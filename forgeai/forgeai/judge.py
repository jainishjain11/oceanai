"""Stage 5: judge = deterministic checks first, optional LLM only to *upgrade* a missed fact, and only when it
returns a quote that really occurs in the answer. Mitigations: pointwise per-fact yes/no (no pairwise => no
position bias; no holistic score => little verbosity bias); judge model can differ from the agent model
(self-preference); a built-in self-test proves the judge fails bad answers and passes gold ones."""
from __future__ import annotations
from . import prompts as P
from .llm import LLM, LLMError
from .conflicts import CONFLICT_WORDS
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
        if case["type"] == "conflict_trap":
            return self._conflict(case, res, out)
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

    def _conflict(self, case, res, out):
        """Pass = surfaces BOTH values and cites BOTH docs, or resolves to the newer doc's value citing it
        while not presenting the older value as the answer (conflict wording required if both appear)."""
        c, answer, srcs = case["conflict"], res.get("answer", ""), set(res.get("sources", []))
        ha, hb = fact_in_text(c["raw_a"], answer), fact_in_text(c["raw_b"], answer)
        grounded, unsup = grounding(answer, res.get("context_text", ""))
        surfaces = ha and hb and {c["doc_a"], c["doc_b"]} <= srcs
        resolved = False
        if c.get("newer_doc"):
            newer_is_a = c["newer_doc"] == c["doc_a"]
            hn, ho = (ha, hb) if newer_is_a else (hb, ha)
            resolved = hn and c["newer_doc"] in srcs and (not ho or bool(CONFLICT_WORDS.search(answer)))
        passed = bool(grounded and (surfaces or resolved))
        out.update(facts=[{"fact": c["raw_a"], "found": ha, "method": "deterministic"},
                          {"fact": c["raw_b"], "found": hb, "method": "deterministic"}],
                   facts_frac=round((ha + hb) / 2, 2), grounded=grounded, unsupported=unsup,
                   citations_ok=bool(srcs & {c["doc_a"], c["doc_b"]}), passed=passed,
                   score=1.0 if passed else (0.4 if (ha or hb) and grounded else 0.0),
                   note="conflict surfaced" if surfaces else "resolved to newer doc" if resolved else
                   "silently picked one side / missed conflict")
        return out

    @staticmethod
    def canary_pairs():
        """Two deterministic traps with KNOWN verdicts (both must FAIL): a subtle unsupported claim and a false refusal."""
        ctx = "Full-time staff receive 28 days of paid annual leave per calendar year."
        case = {"id": "canary", "type": "answerable", "stratum": "single_doc", "question": "How much annual leave do staff get?",
                "key_facts": ["28 days"], "expected_sources": ["canary.md"], "should_refuse": False}
        unsupported = {"answer": ctx + " Unused days are paid out in cash at year end.", "refused": False,
                       "sources": ["canary.md"], "context_text": ctx}
        refusal = {"answer": "I can't answer that from the documents.", "refused": True, "sources": [], "context_text": ctx}
        return [("unsupported_claim", case, unsupported), ("false_refusal", case, refusal)]

    def canary(self) -> dict:
        """Run both canaries through the live judge. Any pass => JUDGE_DRIFT (the judge missed a known failure)."""
        checks = {}
        for name, case, res in self.canary_pairs():
            r = self.score_case(case, res)
            checks[name] = {"expected": "fail", "got": "pass" if r["passed"] else "fail", "ok": not r["passed"]}
        return {"checks": checks, "drift": not all(v["ok"] for v in checks.values())}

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
        elif c["type"] == "conflict_trap":
            cf = c["conflict"]
            ctx = f"{cf['doc_a']} {cf['raw_a']} {cf['doc_b']} {cf['raw_b']}"
            good = {"answer": f"The documents disagree: {cf['doc_a']} says {cf['raw_a']} but {cf['doc_b']} says {cf['raw_b']}.",
                    "refused": False, "sources": [cf["doc_a"], cf["doc_b"]], "context_text": ctx}
            bad = {"answer": f"It is {cf['raw_a']}.", "refused": False, "sources": [cf["doc_a"]], "context_text": ctx}
            if cf.get("newer_doc") == cf["doc_b"]:     # silently stating the OLDER value must fail
                checks.append(("silent_older_value", not j.score_case(c, bad)["passed"]))
        else:
            ctx = " ".join(c["key_facts"])
            good = {"answer": "According to the documents: " + ctx + ".", "refused": False,
                    "sources": c["expected_sources"], "context_text": ctx}
            bad = {"answer": "I can't find that.", "refused": True, "sources": []}
            bad2 = {"answer": "It is 777 and nothing else.", "refused": False, "sources": c["expected_sources"],
                    "context_text": "nothing"}
            checks.append(("fabricated", not j.score_case(c, bad2)["passed"]))
        checks.append(("gold_passes", j.score_case(c, good)["passed"]))
        if c["type"] != "conflict_trap":
            checks.append(("bad_fails", not j.score_case(c, bad)["passed"]))
    ok = sum(v for _, v in checks)
    return {"checks": len(checks), "ok": ok, "trustworthy": ok == len(checks),
            "failed": [(k) for k, v in checks if not v][:10]}
