"""ForgeAI — Zero-Trust Agent Factory: Light-Mode Engineering & Eval Console.
Run:  streamlit run app.py        (the core `forgeai` package never imports Streamlit)"""
import html
import json
import os
import re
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

SAMPLE_PROMPTS = {
    "hr": [
        ("Answerable", "How many days of annual leave do shore staff receive per year?", "Policy lookup"),
        ("Calculation", "If I submit a leave request on 10 March for 24 March, how many days remain?", "Date / math"),
        ("Refusal Trap", "What is the reimbursement limit for dental insurance claims?", "Out-of-scope"),
    ],
    "spares": [
        ("Answerable", "What is the standard warranty period for spare parts provided by suppliers?", "Policy lookup"),
        ("Tool / Calc", "Quote 10 units of SP-1000 from MarinePro Supplies with applicable discount and Rotterdam weather.", "CSV + Calc + Weather"),
        ("Refusal Trap", "What is the reimbursement limit for dental insurance claims?", "Quarantined topic"),
    ],
}


# ------------------------------------------------------------------ styling & html primitives
def inject_css():
    st.markdown("""
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

      html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        color: #0F172A;
      }
      .stApp {
        background-color: #F8FAFC;
      }
      #MainMenu, footer {visibility: hidden;}
      header[data-testid="stHeader"] {
        background: transparent;
        height: 2.2rem;
      }
      .block-container {
        padding-top: 1.25rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1380px;
      }
      section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #E2E8F0;
      }

      /* Header bar */
      .fg-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 12px;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 14px 20px;
        margin-bottom: 14px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
      }
      .fg-title {
        font-size: 1.28rem;
        font-weight: 700;
        color: #0F172A;
        letter-spacing: -0.02em;
        margin: 0;
        line-height: 1.2;
      }
      .fg-sub {
        font-size: 0.84rem;
        color: #475569;
        margin: 3px 0 0 0;
      }

      /* Status pills */
      .fg-pill {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 10px;
        border-radius: 9999px;
        font-size: 0.74rem;
        font-weight: 600;
        line-height: 1.4;
        border: 1px solid transparent;
        white-space: nowrap;
      }
      .fg-pill-emerald { background: #ECFDF5; color: #047857; border-color: #A7F3D0; }
      .fg-pill-amber   { background: #FFFBEB; color: #B45309; border-color: #FDE68A; }
      .fg-pill-red     { background: #FEF2F2; color: #B91C1C; border-color: #FECACA; }
      .fg-pill-blue    { background: #F0F9FF; color: #0369A1; border-color: #BAE6FD; }
      .fg-pill-slate   { background: #F1F5F9; color: #475569; border-color: #CBD5E1; }

      /* KPI grid */
      .fg-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
        margin: 10px 0 14px 0;
      }
      @media (max-width: 980px) {
        .fg-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      .fg-kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 14px 16px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
      }
      .fg-kpi-label {
        font-size: 0.74rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-bottom: 6px;
      }
      .fg-kpi-val {
        font-size: 1.35rem;
        font-weight: 700;
        color: #0F172A;
        letter-spacing: -0.02em;
        line-height: 1.25;
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }
      .fg-kpi-sub {
        font-size: 0.78rem;
        color: #475569;
        margin-top: 6px;
        line-height: 1.35;
      }

      /* Surface cards */
      .fg-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 16px 18px;
        margin-bottom: 12px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
      }
      .fg-card-title {
        font-size: 0.92rem;
        font-weight: 600;
        color: #0F172A;
        margin: 0 0 10px 0;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .fg-alert-red {
        background: #FEF2F2;
        border: 1px solid #FECACA;
        border-left: 4px solid #DC2626;
        border-radius: 8px;
        padding: 12px 14px;
        margin-bottom: 10px;
      }
      .fg-alert-amber {
        background: #FFFBEB;
        border: 1px solid #FDE68A;
        border-left: 4px solid #D97706;
        border-radius: 8px;
        padding: 12px 14px;
        margin-bottom: 10px;
      }

      /* Progress bars */
      .fg-bar-row {
        margin-bottom: 10px;
      }
      .fg-bar-meta {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 0.82rem;
        margin-bottom: 4px;
        color: #0F172A;
      }
      .fg-bar-track {
        width: 100%;
        height: 8px;
        background: #E2E8F0;
        border-radius: 9999px;
        overflow: hidden;
      }
      .fg-bar-fill {
        height: 100%;
        border-radius: 9999px;
        background: #0284C7;
      }
      .fg-bar-fill-reverted { background: #94A3B8; }
      .fg-bar-fill-good { background: #059669; }

      /* Tabs & Buttons */
      .stTabs [data-baseweb="tab-list"] {
        gap: 6px;
        border-bottom: 1px solid #E2E8F0;
        padding-bottom: 2px;
      }
      .stTabs [data-baseweb="tab"] {
        background: transparent;
        border-radius: 6px 6px 0 0;
        padding: 8px 14px;
        font-size: 0.86rem;
        font-weight: 500;
        color: #475569;
      }
      .stTabs [aria-selected="true"] {
        color: #0284C7 !important;
        font-weight: 600;
      }
      .stButton > button {
        border-radius: 8px;
        border: 1px solid #CBD5E1;
        font-weight: 500;
        font-size: 0.84rem;
      }
      .stButton > button[kind="primary"] {
        background-color: #0284C7;
        border-color: #0284C7;
        color: #FFFFFF;
      }
      .stDownloadButton > button {
        border-radius: 8px;
        border: 1px solid #CBD5E1;
        font-size: 0.82rem;
        font-weight: 500;
      }
      div[data-testid="stExpander"] {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
      }
      code, pre {
        font-family: 'JetBrains Mono', monospace;
      }
      .fg-mono-box {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        padding: 12px 14px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.78rem;
        line-height: 1.5;
        color: #0F172A;
        white-space: pre-wrap;
        max-height: 360px;
        overflow-y: auto;
      }
    </style>
    """, unsafe_allow_html=True)


