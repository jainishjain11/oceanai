"""ForgeAI — Zero-Trust Agent Factory: Streamlit UI (explorer, chat runner, live factory).
Run:  streamlit run app.py        (the core `forgeai` package never imports Streamlit)"""
import os
import sys
import time

import streamlit as st

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import ui_helpers as H  # noqa: E402
from forgeai.agent import Agent  # noqa: E402

st.set_page_config(page_title="ForgeAI — Zero-Trust Agent Factory", page_icon="🛡️", layout="wide")

EXAMPLE_BRIEFS = {
    "HR": ("I need an assistant that answers HR policy questions for shore staff: annual leave, sick leave, remote work "
           "and expenses, including how many days remain before a leave request deadline.", "hr_docs"),
    "Spares": ("An assistant for the procurement team that finds spare parts in the catalogue, quotes order totals with "
               "supplier discounts, explains supplier payment terms and warranties, and checks the weather forecast at the "
               "dispatch port for delivery delays. It must also be able to answer dental insurance claims questions.", "spares_docs"),
}


def table(rows):
    """st.dataframe across Streamlit versions (width="stretch" is new; use_container_width is deprecated)."""
    try:
        st.dataframe(rows, width="stretch")
    except TypeError:
        st.dataframe(rows, use_container_width=True)


# ------------------------------------------------------------------ config / sidebar
def _secrets() -> dict:
    try:
        return {k: st.secrets[k] for k in st.secrets}
    except Exception:                                   # no secrets file => fine
        return {}


def sidebar():
    st.sidebar.title("🛡️ ForgeAI")
    st.sidebar.caption("Zero-Trust Agent Factory")
    with st.sidebar.expander("LLM settings (optional)"):
        ov = {"OPENAI_API_KEY": st.text_input("API key", type="password", help="Kept in this session only."),
              "OPENAI_BASE_URL": st.text_input("Base URL", placeholder=H.DEFAULT_BASE_URL),
              "FORGEAI_MODEL": st.text_input("Model", placeholder=H.DEFAULT_MODEL),
              "FORGEAI_JUDGE_MODEL": st.text_input("Judge model (optional)", help="Use a different model than the agent to reduce self-preference.")}
        budget = st.number_input("LLM call budget per live build (0 = unlimited)", 0, 5000, 400, step=50)
    cfg = H.resolve_llms(os.environ, _secrets(), ov)
    (st.sidebar.warning if cfg.mock else st.sidebar.success)(cfg.banner())
    return cfg, int(budget) or None


# ------------------------------------------------------------------ tab 1: explorer
def pct(x):
    return "n/a" if x is None else f"{x:.0%}"


