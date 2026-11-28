"""Stage 7: honest reporting."""
from __future__ import annotations
from collections import Counter
from .optimizer import classify

WHY = {"retrieval_miss": "right passage never reached the model (chunking/ranking limits of BM25)",
       "wrong_refusal": "agent refused although the answer exists (gate or prompt too strict)",
       "hallucination": "answered with content not supported by retrieved context / failed to refuse",
       "prompt_defect": "context was present but the answer missed or distorted key facts"}


def scorecard_md(iters: list[dict]) -> str:
    rows = ["| iter | pass rate | mean score | failures before | changes | reverted |", "|---|---|---|---|---|---|"]
    for it in iters:
        a = it["agg"]
        ch = "; ".join(f"{c['param']}" for c in it["changes"]) or "-"
        rows.append(f"| {it['iteration']} | {a['pass_rate']:.0%} | {a['mean_score']} | "
                    f"{it.get('failures_before', '-')} | {ch} | {it.get('reverted', '-')} |")
    return "\n".join(rows)


def build_report(req, defn, cases, res, jud, iters, selftest, evalmeta, stats, mock=False) -> str:
    final = iters[-1]["agg"] if not iters[-1].get("reverted") else iters[-2]["agg"]
    base = iters[0]["agg"]
    cats = Counter(k for c, r, j in zip(cases, res, jud) if (k := classify(c, r, j)))
    L = [f"# ForgeAI report: {defn['name']}", ""]
    if mock:
        L += ["> **MOCK RUN**: produced with the deterministic mock model; numbers verify plumbing only.", ""]
    L += [f"**Brief:** {req['brief']}", "",
          f"**Result:** pass rate {base['pass_rate']:.0%} (baseline) -> {final['pass_rate']:.0%} (final), "
          f"mean score {base['mean_score']} -> {final['mean_score']} on {final['n']} generated cases.", "",
          "## Per-iteration scorecard", scorecard_md(iters), "", "## Final pass rate by case type"]
    L += [f"- {t}: {v['passed']}/{v['n']}" for t, v in final["by_type"].items()]
    L += ["", "## What still fails and why"]
    if not cats:
        L.append("No failing cases on this eval set. That does NOT mean the agent is perfect; see limitations.")
    for k, n in cats.most_common():
        L.append(f"- **{k}** x{n}: {WHY[k]}")
        for c, r, j in zip(cases, res, jud):
            if classify(c, r, j) == k:
                L.append(f"  - `{c['id']}` ({c['type']}) {c['question']!r} -> "
                         f"{'REFUSED' if j['refused'] else j['answer'][:90]!r}; expected {c['key_facts'] or 'refusal'}")
    L += ["", "## Iteration log"]
    for it in iters[1:]:
        L.append(f"### Iteration {it['iteration']}: score {it['score_before']} -> {it['score_after']}, "
                 f"pass {it['pass_before']:.0%} -> {it['pass_after']:.0%}" + (" (REVERTED)" if it["reverted"] else ""))
        L += [f"- `{c['param']}`: {c['old']} -> {c['new']} | why: {c['why']} | addresses {c['addresses']}" for c in it["changes"]]
        L.append(f"- fixed: {it['fixed']} regressed: {it['regressed']}" + (f" | stop: {it['stop']}" if it.get("stop") else ""))
    if len(iters) == 1:
        L.append(f"No optimisation iterations ran ({iters[0].get('stop', 'n/a')}).")
    L += ["", "## Groundability", ]
    L += [f"- FLAGGED `{u['topic']}`: {u['reason']} (coverage {u['coverage']}); agent instructed to refuse"
          for u in req.get("ungrounded_requests", [])] or ["- All requested topics are supported by the documents."]
    L += ["", "## Tools", f"- attached: {defn['tools'] or 'none'}"]
    L += [f"- rejected `{k}`: {v}" for k, v in defn.get("tools_rejected", {}).items()]
    L += ["", "## Judge trustworthiness",
          f"Self-test: {selftest['ok']}/{selftest['checks']} synthetic checks passed "
          f"({'trustworthy' if selftest['trustworthy'] else 'NOT TRUSTWORTHY: ' + str(selftest['failed'])}).",
          "", "## Limitations (read before trusting the numbers)",
          "- Eval set is LLM-generated from the same documents; question styles may be easier than real users'.",
          "- Out-of-scope cases are LLM-asserted unanswerable; only coarse coverage filtering guards against mistakes.",
          "- Fact matching is deterministic (lexical): paraphrases can be false negatives, so scores lean pessimistic on "
          "correctness but grounding is lexical and can be fooled by copy-paste.",
          f"- Small n ({final['n']}): one case = {1/final['n']:.1%}; differences of 1-2 cases are noise.",
          *[f"- eval warning: {w}" for w in evalmeta["warnings"]],
          "", f"## Cost\n{stats}"]
    return "\n".join(L) + "\n"