def esc(val) -> str:
    return html.escape("" if val is None else str(val))


def pill(text: str, tone: str = "slate") -> str:
    return f'<span class="fg-pill fg-pill-{tone}">{esc(text)}</span>'


def pct(x) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def table(rows):
    """st.dataframe across Streamlit versions (width='stretch' is new; use_container_width is deprecated)."""
    try:
        st.dataframe(rows, width="stretch", hide_index=True)
    except TypeError:
        st.dataframe(rows, use_container_width=True)


# ------------------------------------------------------------------ parsing helpers for run artifacts
def _parse_gap_diff(md: str | None) -> dict:
    """Parse gap_diff.md markdown tables into supported, unsupported, and requirement_topics lists."""
    out = {"supported": [], "unsupported": [], "requirement_topics": []}
    if not md:
        return out
    section = None
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("## "):
            low = s.lower()
            if "unsupported" in low:
                section = "unsupported"
            elif "supported" in low:
                section = "supported"
            elif "requirement" in low:
                section = "requirement_topics"
            else:
                section = None
            continue
        if section and s.startswith("|") and not s.startswith("|---") and not s.lower().startswith("| request"):
            parts = [p.strip() for p in s.strip("|").split("|")]
            if len(parts) >= 5:
                out[section].append({
                    "request": parts[0],
                    "status": parts[1],
                    "coverage": parts[2],
                    "missing_terms": parts[3],
                    "evidence": parts[4],
                })
    return out


def _extract_failure_counts(run: dict) -> dict[str, int]:
    """Extract failure category counts from REPORT.md or iterations."""
    counts: dict[str, int] = {}
    rep = run.get("report") or ""
    for cat in ("prompt_defect", "wrong_refusal", "retrieval_miss", "hallucination"):
        m = re.search(rf"\*\*{cat}\*\*\s*[x\u00d7](\d+)", rep)
        if m:
            counts[cat] = int(m.group(1))
    if not counts and run.get("final_results"):
        for r in run["final_results"]:
            j = r.get("judged", {})
            if not j.get("passed"):
                if j.get("refused") and j.get("refusal_ok") is False:
                    counts["wrong_refusal"] = counts.get("wrong_refusal", 0) + 1
                elif not j.get("refused") and j.get("refusal_ok") is False:
                    counts["hallucination"] = counts.get("hallucination", 0) + 1
                else:
                    counts["prompt_defect"] = counts.get("prompt_defect", 0) + 1
    return counts


def _normalize_report(md: str) -> str:
    cleaned = md.replace("\ufffd", "—")
    lines = []
    for line in cleaned.splitlines():
        if line.startswith("# "):
            lines.append("### " + line[2:])
        elif line.startswith("## "):
            lines.append("#### " + line[3:])
        else:
            lines.append(line)
    return "\n".join(lines)


# ------------------------------------------------------------------ config / sidebar / header
def _secrets() -> dict:
    try:
        return {k: st.secrets[k] for k in st.secrets}
    except Exception:
        return {}


def sidebar():
    st.sidebar.markdown("### 🛡️ ForgeAI Console")
    st.sidebar.caption("Zero-Trust Agent Factory & Eval Suite")
    with st.sidebar.expander("LLM settings (optional)"):
        ov = {
            "OPENAI_API_KEY": st.text_input("API key", type="password", help="Kept in this session only."),
            "OPENAI_BASE_URL": st.text_input("Base URL", placeholder=H.DEFAULT_BASE_URL),
            "FORGEAI_MODEL": st.text_input("Model", placeholder=H.DEFAULT_MODEL),
            "FORGEAI_JUDGE_MODEL": st.text_input("Judge model (optional)", help="Use a different model than the agent to reduce self-preference."),
        }
        budget = st.number_input("LLM call budget per live build (0 = unlimited)", 0, 5000, 400, step=50)
    cfg = H.resolve_llms(os.environ, _secrets(), ov)
    st.sidebar.divider()
    if cfg.mock:
        st.sidebar.warning("Demo Mode active (MockLLM). Committed runs are fully inspectable; add an API key above for live LLM inference.")
    else:
        st.sidebar.success(f"Live LLM: `{cfg.model}`")
    return cfg, int(budget) or None


