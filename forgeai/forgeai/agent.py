"""Generic runtime: loads ANY ForgeAI agent definition and answers questions with it."""
from __future__ import annotations
import json, os, re
from . import prompts as P
from .conflicts import effective_date
from .docs import chunk_documents, load_folder
from .retrieval import Index
from .textutil import grounding, sentences, tokenize
from .tools import REGISTRY, run_tool
from .llm import LLM, LLMError

REFUSAL_DEFAULT = "I can't answer that from the documents I have."


class Agent:
    def __init__(self, definition: dict, llm: LLM, base_dir: str = "."):
        self.d, self.llm = definition, llm
        docs_dir = definition["docs_dir"]
        self.docs_dir = docs_dir if os.path.isabs(docs_dir) else os.path.join(base_dir, docs_dir)
        self.docs = load_folder(self.docs_dir)
        r = definition["retrieval"]
        self.chunks = chunk_documents(self.docs, int(r["chunk_words"]), int(r["overlap"]))
        self.index = Index(self.chunks)
        self.eff = {d.name: effective_date(d.text) for d in self.docs if d.kind != "csv"}
        self.ctx = {"csv_files": [d.path for d in self.docs if d.kind == "csv"]}

    @classmethod
    def from_file(cls, path: str, llm: LLM) -> "Agent":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f), llm, os.path.dirname(os.path.abspath(path)))

    # ---- helpers ----
    def _refuse(self, reason, trace, retrieved=()):
        return {"answer": self.d.get("refusal_message", REFUSAL_DEFAULT), "sources": [], "refused": True,
                "refusal_reason": reason, "retrieved": list(retrieved), "context_text": "", "tool_calls": [],
                "trace": trace}

    def _maybe_tool(self, question):
        names = self.d.get("tools", [])
        if not names:
            return None
        desc = "\n".join(f"- {n}: {REGISTRY[n].description} args={json.dumps(REGISTRY[n].args)}" for n in names)
        try:
            out = self.llm.json(P.TOOL_DECIDE_SYS, P.render(P.TOOL_DECIDE_USER, tools=desc, question=question),
                                task="tool_decide", required=["tool"], retries=1)
        except LLMError:
            return None
        if out.get("tool") in names:
            args = out.get("args") if isinstance(out.get("args"), dict) else {}
            return {"tool": out["tool"], "args": args, "result": run_tool(out["tool"], self.ctx, args)}
        return None

    # ---- main entry ----
    def ask(self, question: str, history: list[tuple[str, str]] | None = None) -> dict:
        r, trace = self.d["retrieval"], []
        history = history or []
        query = question
        if history and len(tokenize(question)) < 4:
            query = history[-1][0] + " " + question
        if r.get("query_rewrite"):
            try:
                hist = " / ".join(q for q, _ in history[-2:]) or "(none)"
                query = self.llm.json(P.REWRITE_SYS, P.render(P.REWRITE_USER, history=hist, question=question),
                                      task="query_rewrite", required=["query"], retries=1)["query"] or query
            except LLMError:
                trace.append("query rewrite failed; used raw question")
        hits = self.index.search(query, int(r["top_k"]))
        coverage = max((h.coverage for h in hits), default=0.0)
        trace.append(f"retrieval coverage={coverage:.2f} (min {r['min_coverage']})")
        retrieved = [{"id": h.chunk.id, "doc": h.chunk.doc, "coverage": round(h.coverage, 2)} for h in hits]

        tool = self._maybe_tool(question)
        if tool:
            trace.append(f"tool {tool['tool']} -> {tool['result'][:80]}")
        if coverage < float(r["min_coverage"]) and not tool:
            return self._refuse("low retrieval coverage", trace, retrieved)

        ctx_lines = [f"[S{i+1}] (source: {h.chunk.doc}{', effective ' + self.eff[h.chunk.doc] if self.eff.get(h.chunk.doc) else ''}) "
                     f"{re.sub(r'\s+', ' ', h.chunk.text)}"
                     for i, h in enumerate(hits)]
        context_text = " ".join(f"{h.chunk.doc} {h.chunk.text}" for h in hits)   # source names count as supported text
        tools_block = f"TOOL RESULTS:\n{tool['tool']}: {tool['result']}" if tool else ""
        if tool:
            context_text += " " + tool["result"]
        hist_block = ("CONVERSATION SO FAR:\n" + "\n".join(f"User: {q}\nAssistant: {a}" for q, a in history[-2:])
                      ) if history else ""
        user = P.render(P.ANSWER_USER, context="\n".join(ctx_lines) or "(none)", tools=tools_block,
                        history=hist_block, question=question)
        try:
            out = self.llm.json(self.d["system_prompt"], user, task="agent_answer",
                                required=["answer", "refused"], retries=1,
                                temperature=self.d.get("model", {}).get("temperature", 0.0))
        except LLMError as e:
            trace.append(f"contract violation: {e}")
            return self._refuse("model output violated the output contract", trace, retrieved)

        answer = str(out.get("answer", "")).strip()
        refused = bool(out.get("refused"))
        retrieved_docs = {h.chunk.doc for h in hits}
        sources = [s for s in (out.get("sources") or []) if s in retrieved_docs]
        if not refused and not sources and not tool and self.d.get("enforce_citation", True):
            # deterministic attribution: cite retrieved docs whose text actually supports the answer
            sources = sorted({h.chunk.doc for h in hits if grounding(answer, h.chunk.text, doc_thresh=0.6)[0]})
            trace.append(f"model cited nothing; attributed sources={sources}")
            if not sources:
                return self._refuse("uncited/unsupported answer suppressed", trace, retrieved)
        return {"answer": answer, "sources": sources, "refused": refused,
                "refusal_reason": out.get("refusal_reason"), "retrieved": retrieved,
                "context_text": context_text, "tool_calls": [tool] if tool else [], "trace": trace}