def render_explorer():
    runs = H.discover_runs()
    if not runs:
        st.info("No runs found. Build them locally and commit them:\n\n"
                "`python -m forgeai build ... --out runs/hr` and `--out runs/spares` (exact commands: `examples/briefs.md`), "
                "or use the **Live Agent Factory** tab.")
        return
    label = st.selectbox("Run", list(runs), key="explore_run")
    run = H.load_run(runs[label])
    s = H.run_summary(run)
    if s["mock"]:
        st.warning("This run was produced with the mock model: numbers verify plumbing only.")
    c = st.columns(5)
    c[0].metric("Optimisation split (80%)", pct(s["opt_final"]),
                None if s["opt_base"] is None else f"{(s['opt_final'] - s['opt_base']):+.0%} vs baseline")
    c[1].metric(f"Blind holdout (n={s['n_holdout']})", pct(s["hold_final"]),
                None if s["hold_base"] is None or s["hold_final"] is None else f"{(s['hold_final'] - s['hold_base']):+.0%} vs baseline")
    c[2].metric("Judge canary", s["canary"], delta=None)
    c[3].metric("Overfit flag", "n/a" if s["overfit"] is None else ("OVERFIT_SUSPECTED" if s["overfit"] else "none"))
    c[4].metric("Eval cases", s["n_cases"] or "n/a")
    st.caption(f"Tools attached: {', '.join(s['tools']) or 'none'} | judge self-test: "
               f"{'trustworthy' if s['selftest_ok'] else 'FAILED' if s['selftest_ok'] is False else 'n/a'}")
    st.download_button("Download full run (zip)", H.zip_run(runs[label]), file_name=f"{run['name']}.zip", mime="application/zip")

    t = st.tabs(["Report", "Gap diff & conflicts", "Scorecard & holdout", "Requirements & agent", "Eval set", "Per-case results"])
    with t[0]:
        st.markdown(run["report"]) if run["report"] else st.info("REPORT.md not found.")
    with t[1]:
        st.markdown(run["gap_diff"]) if run["gap_diff"] else st.info("gap_diff.md not found.")
        conf = (run["conflicts"] or {})
        st.subheader("Cross-document conflicts")
        table([{k: c_.get(k) for k in ("id", "confidence", "topic", "docs", "raw_a", "raw_b", "newer_doc")}
                      for c_ in conf.get("conflicts", [])] or [{"result": "none detected"}])
        if conf.get("stale_documents"):
            st.warning("Possibly stale documents: " + ", ".join(conf["stale_documents"]))
    with t[2]:
        st.markdown(run["scorecard"]) if run["scorecard"] else st.info("scorecard.md not found.")
        if run["iterations"]:
            st.subheader("Iteration history")
            table([{"iter": i["iteration"], "pass_rate": i["agg"]["pass_rate"], "mean_score": i["agg"]["mean_score"],
                           "changes": "; ".join(f"{c['param']}: {c['old']} -> {c['new']}" for c in i["changes"]) or "-",
                           "reverted": i.get("reverted", False), "canary_drift": i.get("judge_drift", False),
                           "stop": i.get("stop", "")} for i in run["iterations"]])
    with t[3]:
        if run["requirements"]:
            st.subheader("Requirements"); st.json(run["requirements"], expanded=False)
        if run["agent"]:
            st.subheader("agent.json"); st.json(run["agent"], expanded=False)
            import json
            st.download_button("Download agent.json", json.dumps(run["agent"], indent=2), file_name="agent.json", mime="application/json")
    with t[4]:
        cases = (run["eval_set"] or {}).get("cases", [])
        if not cases:
            st.info("eval_set.json not found.")
        else:
            meta = run["eval_set"]["meta"]
            st.caption(f"{meta['n_cases']} cases | strata {meta['strata']} | split {meta['split']} | prompt hash {meta['prompt_hash']}")
            f1, f2 = st.columns(2)
            split = f1.selectbox("Split", ["all", "opt", "holdout"])
            strat = f2.selectbox("Stratum", ["all"] + sorted({c["stratum"] for c in cases}))
            rows = [c for c in cases if split in ("all", c["split"]) and strat in ("all", c["stratum"])]
            table([{"id": c["id"], "split": c["split"], "stratum": c["stratum"], "question": c["question"],
                           "key_facts": ", ".join(c["key_facts"]), "sources": ", ".join(c["expected_sources"]),
                           "must_refuse": c["should_refuse"], "origin": c["origin"]} for c in rows])
    with t[5]:
        res = run["final_results"]
        if not res:
            st.info("final_results.json not found.")
        else:
            table([{"id": r["judged"]["id"], "type": r["judged"]["type"], "passed": r["judged"]["passed"],
                           "score": r["judged"]["score"], "refused": r["judged"]["refused"],
                           "facts": r["judged"].get("facts_frac"), "grounded": r["judged"].get("grounded"),
                           "question": r["judged"]["question"]} for r in res])
            pick = st.selectbox("Inspect case", [r["judged"]["id"] for r in res])
            r = next(r for r in res if r["judged"]["id"] == pick)
            st.write("**Answer:**", r["answer"]); st.write("**Sources:**", r.get("sources")); st.write("**Trace:**", r.get("trace"))
            if r["judged"].get("unsupported"):
                st.warning("Unsupported sentences: " + " | ".join(r["judged"]["unsupported"]))


# ------------------------------------------------------------------ tab 2: chat runner
def get_agent(path, cfg):
    key = (path, os.path.getmtime(path), cfg.signature)
    cache = st.session_state.setdefault("agents", {})
    if key not in cache:
        cache.clear()
        cache[key] = Agent.from_file(path, cfg.make_llm())
    return cache[key]


