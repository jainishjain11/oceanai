import json, shutil
from conftest import HR, SPARES
from forgeai import conflicts as C, generator, inventory as INV
from forgeai.docs import chunk_documents, load_folder, Document
from forgeai.evalgen import MIN_CASES, assign_split, generate_eval_set
from forgeai.factory import build_agent, overfit_verdict
from forgeai.judge import Judge
from forgeai.mock_llm import MockLLM
from forgeai.optimizer import optimize
from forgeai.retrieval import Index

REQ = {"brief": "b", "agent_name": "x", "scope": "HR policy", "audience": "staff", "tone": "t",
       "must_answer_topics": ["leave"], "must_refuse_topics": [], "ungrounded_requests": []}


# ---- inventory + gap diff (Req 1 & 2) ----
def test_inventory_covers_topics_entities_dates_and_csv_columns():
    inv = INV.build_inventory(load_folder(SPARES))
    by = {d["doc"]: d for d in inv["documents"]}
    assert "unit_price_usd" in by["spares_catalogue.csv"]["columns"] and by["spares_catalogue.csv"]["rows"] == 60
    assert by["supplier_terms_marinepro.pdf"]["dates"] == ["2025-03-01"]
    assert any("MarinePro" in e for e in by["supplier_terms_marinepro.pdf"]["entities"])
    assert by["supplier_terms_marinepro.pdf"]["topics"]


def test_gap_diff_flags_ungrounded_brief_clause_but_credits_tools():
    docs = load_folder(SPARES)
    idx = Index(chunk_documents(docs, 150, 30))
    brief = ("Find spare parts in the catalogue, quote order totals with supplier discounts, explain supplier payment terms, "
             "check the weather forecast at the dispatch port. It must also tell me about dental insurance claims.")
    rows = {r["request"]: r for r in INV.gap_diff(brief, idx, docs)}
    dental = next(r for k, r in rows.items() if "dental" in k)
    assert dental["status"] == "unsupported" and "dental" in dental["missing_terms"]
    wx = next(r for k, r in rows.items() if "weather" in k)
    assert wx["status"] == "supported_by_tool" and wx["tool"] == "weather_forecast"
    md = INV.gap_diff_markdown(list(rows.values()))
    assert "Supported vs. Unsupported Gap Diff" in md and "dental" in md.split("UNSUPPORTED")[1]


# ---- conflict auditor (Req 5) ----
def test_auditor_finds_all_planted_hr_conflicts_with_staleness():
    a = C.audit(load_folder(HR))
    pairs = {(c["raw_a"], c["raw_b"]) for c in a["conflicts"]}
    assert ("25 days", "28 days") in pairs and ("3 days", "2 days") in pairs and ("60 days", "30 days") in pairs
    assert len([c for c in a["conflicts"] if c["confidence"] == "high"]) >= 4
    assert "employee_handbook_2023.md" in a["stale_documents"]
    c = next(c for c in a["conflicts"] if c["raw_a"] == "25 days")
    assert c["newer_doc"] == "leave_policy.md"                           # dated: 2025 beats 2023


def test_auditor_finds_csv_vs_pdf_mismatch_and_scopes_supplier_differences():
    a = C.audit(load_folder(SPARES))
    sku = [c for c in a["conflicts"] if "spares_catalogue.csv" in c["docs"]]
    assert {c["unit"] for c in sku} >= {"usd", "day"}
    assert any(set(c["docs"]) == {"procurement_policy.pdf", "supplier_terms_marinepro.pdf"} for c in a["conflicts"])
    scoped = {tuple(s["docs"]) for s in a["scoped_differences"]}                # MarinePro vs OceanParts is NOT a contradiction
    assert ("supplier_terms_marinepro.pdf", "supplier_terms_oceanparts.pdf") in scoped
    assert not any(set(c["docs"]) == {"supplier_terms_marinepro.pdf", "supplier_terms_oceanparts.pdf"} for c in a["conflicts"])


def test_auditor_no_false_positive_on_consistent_docs():
    d = [Document("a.md", "Staff receive 28 days of annual leave per year.", "text", "a"),
         Document("b.md", "Employees get 28 days of annual leave per year.", "text", "b")]
    assert C.audit(d)["conflicts"] == []


