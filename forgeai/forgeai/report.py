"""Honest reporting for ForgeAI — Zero-Trust Agent Factory."""
from __future__ import annotations
from collections import Counter
from .conflicts import conflicts_markdown
from .optimizer import classify

TITLE = "ForgeAI — Zero-Trust Agent Factory"
WHY = {"retrieval_miss": "right passage never reached the model (chunking/ranking limits of BM25)",
       "wrong_refusal": "agent refused although the answer exists (gate or prompt too strict)",
       "hallucination": "answered with content not supported by retrieved context / failed to refuse",
       "prompt_defect": "context was present but the answer missed or distorted key facts (incl. silently picking one side of a conflict)"}


def _flags(it):
    return "JUDGE_DRIFT" if it.get("judge_drift") else "ok"


def scorecard_md(iters: list[dict], holdout: dict | None = None) -> str:
    rows = [f"# {TITLE}: scorecard", "", "## Optimisation split (80%)",
            "| iter | pass rate | mean score | failures before | changes | reverted | judge canary |", "|---|---|---|---|---|---|---|"]
    for it in iters:
        a = it["agg"]
        ch = "; ".join(c["param"] for c in it["changes"]) or "-"
        rows.append(f"| {it['iteration']} | {a['pass_rate']:.0%} | {a['mean_score']} | {it.get('failures_before', '-')} | "
                    f"{ch} | {it.get('reverted', '-')} | {_flags(it)} |")
    if holdout and "baseline" in holdout:
        b, f, o = holdout["baseline"], holdout["final"], holdout["overfit"]
        dr = "JUDGE_DRIFT" if holdout["canary_baseline"]["drift"] or holdout["canary_final"]["drift"] else "ok"
        rows += ["", f"## Blind holdout (20%, n={holdout['n']}; never used for tuning)",
                 "| pass | pass rate | mean score | judge canary |", "|---|---|---|---|",
                 f"| baseline (v0) | {b['pass_rate']:.0%} | {b['mean_score']} | {'JUDGE_DRIFT' if holdout['canary_baseline']['drift'] else 'ok'} |",
                 f"| final | {f['pass_rate']:.0%} | {f['mean_score']} | {'JUDGE_DRIFT' if holdout['canary_final']['drift'] else 'ok'} |",
                 "", f"Opt gain {o['opt_gain']:+.0%} vs holdout gain {o['holdout_gain']:+.0%} -> "
                 f"**{'OVERFIT_SUSPECTED' if o['overfit_suspected'] else 'no overfit signal'}** ({o['note']})"]
    drift = any(it.get("judge_drift") for it in iters) or bool(holdout and "baseline" in holdout and (
        holdout["canary_baseline"]["drift"] or holdout["canary_final"]["drift"]))
    rows += ["", f"Flags: {'JUDGE_DRIFT' if drift else 'none'}"]
    return "\n".join(rows)


