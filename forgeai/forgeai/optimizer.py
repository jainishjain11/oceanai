"""Stage 6: critic-optimizer. Classify each failure, apply TARGETED fixes (parameter nudges / one learned rule),
re-run, revert if the score drops. Max 3 iterations; everything is logged."""
from __future__ import annotations
import copy
from collections import Counter, defaultdict
from . import prompts as P
from .generator import render_prompt
from .judge import Judge
from .llm import BudgetExceeded, LLM, LLMError

CATS = ("retrieval_miss", "wrong_refusal", "hallucination", "prompt_defect")
TEMPLATES = {
    "wrong_refusal": "If the context contains relevant information, answer with what it states (note anything missing); refuse only when it has nothing relevant.",
    "hallucination": "State only facts present in the context. If a requested detail is absent, say so and set refused=true instead of guessing.",
    "conflict": "When sources give different values for the same item, state both with their sources, say they disagree, and prefer the more recent dated document.",
    "prompt_defect": "Quote exact figures, names and durations from the context and cite the source document for every answer.",
}


def classify(case: dict, res: dict, j: dict) -> str | None:
    if j["passed"]:
        return None
    if case["should_refuse"]:
        return "hallucination"                      # answered something it should have refused
    got = {r["doc"] for r in res.get("retrieved", [])}
    if not set(case["expected_sources"]) <= got:
        return "retrieval_miss"
    if j["refused"]:
        return "wrong_refusal"
    if j["grounded"] is False:
        return "hallucination"
    return "prompt_defect"


def _rule(llm, cat, examples, existing):
    r = None
    try:
        r = str(llm.json(P.RULE_SYS, P.render(P.RULE_USER, category=cat, examples="\n".join(examples[:4])),
                         task="rule_patch", required=["rule"], retries=1)["rule"]).strip()
    except LLMError:
        pass
    if not r or not (20 <= len(r) <= 300) or "\n" in r or r in existing:
        r = TEMPLATES[cat]
    return r if r not in existing else None


def apply_fixes(defn: dict, by_cat: dict, llm: LLM):
    """by_cat: category -> list of (case, res, judged). Returns (new_definition, changes)."""
    d, changes, touched = copy.deepcopy(defn), [], set()
    ranked = sorted(((c, v) for c, v in by_cat.items() if v), key=lambda kv: -len(kv[1]))[:2]
    for cat, items in ranked:
        ids = [c["id"] for c, _, _ in items]
        r = d["retrieval"]

        def change(param, old, new, why):
            changes.append({"category": cat, "param": param, "old": old, "new": new, "why": why, "addresses": ids})

        if cat == "retrieval_miss":
            if not r["query_rewrite"] and "query_rewrite" not in touched:
                r["query_rewrite"] = True; change("retrieval.query_rewrite", False, True, "expected source not retrieved; add LLM query rewrite")
            elif r["top_k"] < 8 and "top_k" not in touched:
                change("retrieval.top_k", r["top_k"], r["top_k"] + 2, "expected source not in top-k"); r["top_k"] += 2
            elif r["chunk_words"] > 80 and "chunk_words" not in touched:
                new = int(r["chunk_words"] * 0.7); change("retrieval.chunk_words", r["chunk_words"], new, "chunks too coarse to rank the right passage"); r["chunk_words"] = new
            touched.add("top_k")
        elif cat in ("wrong_refusal", "hallucination"):
            delta = -0.1 if cat == "wrong_refusal" else 0.1
            new = round(min(0.6, max(0.15, r["min_coverage"] + delta)), 2)
            if "min_coverage" not in touched and new != r["min_coverage"]:
                change("retrieval.min_coverage", r["min_coverage"], new,
                       "answerable questions gated out" if delta < 0 else "unanswerable questions passed the gate")
                r["min_coverage"] = new; touched.add("min_coverage")
        if cat in ("wrong_refusal", "hallucination", "prompt_defect"):
            ex = [f"{c['question']} -> {j['answer'][:100]!r} -> expected {c['key_facts'] or 'REFUSAL'}" for c, _, j in items]
            parts = d["prompt_parts"]
            if len(parts["learned_rules"]) < 5:
                kind = "conflict" if cat == "prompt_defect" and all(c["type"] == "conflict_trap" for c, _, _ in items) else cat
                rule = _rule(llm, kind, ex, parts["learned_rules"])
                if rule:
                    parts["learned_rules"].append(rule)
                    change("prompt.learned_rules", None, rule, f"targeted rule for {cat}")
    d["system_prompt"] = render_prompt(d["prompt_parts"])
    d["version"] = defn.get("version", 0) + 1
    return d, changes