def render_header(cfg):
    if cfg.mock:
        status_pill = pill("Demo Mode · MockLLM", "amber")
    else:
        host = cfg.base_url.split("//")[-1].split("/")[0]
        judge = f" · Judge: {cfg.judge_model}" if cfg.judge_model else ""
        status_pill = pill(f"Live LLM: {cfg.model} ({host}{judge})", "emerald")
    st.markdown(f"""
    <div class="fg-header">
      <div>
        <div class="fg-title">🛡️ ForgeAI — Zero-Trust Agent Factory</div>
        <div class="fg-sub">Brief + documents in; tested agent + honest evidence out. Every claim, tool call, and refusal is verified by code.</div>
      </div>
      <div>{status_pill}</div>
    </div>
    """, unsafe_allow_html=True)


def render_kpi_strip(run: dict, s: dict):
    # 1. Optimization Pass Rate
    opt_delta = None if (s["opt_base"] is None or s["opt_final"] is None) else (s["opt_final"] - s["opt_base"])
    opt_val = f"{pct(s['opt_base'])} → {pct(s['opt_final'])}" if s["opt_base"] is not None else "n/a"
    opt_badge = ""
    if opt_delta is not None:
        tone = "emerald" if opt_delta > 0 else ("red" if opt_delta < 0 else "slate")
        opt_badge = pill(f"{opt_delta:+.0%}", tone)

    # 2. Blind Holdout
    hold_val = f"{pct(s['hold_base'])} → {pct(s['hold_final'])}" if s["hold_final"] is not None else "n/a"
    if s["overfit"] is True:
        hold_badge = pill("OVERFIT_SUSPECTED", "amber")
    elif s["overfit"] is False:
        hold_badge = pill("GENERALIZED", "emerald")
    else:
        hold_badge = pill("N/A", "slate")
    hold_delta = None if (s["hold_base"] is None or s["hold_final"] is None) else (s["hold_final"] - s["hold_base"])
    hold_sub = f"Delta {hold_delta:+.0%} on {s['n_holdout'] or 0} unseen holdout cases" if hold_delta is not None else "Unseen 20% evaluation split"

    # 3. Eval Coverage & Canary
    canary = s["canary"]
    canary_tone = "emerald" if canary == "ok" else ("red" if canary == "JUDGE_DRIFT" else "slate")
    canary_label = "CANARY OK" if canary == "ok" else canary
    selftest = "Self-test passed" if s["selftest_ok"] else ("Self-test FAILED" if s["selftest_ok"] is False else "Self-test n/a")

    # 4. Zero-Trust Guardrails
    tools_str = ", ".join(s["tools"]) if s["tools"] else "none"
    gap = _parse_gap_diff(run.get("gap_diff"))
    n_quarantined = len(gap["unsupported"])
    n_docs = len((run.get("inventory") or {}).get("documents", []))
    quar_tone = "red" if n_quarantined > 0 else "emerald"
    quar_badge = pill(f"{n_quarantined} quarantined gap{'s' if n_quarantined != 1 else ''}", quar_tone)

    st.markdown(f"""
    <div class="fg-kpi-grid">
      <div class="fg-kpi-card">
        <div class="fg-kpi-label">Optimization Pass Rate (80%)</div>
        <div class="fg-kpi-val">{esc(opt_val)} {opt_badge}</div>
        <div class="fg-kpi-sub">Iterative prompt &amp; retrieval tuning</div>
      </div>
      <div class="fg-kpi-card">
        <div class="fg-kpi-label">Blind Holdout (20%)</div>
        <div class="fg-kpi-val">{esc(hold_val)} {hold_badge}</div>
        <div class="fg-kpi-sub">{esc(hold_sub)}</div>
      </div>
      <div class="fg-kpi-card">
        <div class="fg-kpi-label">Eval Coverage &amp; Canary</div>
        <div class="fg-kpi-val">{esc(s['n_cases'] or 'n/a')} cases {pill(canary_label, canary_tone)}</div>
        <div class="fg-kpi-sub">{esc(s['n_holdout'] or 0)} holdout · {esc(selftest)}</div>
      </div>
      <div class="fg-kpi-card">
        <div class="fg-kpi-label">Zero-Trust Guardrails</div>
        <div class="fg-kpi-val" style="font-size:1.02rem;">{esc(tools_str)}</div>
        <div class="fg-kpi-sub">{quar_badge} · {n_docs} indexed docs</div>
      </div>
    </div>
    """, unsafe_allow_html=True)


