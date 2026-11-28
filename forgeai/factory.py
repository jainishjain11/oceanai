"""Orchestrator: brief + docs folder -> tested agent + evidence. Writes every artifact to out_dir."""
from __future__ import annotations
import json, os, shutil
from . import generator, groundability, intake
from .agent import Agent
from .docs import chunk_documents, load_folder, summarize
from .evalgen import generate_eval_set
from .judge import Judge, judge_selftest
from .llm import BudgetExceeded, LLM
from .optimizer import optimize
from .report import build_report, scorecard_md
from .retrieval import Index


def _dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def make_runner(llm, judge, cases, base_dir):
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
        return res, jud
    return run_eval


def build_agent(brief, docs_dir, out_dir, llm: LLM, judge_llm: LLM | None = None, answer_fn=None, max_iters=3,
                n_cases=24, target=0.9, strict=False, approve_fn=None, log=print, mock=False):
    os.makedirs(out_dir, exist_ok=True)
    local_docs = os.path.join(out_dir, "docs")
    if os.path.abspath(local_docs) != os.path.abspath(docs_dir):
        shutil.copytree(docs_dir, local_docs, dirs_exist_ok=True)
    docs = load_folder(local_docs)
    log(f"[1/7] intake: {len(docs)} documents")
    qa = intake.interview(llm, brief, docs, answer_fn)
    req = intake.build_requirements(llm, brief, docs, qa)

    log("[2/7] groundability guard")
    chunks = chunk_documents(docs, 150, 30)
    findings = groundability.check_topics(llm, Index(chunks), req["must_answer_topics"])
    _dump(os.path.join(out_dir, "groundability.json"), findings)
    try:
        req = groundability.apply_guard(req, findings, strict)
    except groundability.FactoryAbort:
        _dump(os.path.join(out_dir, "requirements.json"), req)
        raise
    for u in req["ungrounded_requests"]:
        log(f"   FLAG: '{u['topic']}' not supported by documents ({u['reason']})")
    _dump(os.path.join(out_dir, "requirements.json"), req)
    open(os.path.join(out_dir, "requirements.md"), "w").write(intake.requirements_markdown(req))
    if approve_fn:                                       # stretch: human checkpoint
        approve_fn(os.path.join(out_dir, "requirements.json"))
        req = json.load(open(os.path.join(out_dir, "requirements.json")))

    log("[3/7] agent generation")
    defn = generator.generate(llm, req, docs, "docs", llm.model)
    _dump(os.path.join(out_dir, "agent.v0.json"), defn)
    log(f"   tools attached: {defn['tools'] or 'none'}; rejected: {list(defn['tools_rejected'])}")

    log("[4/7] eval generation")
    # fine-grained, non-overlapping gold passages (~60 words) => more diverse, verifiable cases than agent-size chunks
    evalset = generate_eval_set(llm, req, chunk_documents(docs, 60, 0), summarize(docs, 200), n_cases, index=Index(chunks))
    cases = evalset["cases"]
    _dump(os.path.join(out_dir, "eval_set.json"), evalset)
    log(f"   {len(cases)} cases; warnings: {evalset['meta']['warnings']}")

    log("[5/7] judge self-test")
    selftest = judge_selftest(cases)
    _dump(os.path.join(out_dir, "judge_selftest.json"), selftest)
    if not selftest["trustworthy"]:
        log(f"   WARNING judge self-test failed: {selftest['failed']}")

    log("[6/7] critic-optimizer loop")
    run_eval = make_runner(llm, Judge(judge_llm), cases, out_dir)
    final_def, iters, res, jud = optimize(defn, cases, run_eval, llm, max_iters, target, log=log)
    for it in iters:
        _dump(os.path.join(out_dir, f"iteration_{it['iteration']}.json"), it)
    _dump(os.path.join(out_dir, "iterations.json"), iters)
    _dump(os.path.join(out_dir, "agent.json"), final_def)
    _dump(os.path.join(out_dir, "final_results.json"), [{**r, "judged": j} for r, j in zip(res, jud)])

    log("[7/7] report")
    stats = {"agent_llm": llm.stats(), "judge_llm": judge_llm.stats() if judge_llm else "deterministic only"}
    open(os.path.join(out_dir, "scorecard.md"), "w").write(scorecard_md(iters) + "\n")
    open(os.path.join(out_dir, "REPORT.md"), "w").write(
        build_report(req, final_def, cases, res, jud, iters, selftest, evalset["meta"], stats, mock))
    log(f"done -> {out_dir}/agent.json , REPORT.md")
    return final_def, iters
