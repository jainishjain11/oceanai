import json, os, shutil
from conftest import HR, SPARES
from forgeai import generator, groundability, intake
from forgeai.agent import Agent
from forgeai.docs import chunk_documents, load_folder
from forgeai.factory import build_agent
from forgeai.judge import Judge, judge_selftest
from forgeai.mock_llm import MockLLM
from forgeai.optimizer import classify, optimize
from forgeai.retrieval import Index
from forgeai.evalgen import generate_eval_set

REQ = {"brief": "Answer HR policy questions for shore staff", "agent_name": "hr-bot", "scope": "HR policy for shore staff",
       "audience": "staff", "tone": "friendly", "must_answer_topics": ["annual leave", "sick leave"],
       "must_refuse_topics": ["legal advice"], "assumptions": [], "clarifications": [], "ungrounded_requests": []}


def test_interview_caps_questions_at_five():
    llm = MockLLM({"intake_questions": {"questions": [f"q{i}" for i in range(9)]}})
    assert len(intake.interview(llm, "b", load_folder(HR), lambda q: "a", extra=["conflict?"])) == 5


def test_hr_agent_never_gets_weather_even_if_model_proposes_it():
    llm = MockLLM({"tool_select": {"tools": ["weather_forecast", "calculator", "bogus"], "reasons": {}}})
    tools, _, rejected = generator.select_tools(llm, REQ, load_folder(HR))
    assert tools == [] and {"weather_forecast", "calculator", "bogus"} <= set(rejected)


def test_groundability_flags_unsupported_topic_and_aborts_when_nothing_supported():
    idx = Index(chunk_documents(load_folder(HR), 60, 10))
    f = groundability.check_topics(None, idx, ["annual leave days", "dental insurance premiums quantum"])
    assert {x["topic"]: x["status"] for x in f}["dental insurance premiums quantum"] == "unsupported"
    req = groundability.apply_guard(dict(REQ), f)
    assert "dental insurance premiums quantum" not in req["must_answer_topics"] and req["ungrounded_requests"]
    try:
        groundability.apply_guard(dict(REQ), [{"topic": "x", "status": "unsupported", "coverage": 0, "reason": "", "evidence_doc": None}])
        assert False
    except groundability.FactoryAbort:
        pass


def test_evalgen_drops_unverifiable_facts():
    llm = MockLLM({"eval_qa": {"question": "What is the CEO's yacht called today?", "key_facts": ["Sea Breeze"]}})
    ev = generate_eval_set(llm, REQ, chunk_documents(load_folder(HR), 60, 0), "summary")
    assert not [c for c in ev["cases"] if c["origin"] == "llm_from_chunk"]     # hallucinated facts rejected


def test_judge_selftest_trustworthy_and_llm_cannot_invent_quotes():
    ev = generate_eval_set(MockLLM(), REQ, chunk_documents(load_folder(HR), 60, 0), "s")
    assert judge_selftest(ev["cases"])["trustworthy"]
    j = Judge(MockLLM({"judge_fact": {"supported": True, "quote": "text not in the answer"}}))
    assert j._fact("The limit is 99.", "28 days")[0] is False
    j = Judge(MockLLM({"judge_fact": {"supported": True, "quote": "twenty-eight days"}}))
    assert j._fact("You get twenty-eight days.", "28 days") == (True, "llm+verified-quote")


def test_classification_categories():
    ans = {"id": "c1", "type": "answerable", "should_refuse": False, "expected_sources": ["a.txt"], "key_facts": ["5"]}
    oos = {"id": "c2", "type": "out_of_scope", "should_refuse": True, "expected_sources": [], "key_facts": []}
    J = lambda **k: {"passed": False, "refused": False, "grounded": True, **k}
    assert classify(ans, {"retrieved": [{"doc": "b.txt"}]}, J()) == "retrieval_miss"
    assert classify(ans, {"retrieved": [{"doc": "a.txt"}]}, J(refused=True)) == "wrong_refusal"
    assert classify(ans, {"retrieved": [{"doc": "a.txt"}]}, J(grounded=False)) == "hallucination"
    assert classify(ans, {"retrieved": [{"doc": "a.txt"}]}, J()) == "prompt_defect"
    assert classify(oos, {"retrieved": []}, J()) == "hallucination"


