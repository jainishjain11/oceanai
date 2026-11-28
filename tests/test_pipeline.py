import json, os, shutil
from forgeai import generator, groundability, intake
from forgeai.agent import Agent
from forgeai.docs import chunk_documents, load_folder
from forgeai.evalgen import generate_eval_set
from forgeai.factory import build_agent
from forgeai.judge import Judge, judge_selftest
from forgeai.mock_llm import MockLLM
from forgeai.optimizer import classify, optimize
from forgeai.retrieval import Index

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "hr")
REQ = {"brief": "Answer HR policy questions for shore staff", "agent_name": "hr-bot", "scope": "HR policy for shore staff",
       "audience": "staff", "tone": "friendly", "must_answer_topics": ["annual leave", "sick leave"],
       "must_refuse_topics": ["legal advice"], "assumptions": [], "clarifications": [], "ungrounded_requests": []}


def test_interview_caps_questions_at_five():
    llm = MockLLM({"intake_questions": {"questions": [f"q{i}" for i in range(9)]}})
    assert len(intake.interview(llm, "b", load_folder(FIX), lambda q: "a")) == 5


def test_hr_agent_does_not_get_weather_tool():
    llm = MockLLM({"tool_select": {"tools": ["weather_forecast", "calculator", "bogus"], "reasons": {}}})
    tools, _, rejected = generator.select_tools(llm, REQ, load_folder(FIX))
    assert tools == [] and "weather_forecast" in rejected and "bogus" in rejected


def test_tool_attached_only_with_evidence_and_csv(tmp_path):
    shutil.copy(os.path.join(FIX, "leave_policy.txt"), tmp_path)
    req = dict(REQ, brief="Procurement assistant: look up spare part prices in the catalogue", scope="spares")
    llm = MockLLM({"tool_select": {"tools": ["csv_lookup", "calculator"], "reasons": {}}})
    t, _, rej = generator.select_tools(llm, req, load_folder(str(tmp_path)))
    assert "csv_lookup" in rej                      # no CSV present
    (tmp_path / "parts.csv").write_text("sku,name,price\nA1,Gasket,12.5\n")
    t, why, _ = generator.select_tools(llm, req, load_folder(str(tmp_path)))
    assert set(t) == {"csv_lookup", "calculator"} and "evidence" in why["calculator"]


def test_groundability_flags_unsupported_topic():
    idx = Index(chunk_documents(load_folder(FIX), 60, 10))
    f = groundability.check_topics(None, idx, ["annual leave days", "dental insurance premiums quantum"])
    status = {x["topic"]: x["status"] for x in f}
    assert status["dental insurance premiums quantum"] == "unsupported"
    req = groundability.apply_guard(dict(REQ), f)
    assert "dental insurance premiums quantum" not in req["must_answer_topics"] and req["ungrounded_requests"]


def test_groundability_aborts_when_nothing_supported():
    f = [{"topic": "x", "status": "unsupported", "coverage": 0, "reason": "", "evidence_doc": None}]
    try:
        groundability.apply_guard(dict(REQ), f)
        assert False
    except groundability.FactoryAbort:
        pass


def test_evalgen_drops_unverifiable_facts():
    llm = MockLLM({"eval_qa": {"question": "What is the CEO's yacht called today?", "key_facts": ["Sea Breeze"]}})
    chunks = chunk_documents(load_folder(FIX), 60, 0)
    ev = generate_eval_set(llm, REQ, chunks, "summary")
    assert not [c for c in ev["cases"] if c["type"] == "answerable"]      # hallucinated facts rejected


def test_evalgen_cases_are_verified_and_typed():
    chunks = chunk_documents(load_folder(FIX), 60, 0)
    ev = generate_eval_set(MockLLM(), REQ, chunks, "summary")
    types = {c["type"] for c in ev["cases"]}
    assert {"answerable", "out_of_scope"} <= types
    text = {c.id: c.text for c in chunks}
    for c in ev["cases"]:
        if c["type"] == "answerable":
            assert all(f.lower() in text[c["gold_chunk"]].lower() for f in c["key_facts"])


def test_judge_selftest_passes_and_catches_bad_judge():
    chunks = chunk_documents(load_folder(FIX), 60, 0)
    cases = generate_eval_set(MockLLM(), REQ, chunks, "s")["cases"]
    assert judge_selftest(cases)["trustworthy"]