def optimize(defn, cases, run_eval, llm, max_iters=3, target=0.9, min_gain=0.01, log=print):
    """run_eval(definition) -> (results, judged, canary). `cases` must be the OPTIMISATION split only; the blind holdout
    never reaches this function. Halts if a judge canary fails (JUDGE_DRIFT). Returns (best_def, log, results, judged)."""
    iters, cur, stalls = [], defn, 0
    res, jud, can = run_eval(cur)
    agg = Judge.aggregate(jud)
    iters.append({"iteration": 0, "definition_version": cur.get("version", 0), "agg": agg, "changes": [],
                  "note": "baseline", "canary": can, "judge_drift": can["drift"]})
    log(f"iter 0 baseline: pass_rate={agg['pass_rate']} score={agg['mean_score']} canary_drift={can['drift']}")
    if can["drift"]:
        iters[-1]["stop"] = "JUDGE_DRIFT at baseline: judge failed a canary, optimisation not attempted"
        return cur, iters, res, jud
    for i in range(1, max_iters + 1):
        by_cat = defaultdict(list)
        for c, r, j in zip(cases, res, jud):
            k = classify(c, r, j)
            if k:
                by_cat[k].append((c, r, j))
        counts = {k: len(v) for k, v in by_cat.items()}
        if not counts or agg["pass_rate"] >= target:
            iters[-1]["stop"] = "target reached" if counts else "no failures"
            break
        new_def, changes = apply_fixes(cur, by_cat, llm)
        if not changes:
            iters[-1]["stop"] = "no remaining automatic fix for: " + ", ".join(counts)
            break
        try:
            res2, jud2, can2 = run_eval(new_def)
        except BudgetExceeded:
            iters[-1]["stop"] = "budget exhausted"
            break
        agg2 = Judge.aggregate(jud2)
        before_pass = {j["id"] for j in jud if j["passed"]}
        after_pass = {j["id"] for j in jud2 if j["passed"]}
        entry = {"iteration": i, "failures_before": counts, "changes": changes,
                 "score_before": agg["mean_score"], "score_after": agg2["mean_score"],
                 "pass_before": agg["pass_rate"], "pass_after": agg2["pass_rate"], "agg": agg2,
                 "fixed": sorted(after_pass - before_pass), "regressed": sorted(before_pass - after_pass),
                 "reverted": False, "canary": can2, "judge_drift": can2["drift"]}
        log(f"iter {i}: {counts} -> pass {agg['pass_rate']}->{agg2['pass_rate']} score {agg['mean_score']}->{agg2['mean_score']}")
        if can2["drift"]:
            entry["reverted"], entry["stop"] = True, "JUDGE_DRIFT: canary failed, scores untrustworthy; change reverted"
            iters.append(entry)
            break
        if agg2["mean_score"] < agg["mean_score"] or agg2["pass_rate"] < agg["pass_rate"]:
            entry["reverted"], entry["stop"] = True, "change made things worse; reverted"
            iters.append(entry)
            break
        gain = agg2["mean_score"] - agg["mean_score"]
        cur, res, jud, agg = new_def, res2, jud2, agg2
        iters.append(entry)
        stalls = stalls + 1 if gain < min_gain else 0   # a single flat step is allowed (multi-rung fix ladders)
        if stalls >= 2:
            entry["stop"] = "diminishing returns (two consecutive iterations with gain < %.2f)" % min_gain
            break
    return cur, iters, res, jud
