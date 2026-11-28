"""Stage 2: groundability guard. Flags requested topics the documents cannot support so the generated agent
is told to refuse them instead of hallucinating. Deterministic coverage decides the clear cases; the LLM only
arbitrates the grey zone (and may not upgrade a topic that has near-zero lexical support)."""
from __future__ import annotations
from . import prompts as P
from .llm import LLM, LLMError
from .retrieval import Index

SUPPORTED_AT, UNSUPPORTED_BELOW = 0.67, 0.34


class FactoryAbort(RuntimeError):
    pass


def check_topics(llm: LLM | None, index: Index, topics: list[str]) -> list[dict]:
    out = []
    for t in topics:
        hits = index.search(t, 3)
        cov = round(max((h.coverage for h in hits), default=0.0), 2)
        ev = hits[0].chunk.doc if hits else None
        if cov >= SUPPORTED_AT:
            status, reason = "supported", "strong lexical coverage"
        elif cov < UNSUPPORTED_BELOW:
            status, reason = "unsupported", "documents barely mention this topic"
        else:
            status, reason = "partial", "grey zone"
            if llm:
                try:
                    ex = "\n".join(f"({h.chunk.doc}) {h.chunk.text[:400]}" for h in hits)
                    v = llm.json(P.GROUND_SYS, P.render(P.GROUND_USER, topic=t, excerpts=ex),
                                 task="groundability", required=["verdict"], retries=1)
                    if v.get("verdict") in ("supported", "partial", "unsupported"):
                        status, reason = v["verdict"], str(v.get("reason", ""))[:200]
                except LLMError:
                    pass
        out.append({"topic": t, "coverage": cov, "status": status, "reason": reason, "evidence_doc": ev})
    return out


def apply_guard(req: dict, findings: list[dict], strict=False) -> dict:
    bad = [f for f in findings if f["status"] == "unsupported"]
    if strict and bad:
        raise FactoryAbort("Brief asks for topics the documents cannot support: " + ", ".join(f["topic"] for f in bad))
    keep = [f["topic"] for f in findings if f["status"] != "unsupported"]
    if not keep:
        raise FactoryAbort("None of the requested topics are supported by the documents; refusing to build an "
                           "agent that would have to hallucinate everything.")
    req = dict(req)
    req["must_answer_topics"] = keep
    req["ungrounded_requests"] = bad
    req["must_refuse_topics"] = req["must_refuse_topics"] + [
        f"{f['topic']} (not covered by the documents: say so, never guess)" for f in bad]
    return req