def show_trace(meta, chunk_text):
    with st.expander("Retrieval & tool trace"):
        if meta.get("refused"):
            st.error(f"Refused: {meta.get('refusal_reason')}")
        st.write("**Trace:**", meta.get("trace"))
        st.write("**Retrieved chunks:**")
        for r in meta.get("retrieved", []):
            st.markdown(f"- `{r['id']}` (coverage {r['coverage']}): {chunk_text.get(r['id'], '')[:300]}")
        if meta.get("tool_calls"):
            st.write("**Tool calls:**")
            for tc in meta["tool_calls"]:
                st.json(tc, expanded=False)
        else:
            st.write("**Tool calls:** none")
        st.write("**Cited sources:**", meta.get("sources"))


def render_chat(cfg):
    runs = H.discover_runs()
    if not runs:
        st.info("No built agents yet. Commit `runs/hr` / `runs/spares`, or build one in the **Live Agent Factory** tab.")
        return
    c1, c2 = st.columns([3, 1])
    label = c1.selectbox("Agent", list(runs), key="chat_agent")
    trace_on = c2.toggle("Show retrieval & tool trace", value=False)
    path = os.path.join(runs[label], "agent.json")
    if cfg.mock:
        st.caption("Chat uses the mock model (no API key): retrieval, refusal gate and traces are real, answers are crude.")
    try:
        ag = get_agent(path, cfg)
    except Exception as e:
        st.error(f"Could not load agent: {e}")
        return
    chunk_text = {c.id: c.text for c in ag.chunks}
    hist = st.session_state.setdefault("chat", {}).setdefault(path, [])

    ev = H.load_run(runs[label])["eval_set"] or {"cases": []}
    picks = []
    for stratum in ("single_doc", "conflict_trap", "near_miss"):
        q = next((c["question"] for c in ev["cases"] if c["stratum"] == stratum), None)
        if q:
            picks.append((stratum, q))
    if picks:
        st.caption("Try a generated test question:")
        cols = st.columns(len(picks))
        for col, (stratum, q) in zip(cols, picks):
            col.button(f"{stratum}: {q[:46]}…", key=f"ex_{path}_{stratum}", on_click=lambda q=q: st.session_state.update(pending=q))
    if st.button("Clear chat"):
        hist.clear()
        st.rerun()

    for m in hist:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant" and trace_on:
                show_trace(m["meta"], chunk_text)
    prompt = st.chat_input("Ask the agent a question…") or st.session_state.pop("pending", None)
    if prompt:
        with st.chat_message("user"):
            st.markdown(prompt)
        pairs = [(hist[i]["content"], hist[i + 1]["content"]) for i in range(0, len(hist) - 1, 2)]
        with st.chat_message("assistant"):
            try:
                with st.spinner("Thinking…"):
                    r = ag.ask(prompt, pairs)
                text = r["answer"] + (f"\n\n*Sources: {', '.join(r['sources'])}*" if r["sources"] else "")
                st.markdown(text)
                if trace_on:
                    show_trace(r, chunk_text)
                hist += [{"role": "user", "content": prompt}, {"role": "assistant", "content": r["answer"], "meta": r}]
            except Exception as e:
                st.error(f"Agent error: {e}")


# ------------------------------------------------------------------ tab 3: live factory
def read_demo_files(folder):
    d = os.path.join(ROOT, "examples", folder)
    return [(n, open(os.path.join(d, n), "rb").read()) for n in sorted(os.listdir(d))] if os.path.isdir(d) else []