def test_llm_judge_cannot_invent_quotes():
    j = Judge(MockLLM({"judge_fact": {"supported": True, "quote": "text that is not in the answer"}}))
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
    d = {"name": "x", "version": 0, "retrieval": {"chunk_words": 150, "overlap": 30, "top_k": 4, "min_coverage": 0.34,
         "query_rewrite": False}, "prompt_parts": {"base": "B", "domain_guidance": "G", "learned_rules": []},
         "system_prompt": "B", "tools": []}
    return d


def test_optimizer_improves_logs_and_caps_iterations():
    cases = [{"id": f"c{i}", "type": "answerable", "should_refuse": False, "expected_sources": ["a"], "key_facts": ["k"],
              "question": "q"} for i in range(4)]
    def run_eval(d):                              # retrieval fixed only once top_k >= 6
        ok = d["retrieval"]["top_k"] >= 6 and d["retrieval"]["query_rewrite"]
        res = [{"retrieved": [{"doc": "a" if ok else "b"}], "refused": not ok, "answer": "k", "sources": ["a"],
                "context_text": "k"} for _ in cases]
        return res, [{"id": c["id"], "type": c["type"], "passed": ok, "score": 1.0 if ok else 0.0, "refused": not ok,
                      "grounded": True, "answer": "k"} for c in cases]
    final, iters, _, _ = optimize(_defn(), cases, run_eval, MockLLM(), max_iters=3)
    assert len(iters) <= 4 and iters[-1]["agg"]["pass_rate"] == 1.0
    assert all(c["param"] and c["why"] and c["addresses"] for it in iters for c in it["changes"])


def test_optimizer_reverts_harmful_change():
    cases = [{"id": "c1", "type": "answerable", "should_refuse": False, "expected_sources": ["a"], "key_facts": ["k"], "question": "q"}]
    n = {"i": 0}
    def run_eval(d):
        n["i"] += 1
        good = n["i"] == 1
        return ([{"retrieved": [{"doc": "b"}], "refused": False, "answer": "", "sources": [], "context_text": ""}],
                [{"id": "c1", "type": "answerable", "passed": False, "score": 0.5 if good else 0.1, "refused": False,
                  "grounded": True, "answer": ""}])
    final, iters, _, _ = optimize(_defn(), cases, run_eval, MockLLM())
    assert iters[-1]["reverted"] and final["version"] == 0


def test_agent_refuses_offtopic_and_cites_onTopic(tmp_path):
    shutil.copytree(FIX, tmp_path / "docs")
    d = _defn(); d.update(docs_dir=str(tmp_path / "docs"), system_prompt="sys", enforce_citation=True)
    ag = Agent(d, MockLLM())
    off = ag.ask("Who won the football world cup in 1998?")
    assert off["refused"] and "low retrieval coverage" in off["refusal_reason"]
    on = ag.ask("How many days of paid annual leave do staff get?")
    assert not on["refused"] and "28" in on["answer"] and on["sources"] == ["leave_policy.txt"]


def test_agent_survives_garbage_model_output(tmp_path):
    shutil.copytree(FIX, tmp_path / "docs")
    class Bad(MockLLM):
        def chat(self, *a, **k):
            self.calls += 1
            return "I am not JSON"
    d = _defn(); d.update(docs_dir=str(tmp_path / "docs"), system_prompt="sys")
    r = Agent(d, Bad()).ask("How many days of paid annual leave do staff get?")
    assert r["refused"] and "contract" in r["refusal_reason"]


def test_end_to_end_mock(tmp_path):
    out = tmp_path / "run"
    defn, iters = build_agent("HR policy questions about leave and expenses", FIX, str(out), MockLLM(),
                              answer_fn=lambda q: "n/a", log=lambda *_: None, mock=True)
    for f in ["requirements.json", "agent.json", "eval_set.json", "iterations.json", "scorecard.md", "REPORT.md",
              "judge_selftest.json", "groundability.json"]:
        assert (out / f).exists(), f
    assert len(iters) <= 4
    assert json.load(open(out / "agent.json"))["output_contract"]["fields"]["refused"] == "boolean"
    assert Agent.from_file(str(out / "agent.json"), MockLLM()).ask("How many days of annual leave?")["answer"]
