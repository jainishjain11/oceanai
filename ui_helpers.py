"""UI-independent helpers for app.py. NO Streamlit import here (so they are unit-testable and the core
`forgeai` package stays Streamlit-free)."""
from __future__ import annotations
import io, json, os, tempfile, threading, time, zipfile
from dataclasses import dataclass
from typing import Callable

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"       # any OpenAI-compatible endpoint works (OpenRouter, OpenAI, ...)
DEFAULT_MODEL = "llama-3.1-8b-instant"                     # override with FORGEAI_MODEL if your provider renamed it
ALLOWED_EXT = (".pdf", ".txt", ".md", ".csv")
MAX_FILES, MAX_BYTES = 5, 5 * 1024 * 1024
PREFERRED_RUNS = ("hr", "spares")
MOCK_BANNER = ("Demo mode: no OPENAI_API_KEY configured, so chat and live builds use a deterministic MockLLM "
               "(plumbing only, NOT model quality). Committed runs are fully inspectable. Add a key in the sidebar or "
               "app secrets to use a real model.")


# ---------------- paths & runs ----------------
def runs_root() -> str:
    p = os.environ.get("FORGEAI_RUNS_DIR", "runs")
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def workdir() -> str:
    p = os.environ.get("FORGEAI_WORKDIR") or os.path.join(tempfile.gettempdir(), "forgeai_live")
    os.makedirs(p, exist_ok=True)
    return p


def _agent_dirs(root: str) -> dict:
    if not os.path.isdir(root):
        return {}
    found = {n: os.path.join(root, n) for n in sorted(os.listdir(root))
             if os.path.isfile(os.path.join(root, n, "agent.json"))}
    order = [n for n in PREFERRED_RUNS if n in found] + [n for n in found if n not in PREFERRED_RUNS]
    return {n: found[n] for n in order}


def discover_runs() -> dict:
    """name -> run dir for committed runs (runs/hr, runs/spares first) and live builds."""
    out = {f"{n} (committed)": p for n, p in _agent_dirs(runs_root()).items()}
    out.update({f"{n} (live build)": p for n, p in _agent_dirs(workdir()).items()})
    return out


def _read(path: str, as_json: bool = False):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return json.load(f) if as_json else f.read()
    except (OSError, ValueError):
        return None


def load_run(path: str) -> dict:
    j = lambda n: _read(os.path.join(path, n), True)
    t = lambda n: _read(os.path.join(path, n))
    return {"path": path, "name": os.path.basename(path), "report": t("REPORT.md"), "gap_diff": t("gap_diff.md"),
            "scorecard": t("scorecard.md"), "requirements_md": t("requirements.md"), "requirements": j("requirements.json"),
            "agent": j("agent.json"), "agent_v0": j("agent.v0.json"), "eval_set": j("eval_set.json"),
            "iterations": j("iterations.json") or [], "holdout": j("holdout_results.json") or {},
            "final_results": j("final_results.json") or [], "conflicts": j("conflicts.json"),
            "inventory": j("inventory.json"), "selftest": j("judge_selftest.json")}


def run_summary(run: dict) -> dict:
    its, hold = run["iterations"], run["holdout"]
    final = None
    if its:
        final = its[-2]["agg"] if len(its) > 1 and its[-1].get("reverted") else its[-1]["agg"]
    drift = any(i.get("judge_drift") for i in its) or any(
        hold.get(k, {}).get("drift") for k in ("canary_baseline", "canary_final"))
    has_canary = any("canary" in i for i in its) or "canary_baseline" in hold
    meta = (run["eval_set"] or {}).get("meta", {})
    return {"opt_base": its[0]["agg"]["pass_rate"] if its else None, "opt_final": final["pass_rate"] if final else None,
            "hold_base": hold.get("baseline", {}).get("pass_rate"), "hold_final": hold.get("final", {}).get("pass_rate"),
            "overfit": hold.get("overfit", {}).get("overfit_suspected"), "n_cases": meta.get("n_cases"),
            "n_holdout": hold.get("n"), "canary": "JUDGE_DRIFT" if drift else ("ok" if has_canary else "n/a"),
            "tools": (run["agent"] or {}).get("tools", []), "mock": "MOCK RUN" in (run["report"] or ""),
            "selftest_ok": (run["selftest"] or {}).get("trustworthy")}