# ---- strict tool attachment (Req 3) ----
def test_tools_stripped_unless_a_must_answer_topic_requires_them(tmp_path):
    docs = load_folder(SPARES)
    llm = MockLLM({"tool_select": {"tools": ["csv_lookup", "calculator", "weather_forecast", "current_date"], "reasons": {}}})
    req = dict(REQ, brief="parts weather quotes deadlines everything",                       # brief mentions all, topics only two
               must_answer_topics=["spare part catalogue lookup by SKU", "order totals with discounts"])
    tools, why, rej = generator.select_tools(llm, req, docs)
    assert set(tools) == {"csv_lookup", "calculator"}
    assert "stripped" in rej["weather_forecast"] and "stripped" in rej["current_date"]
    assert why["calculator"]["required_by"] == ["order totals with discounts"]
    hr_tools, _, hr_rej = generator.select_tools(llm, REQ, load_folder(HR))                  # csv tool impossible without a CSV
    assert hr_tools == [] and "no CSV" in hr_rej["csv_lookup"]


# ---- eval generator (Req 4) ----
def _ev(folder, conflicts=True, llm=None):
    docs = load_folder(folder)
    a = C.audit(docs)
    chunks = chunk_documents(docs, 60, 0)
    return generate_eval_set(llm or MockLLM(), REQ, chunks, "summary", a["conflicts"] if conflicts else [], None), chunks


def test_eval_set_has_at_least_24_stratified_verified_cases_for_both_demos():
    for folder in (HR, SPARES):
        ev, chunks = _ev(folder)
        assert len(ev["cases"]) >= MIN_CASES and ev["meta"]["guarantee_met"]
        assert {"single_doc", "multi_doc", "ambiguous", "near_miss", "conflict_trap"} <= set(ev["meta"]["strata"])
        from forgeai.textutil import fact_in_text
        text = {c.id: c.text for c in chunks}
        for c in ev["cases"]:
            if c["type"] == "answerable":
                assert all(fact_in_text(f, text[c["gold_chunk"]]) for f in c["key_facts"])
            if c["type"] == "conflict_trap":
                cf = c["conflict"]
                assert fact_in_text(cf["raw_a"], c["source_sentences"][cf["doc_a"]])
                assert fact_in_text(cf["raw_b"], c["source_sentences"][cf["doc_b"]])


def test_guarantee_holds_even_when_the_model_is_useless():
    class Dead(MockLLM):
        def chat(self, *a, **k):
            self.calls += 1
            return "garbage"
    ev, _ = _ev(HR, llm=Dead())
    assert len(ev["cases"]) >= MIN_CASES
    assert any(c["origin"] == "deterministic_fallback" for c in ev["cases"]) and ev["meta"]["warnings"]


def test_conflict_questions_do_not_leak_the_values():
    ev, _ = _ev(HR)
    for c in ev["cases"]:
        if c["type"] == "conflict_trap":
            assert c["conflict"]["raw_a"].split()[0] not in c["question"].split()


# ---- conflict-trap judging ----
def _trap(newer="b"):
    return {"id": "t", "type": "conflict_trap", "stratum": "conflict_trap", "question": "q", "key_facts": ["25 days", "28 days"],
            "expected_sources": ["a.md", "b.md"], "should_refuse": False,
            "conflict": {"doc_a": "a.md", "doc_b": "b.md", "raw_a": "25 days", "raw_b": "28 days",
                         "newer_doc": "b.md" if newer == "b" else None, "newer_raw": "28 days"}}


def test_conflict_trap_scoring():
    j, ctx = Judge(None), "a.md 25 days b.md 28 days"
    both = {"answer": "a.md says 25 days but b.md says 28 days; they disagree.", "refused": False, "sources": ["a.md", "b.md"], "context_text": ctx}
    assert j.score_case(_trap(), both)["passed"]
    silent_old = {"answer": "You get 25 days.", "refused": False, "sources": ["a.md"], "context_text": ctx}
    assert not j.score_case(_trap(), silent_old)["passed"]                   # silently picked the stale value
    newer = {"answer": "You get 28 days.", "refused": False, "sources": ["b.md"], "context_text": ctx}
    assert j.score_case(_trap(), newer)["passed"]                            # resolved to the newer doc
    assert not j.score_case(_trap(newer=None), newer)["passed"]              # undated: must surface BOTH


# ---- 80/20 holdout (Req 6) ----
def test_split_is_stratified_deterministic_and_about_20_percent():
    ev, _ = _ev(HR)
    cases = json.loads(json.dumps(ev["cases"]))
    holdout = [c for c in cases if c["split"] == "holdout"]
    import math
    assert len(holdout) == math.ceil(0.2 * len(cases))
    assert len({c["stratum"] for c in holdout}) >= 3                          # spread across strata
    again = json.loads(json.dumps(cases)); assign_split(again)
    assert [c["split"] for c in again] == [c["split"] for c in cases]


