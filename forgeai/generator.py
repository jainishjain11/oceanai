"""Stage 3: declarative agent definition from requirements + documents."""
from __future__ import annotations
import json
from . import prompts as P
from .docs import Document
from .llm import LLM, LLMError
from .tools import REGISTRY, evidence

LEARNED_MARK = "## LEARNED RULES (added by the optimiser)"


def render_prompt(parts: dict) -> str:
    s = parts["base"] + "\n\n## DOMAIN GUIDANCE\n" + parts["domain_guidance"]
    if parts.get("learned_rules"):
        s += "\n\n" + LEARNED_MARK + "\n" + "\n".join(f"- {r}" for r in parts["learned_rules"])
    return s


def select_tools(llm: LLM, req: dict, docs: list[Document]):
    """LLM proposes; deterministic gate disposes. Returns (attached, rationale, rejected)."""
    has_csv = any(d.kind == "csv" for d in docs)
    desc = "\n".join(f"- {t.name}: {t.description}" for t in REGISTRY.values()
                     if has_csv or not t.needs_csv)
    try:
        out = llm.json(P.TOOLSEL_SYS, P.render(P.TOOLSEL_USER, req=json.dumps(
            {k: req[k] for k in ("brief", "scope", "audience", "must_answer_topics")}), tools=desc,
            files=", ".join(f"{d.name}({d.kind})" for d in docs)), task="tool_select", required=["tools"])
        proposed = [t for t in out["tools"] if isinstance(t, str)]
        reasons = out.get("reasons") if isinstance(out.get("reasons"), dict) else {}
    except LLMError:
        proposed, reasons = [], {}
    text = " ".join([req["brief"], req["scope"], *req["must_answer_topics"]])
    attached, why, rejected = [], {}, {}
    for name in dict.fromkeys(proposed):
        tool = REGISTRY.get(name)
        if tool is None:
            rejected[name] = "not in registry"
        elif tool.needs_csv and not has_csv:
            rejected[name] = "no CSV among the documents"
        elif not (ev := evidence(tool, text)):
            rejected[name] = "no evidence in brief/requirements that this tool is needed"
        else:
            attached.append(name)
            why[name] = f"{reasons.get(name, 'proposed by model')} [evidence: '{ev}']"
    return attached, why, rejected


def retrieval_params(docs: list[Document]) -> dict:
    n_text = sum(1 for d in docs if d.kind == "text")
    return {"chunk_words": 150, "overlap": 30, "top_k": 4 if len(docs) <= 5 else 6,
            "min_coverage": 0.34, "query_rewrite": False, "method": "bm25+coverage-gate" if n_text else "bm25-rows"}


def generate(llm: LLM, req: dict, docs: list[Document], docs_dir: str = "docs", model_name: str = "") -> dict:
    fill = dict(name=req["agent_name"], scope=req["scope"], audience=req["audience"], tone=req["tone"],
                answer_topics="; ".join(req["must_answer_topics"]),
                refuse_topics="; ".join(req["must_refuse_topics"]) or "anything outside the scope")
    try:
        guidance = llm.json(P.PERSONA_SYS, P.render(P.PERSONA_USER, req=json.dumps(
            {k: req[k] for k in ("scope", "audience", "tone", "must_answer_topics", "must_refuse_topics")})),
            task="persona", required=["domain_guidance"])["domain_guidance"]
    except LLMError:
        guidance = "Answer plainly and precisely, using the terminology found in the documents."
    parts = {"base": P.render(P.BASE_PROMPT, **fill), "domain_guidance": str(guidance).strip(), "learned_rules": []}
    tools, why, rejected = select_tools(llm, req, docs)
    return {
        "name": req["agent_name"], "version": 0, "model": {"name": model_name, "temperature": 0.0},
        "docs_dir": docs_dir, "prompt_parts": parts, "system_prompt": render_prompt(parts),
        "retrieval": retrieval_params(docs), "tools": tools, "tool_rationale": why, "tools_rejected": rejected,
        "enforce_citation": True,
        "refusal_message": "I can't answer that from the documents I have. Please check with the relevant team.",
        "output_contract": {"format": "json", "fields": {
            "answer": "string", "sources": "list of document file names", "refused": "boolean",
            "refusal_reason": "string|null"}},
    }
