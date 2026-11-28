"""ForgeAI orchestrator: brief + docs -> tested agent + evidence. Writes every artifact to out_dir.
Order: inventory + conflict audit + gap diff (deterministic) -> intake -> requirements -> guard -> generate ->
stratified evals (80/20 split) -> judge self-test -> optimise on 80% -> blind holdout at baseline & final -> report."""
from __future__ import annotations
import json, os, shutil
from . import conflicts as C, generator, groundability, intake
from . import inventory as INV
from .agent import Agent
from .docs import chunk_documents, load_folder, summarize
from .evalgen import eval_prompt_templates, generate_eval_set
from .judge import Judge, judge_selftest
from .llm import BudgetExceeded, LLM
from .optimizer import optimize
from .report import build_report, scorecard_md
from .retrieval import Index

TITLE = "ForgeAI — Zero-Trust Agent Factory"


def _dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def make_runner(llm, judge, cases, base_dir):
    """run_eval(defn) -> (results, judged, canary). The judge canaries run on EVERY judge pass."""
    def run_eval(defn):
        agent = Agent(defn, llm, base_dir)
        res, jud = [], []
        for c in cases:
            try:
                r = agent.ask(c["question"])
            except BudgetExceeded:
                raise
            except Exception as e:  # one broken case must not kill the run
                r = {"answer": "", "refused": False, "sources": [], "retrieved": [], "context_text": "",
                     "trace": [f"runtime error: {e}"]}
            res.append(r)
            jud.append(judge.score_case(c, r))
        return res, jud, judge.canary()
    return run_eval


def overfit_verdict(opt_base, opt_final, hold_base, hold_final, n_hold, tol=0.15):
    gain_opt = opt_final["pass_rate"] - opt_base["pass_rate"]
    gain_hold = hold_final["pass_rate"] - hold_base["pass_rate"]
    flag = bool(n_hold and (gain_opt - gain_hold > tol or gain_hold < -tol))
    return {"opt_gain": round(gain_opt, 3), "holdout_gain": round(gain_hold, 3), "n_holdout": n_hold,
            "overfit_suspected": flag,
            "note": "optimisation gains did not transfer to the blind holdout" if flag else "holdout is small, so this is noisy"}