def zip_run(path: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(path):
            for f in files:
                full = os.path.join(base, f)
                z.write(full, os.path.relpath(full, os.path.dirname(path)))
    return buf.getvalue()


# ---------------- uploads ----------------
def validate_uploads(files: list[tuple[str, bytes]]) -> tuple[list[tuple[str, bytes]], list[str]]:
    errs, clean, seen = [], [], set()
    if not files:
        return [], ["Upload 1-5 documents (.pdf, .txt, .md, .csv)."]
    if len(files) > MAX_FILES:
        errs.append(f"At most {MAX_FILES} documents (got {len(files)}).")
    for name, data in files[:MAX_FILES]:
        base = os.path.basename(name.replace("\\", "/"))
        if not base.lower().endswith(ALLOWED_EXT):
            errs.append(f"{base}: unsupported type (allowed: {', '.join(ALLOWED_EXT)}).")
        elif len(data) > MAX_BYTES:
            errs.append(f"{base}: larger than {MAX_BYTES // (1024 * 1024)} MB.")
        elif not data:
            errs.append(f"{base}: empty file.")
        elif base in seen:
            errs.append(f"{base}: duplicate file name.")
        else:
            seen.add(base)
            clean.append((base, data))
    return clean, errs


# ---------------- LLM configuration (env / st.secrets / sidebar) with zero-config fallback ----------------
@dataclass
class LLMConfig:
    mock: bool
    api_key: str = ""
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    judge_model: str | None = None

    @property
    def signature(self) -> tuple:
        return (self.mock, self.base_url, self.model, self.judge_model, bool(self.api_key))

    def make_llm(self, max_calls: int | None = None):
        if self.mock:
            from forgeai.mock_llm import MockLLM
            return MockLLM(max_calls=max_calls)
        from forgeai.llm import LLM
        return LLM(self.model, "openai", self.base_url, max_calls=max_calls, api_key=self.api_key)

    def make_judge(self):
        if self.mock or not self.judge_model:
            return None                                   # deterministic-only judge
        from forgeai.llm import LLM
        return LLM(self.judge_model, "openai", self.base_url, api_key=self.api_key)

    def banner(self) -> str:
        host = self.base_url.split("//")[-1].split("/")[0]
        return MOCK_BANNER if self.mock else (
            f"Live LLM: {self.model} via {host}" + (f" | judge: {self.judge_model}" if self.judge_model
                                                    else " | judge: deterministic (set FORGEAI_JUDGE_MODEL for an LLM judge)"))


def resolve_llms(env, secrets: dict | None = None, overrides: dict | None = None) -> LLMConfig:
    """Priority: sidebar overrides > st.secrets > environment. No key => MockLLM (the hosted app never crashes)."""
    secrets, overrides = secrets or {}, overrides or {}
    pick = lambda k: str(overrides.get(k) or secrets.get(k) or env.get(k) or "").strip()
    key = pick("OPENAI_API_KEY")
    return LLMConfig(mock=not key, api_key=key, base_url=pick("OPENAI_BASE_URL") or DEFAULT_BASE_URL,
                     model=pick("FORGEAI_MODEL") or DEFAULT_MODEL, judge_model=pick("FORGEAI_JUDGE_MODEL") or None)


# ---------------- background build job (supports the human checkpoint without blocking Streamlit) ----------------
class BuildJob:
    def __init__(self, brief: str, files: list[tuple[str, bytes]], cfg: LLMConfig, strict=False, approve=False,
                 max_iters=3, budget: int | None = None):
        self.cfg, self.brief, self.strict, self.approve_requirements = cfg, brief, strict, approve
        self.max_iters, self.budget = max_iters, budget
        self.id = time.strftime("%Y%m%d-%H%M%S")
        self.out_dir = os.path.join(workdir(), f"live-{self.id}")
        self.docs_dir = tempfile.mkdtemp(prefix="forgeai_docs_")
        for name, data in files:
            with open(os.path.join(self.docs_dir, name), "wb") as f:
                f.write(data)
        self.logs: list[str] = []
        self.status, self.error, self.req_path = "queued", None, None
        self._event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.status = "running"
        self._thread.start()

    def _approve_fn(self, path: str):
        self.req_path, self.status = path, "awaiting_approval"
        self._event.wait(900)                                # 15 min, then continue with the unedited requirements
        self.status = "running"

    def approve(self, edited_json: str) -> str | None:
        try:
            req = json.loads(edited_json)
            if not isinstance(req, dict) or not req.get("must_answer_topics") or not req.get("scope"):
                return "Requirements need a 'scope' and a non-empty 'must_answer_topics' list."
        except ValueError as e:
            return f"Invalid JSON: {e}"
        with open(self.req_path, "w", encoding="utf-8") as f:
            json.dump(req, f, indent=2, ensure_ascii=False)
        self._event.set()
        return None

    def _run(self):
        from forgeai.factory import build_agent
        from forgeai.intake import DEFAULT_ANSWER
        try:
            build_agent(self.brief, self.docs_dir, self.out_dir, self.cfg.make_llm(self.budget), self.cfg.make_judge(),
                        answer_fn=lambda q: DEFAULT_ANSWER, max_iters=self.max_iters, strict=self.strict,
                        approve_fn=self._approve_fn if self.approve_requirements else None,
                        log=lambda m: self.logs.append(str(m)), mock=self.cfg.mock)
            self.status = "done"
        except Exception as e:                               # FactoryAbort, BudgetExceeded, LLMError ...
            self.error, self.status = f"{type(e).__name__}: {e}", "error"

