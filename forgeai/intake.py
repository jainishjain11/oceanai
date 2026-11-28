"""Stage 1: intake interview -> structured requirements."""
from __future__ import annotations
from . import prompts as P
from .docs import Document, summarize
from .llm import LLM, LLMError

MAX_QUESTIONS = 5
DEFAULT_ANSWER = "No preference - use your best judgement based on the documents."


def ask_questions(llm: LLM, brief: str, docs: list[Document]) -> list[str]:
    try:
        out = llm.json(P.INTAKE_Q_SYS, P.render(P.INTAKE_Q_USER, brief=brief, docs=summarize(docs),
                                                max_q=MAX_QUESTIONS), task="intake_questions", required=["questions"])
        qs = [q.strip() for q in out["questions"] if isinstance(q, str) and q.strip()]
    except LLMError:
        qs = []
    return qs[:MAX_QUESTIONS]          # hard cap enforced in code, not trusted to the model


def interview(llm: LLM, brief: str, docs: list[Document], answer_fn=None) -> list[tuple[str, str]]:
    answer_fn = answer_fn or (lambda q: input(f"\n? {q}\n> ").strip() or DEFAULT_ANSWER)
    return [(q, answer_fn(q)) for q in ask_questions(llm, brief, docs)]


def build_requirements(llm: LLM, brief: str, docs: list[Document], qa: list[tuple[str, str]]) -> dict:
    qa_text = "\n".join(f"- {q} -> {a}" for q, a in qa) or "(none)"
    req = llm.json(P.REQ_SYS, P.render(P.REQ_USER, brief=brief, docs=summarize(docs), qa=qa_text),
                   task="requirements", required=["scope", "must_answer_topics"])
    def lst(k):
        v = req.get(k) or []
        return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
    out = {
        "brief": brief,
        "agent_name": (req.get("agent_name") or "forge-agent").strip().lower().replace(" ", "-")[:40],
        "scope": str(req.get("scope", brief)).strip(),
        "audience": str(req.get("audience") or "general users").strip(),
        "tone": str(req.get("tone") or "clear and professional").strip(),
        "must_answer_topics": lst("must_answer_topics"),
        "must_refuse_topics": lst("must_refuse_topics"),
        "assumptions": lst("assumptions"),
        "clarifications": [{"question": q, "answer": a} for q, a in qa],
        "ungrounded_requests": [],
    }
    if not out["must_answer_topics"]:
        raise ValueError("Requirements stage produced no must-answer topics; brief too vague")
    return out


def requirements_markdown(req: dict) -> str:
    b = lambda xs: "\n".join(f"- {x}" for x in xs) or "- (none)"
    md = [f"# Requirements: {req['agent_name']}", f"**Brief:** {req['brief']}", f"**Scope:** {req['scope']}",
          f"**Audience:** {req['audience']}  \n**Tone:** {req['tone']}",
          "## Must answer\n" + b(req["must_answer_topics"]), "## Must refuse\n" + b(req["must_refuse_topics"]),
          "## Assumptions\n" + b(req["assumptions"]),
          "## Clarifications\n" + b(f"{c['question']} -> {c['answer']}" for c in req["clarifications"])]
    if req.get("ungrounded_requests"):
        md.append("## Ungrounded requests (documents cannot support these)\n" + b(
            f"{u['topic']} ({u['status']}, coverage {u['coverage']}): {u['reason']}" for u in req["ungrounded_requests"]))
    return "\n\n".join(md) + "\n"