def build_agent(brief, docs_dir, out_dir, llm: LLM, judge_llm: LLM | None = None, answer_fn=None, max_iters=3,
                n_cases=None, target=0.9, strict=False, approve_fn=None, log=print, mock=False):
    os.makedirs(out_dir, exist_ok=True)
    local_docs = os.path.join(out_dir, "docs")
    if os.path.abspath(local_docs) != os.path.abspath(docs_dir):
        shutil.copytree(docs_dir, local_docs, dirs_exist_ok=True)
    docs = load_folder(local_docs)
    has_csv = any(d.kind == "csv" for d in docs)
    chunks = chunk_documents(docs, 150, 30)
    index = Index(chunks)

    log(f"[1/8] corpus inventory + conflict audit + gap diff ({len(docs)} documents)")
    inv = INV.build_inventory(docs)
    audit = C.audit(docs)
    brief_gaps = INV.gap_diff(brief, index, docs)
    _dump(os.path.join(out_dir, "inventory.json"), inv)
    _dump(os.path.join(out_dir, "conflicts.json"), audit)
    for g in brief_gaps:
        if g["status"] == "unsupported":
            log(f"   GAP: brief asks for '{g['request']}' but documents do not support it (coverage {g['coverage']})")
    for c in audit["conflicts"]:
        log(f"   CONFLICT {c['id']} [{c['confidence']}]: {c['topic']}: {c['docs'][0]} {c['raw_a']} vs {c['docs'][1]} {c['raw_b']}")
    for d in audit["stale_documents"]:
        log(f"   STALE: {d}")

    log("[2/8] intake interview -> requirements")
    high = [c for c in audit["conflicts"] if c["confidence"] == "high"] or audit["conflicts"]
    extra = [intake.conflict_question(high[0])] if high else []
    known = "; ".join(f"{c['topic']}" for c in audit["conflicts"][:4]) + "; gaps: " + ", ".join(
        g["request"] for g in brief_gaps if g["status"] == "unsupported")
    qa = intake.interview(llm, brief, docs, answer_fn, extra, known)
    req = intake.build_requirements(llm, brief, docs, qa, INV.inventory_text(inv), brief_gaps, audit["conflicts"])

    log("[3/8] groundability guard")
    findings = groundability.check_topics(llm, index, req["must_answer_topics"], has_csv)
    _dump(os.path.join(out_dir, "gap_diff.json"), {"brief_clauses": brief_gaps, "topics": findings})
    open(os.path.join(out_dir, "gap_diff.md"), "w").write(INV.gap_diff_markdown(brief_gaps, findings))
    try:
        req = groundability.apply_guard(req, findings, strict, brief_gaps)
    except groundability.FactoryAbort:
        _dump(os.path.join(out_dir, "requirements.json"), req)
        raise
    for u in req["ungrounded_requests"]:
        log(f"   FLAG: '{u['topic']}' not supported by documents ({u['reason']})")
    _dump(os.path.join(out_dir, "requirements.json"), req)
    open(os.path.join(out_dir, "requirements.md"), "w").write(intake.requirements_markdown(req))
    if approve_fn:                                       # human checkpoint
        approve_fn(os.path.join(out_dir, "requirements.json"))
        req = json.load(open(os.path.join(out_dir, "requirements.json")))

    log("[4/8] agent generation")
    defn = generator.generate(llm, req, docs, "docs", llm.model)
    _dump(os.path.join(out_dir, "agent.v0.json"), defn)
    log(f"   tools attached: {defn['tools'] or 'none'}; stripped: {defn['tools_rejected'] or 'none'}")

    log("[5/8] stratified eval generation (>=24) + 80/20 split")
    evalset = generate_eval_set(llm, req, chunk_documents(docs, 60, 0), summarize(docs, 200),
                                audit["conflicts"], index)
    cases = evalset["cases"]
    opt_cases = [c for c in cases if c["split"] == "opt"]
    hold_cases = [c for c in cases if c["split"] == "holdout"]
    _dump(os.path.join(out_dir, "eval_set.json"), evalset)
    open(os.path.join(out_dir, "eval_generation_prompts.md"), "w").write(eval_prompt_templates())
    log(f"   {len(cases)} cases (opt {len(opt_cases)} / holdout {len(hold_cases)}); strata {evalset['meta']['strata']}")

    log("[6/8] judge self-test")
    selftest = judge_selftest(cases)
    _dump(os.path.join(out_dir, "judge_selftest.json"), selftest)
    if not selftest["trustworthy"]:
        log(f"   WARNING judge self-test failed: {selftest['failed']}")

    log("[7/8] critic-optimizer loop on the 80% optimisation split")
    judge = Judge(judge_llm)
    final_def, iters, res, jud = optimize(defn, opt_cases, make_runner(llm, judge, opt_cases, out_dir), llm,
                                          max_iters, target, log=log)
    for it in iters:
        _dump(os.path.join(out_dir, f"iteration_{it['iteration']}.json"), it)
    _dump(os.path.join(out_dir, "iterations.json"), iters)
    _dump(os.path.join(out_dir, "agent.json"), final_def)
    _dump(os.path.join(out_dir, "final_results.json"), [{**r, "judged": j} for r, j in zip(res, jud)])

    log("[8/8] blind holdout (scored at baseline and final; never used for tuning) + report")
    holdout = {"n": len(hold_cases)}
    if hold_cases:
        run_h = make_runner(llm, judge, hold_cases, out_dir)
        try:
            hb_res, hb_jud, hb_can = run_h(defn)
            hf_res, hf_jud, hf_can = (hb_res, hb_jud, hb_can) if final_def is defn else run_h(final_def)
            holdout.update(baseline=Judge.aggregate(hb_jud), final=Judge.aggregate(hf_jud),
                           canary_baseline=hb_can, canary_final=hf_can, results_final=[{**r, "judged": j} for r, j in zip(hf_res, hf_jud)])
        except BudgetExceeded:
            holdout["error"] = "budget exhausted before holdout could be scored"
    if "baseline" in holdout:
        holdout["overfit"] = overfit_verdict(iters[0]["agg"], iters[-1]["agg"] if not iters[-1].get("reverted") else iters[-2]["agg"],
                                             holdout["baseline"], holdout["final"], len(hold_cases))
    _dump(os.path.join(out_dir, "holdout_results.json"), holdout)
    stats = {"agent_llm": llm.stats(), "judge_llm": judge_llm.stats() if judge_llm else "deterministic only"}
    open(os.path.join(out_dir, "scorecard.md"), "w").write(scorecard_md(iters, holdout) + "\n")
    open(os.path.join(out_dir, "REPORT.md"), "w").write(
        build_report(req, final_def, opt_cases, res, jud, iters, selftest, evalset["meta"], stats, mock, audit,
                     brief_gaps, holdout))
    log(f"done -> {out_dir}/agent.json , REPORT.md")
    return final_def, iters