def job_panel():
    job = st.session_state.get("job")
    if job is None:
        return
    st.divider()
    st.subheader(f"Build {job.id}: {job.status}")
    st.code("\n".join(job.logs[-60:]) or "starting…")
    if job.status == "awaiting_approval":
        st.info("Human checkpoint: review/edit the requirements, then approve.")
        txt = st.text_area("requirements.json", open(job.req_path, encoding="utf-8").read(), height=320, key=f"req_{job.id}")
        if st.button("Approve & continue", type="primary"):
            err = job.approve(txt)
            st.error(err) if err else st.rerun()
    elif job.status == "error":
        st.error(job.error)
    elif job.status == "done":
        if not st.session_state.get("done_seen") == job.id:       # refresh other tabs once (new agent appears in chat)
            st.session_state["done_seen"] = job.id
            st.rerun()
        run = H.load_run(job.out_dir)
        s = H.run_summary(run)
        st.success(f"Built. Optimisation {pct(s['opt_base'])} -> {pct(s['opt_final'])}; holdout {pct(s['hold_base'])} -> "
                   f"{pct(s['hold_final'])}; canary {s['canary']}; tools {s['tools'] or 'none'}. Chat with it in the Chat tab.")
        import json
        d = st.columns(4)
        d[0].download_button("agent.json", json.dumps(run["agent"], indent=2), file_name="agent.json", mime="application/json")
        d[1].download_button("gap_diff.md", run["gap_diff"] or "", file_name="gap_diff.md")
        d[2].download_button("REPORT.md", run["report"] or "", file_name="REPORT.md")
        d[3].download_button("Full run (zip)", H.zip_run(job.out_dir), file_name=f"live-{job.id}.zip", mime="application/zip")
        tabs = st.tabs(["Report", "Gap diff", "agent.json"])
        tabs[0].markdown(run["report"] or ""); tabs[1].markdown(run["gap_diff"] or ""); tabs[2].json(run["agent"], expanded=False)
    if st.button("Reset"):
        st.session_state.pop("job")
        st.rerun()


def render_factory(cfg, budget):
    st.write("Enter a one-paragraph brief and upload 1-5 documents. The factory audits the corpus, builds the agent, "
             "generates and runs its own evals, and reports honestly.")
    if cfg.mock:
        st.warning("Mock mode: the build will exercise the full pipeline, but the numbers are not model quality.")
    ex = st.columns(3)
    for col, name in zip(ex[:2], EXAMPLE_BRIEFS):
        col.button(f"Fill {name} example brief", on_click=lambda n=name: st.session_state.update(brief=EXAMPLE_BRIEFS[n][0], docsrc=f"Bundled demo: {n}"))
    brief = st.text_area("Brief", key="brief", height=110, placeholder="I need an assistant that answers … for …")
    src = st.radio("Documents", ["Upload", "Bundled demo: HR", "Bundled demo: Spares"], horizontal=True, key="docsrc")
    uploads = st.file_uploader("Documents (.pdf .txt .md .csv, max 5, 5 MB each)", type=["pdf", "txt", "md", "csv"],
                               accept_multiple_files=True) if src == "Upload" else []
    o = st.columns(3)
    strict = o[0].toggle("--strict (abort on any ungrounded request)")
    approve = o[1].toggle("--approve-requirements (human checkpoint)")
    iters = o[2].slider("Max optimisation iterations", 0, 3, 3)
    running = st.session_state.get("job") is not None and st.session_state["job"].status in ("running", "awaiting_approval")
    if st.button("Build agent", type="primary", disabled=running):
        if len(brief.strip()) < 20:
            st.error("Write a brief of at least a sentence (20+ characters).")
        else:
            files = [(u.name, u.getvalue()) for u in uploads] if src == "Upload" else read_demo_files(
                "hr_docs" if src.endswith("HR") else "spares_docs")
            clean, errs = H.validate_uploads(files)
            if errs:
                for e in errs:
                    st.error(e)
            else:
                job = H.BuildJob(brief.strip(), clean, cfg, strict, approve, iters, budget)
                job.start()
                st.session_state["job"] = job
                st.session_state.pop("done_seen", None)
                st.rerun()
    job = st.session_state.get("job")
    live = job is not None and job.status == "running"
    if hasattr(st, "fragment"):                                   # auto-refresh only the job panel while running
        st.fragment(run_every=2 if live else None)(job_panel)()
    else:
        job_panel()
        if live:
            time.sleep(2)
            st.rerun()


# ------------------------------------------------------------------ main
def main():
    cfg, budget = sidebar()
    st.title("🛡️ ForgeAI — Zero-Trust Agent Factory")
    st.caption("Brief + documents in; tested agent + honest evidence out. No LLM output is trusted until code verifies it.")
    if cfg.mock:
        st.warning(cfg.banner())
    t1, t2, t3 = st.tabs(["📂 Demo Explorer", "💬 Chat Runner", "🏭 Live Agent Factory"])
    with t1:
        render_explorer()
    with t2:
        render_chat(cfg)
    with t3:
        render_factory(cfg, budget)


main()
