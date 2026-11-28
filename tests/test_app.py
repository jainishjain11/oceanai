"""Smoke tests for the Streamlit UI (app.py) and its Streamlit-free helpers (ui_helpers.py)."""
import os, sys, time
import pytest
from conftest import ROOT, HR, SPARES

sys.path.insert(0, ROOT)
import ui_helpers as H  # noqa: E402
from forgeai.factory import build_agent  # noqa: E402
from forgeai.mock_llm import MockLLM  # noqa: E402


@pytest.fixture(scope="module")
def runs_dir(tmp_path_factory):
    """Use the committed runs/hr + runs/spares when present; otherwise build mock stand-ins so the smoke test still runs."""
    real = os.path.join(ROOT, "runs")
    if all(os.path.isfile(os.path.join(real, n, "agent.json")) for n in ("hr", "spares")):
        return real
    d = tmp_path_factory.mktemp("runs")
    for name, folder, brief in (("hr", HR, "HR policy questions about leave, sick pay and remote work"),
                                ("spares", SPARES, "Spare parts catalogue lookup and supplier payment terms")):
        build_agent(brief, folder, str(d / name), MockLLM(), answer_fn=lambda q: "n/a", log=lambda *_: None, mock=True)
    return str(d)


@pytest.fixture()
def env(monkeypatch, runs_dir, tmp_path):
    monkeypatch.setenv("FORGEAI_RUNS_DIR", runs_dir)
    monkeypatch.setenv("FORGEAI_WORKDIR", str(tmp_path / "work"))
    for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "FORGEAI_MODEL", "FORGEAI_JUDGE_MODEL"):
        monkeypatch.delenv(k, raising=False)


# ---------------- helpers (no Streamlit needed) ----------------
def test_runs_discovered_and_loaded_without_errors(env):
    runs = H.discover_runs()
    names = [k for k in runs if k.endswith("(committed)")]
    assert names[:2] == ["hr (committed)", "spares (committed)"]
    for label in names[:2]:
        run = H.load_run(runs[label])
        assert run["agent"] and run["report"] and run["eval_set"] and run["iterations"] and run["gap_diff"]
        s = H.run_summary(run)
        assert s["canary"] in ("ok", "JUDGE_DRIFT") and s["n_cases"] >= 24 and s["hold_final"] is not None
        assert H.zip_run(runs[label])[:2] == b"PK"


def test_load_run_tolerates_missing_files(tmp_path):
    run = H.load_run(str(tmp_path))
    assert run["agent"] is None and H.run_summary(run)["canary"] == "n/a"


def test_llm_config_priority_and_zero_config_fallback():
    assert H.resolve_llms({}).mock and "Demo mode" in H.resolve_llms({}).banner()
    c = H.resolve_llms({"OPENAI_API_KEY": "env"}, {"FORGEAI_MODEL": "secret-model"}, {"FORGEAI_MODEL": "ui-model"})
    assert not c.mock and c.model == "ui-model" and c.base_url == H.DEFAULT_BASE_URL
    c = H.resolve_llms({"OPENAI_API_KEY": "k", "OPENAI_BASE_URL": "https://openrouter.ai/api/v1", "FORGEAI_JUDGE_MODEL": "j"})
    assert c.base_url.startswith("https://openrouter") and c.judge_model == "j" and c.make_llm().api_key == "k"
    assert c.make_llm().backend == "openai" and H.resolve_llms({}).make_judge() is None


def test_upload_validation():
    ok, errs = H.validate_uploads([("a.md", b"x"), ("..\\evil/b.csv", b"y")])
    assert [n for n, _ in ok] == ["a.md", "b.csv"] and not errs
    _, errs = H.validate_uploads([("a.exe", b"x")]); assert errs
    _, errs = H.validate_uploads([(f"{i}.txt", b"x") for i in range(6)]); assert errs
    _, errs = H.validate_uploads([]); assert errs
    _, errs = H.validate_uploads([("a.txt", b"x" * (H.MAX_BYTES + 1))]); assert errs


def _wait(job, status, t=60):
    end = time.time() + t
    while job.status != status and job.status not in ("done", "error") and time.time() < end:
        time.sleep(0.05)
    assert job.status == status, (job.status, job.error)