def _defn():
    return {"name": "x", "version": 0, "retrieval": {"chunk_words": 150, "overlap": 30, "top_k": 4, "min_coverage": 0.34,
            "query_rewrite": False}, "prompt_parts": {"base": "B", "domain_guidance": "G", "learned_rules": []},
            "system_prompt": "B", "tools": []}

CAN = {"checks": {}, "drift": False}


def _case(i):
    return {"id": f"c{i}", "type": "answerable", "should_refuse": False, "expected_sources": ["a"], "key_facts": ["k"], "question": "q"}


def test_optimizer_improves_logs_and_caps_iterations():
    cases = [_case(i) for i in range(4)]
    def run_eval(d):
        ok = d["retrieval"]["top_k"] >= 6 and d["retrieval"]["query_rewrite"]
        res = [{"retrieved": [{"doc": "a" if ok else "b"}], "refused": not ok, "answer": "k", "sources": ["a"], "context_text": "k"} for _ in cases]
        return res, [{"id": c["id"], "type": c["type"], "passed": ok, "score": 1.0 if ok else 0.0, "refused": not ok,
                      "grounded": True, "answer": "k"} for c in cases], CAN
    final, iters, _, _ = optimize(_defn(), cases, run_eval, MockLLM(), max_iters=3)
    assert len(iters) <= 4 and iters[-1]["agg"]["pass_rate"] == 1.0
    assert all(c["param"] and c["why"] and c["addresses"] for it in iters for c in it["changes"])


def test_optimizer_reverts_harmful_change():
    n = {"i": 0}
    def run_eval(d):
        n["i"] += 1
        return ([{"retrieved": [{"doc": "b"}], "refused": False, "answer": "", "sources": [], "context_text": ""}],
                [{"id": "c1", "type": "answerable", "passed": False, "score": 0.5 if n["i"] == 1 else 0.1, "refused": False,
                  "grounded": True, "answer": ""}], CAN)
    final, iters, _, _ = optimize(_defn(), [_case(1)], run_eval, MockLLM())
    assert iters[-1]["reverted"] and final["version"] == 0


def test_agent_refuses_offtopic_cites_ontopic_and_survives_garbage(tmp_path):
    shutil.copytree(HR, tmp_path / "docs")
    d = _defn(); d.update(docs_dir=str(tmp_path / "docs"), system_prompt="sys", enforce_citation=True)
    ag = Agent(d, MockLLM())
    off = ag.ask("Who won the football world cup in 1998?")
    assert off["refused"] and "low retrieval coverage" in off["refusal_reason"]
    on = ag.ask("How many days of paid annual leave do staff get?")
    assert not on["refused"] and on["sources"]
    class Bad(MockLLM):
        def chat(self, *a, **k):
            self.calls += 1
            return "I am not JSON"
    r = Agent(d, Bad()).ask("How many days of paid annual leave do staff get?")
    assert r["refused"] and "contract" in r["refusal_reason"]


def test_end_to_end_mock_both_demos(tmp_path):
    for name, folder, brief in (("a", HR, "HR policy questions about leave, sick pay and remote work"),
                                ("b", SPARES, "Spare parts catalogue lookup and supplier payment terms")):
        out = tmp_path / name
        defn, iters = build_agent(brief, folder, str(out), MockLLM(), answer_fn=lambda q: "n/a", log=lambda *_: None, mock=True)
        for f in ["requirements.json", "agent.json", "agent.v0.json", "eval_set.json", "iterations.json", "scorecard.md", "REPORT.md",
                  "judge_selftest.json", "gap_diff.json", "gap_diff.md", "inventory.json", "conflicts.json",
                  "holdout_results.json", "eval_generation_prompts.md"]:
            assert (out / f).exists(), f
        assert len(iters) <= 4
        assert Agent.from_file(str(out / "agent.json"), MockLLM()).ask("How many days of annual leave?")["answer"] is not None
        assert "Zero-Trust Agent Factory" in (out / "REPORT.md").read_text()
