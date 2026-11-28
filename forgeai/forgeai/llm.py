"""Thin LLM client (Ollama or any OpenAI-compatible server) with JSON repair + budget tracking."""
from __future__ import annotations
import json, time, urllib.request


class LLMError(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


def extract_json(text: str):
    """Pull the first valid JSON object/array out of messy model output."""
    text = text.replace("```json", "").replace("```", "").strip()
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                return dec.raw_decode(text[i:])[0]
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON found in model output")


class LLM:
    def __init__(self, model="qwen2.5:3b-instruct", backend="ollama", base_url=None,
                 timeout=180, max_calls=None):
        self.model, self.backend, self.timeout, self.max_calls = model, backend, timeout, max_calls
        self.base_url = (base_url or ("http://localhost:11434" if backend == "ollama"
                                      else "http://localhost:11434/v1")).rstrip("/")
        self.calls = 0
        self.latency = 0.0
        self.chars_in = 0
        self.chars_out = 0

    def stats(self) -> dict:
        return {"model": self.model, "calls": self.calls, "latency_s": round(self.latency, 1),
                "chars_in": self.chars_in, "chars_out": self.chars_out}

    def _post(self, path, payload):
        req = urllib.request.Request(self.base_url + path, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except Exception as e:
            raise LLMError(f"LLM request failed: {e}") from e

    def chat(self, system: str, user: str, task: str = "generic", temperature: float = 0.0,
             json_mode: bool = False) -> str:
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise BudgetExceeded(f"LLM call budget of {self.max_calls} exhausted")
        self.calls += 1
        self.chars_in += len(system) + len(user)
        t0 = time.time()
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if self.backend == "ollama":
            p = {"model": self.model, "messages": msgs, "stream": False,
                 "options": {"temperature": temperature}}
            if json_mode:
                p["format"] = "json"
            out = self._post("/api/chat", p)["message"]["content"]
        else:
            p = {"model": self.model, "messages": msgs, "temperature": temperature}
            if json_mode:
                p["response_format"] = {"type": "json_object"}
            out = self._post("/chat/completions", p)["choices"][0]["message"]["content"]
        self.latency += time.time() - t0
        self.chars_out += len(out)
        return out

    def json(self, system, user, task="generic", required=None, retries=2, temperature=0.0):
        """Ask for JSON; on parse/shape failure re-ask with the error (small models need this)."""
        u, last = user, None
        for attempt in range(retries + 1):
            raw = self.chat(system, u, task, temperature + 0.2 * attempt, json_mode=True)
            try:
                obj = extract_json(raw)
                if required and (not isinstance(obj, dict) or any(k not in obj for k in required)):
                    raise ValueError(f"missing keys, need {required}")
                return obj
            except ValueError as e:
                last = e
                u = user + f"\n\nYour previous reply was invalid ({e}). Reply with ONLY valid JSON."
        raise LLMError(f"no valid JSON after {retries + 1} attempts for task '{task}': {last}")
