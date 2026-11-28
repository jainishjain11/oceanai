"""Groundability guard. Deterministic coverage decides clear cases; the LLM only arbitrates the grey zone.
A request is 'supported_by_tool' when the documents lack it but a registry tool legitimately provides it."""
from __future__ import annotations
from . import prompts as P
from .inventory import SUPPORTED_AT, UNSUPPORTED_BELOW, classify_text
from .llm import LLM, LLMError
from .retrieval import Index


class FactoryAbort(RuntimeError):
    pass


def check_topics(llm: LLM | None, index: Index, topics: list[str], has_csv: bool = False) -> list[dict]:
    out = []
    for t in topics:
        status, cov, missing, ev, tool = classify_text(index, t, has_csv)
        reason = {"supported": "strong lexical coverage", "unsupported": "documents barely mention this topic",
                  "supported_by_tool": f"not in documents but provided by tool '{tool}'",
                  "partial": "grey zone"}[status]
        if status == "partial" and llm:
            try:
                hits = index.search(t, 3)
                ex = "\n".join(f"({h.chunk.doc}) {h.chunk.text[:400]}" for h in hits)
                v = llm.json(P.GROUND_SYS, P.render(P.GROUND_USER, topic=t, excerpts=ex),
                             task="groundability", required=["verdict"], retries=1)
                if v.get("verdict") in ("supported", "partial", "unsupported"):
                    status, reason = v["verdict"], str(v.get("reason", ""))[:200]
            except LLMError:
                pass
        out.append({"topic": t, "coverage": cov, "status": status, "reason": reason, "evidence_doc": ev,
                    "missing_terms": missing, "tool": tool})
    return out


def apply_guard(req: dict, findings: list[dict], strict=False, brief_findings: list[dict] | None = None) -> dict:
    bad = [f for f in findings if f["status"] == "unsupported"]
    seen = {f["topic"].lower() for f in bad}
    for b in brief_findings or []:                      # unsupported brief clauses found BEFORE requirements
        if b["status"] == "unsupported" and b["request"].lower() not in seen:
            bad.append({"topic": b["request"], "status": "unsupported", "coverage": b["coverage"],
                        "reason": "brief clause not supported by documents", "evidence_doc": b["evidence_doc"]})
            seen.add(b["request"].lower())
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