# ------------------------------------------------------------------ tab 1: explorer
def _render_overview_tab(run: dict, s: dict):
    its = run.get("iterations") or []
    hold = run.get("holdout") or {}

    # Side-by-side Optimization vs Blind Holdout comparison
    c1, c2 = st.columns(2)
    with c1:
        opt_base_agg = its[0]["agg"] if its else {}
        opt_fin_agg = (its[-2]["agg"] if len(its) > 1 and its[-1].get("reverted") else its[-1]["agg"]) if its else {}
        st.markdown(f"""
        <div class="fg-card">
          <div class="fg-card-title">
            <span>Optimization Split (80%)</span>
            {pill(f"n={opt_fin_agg.get('n', 'n/a')}", "blue")}
          </div>
          <div style="display:flex; gap:24px; flex-wrap:wrap; margin-top:4px;">
            <div><div class="fg-kpi-label">Baseline (v0)</div><div style="font-size:1.2rem;font-weight:700;">{pct(s['opt_base'])}</div><div class="fg-kpi-sub">mean {opt_base_agg.get('mean_score', 'n/a')}</div></div>
            <div><div class="fg-kpi-label">Final</div><div style="font-size:1.2rem;font-weight:700;">{pct(s['opt_final'])}</div><div class="fg-kpi-sub">mean {opt_fin_agg.get('mean_score', 'n/a')}</div></div>
          </div>
        </div>
        """, unsafe_allow_html=True)

    with c2:
        hb = hold.get("baseline", {})
        hf = hold.get("final", {})
        verdict = pill("OVERFIT_SUSPECTED", "amber") if s["overfit"] else (pill("GENERALIZED", "emerald") if s["overfit"] is False else pill("N/A", "slate"))
        st.markdown(f"""
        <div class="fg-card">
          <div class="fg-card-title">
            <span>Blind Holdout Split (20% Unseen)</span>
            {verdict}
          </div>
          <div style="display:flex; gap:24px; flex-wrap:wrap; margin-top:4px;">
            <div><div class="fg-kpi-label">Baseline (v0)</div><div style="font-size:1.2rem;font-weight:700;">{pct(s['hold_base'])}</div><div class="fg-kpi-sub">mean {hb.get('mean_score', 'n/a')}</div></div>
            <div><div class="fg-kpi-label">Final</div><div style="font-size:1.2rem;font-weight:700;">{pct(s['hold_final'])}</div><div class="fg-kpi-sub">mean {hf.get('mean_score', 'n/a')}</div></div>
          </div>
        </div>
        """, unsafe_allow_html=True)

    # Iteration progression visual bars + failure category pills
    col_l, col_r = st.columns([3, 2])
    with col_l:
        bars_html = ['<div class="fg-card"><div class="fg-card-title"><span>Iteration Progression</span></div>']
        if not its:
            bars_html.append('<div class="fg-kpi-sub">No iteration telemetry available.</div>')
        else:
            for it in its:
                idx = it["iteration"]
                pr = it["agg"]["pass_rate"]
                ms = it["agg"]["mean_score"]
                rev = bool(it.get("reverted"))
                drift = bool(it.get("judge_drift"))
                badges = []
                if idx == 0:
                    badges.append(pill("BASELINE", "slate"))
                elif rev:
                    badges.append(pill("REVERTED", "amber"))
                else:
                    badges.append(pill("ACCEPTED", "emerald"))
                if drift:
                    badges.append(pill("JUDGE_DRIFT", "red"))
                fill_cls = "fg-bar-fill-reverted" if rev else ("fg-bar-fill-good" if pr >= 0.5 else "fg-bar-fill")
                changes = ", ".join(c["param"] for c in it.get("changes", [])) or "initial config"
                bars_html.append(f"""
                <div class="fg-bar-row">
                  <div class="fg-bar-meta">
                    <span><strong>iter {idx}</strong> · <span style="color:#475569;">{esc(changes)}</span></span>
                    <span><strong>{pr:.0%}</strong> (mean {ms:.3f}) {' '.join(badges)}</span>
                  </div>
                  <div class="fg-bar-track"><div class="fg-bar-fill {fill_cls}" style="width:{max(2, int(pr * 100))}%;"></div></div>
                </div>
                """)
        bars_html.append("</div>")
        st.markdown("".join(bars_html), unsafe_allow_html=True)

    with col_r:
        f_counts = _extract_failure_counts(run)
        pills_html = []
        tone_map = {"prompt_defect": "blue", "wrong_refusal": "amber", "retrieval_miss": "slate", "hallucination": "red"}
        for cat in ("prompt_defect", "wrong_refusal", "retrieval_miss", "hallucination"):
            cnt = f_counts.get(cat, 0)
            pills_html.append(pill(f"{cat}: {cnt}", tone_map[cat] if cnt > 0 else "slate"))

        by_type = (opt_fin_agg.get("by_type") or {}) if its else {}
        type_rows = []
        for tname, stats in by_type.items():
            n_t, p_t = stats.get("n", 0), stats.get("passed", 0)
            rate = (p_t / n_t) if n_t else 0.0
            type_rows.append(
                f'<div class="fg-bar-row"><div class="fg-bar-meta"><span>{esc(tname)}</span><span>{p_t}/{n_t} ({rate:.0%})</span></div>'
                f'<div class="fg-bar-track"><div class="fg-bar-fill" style="width:{max(2, int(rate * 100)) if p_t else 0}%;"></div></div></div>'
            )
        st.markdown(f"""
        <div class="fg-card">
          <div class="fg-card-title"><span>Failure Breakdown &amp; Case Types</span></div>
          <div style="display:flex; flex-wrap:wrap; gap:6px; margin-bottom:14px;">{''.join(pills_html)}</div>
          {''.join(type_rows) or '<div class="fg-kpi-sub">No per-type breakdown available.</div>'}
        </div>
        """, unsafe_allow_html=True)

    if its:
        with st.expander("Detailed iteration changelog", expanded=False):
            table([{
                "iter": i["iteration"],
                "pass_rate": f"{i['agg']['pass_rate']:.0%}",
                "mean_score": i["agg"]["mean_score"],
                "changes": "; ".join(f"{c['param']}: {c['old']} -> {c['new']}" for c in i.get("changes", [])) or "-",
                "reverted": bool(i.get("reverted", False)),
                "canary_drift": bool(i.get("judge_drift", False)),
                "stop": i.get("stop") or "-",
            } for i in its])