def build_report(req, defn, cases, res, jud, iters, selftest, evalmeta, stats, mock=False, audit=None,
                 brief_gaps=None, holdout=None) -> str:
    final = iters[-1]["agg"] if not iters[-1].get("reverted") else iters[-2]["agg"]
    base = iters[0]["agg"]
    cats = Counter(k for c, r, j in zip(cases, res, jud) if (k := classify(c, r, j)))
    L = [f"# {TITLE}: report for `{defn['name']}`", ""]
    if mock:
        L += ["> **MOCK RUN**: produced with the deterministic mock model; numbers verify plumbing only.", ""]
    L += [f"**Brief:** {req['brief']}", "",
          f"**Optimisation split:** pass rate {base['pass_rate']:.0%} (baseline) -> {final['pass_rate']:.0%} (final), "
          f"mean score {base['mean_score']} -> {final['mean_score']} on {final['n']} generated cases.", ""]
    if holdout and "baseline" in holdout:
        o = holdout["overfit"]
        L += [f"**Blind holdout (n={holdout['n']}):** {holdout['baseline']['pass_rate']:.0%} -> {holdout['final']['pass_rate']:.0%}; "
              f"{'**OVERFIT_SUSPECTED**' if o['overfit_suspected'] else 'no overfit signal'}. {o['note']}.", ""]
    L += ["## Per-iteration scorecard", scorecard_md(iters, holdout).split("\n", 2)[2], "",
          "## Final pass rate by case type (optimisation split)"]
    L += [f"- {t}: {v['passed']}/{v['n']}" for t, v in final["by_type"].items()]
    L += ["", f"Eval set: {evalmeta['n_cases']} cases (min {evalmeta['min_cases']}, guarantee "
          f"{'met' if evalmeta['guarantee_met'] else 'NOT MET'}); strata {evalmeta['strata']}; split {evalmeta['split']}; prompt hash `{evalmeta['prompt_hash']}`."]
    L += ["", "## What still fails and why (optimisation split)"]
    if not cats:
        L.append("No failing cases on this eval set. That does NOT mean the agent is perfect; see limitations.")
    for k, n in cats.most_common():
        L.append(f"- **{k}** x{n}: {WHY[k]}")
        for c, r, j in zip(cases, res, jud):
            if classify(c, r, j) == k:
                L.append(f"  - `{c['id']}` ({c['stratum']}) {c['question']!r} -> "
                         f"{'REFUSED' if j['refused'] else j['answer'][:90]!r}; expected {c['key_facts'] or 'refusal'}")
    if holdout and holdout.get("results_final"):
        bad = [r["judged"] for r in holdout["results_final"] if not r["judged"]["passed"]]
        L += ["", f"## Holdout failures at final ({len(bad)}/{holdout['n']}; informational, never used for fixes)"]
        L += [f"- `{j['id']}` ({j['type']}) {j['question']!r}" for j in bad] or ["- none"]
    L += ["", "## Iteration log"]
    for it in iters[1:]:
        L.append(f"### Iteration {it['iteration']}: score {it['score_before']} -> {it['score_after']}, "
                 f"pass {it['pass_before']:.0%} -> {it['pass_after']:.0%}" + (" (REVERTED)" if it["reverted"] else ""))
        L += [f"- `{c['param']}`: {c['old']} -> {c['new']} | why: {c['why']} | addresses {c['addresses']}" for c in it["changes"]]
        L.append(f"- fixed: {it['fixed']} regressed: {it['regressed']}" + (f" | stop: {it['stop']}" if it.get("stop") else ""))
    if len(iters) == 1:
        L.append(f"No optimisation iterations ran ({iters[0].get('stop', 'target reached or no failures')}).")
    L += ["", "## Groundability (Supported vs. Unsupported gap diff)"]
    L += [f"- FLAGGED `{u['topic']}`: {u['reason']} (coverage {u['coverage']}); agent instructed to refuse"
          for u in req.get("ungrounded_requests", [])] or ["- All requested topics are supported by the documents or tools."]
    if audit is not None:
        L += ["", conflicts_markdown(audit)]
    L += ["", "## Tools (attach only what must-answer topics require)", f"- attached: {defn['tools'] or 'none'}"]
    L += [f"- `{k}` required by {v['required_by']} (evidence {v['evidence']})" for k, v in defn.get("tool_rationale", {}).items()]
    L += [f"- `{k}`: {v}" for k, v in defn.get("tools_rejected", {}).items()]
    L += ["", "## Judge trustworthiness",
          f"Self-test: {selftest['ok']}/{selftest['checks']} synthetic checks passed "
          f"({'trustworthy' if selftest['trustworthy'] else 'NOT TRUSTWORTHY: ' + str(selftest['failed'])}).",
          "Live canaries (unsupported-claim trap + false-refusal trap) run on every judge pass; failure => JUDGE_DRIFT.",
          "", "## Limitations (read before trusting the numbers)",
          "- Eval set is LLM-generated from the same documents; question styles may be easier than real users'.",
          "- Out-of-scope cases are LLM-asserted unanswerable; only coarse coverage filtering guards against mistakes.",
          "- Fact matching is lexical: paraphrases can be false negatives; grounding is lexical and can be fooled by copy-paste.",
          "- Conflict detection is heuristic (shared terms + same unit + different value); 'medium' confidence items may be false positives.",
          f"- Small n ({final['n']} opt / {holdout['n'] if holdout else 0} holdout): one case = {1/final['n']:.1%}; the holdout is very noisy.",
          *[f"- eval warning: {w}" for w in evalmeta["warnings"]],
          "", f"## Cost\n{stats}"]
    return "\n".join(L) + "\n"
