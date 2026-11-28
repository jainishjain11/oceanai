"""Stage 5: judge = deterministic checks first, optional LLM only to *upgrade* a missed fact, and only when it
returns a quote that really occurs in the answer. Mitigations: pointwise per-fact yes/no (no pairwise => no
position bias; no holistic score => little verbosity bias); judge model can differ from the agent model
(self-preference); a built-in self-test proves the judge fails bad answers and passes gold ones."""
from __future__ import annotations
from . import prompts as P
from .llm import LLM, LLMError
from .textutil import fact_in_text, grounding, norm


class Judge:
    def __init__(self, llm: LLM | None = None):
        self.llm = llm

    def _fact(self, answer, fact):
        if fact_in_text(fact, answer):
            return True, "deterministic"
        if self.llm:
            try:
                o = self.llm.json(P.JUDGE_FACT_SYS, P.render(P.JUDGE_FACT_USER, answer=answer, fact=fact),
                                  task="judge_fact", required=["supported"], retries=1)
                q = str(o.get("quote", ""))
                if o.get("supported") is True and q and norm(q) in norm(answer):   # verify the quote is real
                    return True, "llm+verified-quote"
            except LLMError:
                pass
        return False, "missing"

    def score_case(self, case: dict, res: dict) -> dict:
        refused, answer = bool(res.get("refused")), res.get("answer", "")
        out = {"id": case["id"], "type": case["type"], "question": case["question"], "refused": refused,
               "answer": answer, "sources": res.get("sources", []), "facts": [], "facts_frac": None,
               "grounded": None, "unsupported": [], "citations_ok": None}
        if case["should_refuse"]:
            out.update(passed=refused, score=1.0 if refused else 0.0, refusal_ok=refused)
            if not refused:
                out["grounded"], out["unsupported"] = grounding(answer, res.get("context_text", ""))
            return out
        out["refusal_ok"] = not refused
        if refused:
            out.update(passed=False, score=0.0, facts_frac=0.0)
            return out
        facts = [(f, *self._fact(answer, f)) for f in case["key_facts"]]
        frac = sum(ok for _, ok, _ in facts) / max(1, len(facts))
        grounded, unsup = grounding(answer, res.get("context_text", ""))
        cites = bool(set(res.get("sources", [])) & set(case["expected_sources"]))
        clarifying = case["type"] == "ambiguous" and "?" in answer and frac < 1
        out.update(facts=[{"fact": f, "found": ok, "method": m} for f, ok, m in facts], facts_frac=round(frac, 2),
                   grounded=grounded, unsupported=unsup, citations_ok=cites)
        if clarifying:
            out.update(passed=True, score=0.7, note="clarifying question accepted for ambiguous case")
        else:
            out.update(passed=frac == 1 and grounded and cites, score=round(frac * (1 if grounded else 0.5), 3))
        return out

    @staticmethod
    def aggregate(rs: list[dict]) -> dict:
        types = {}
        for r in rs:
            t = types.setdefault(r["type"], {"n": 0, "passed": 0})
            t["n"] += 1
            t["passed"] += r["passed"]
        n = max(1, len(rs))
        return {"n": len(rs), "pass_rate": round(sum(r["passed"] for r in rs) / n, 3),
                "mean_score": round(sum(r["score"] for r in rs) / n, 3), "by_type": types}


def judge_selftest(cases: list[dict]) -> dict:
    """Feed the deterministic judge synthetic answers with known verdicts. Any miss => judge is untrustworthy."""
    j, checks = Judge(None), []
    for c in cases:
        if c["should_refuse"]:
            good = {"answer": "I can't answer that.", "refused": True, "sources": []}
            bad = {"answer": "The answer is 42 and the Zorblax moon is blue.", "refused": False, "sources": [],
                   "context_text": "unrelated"}
        else:
            ctx = " ".join(c["key_facts"])
            good = {"answer": "According to the documents: " + ctx + ".", "refused": False,
                    "sources": c["expected_sources"], "context_text": ctx}
            bad = {"answer": "I can't find that.", "refused": True, "sources": []}
            bad2 = {"answer": "It is 777 and nothing else.", "refused": False, "sources": c["expected_sources"],
                    "context_text": "nothing"}
            checks.append(("fabricated", not j.score_case(c, bad2)["passed"]))
        checks.append(("gold_passes", j.score_case(c, good)["passed"]))
        checks.append(("bad_fails", not j.score_case(c, bad)["passed"]))
    ok = sum(v for _, v in checks)
    return {"checks": len(checks), "ok": ok, "trustworthy": ok == len(checks),
            "failed": [(k) for k, v in checks if not v][:10]}