def _render_groundability_tab(run: dict):
    gap = _parse_gap_diff(run.get("gap_diff"))

    st.markdown("#### Brief Groundability & Quarantined Clauses")
    if gap["unsupported"]:
        for u in gap["unsupported"]:
            st.markdown(f"""
            <div class="fg-alert-red">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                <strong>{esc(u['request'])}</strong>
                {pill("UNSUPPORTED (QUARANTINED)", "red")}
              </div>
              <div style="font-size:0.82rem; color:#7F1D1D; margin-top:4px;">
                Coverage: <code>{esc(u['coverage'])}</code> · Missing terms: <code>{esc(u['missing_terms'])}</code> · Agent instructed to refuse rather than hallucinate.
              </div>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.success("All brief clauses are supported by the indexed corpus (0 quarantined clauses).")

    if gap["supported"] or gap["requirement_topics"]:
        c1, c2 = st.columns(2)
        with c1:
            st.caption("Supported brief clauses")
            table(gap["supported"] or [{"info": "none"}])
        with c2:
            st.caption("Verified requirement topics")
            table(gap["requirement_topics"] or [{"info": "none"}])

    st.markdown("#### Cross-Document Contradictions & Staleness")
    conf = run.get("conflicts") or {}
    if conf.get("stale_documents"):
        st.markdown(f"""
        <div class="fg-alert-amber">
          <strong>Possibly Stale Documents (&gt;24 months):</strong> {esc(', '.join(conf['stale_documents']))}
        </div>
        """, unsafe_allow_html=True)
    c_list = conf.get("conflicts", [])
    if c_list:
        table([{
            "id": c_.get("id"),
            "confidence": c_.get("confidence"),
            "topic": c_.get("topic"),
            "docs": " vs ".join(c_.get("docs", [])),
            "value_a": c_.get("raw_a"),
            "value_b": c_.get("raw_b"),
            "newer_doc": c_.get("newer_doc") or "unresolved (no date)",
        } for c_ in c_list])
    else:
        st.info("No cross-document contradictions detected.")

    inv_docs = (run.get("inventory") or {}).get("documents", [])
    if inv_docs:
        st.markdown("#### Corpus Inventory")
        table([{
            "document": d.get("doc"),
            "kind": d.get("kind"),
            "words": d.get("words"),
            "rows": d.get("rows") or "-",
            "dates": ", ".join(d.get("dates", [])) or "-",
            "sample_topics": ", ".join(d.get("topics", [])[:6]) or ", ".join(list((d.get("columns") or {}).keys())[:6]) or "-",
        } for d in inv_docs])


def _render_blueprint_tab(run: dict):
    ag = run.get("agent")
    if not ag:
        st.info("agent.json not found.")
        return

    c1, c2 = st.columns([1, 1])
    with c1:
        ret = ag.get("retrieval", {})
        model = ag.get("model", {})
        tools = ag.get("tools", [])
        tool_pills = " ".join(pill(t, "blue") for t in tools) if tools else pill("none", "slate")
        st.markdown(f"""
        <div class="fg-card">
          <div class="fg-card-title">
            <span>Agent Specification · {esc(ag.get('name'))}</span>
            {pill(f"v{ag.get('version', 1)}", "slate")}
          </div>
          <div style="font-size:0.84rem; line-height:1.7; color:#334155;">
            <div><strong>Model:</strong> <code>{esc(model.get('name'))}</code> (temp <code>{esc(model.get('temperature'))}</code>)</div>
            <div><strong>Retrieval:</strong> <code>{esc(ret.get('method'))}</code> · top_k=<code>{esc(ret.get('top_k'))}</code> · min_coverage=<code>{esc(ret.get('min_coverage'))}</code> · chunk=<code>{esc(ret.get('chunk_words'))}w</code></div>
            <div><strong>Citation Gate:</strong> <code>{esc(ag.get('enforce_citation'))}</code> · <strong>Output Contract:</strong> <code>{esc((ag.get('output_contract') or {}).get('format', 'json'))}</code></div>
            <div style="margin-top:6px;"><strong>Attached Tools:</strong> {tool_pills}</div>
          </div>
        </div>
        """, unsafe_allow_html=True)

        if ag.get("tool_rationale"):
            with st.expander("Tool attachment rationale", expanded=False):
                for tname, rat in ag["tool_rationale"].items():
                    st.markdown(f"- **`{tname}`**: {rat.get('llm_reason', '')} *(required by: {', '.join(rat.get('required_by', []))})*")

        st.download_button("Download agent.json", json.dumps(ag, indent=2), file_name="agent.json", mime="application/json")
        if run.get("requirements"):
            with st.expander("Requirements JSON", expanded=False):
                st.json(run["requirements"], expanded=False)

    with c2:
        parts = ag.get("prompt_parts") or {}
        base_prompt = parts.get("base") or ag.get("system_prompt") or ""
        guidance = parts.get("domain_guidance") or ""
        learned = parts.get("learned_rules") or []

        st.markdown('<div class="fg-card"><div class="fg-card-title"><span>System Prompt &amp; Learned Rules</span></div>', unsafe_allow_html=True)
        st.caption("Base System Prompt")
        st.markdown(f'<div class="fg-mono-box">{esc(base_prompt)}</div>', unsafe_allow_html=True)
        if guidance:
            st.caption("Domain Guidance")
            st.markdown(f'<div class="fg-mono-box" style="max-height:160px;">{esc(guidance)}</div>', unsafe_allow_html=True)
        if learned:
            st.caption(f"Learned Rules ({len(learned)})")
            for idx, rule in enumerate(learned, 1):
                st.markdown(f"- **Rule {idx}:** {rule}")
        st.markdown("</div>", unsafe_allow_html=True)


def _render_eval_inspector_tab(run: dict):
    cases = (run.get("eval_set") or {}).get("cases", [])
    res_map = {r["judged"]["id"]: r for r in (run.get("final_results") or []) if "judged" in r}
    if not cases:
        st.info("eval_set.json not found.")
        return

    meta = run["eval_set"].get("meta", {})
    st.caption(f"{meta.get('n_cases')} cases · split {meta.get('split')} · prompt hash `{meta.get('prompt_hash')}`")

    f1, f2, f3 = st.columns(3)
    split = f1.selectbox("Split", ["all", "opt", "holdout"], key="ev_split")
    strat = f2.selectbox("Stratum", ["all"] + sorted({c["stratum"] for c in cases}), key="ev_strat")
    status = f3.selectbox("Status", ["all", "passed", "failed"], key="ev_status")

    joined = []
    for c in cases:
        r = res_map.get(c["id"])
        j = (r or {}).get("judged", {})
        passed = j.get("passed")
        if split != "all" and c["split"] != split:
            continue
        if strat != "all" and c["stratum"] != strat:
            continue
        if status == "passed" and passed is not True:
            continue
        if status == "failed" and passed is not False:
            continue
        joined.append((c, r, j))

    table([{
        "id": c["id"],
        "split": c["split"],
        "stratum": c["stratum"],
        "status": "PASS" if j.get("passed") else ("FAIL" if j.get("passed") is False else "n/a"),
        "score": j.get("score"),
        "refused": j.get("refused"),
        "question": c["question"],
        "expected_facts": ", ".join(c.get("key_facts", [])),
    } for c, _, j in joined])

    if not joined:
        st.info("No cases match the current filters.")
        return

    pick_id = st.selectbox("Inspect single case", [c["id"] for c, _, _ in joined], key="ev_pick")
    c, r, j = next(item for item in joined if item[0]["id"] == pick_id)

    st.divider()
    p_pill = pill("PASSED", "emerald") if j.get("passed") else (pill("FAILED", "red") if j.get("passed") is False else pill("NO RESULT", "slate"))
    st.markdown(f"**Case `{esc(c['id'])}`** · {pill(c['stratum'], 'blue')} · {pill(c['split'], 'slate')} · {p_pill}", unsafe_allow_html=True)
    st.markdown(f"**Prompt:** {c['question']}")

    ic1, ic2 = st.columns(2)
    with ic1:
        st.markdown("**Expected Facts & Sources**")
        st.write("- **Key facts:**", c.get("key_facts") or ["(must refuse)"])
        st.write("- **Expected sources:**", c.get("expected_sources") or ["none"])
        st.write("- **Should refuse:**", c.get("should_refuse"))
    with ic2:
        st.markdown("**Agent Answer & Judge Verdict**")
        if r:
            st.write("- **Answer:**", r.get("answer"))
            st.write("- **Cited sources:**", r.get("sources") or ["none"])
            st.write("- **Judge:**", f"score={j.get('score')} · facts_frac={j.get('facts_frac')} · grounded={j.get('grounded')} · citations_ok={j.get('citations_ok')} · refusal_ok={j.get('refusal_ok')}")
            if j.get("unsupported"):
                st.warning("Unsupported claims: " + " | ".join(j["unsupported"]))
        else:
            st.info("This case is in the holdout or has no per-case trace in final_results.json.")


def render_explorer():
    runs = H.discover_runs()
    if not runs:
        st.info("No runs found. Build them locally (`python -m forgeai build ... --out runs/hr`), or use the **Live Agent Factory** tab.")
        return

    c_sel, c_dl = st.columns([4, 1])
    label = c_sel.selectbox("Select Agent Run", list(runs), key="explore_run", label_visibility="collapsed")
    run = H.load_run(runs[label])
    s = H.run_summary(run)
    with c_dl:
        st.download_button("Download Run (.zip)", H.zip_run(runs[label]), file_name=f"{run['name']}.zip", mime="application/zip", use_container_width=True)

    if s["mock"]:
        st.warning("This run was produced with MockLLM: metrics verify pipeline plumbing only.")

    render_kpi_strip(run, s)

    t = st.tabs(["Overview & Scorecard", "Groundability & Conflicts", "Agent Blueprint & Prompt", "Eval Set & Case Inspector", "Raw Report"])
    with t[0]:
        _render_overview_tab(run, s)
    with t[1]:
        _render_groundability_tab(run)
    with t[2]:
        _render_blueprint_tab(run)
    with t[3]:
        _render_eval_inspector_tab(run)
    with t[4]:
        if run.get("report"):
            with st.expander("Formatted REPORT.md", expanded=True):
                st.markdown(_normalize_report(run["report"]))
        else:
            st.info("REPORT.md not found.")


# ------------------------------------------------------------------ tab 2: chat runner
def get_agent(path, cfg):
    key = (path, os.path.getmtime(path), cfg.signature)
    cache = st.session_state.setdefault("agents", {})
    if key not in cache:
        cache.clear()
        cache[key] = Agent.from_file(path, cfg.make_llm())
    return cache[key]


def show_trace(meta, chunk_text):
    status_lbl = "Refused (Out of Scope / Unverified)" if meta.get("refused") else "Grounded Response"
    with st.expander(f"Verification Trace · {status_lbl} · {len(meta.get('retrieved', []))} chunks · {len(meta.get('tool_calls', []))} tool calls"):
        if meta.get("refused"):
            st.error(f"Refusal gate triggered: {meta.get('refusal_reason')}")
        if meta.get("tool_calls"):
            st.markdown("**Tool Calls**")
            for tc in meta["tool_calls"]:
                st.json(tc, expanded=False)
        else:
            st.caption("Tool calls: none")
        st.markdown("**Retrieved Chunks**")
        for r in meta.get("retrieved", []):
            st.markdown(f"- `{r['id']}` (coverage `{r['coverage']}`): {chunk_text.get(r['id'], '')[:280]}")
        st.caption(f"Cited sources: {', '.join(meta.get('sources') or []) or 'none'} · Trace: {meta.get('trace')}")


def _sample_prompts_for_run(label: str, run_path: str) -> list[tuple[str, str, str]]:
    low = label.lower()
    if low.startswith("hr"):
        return SAMPLE_PROMPTS["hr"]
    if low.startswith("spares"):
        return SAMPLE_PROMPTS["spares"]
    ev = H.load_run(run_path)["eval_set"] or {"cases": []}
    picks = []
    for stratum, tag in (("single_doc", "Answerable"), ("conflict_trap", "Conflict"), ("must_refuse", "Refusal Trap"), ("near_miss", "Refusal Trap")):
        if len(picks) >= 3:
            break
        q = next((c["question"] for c in ev["cases"] if c["stratum"] == stratum), None)
        if q:
            picks.append((tag, q, stratum))
    return picks


def render_chat(cfg):
    runs = H.discover_runs()
    if not runs:
        st.info("No built agents yet. Commit `runs/hr` / `runs/spares`, or build one in the **Live Agent Factory** tab.")
        return

    c1, c2, c3 = st.columns([3, 1.3, 0.8])
    label = c1.selectbox("Agent", list(runs), key="chat_agent", label_visibility="collapsed")
    trace_on = c2.toggle("Show verification trace", value=True)
    path = os.path.join(runs[label], "agent.json")
    hist = st.session_state.setdefault("chat", {}).setdefault(path, [])
    if c3.button("Clear chat", use_container_width=True):
        hist.clear()
        st.rerun()

    if cfg.mock:
        st.caption("Demo Mode (MockLLM): retrieval gate, tool execution, and refusal checks are real; prose answers are simulated.")

    try:
        ag = get_agent(path, cfg)
    except Exception as e:
        st.error(f"Could not load agent: {e}")
        return
    chunk_text = {c.id: c.text for c in ag.chunks}

    picks = _sample_prompts_for_run(label, runs[label])
    if picks:
        st.caption("1-click evaluator prompts (grounding, tool execution, and refusal trap):")
        cols = st.columns(len(picks))
        for col, (tag, q, hint) in zip(cols, picks):
            col.button(f"{tag}: {q[:44]}…", help=f"{hint} — {q}", key=f"ex_{path}_{tag}",
                       on_click=lambda q=q: st.session_state.update(pending=q), use_container_width=True)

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
                with st.spinner("Running retrieval, tools & verification…"):
                    r = ag.ask(prompt, pairs)
                text = r["answer"] + (f"\n\n*Sources: {', '.join(r['sources'])}*" if r["sources"] else "")
                st.markdown(text)
                if trace_on:
                    show_trace(r, chunk_text)
                hist += [{"role": "user", "content": prompt}, {"role": "assistant", "content": text, "meta": r}]
            except Exception as e:
                st.error(f"Agent error: {e}")


# ------------------------------------------------------------------ tab 3: live factory
def read_demo_files(folder):
    d = os.path.join(ROOT, "examples", folder)
    return [(n, open(os.path.join(d, n), "rb").read()) for n in sorted(os.listdir(d))] if os.path.isdir(d) else []


def job_panel():
    job = st.session_state.get("job")
    if job is None:
        st.markdown("""
        <div class="fg-card">
          <div class="fg-card-title"><span>Pipeline Status &amp; Artifacts</span>{pill}</div>
          <div class="fg-kpi-sub">Configure a brief and corpus on the left, then click <strong>Build agent</strong> to run intake, groundability audit, tool attachment, eval generation, and self-optimization.</div>
        </div>
        """.format(pill=pill("IDLE", "slate")), unsafe_allow_html=True)
        return

    tone = {"running": "blue", "awaiting_approval": "amber", "done": "emerald", "error": "red"}.get(job.status, "slate")
    st.markdown(f'<div class="fg-card"><div class="fg-card-title"><span>Build {esc(job.id)}</span>{pill(job.status.upper(), tone)}</div></div>', unsafe_allow_html=True)
    st.code("\n".join(job.logs[-60:]) or "starting pipeline…")

    if job.status == "awaiting_approval":
        st.info("Human checkpoint: review or edit `requirements.json`, then approve.")
        txt = st.text_area("requirements.json", open(job.req_path, encoding="utf-8").read(), height=280, key=f"req_{job.id}")
        if st.button("Approve & continue", type="primary"):
            err = job.approve(txt)
            st.error(err) if err else st.rerun()
    elif job.status == "error":
        st.error(job.error)
    elif job.status == "done":
        if st.session_state.get("done_seen") != job.id:
            st.session_state["done_seen"] = job.id
            st.rerun()
        run = H.load_run(job.out_dir)
        s = H.run_summary(run)
        st.success(f"Build complete · Opt {pct(s['opt_base'])} → {pct(s['opt_final'])} · Holdout {pct(s['hold_base'])} → {pct(s['hold_final'])} · Canary: {s['canary']}")
        d = st.columns(4)
        d[0].download_button("agent.json", json.dumps(run["agent"], indent=2), file_name="agent.json", mime="application/json", use_container_width=True)
        d[1].download_button("gap_diff.md", run["gap_diff"] or "", file_name="gap_diff.md", use_container_width=True)
        d[2].download_button("REPORT.md", run["report"] or "", file_name="REPORT.md", use_container_width=True)
        d[3].download_button("Full run (.zip)", H.zip_run(job.out_dir), file_name=f"live-{job.id}.zip", mime="application/zip", use_container_width=True)
        tabs = st.tabs(["Report", "Gap diff", "agent.json"])
        tabs[0].markdown(_normalize_report(run["report"] or ""))
        tabs[1].markdown(run["gap_diff"] or "")
        tabs[2].json(run["agent"], expanded=False)

    if st.button("Reset build"):
        st.session_state.pop("job", None)
        st.rerun()


def render_factory(cfg, budget):
    if cfg.mock:
        st.warning("Mock mode: live builds exercise the full zero-trust pipeline, but numeric scores reflect MockLLM plumbing.")

    left, right = st.columns([1, 1], gap="large")
    with left:
        st.markdown("#### 1. Brief & Corpus")
        ex = st.columns(2)
        for col, name in zip(ex, EXAMPLE_BRIEFS):
            col.button(f"Fill {name} example", use_container_width=True,
                       on_click=lambda n=name: st.session_state.update(brief=EXAMPLE_BRIEFS[n][0], docsrc=f"Bundled demo: {n}"))
        brief = st.text_area("Agent Brief", key="brief", height=115, placeholder="I need an assistant that answers … for …")
        src = st.radio("Corpus Source", ["Upload", "Bundled demo: HR", "Bundled demo: Spares"], horizontal=True, key="docsrc")
        uploads = st.file_uploader("Upload Documents (.pdf, .txt, .md, .csv · max 5 files, 5 MB each)",
                                   type=["pdf", "txt", "md", "csv"], accept_multiple_files=True) if src == "Upload" else []

        st.markdown("#### 2. Guardrails & Budget")
        g1, g2 = st.columns(2)
        strict = g1.toggle("--strict (abort on ungrounded)", value=False)
        approve = g2.toggle("--approve-requirements", value=False)
        iters = st.slider("Max optimisation iterations", 0, 3, 3)

        running = st.session_state.get("job") is not None and st.session_state["job"].status in ("running", "awaiting_approval")
        if st.button("Build agent", type="primary", disabled=running, use_container_width=True):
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

    with right:
        st.markdown("#### 3. Live Pipeline & Output")
        job = st.session_state.get("job")
        live = job is not None and job.status == "running"
        if hasattr(st, "fragment"):
            st.fragment(run_every=2 if live else None)(job_panel)()
        else:
            job_panel()
            if live:
                time.sleep(2)
                st.rerun()


# ------------------------------------------------------------------ main
def main():
    inject_css()
    cfg, budget = sidebar()
    render_header(cfg)
    t1, t2, t3 = st.tabs(["📂 Demo Explorer", "💬 Chat Runner", "🏭 Live Agent Factory"])
    with t1:
        render_explorer()
    with t2:
        render_chat(cfg)
    with t3:
        render_factory(cfg, budget)


main()