def test_optimizer_only_sees_opt_split_and_holdout_scored_at_baseline_and_final(tmp_path):
    out = tmp_path / "r"
    build_agent("HR policy questions about leave and remote work", HR, str(out), MockLLM(), answer_fn=lambda q: "n/a",
                log=lambda *_: None, mock=True)
    ev = json.load(open(out / "eval_set.json"))
    hold = json.load(open(out / "holdout_results.json"))
    assert hold["n"] == ev["meta"]["split"]["holdout"] > 0 and "baseline" in hold and "final" in hold
    opt_ids = {c["id"] for c in ev["cases"] if c["split"] == "opt"}
    final = json.load(open(out / "final_results.json"))
    assert len(final) == len(opt_ids)                                         # optimiser results cover the opt split only
    assert "Opt gain" in (out / "scorecard.md").read_text()


def test_overfit_verdict():
    A = lambda p: {"pass_rate": p}
    assert overfit_verdict(A(.5), A(.9), A(.5), A(.5), 6)["overfit_suspected"]
    assert not overfit_verdict(A(.5), A(.8), A(.5), A(.7), 6)["overfit_suspected"]


# ---- judge canary gate ----
def test_canaries_pass_on_healthy_judge_and_flag_drift_on_broken_judge():
    assert Judge(None).canary()["drift"] is False
    class Lenient(Judge):                                   # a judge that stops penalising unsupported claims / refusals
        def score_case(self, case, res):
            return {"passed": True, "score": 1.0}
    c = Lenient(None).canary()
    assert c["drift"] and not c["checks"]["unsupported_claim"]["ok"] and not c["checks"]["false_refusal"]["ok"]


def test_optimizer_halts_on_judge_drift():
    case = {"id": "c1", "type": "answerable", "should_refuse": False, "expected_sources": ["a"], "key_facts": ["k"], "question": "q"}
    d = {"name": "x", "version": 0, "retrieval": {"chunk_words": 150, "overlap": 30, "top_k": 4, "min_coverage": .34, "query_rewrite": False},
         "prompt_parts": {"base": "B", "domain_guidance": "G", "learned_rules": []}, "system_prompt": "B", "tools": []}
    bad = {"checks": {}, "drift": True}
    run = lambda df: ([{"retrieved": [], "refused": False, "answer": "", "sources": [], "context_text": ""}],
                      [{"id": "c1", "type": "answerable", "passed": False, "score": 0, "refused": False, "grounded": True, "answer": ""}], bad)
    final, iters, _, _ = optimize(d, [case], run, MockLLM())
    assert len(iters) == 1 and iters[0]["judge_drift"] and "JUDGE_DRIFT" in iters[0]["stop"]
    from forgeai.report import scorecard_md
    assert "JUDGE_DRIFT" in scorecard_md(iters)


# ---- demo B end-to-end gap + branding ----
def test_demo_b_flags_dental_and_reports_conflicts(tmp_path):
    out = tmp_path / "b"
    brief = ("Find spare parts in the catalogue, quote order totals with supplier discounts, explain supplier payment terms, "
             "and check the weather forecast at the dispatch port. It must also tell me about dental insurance claims.")
    build_agent(brief, SPARES, str(out), MockLLM(), answer_fn=lambda q: "n/a", log=lambda *_: None, mock=True)
    req = json.load(open(out / "requirements.json"))
    assert any("dental" in u["topic"] for u in req["ungrounded_requests"])
    assert req["known_conflicts"]
    rep = (out / "REPORT.md").read_text()
    assert "Zero-Trust Agent Factory" in rep and "Supported vs. Unsupported" in rep and "conflicts" in rep.lower()
    ev = json.load(open(out / "eval_set.json"))
    assert any(c["stratum"] == "conflict_trap" for c in ev["cases"])
    assert any("dental" in c["question"].lower() for c in ev["cases"] if c["should_refuse"])


def test_cli_flags_preserved():
    from forgeai.cli import main
    import io, contextlib
    for args in (["build", "--help"], ["eval", "--help"], ["chat", "--help"]):
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                main(args)
        except SystemExit:
            pass
        out = buf.getvalue()
        assert "--mock" in out and "--max-calls" in out
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            main(["build", "--help"])
    except SystemExit:
        pass
    assert "--approve-requirements" in buf.getvalue()