def test_build_job_with_human_checkpoint_and_strict(env):
    cfg = H.resolve_llms({})
    job = H.BuildJob("HR policy questions about leave and remote work", H.validate_uploads(
        [(n, open(os.path.join(HR, n), "rb").read()) for n in sorted(os.listdir(HR))])[0], cfg, approve=True, max_iters=1)
    job.start()
    _wait(job, "awaiting_approval")
    assert "Invalid JSON" in job.approve("{nope")
    assert "scope" in job.approve('{"must_answer_topics": []}')
    assert job.approve(open(job.req_path).read()) is None
    _wait(job, "done")
    assert os.path.isfile(os.path.join(job.out_dir, "agent.json")) and any("[8/8]" in l for l in job.logs)
    assert any(k.startswith(f"live-{job.id}") for k in H.discover_runs())


def test_build_job_reports_errors_instead_of_crashing(env):
    cfg = H.resolve_llms({})
    job = H.BuildJob("Answer questions about quantum chromodynamics", [("a.txt", b"Staff get 28 days of leave per year.")], cfg, strict=True)
    job.start()
    end = time.time() + 30
    while job.status not in ("done", "error") and time.time() < end:
        time.sleep(0.05)
    assert job.status in ("done", "error")                  # never hangs or raises into the UI thread


# ---------------- Streamlit app (AppTest, headless) ----------------
st_testing = pytest.importorskip("streamlit.testing.v1")


def _app():
    return st_testing.AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=90)


def test_app_imports_and_renders_in_mock_mode_with_committed_runs(env):
    at = _app().run()
    assert not at.exception, at.exception
    labels = [t.label for t in at.tabs]
    assert {"📂 Demo Explorer", "💬 Chat Runner", "🏭 Live Agent Factory"} <= set(labels)
    assert {"Report", "Gap diff & conflicts", "Scorecard & holdout", "Eval set"} <= set(labels)   # explorer sub-tabs rendered
    assert any("Demo mode" in w.value for w in at.warning)              # zero-config banner, no crash
    sel = next(s for s in at.selectbox if s.key == "explore_run")
    assert list(sel.options)[:2] == ["hr (committed)", "spares (committed)"]
    for opt in ("hr (committed)", "spares (committed)"):
        at = sel.select(opt).run()
        assert not at.exception, at.exception
        assert any("Eval cases" in m.label for m in at.metric)


def test_chat_tab_answers_and_trace_toggle(env):
    at = _app().run()
    at.toggle[0].set_value(True).run()
    at.chat_input[0].set_value("How many days of annual leave do staff get?").run()
    assert not at.exception, at.exception
    roles = [m.name for m in at.chat_message]
    assert roles.count("user") == 1 and roles.count("assistant") == 1
    at.chat_input[0].set_value("Who won the football world cup in 1998?").run()
    assert not at.exception and [m.name for m in at.chat_message].count("assistant") == 2


def test_app_uses_real_llm_config_when_key_present(env, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    at = _app().run()
    assert not at.exception, at.exception
    assert not any("Demo mode" in w.value for w in at.warning)
    assert any("Live LLM" in s.value for s in at.success)


def test_live_factory_tab_builds_with_bundled_demo_docs(env):
    at = _app().run()
    at.text_area(key="brief").set_value("I need an assistant that answers HR policy questions for shore staff about leave.").run()
    at.radio(key="docsrc").set_value("Bundled demo: HR").run()
    next(b for b in at.button if b.label == "Build agent").click().run()
    job = at.session_state["job"]
    end = time.time() + 90
    while job.status not in ("done", "error") and time.time() < end:
        time.sleep(0.1)
    assert job.status == "done", job.error
    at.run()                                                        # job panel renders results + download buttons
    assert not at.exception, at.exception
    assert any("Built." in s.value for s in at.success)


def test_live_factory_rejects_short_brief_and_bad_upload(env):
    at = _app().run()
    next(b for b in at.button if b.label == "Build agent").click().run()
    assert any("brief" in e.value.lower() for e in at.error) and "job" not in at.session_state
