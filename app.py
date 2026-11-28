"""ForgeAI — Zero-Trust Agent Factory: Day/Night Engineering & Eval Console.
Run:  streamlit run app.py        (the core `forgeai` package never imports Streamlit)"""
import html
import json
import os
import re
import sys
import time

import altair as alt
import pandas as pd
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

STRATUM_ORDER = ["single_doc", "multi_doc", "ambiguous", "conflict_trap", "near_miss", "off_topic", "must_refuse"]


# ------------------------------------------------------------------ theme & html helpers
def _theme_tokens(dark: bool) -> dict:
    if dark:
        return {
            "bg": "#0B1120",
            "card": "#111827",
            "card_alt": "#1E293B",
            "border": "#1F2937",
            "text": "#F1F5F9",
            "muted": "#94A3B8",
            "accent": "#38BDF8",
            "indigo": "#818CF8",
            "emerald": "#34D399",
            "amber": "#FBBF24",
            "coral": "#FB7185",
            "badge_bg": "#1E293B",
            "grid": "#1F2937",
            "alert_red_bg": "#2A1215",
            "alert_red_border": "#7F1D1D",
            "alert_red_text": "#FCA5A5",
            "alert_amber_bg": "#261B0A",
            "alert_amber_border": "#78350F",
            "alert_amber_text": "#FDE68A",
        }
    return {
        "bg": "#F4F7FB",
        "card": "#FFFFFF",
        "card_alt": "#F8FAFC",
        "border": "#DCE4F0",
        "text": "#0F172A",
        "muted": "#475569",
        "accent": "#0284C7",
        "indigo": "#4F46E5",
        "emerald": "#059669",
        "amber": "#D97706",
        "coral": "#DC2626",
        "badge_bg": "#F1F5F9",
        "grid": "#E2E8F0",
        "alert_red_bg": "#FEF2F2",
        "alert_red_border": "#FECACA",
        "alert_red_text": "#7F1D1D",
        "alert_amber_bg": "#FFFBEB",
        "alert_amber_border": "#FDE68A",
        "alert_amber_text": "#78350F",
    }


def md_html(markup: str):
    """Strip per-line indentation so Markdown never interprets HTML blocks as <pre><code>."""
    cleaned = "\n".join(line.lstrip() for line in markup.splitlines() if line.strip())
    st.markdown(cleaned, unsafe_allow_html=True)


def inject_css(dark: bool):
    t = _theme_tokens(dark)
    pill_styles = (
        ".fg-pill-emerald { background: #064E3B; color: #34D399; border-color: #065F46; }"
        ".fg-pill-amber { background: #451A03; color: #FBBF24; border-color: #78350F; }"
        ".fg-pill-red { background: #4C0519; color: #FB7185; border-color: #881337; }"
        ".fg-pill-blue { background: #0C4A6E; color: #38BDF8; border-color: #075985; }"
        ".fg-pill-slate { background: #1E293B; color: #CBD5E1; border-color: #334155; }"
        if dark else
        ".fg-pill-emerald { background: #ECFDF5; color: #047857; border-color: #A7F3D0; }"
        ".fg-pill-amber { background: #FFFBEB; color: #B45309; border-color: #FDE68A; }"
        ".fg-pill-red { background: #FEF2F2; color: #B91C1C; border-color: #FECACA; }"
        ".fg-pill-blue { background: #F0F9FF; color: #0369A1; border-color: #BAE6FD; }"
        ".fg-pill-slate { background: #F1F5F9; color: #475569; border-color: #CBD5E1; }"
    )
    css = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root {{
  --bg: {t['bg']};
  --card: {t['card']};
  --card-alt: {t['card_alt']};
  --border: {t['border']};
  --text: {t['text']};
  --muted: {t['muted']};
  --accent: {t['accent']};
  --badge-bg: {t['badge_bg']};
}}
html, body, [class*="css"] {{
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  color: var(--text);
}}
.stApp {{ background-color: var(--bg); color: var(--text); }}
#MainMenu, footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; height: 2.2rem; }}
.block-container {{ padding-top: 1.2rem !important; padding-bottom: 2.5rem !important; max-width: 1380px; }}
section[data-testid="stSidebar"] {{ background-color: var(--card); border-right: 1px solid var(--border); }}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span {{ color: var(--text); }}

/* Alerts (st.success / st.warning / st.info / st.error) */
div[data-testid="stAlert"],
div[data-testid="stAlert"] > div {{
  background-color: var(--card-alt) !important;
  border: 1px solid var(--border) !important;
  color: var(--text) !important;
  border-radius: 8px !important;
}}
div[data-testid="stAlert"] p,
div[data-testid="stAlert"] span,
div[data-testid="stAlert"] div {{ color: var(--text) !important; }}

/* Selectboxes, Inputs & Popovers */
div[data-baseweb="select"] > div,
div[data-baseweb="input"] > div,
div[data-baseweb="base-input"] > div,
textarea,
input {{
  background-color: var(--card) !important;
  color: var(--text) !important;
  border-color: var(--border) !important;
}}
div[data-baseweb="select"] span,
div[data-baseweb="select"] input,
div[data-baseweb="select"] svg {{
  color: var(--text) !important;
  fill: var(--text) !important;
}}
div[data-baseweb="popover"],
ul[role="listbox"],
li[role="option"] {{
  background-color: var(--card) !important;
  color: var(--text) !important;
}}
li[role="option"]:hover {{
  background-color: var(--card-alt) !important;
}}

/* Chat Input & Bottom Bar */
div[data-testid="stBottom"],
div[data-testid="stBottom"] > div {{
  background-color: var(--bg) !important;
}}
div[data-testid="stChatInput"],
div[data-testid="stChatInput"] > div {{
  background-color: var(--card) !important;
  border: 1px solid var(--border) !important;
  border-radius: 10px !important;
}}
div[data-testid="stChatInput"] textarea {{
  background-color: var(--card) !important;
  color: var(--text) !important;
}}
div[data-testid="stChatInput"] textarea::placeholder {{
  color: var(--muted) !important;
  opacity: 1 !important;
}}
div[data-testid="stChatInput"] button {{
  background-color: var(--accent) !important;
  color: #FFFFFF !important;
}}

/* Buttons */
.stButton > button,
.stDownloadButton > button,
button[data-testid="stBaseButton-secondary"] {{
  border-radius: 8px !important;
  border: 1px solid var(--border) !important;
  background-color: var(--card) !important;
  color: var(--text) !important;
  font-weight: 500 !important;
  font-size: 0.84rem !important;
}}
.stButton > button p,
.stDownloadButton > button p,
button[data-testid="stBaseButton-secondary"] p {{
  color: var(--text) !important;
}}
.stButton > button:hover,
.stDownloadButton > button:hover,
button[data-testid="stBaseButton-secondary"]:hover {{
  background-color: var(--card-alt) !important;
  border-color: var(--accent) !important;
}}
.stButton > button[kind="primary"],
button[data-testid="stBaseButton-primary"] {{
  background-color: var(--accent) !important;
  border-color: var(--accent) !important;
  color: #FFFFFF !important;
}}
.stButton > button[kind="primary"] p,
button[data-testid="stBaseButton-primary"] p {{
  color: #FFFFFF !important;
}}

/* Expanders & Metrics */
div[data-testid="stExpander"],
div[data-testid="stExpander"] details,
div[data-testid="stExpander"] summary {{
  background-color: var(--card) !important;
  border-color: var(--border) !important;
  color: var(--text) !important;
  border-radius: 10px;
}}
div[data-testid="stMetric"] {{
  background-color: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 14px;
}}
div[data-testid="stMetric"] * {{
  color: var(--text) !important;
}}
h1, h2, h3, h4, h5, h6, p, label, .stMarkdown {{ color: var(--text); }}
.stCaption, [data-testid="stCaptionContainer"] * {{ color: var(--muted) !important; }}
.fg-header {{
  display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
  background: var(--card); border: 1px solid var(--border); border-radius: 10px;
  padding: 14px 20px; margin-bottom: 14px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}}
.fg-title {{ font-size: 1.28rem; font-weight: 700; color: var(--text); letter-spacing: -0.02em; margin: 0; line-height: 1.2; }}
.fg-sub {{ font-size: 0.84rem; color: var(--muted); margin: 3px 0 0 0; }}
.fg-pill {{
  display: inline-flex; align-items: center; gap: 5px; padding: 3px 10px; border-radius: 9999px;
  font-size: 0.74rem; font-weight: 600; line-height: 1.4; border: 1px solid transparent; white-space: nowrap;
}}
{pill_styles}
.fg-kpi-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 10px 0 14px 0; }}
@media (max-width: 980px) {{ .fg-kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.fg-kpi-card {{
  background: var(--card); border: 1px solid var(--border); border-radius: 10px;
  padding: 14px 16px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}}
.fg-kpi-label {{ font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin-bottom: 6px; }}
.fg-kpi-val {{ font-size: 1.32rem; font-weight: 700; color: var(--text); letter-spacing: -0.02em; line-height: 1.25; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }}
.fg-kpi-sub {{ font-size: 0.78rem; color: var(--muted); margin-top: 6px; line-height: 1.35; }}
.fg-card {{
  background: var(--card); border: 1px solid var(--border); border-radius: 10px;
  padding: 16px 18px; margin-bottom: 12px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}}
.fg-card-title {{ font-size: 0.92rem; font-weight: 600; color: var(--text); margin: 0 0 10px 0; display: flex; align-items: center; justify-content: space-between; gap: 8px; }}
.fg-alert-red {{
  background: {t['alert_red_bg']}; border: 1px solid {t['alert_red_border']}; border-left: 4px solid {t['coral']};
  border-radius: 8px; padding: 12px 14px; margin-bottom: 10px; color: {t['alert_red_text']};
}}
.fg-alert-amber {{
  background: {t['alert_amber_bg']}; border: 1px solid {t['alert_amber_border']}; border-left: 4px solid {t['amber']};
  border-radius: 8px; padding: 12px 14px; margin-bottom: 10px; color: {t['alert_amber_text']};
}}
.stTabs [data-baseweb="tab-list"] {{ gap: 6px; border-bottom: 1px solid var(--border); padding-bottom: 2px; }}
.stTabs [data-baseweb="tab"] {{ background: transparent; border-radius: 6px 6px 0 0; padding: 8px 14px; font-size: 0.86rem; font-weight: 500; color: var(--muted); }}
.stTabs [aria-selected="true"] {{ color: var(--accent) !important; font-weight: 600; }}
code, pre {{ font-family: 'JetBrains Mono', monospace; }}
.fg-mono-box {{
  background: var(--card-alt); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px;
  font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; line-height: 1.5; color: var(--text);
  white-space: pre-wrap; max-height: 360px; overflow-y: auto;
}}
</style>
"""
    st.markdown(css, unsafe_allow_html=True)


def esc(val) -> str:
    return html.escape("" if val is None else str(val))


def pill(text: str, tone: str = "slate") -> str:
    return f'<span class="fg-pill fg-pill-{tone}">{esc(text)}</span>'


def pct(x) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def table(rows, column_config=None):
    """st.dataframe across Streamlit versions with optional column_config."""
    try:
        st.dataframe(rows, width="stretch", hide_index=True, column_config=column_config)
    except TypeError:
        st.dataframe(rows, use_container_width=True, column_config=column_config)


def style_chart(chart: alt.Chart, dark: bool) -> alt.Chart:
    t = _theme_tokens(dark)
    return (
        chart.configure(background="transparent")
        .configure_view(strokeWidth=0)
        .configure_axis(labelColor=t["muted"], titleColor=t["muted"], gridColor=t["grid"], domainColor=t["border"])
        .configure_legend(labelColor=t["text"], titleColor=t["muted"])
        .configure_title(color=t["text"], fontSize=13, anchor="start")
    )


def render_chart(chart: alt.Chart, dark: bool):
    styled = style_chart(chart, dark)
    try:
        st.altair_chart(styled, use_container_width=True)
    except TypeError:
        st.altair_chart(styled)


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
                try:
                    cov = float(parts[2])
                except ValueError:
                    cov = 0.0
                out[section].append({
                    "request": parts[0],
                    "status": parts[1].upper(),
                    "coverage": cov,
                    "missing_terms": parts[3],
                    "evidence": parts[4],
                })
    return out


def _extract_failure_counts(run: dict) -> dict[str, int]:
    """Extract failure category counts from REPORT.md or final_results."""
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
    theme = st.sidebar.radio("Theme", ["🌙 Night", "☀️ Day"], horizontal=True, index=0, key="theme_mode")
    night = theme == "🌙 Night"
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
    (st.sidebar.warning if cfg.mock else st.sidebar.success)(cfg.banner())
    return cfg, int(budget) or None, night


def render_header(cfg, dark: bool):
    if cfg.mock:
        status_pill = pill("Demo Mode · MockLLM", "amber")
    else:
        host = cfg.base_url.split("//")[-1].split("/")[0]
        judge = f" · Judge: {cfg.judge_model}" if cfg.judge_model else ""
        status_pill = pill(f"Live LLM: {cfg.model} ({host}{judge})", "emerald")
    mode_pill = pill("🌙 Night" if dark else "☀️ Day", "blue" if dark else "slate")
    md_html(f"""
    <div class="fg-header">
      <div>
        <div class="fg-title">🛡️ ForgeAI — Zero-Trust Agent Factory</div>
        <div class="fg-sub">Brief + documents in; tested agent + honest evidence out. Every claim, tool call, and refusal is verified by code.</div>
      </div>
      <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">{mode_pill} {status_pill}</div>
    </div>
    """)


def render_kpi_strip(run: dict, s: dict):
    opt_delta = None if (s["opt_base"] is None or s["opt_final"] is None) else (s["opt_final"] - s["opt_base"])
    opt_val = f"{pct(s['opt_base'])} → {pct(s['opt_final'])}" if s["opt_base"] is not None else "n/a"
    opt_badge = ""
    if opt_delta is not None:
        tone = "emerald" if opt_delta > 0 else ("red" if opt_delta < 0 else "slate")
        opt_badge = pill(f"{opt_delta:+.0%}", tone)

    hold_val = f"{pct(s['hold_base'])} → {pct(s['hold_final'])}" if s["hold_final"] is not None else "n/a"
    if s["overfit"] is True:
        hold_badge = pill("OVERFIT_SUSPECTED", "amber")
    elif s["overfit"] is False:
        hold_badge = pill("GENERALIZED", "emerald")
    else:
        hold_badge = pill("N/A", "slate")
    hold_delta = None if (s["hold_base"] is None or s["hold_final"] is None) else (s["hold_final"] - s["hold_base"])
    hold_sub = f"Delta {hold_delta:+.0%} on {s['n_holdout'] or 0} unseen holdout cases" if hold_delta is not None else "Unseen 20% evaluation split"

    canary = s["canary"]
    canary_tone = "emerald" if canary == "ok" else ("red" if canary == "JUDGE_DRIFT" else "slate")
    canary_label = "CANARY OK" if canary == "ok" else canary
    selftest = "Self-test passed" if s["selftest_ok"] else ("Self-test FAILED" if s["selftest_ok"] is False else "Self-test n/a")

    tools_str = ", ".join(s["tools"]) if s["tools"] else "none"
    gap = _parse_gap_diff(run.get("gap_diff"))
    n_quarantined = len(gap["unsupported"])
    n_docs = len((run.get("inventory") or {}).get("documents", []))
    quar_tone = "red" if n_quarantined > 0 else "emerald"
    quar_badge = pill(f"{n_quarantined} quarantined gap{'s' if n_quarantined != 1 else ''}", quar_tone)

    md_html(f"""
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
    """)


# ------------------------------------------------------------------ tab 1: explorer
def _render_overview_tab(run: dict, s: dict, dark: bool):
    t = _theme_tokens(dark)
    its = run.get("iterations") or []

    # Row 1: Chart 1 (Iteration Trajectory) & Chart 2 (Optimization vs Blind Holdout)
    c_left, c_right = st.columns([3, 2], gap="medium")
    with c_left:
        st.markdown("##### Iteration Score & Pass Rate Trajectory")
        if not its:
            st.info("No iteration telemetry available.")
        else:
            rows = []
            for it in its:
                lbl = f"iter {it['iteration']}" + (" (reverted)" if it.get("reverted") else "")
                rows.append({
                    "Iteration": lbl,
                    "order": it["iteration"],
                    "Pass Rate (%)": round(it["agg"]["pass_rate"] * 100, 1),
                    "Mean Judge Score (%)": round(it["agg"]["mean_score"] * 100, 1),
                    "Status": "Reverted" if it.get("reverted") else ("Baseline" if it["iteration"] == 0 else "Accepted"),
                })
            df_it = pd.DataFrame(rows)
            df_melt = df_it.melt(id_vars=["Iteration", "order", "Status"], value_vars=["Pass Rate (%)", "Mean Judge Score (%)"],
                                 var_name="Metric", value_name="Score")
            bars = alt.Chart(df_melt).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=alt.X("Iteration:N", sort=alt.SortField("order"), title=None, axis=alt.Axis(labelAngle=0)),
                xOffset="Metric:N",
                y=alt.Y("Score:Q", scale=alt.Scale(domain=[0, 100]), title="Score (%)"),
                color=alt.Color("Metric:N", scale=alt.Scale(domain=["Pass Rate (%)", "Mean Judge Score (%)"],
                                                            range=[t["accent"], t["indigo"]]),
                                legend=alt.Legend(orient="top", title=None)),
                tooltip=["Iteration", "Metric", "Score", "Status"],
            )
            reverted_pts = alt.Chart(df_it[df_it["Status"] == "Reverted"]).mark_point(
                shape="diamond", size=140, filled=True, color=t["coral"]
            ).encode(
                x=alt.X("Iteration:N", sort=alt.SortField("order")),
                y=alt.Y("Pass Rate (%):Q"),
                tooltip=["Iteration", "Pass Rate (%)", "Status"],
            )
            render_chart((bars + reverted_pts).properties(height=270), dark)

    with c_right:
        st.markdown("##### Optimization (80%) vs. Blind Holdout (20%)")
        comp_rows = [
            {"Split": "Optimization (80%)", "Stage": "Baseline (v0)", "Pass Rate (%)": round((s["opt_base"] or 0) * 100, 1)},
            {"Split": "Optimization (80%)", "Stage": "Final", "Pass Rate (%)": round((s["opt_final"] or 0) * 100, 1)},
            {"Split": "Blind Holdout (20%)", "Stage": "Baseline (v0)", "Pass Rate (%)": round((s["hold_base"] or 0) * 100, 1)},
            {"Split": "Blind Holdout (20%)", "Stage": "Final", "Pass Rate (%)": round((s["hold_final"] or 0) * 100, 1)},
        ]
        df_comp = pd.DataFrame(comp_rows)
        comp_chart = alt.Chart(df_comp).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("Split:N", title=None, axis=alt.Axis(labelAngle=0)),
            xOffset="Stage:N",
            y=alt.Y("Pass Rate (%):Q", scale=alt.Scale(domain=[0, 100]), title="Pass Rate (%)"),
            color=alt.Color("Stage:N", scale=alt.Scale(domain=["Baseline (v0)", "Final"],
                                                       range=[t["muted"], t["amber"] if s["overfit"] else t["emerald"]]),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["Split", "Stage", "Pass Rate (%)"],
        ).properties(height=270)
        render_chart(comp_chart, dark)

    # Row 2: Chart 3 (Performance by Eval Stratum + Failure Modes)
    cases = (run.get("eval_set") or {}).get("cases", [])
    res_map = {r["judged"]["id"]: r["judged"] for r in (run.get("final_results") or []) if "judged" in r}
    s_left, s_right = st.columns([3, 2], gap="medium")

    with s_left:
        st.markdown("##### Performance by Eval Stratum")
        strat_rows = []
        for st_name in STRATUM_ORDER + sorted({c["stratum"] for c in cases if c["stratum"] not in STRATUM_ORDER}):
            sub = [c for c in cases if c["stratum"] == st_name and c["id"] in res_map]
            if not sub:
                continue
            passed = sum(1 for c in sub if res_map[c["id"]].get("passed"))
            total = len(sub)
            strat_rows.append({
                "Stratum": st_name,
                "Passed": passed,
                "Total": total,
                "Pass Rate (%)": round(passed / total * 100, 1),
            })
        if strat_rows:
            df_st = pd.DataFrame(strat_rows)
            st_chart = alt.Chart(df_st).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                y=alt.Y("Stratum:N", sort="-x", title=None),
                x=alt.X("Pass Rate (%):Q", scale=alt.Scale(domain=[0, 100]), title="Pass Rate (%)"),
                color=alt.condition(alt.datum["Pass Rate (%)"] >= 50, alt.value(t["emerald"]), alt.value(t["coral"])),
                tooltip=["Stratum", "Passed", "Total", "Pass Rate (%)"],
            ).properties(height=230)
            render_chart(st_chart, dark)
            table(df_st, column_config={
                "Pass Rate (%)": st.column_config.ProgressColumn("Pass Rate (%)", min_value=0, max_value=100, format="%.0f%%"),
            })
        else:
            st.info("No per-stratum results found.")

    with s_right:
        st.markdown("##### Failure Mode Distribution")
        f_counts = _extract_failure_counts(run)
        f_rows = [{"Failure Mode": k, "Count": f_counts.get(k, 0)}
                  for k in ("prompt_defect", "wrong_refusal", "retrieval_miss", "hallucination")]
        df_fail = pd.DataFrame(f_rows)
        if df_fail["Count"].sum() > 0:
            donut = alt.Chart(df_fail[df_fail["Count"] > 0]).mark_arc(innerRadius=52, outerRadius=92).encode(
                theta=alt.Theta("Count:Q"),
                color=alt.Color("Failure Mode:N", scale=alt.Scale(
                    domain=["prompt_defect", "wrong_refusal", "retrieval_miss", "hallucination"],
                    range=[t["accent"], t["amber"], t["indigo"], t["coral"]],
                ), legend=alt.Legend(orient="bottom", title=None)),
                tooltip=["Failure Mode", "Count"],
            ).properties(height=230)
            render_chart(donut, dark)
        else:
            st.success("Zero failures recorded in final evaluation.")
        table(df_fail)

    if its:
        with st.expander("Detailed iteration changelog", expanded=False):
            table([{
                "iter": i["iteration"],
                "pass_rate": round(i["agg"]["pass_rate"] * 100, 1),
                "mean_score": i["agg"]["mean_score"],
                "changes": "; ".join(f"{c['param']}: {c['old']} -> {c['new']}" for c in i.get("changes", [])) or "-",
                "reverted": bool(i.get("reverted", False)),
                "canary_drift": bool(i.get("judge_drift", False)),
                "stop": i.get("stop") or "-",
            } for i in its], column_config={
                "pass_rate": st.column_config.ProgressColumn("Pass Rate (%)", min_value=0, max_value=100, format="%.1f%%"),
            })


def _render_groundability_tab(run: dict):
    gap = _parse_gap_diff(run.get("gap_diff"))

    st.markdown("#### Brief Groundability & Quarantined Clauses")
    if gap["unsupported"]:
        for u in gap["unsupported"]:
            md_html(f"""
            <div class="fg-alert-red">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                <strong>{esc(u['request'])}</strong>
                {pill("UNSUPPORTED — QUARANTINED", "red")}
              </div>
              <div style="font-size:0.82rem; margin-top:4px;">
                Coverage: <code>{u['coverage']:.0%}</code> · Missing terms: <code>{esc(u['missing_terms'])}</code> · Agent instructed to refuse rather than hallucinate.
              </div>
            </div>
            """)
    else:
        st.success("All brief clauses are supported by the indexed corpus (0 quarantined clauses).")

    cov_cfg = {
        "coverage": st.column_config.ProgressColumn("Coverage", min_value=0.0, max_value=1.0, format="%.0%"),
        "status": st.column_config.TextColumn("Status"),
    }
    if gap["supported"] or gap["requirement_topics"]:
        c1, c2 = st.columns(2)
        with c1:
            st.caption("Supported brief clauses")
            table(gap["supported"] or [{"request": "none", "status": "-", "coverage": 0.0}], column_config=cov_cfg)
        with c2:
            st.caption("Verified requirement topics")
            table(gap["requirement_topics"] or [{"request": "none", "status": "-", "coverage": 0.0}], column_config=cov_cfg)

    st.markdown("#### Cross-Document Contradictions & Staleness")
    conf = run.get("conflicts") or {}
    if conf.get("stale_documents"):
        md_html(f"""
        <div class="fg-alert-amber">
          <strong>Possibly Stale Documents (&gt;24 months):</strong> {esc(', '.join(conf['stale_documents']))}
        </div>
        """)
    c_list = conf.get("conflicts", [])
    if c_list:
        table([{
            "id": c_.get("id"),
            "confidence": (c_.get("confidence") or "").upper(),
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
        md_html(f"""
        <div class="fg-card">
          <div class="fg-card-title">
            <span>Agent Specification · {esc(ag.get('name'))}</span>
            {pill(f"v{ag.get('version', 1)}", "slate")}
          </div>
          <div style="font-size:0.84rem; line-height:1.7;">
            <div><strong>Model:</strong> <code>{esc(model.get('name'))}</code> (temp <code>{esc(model.get('temperature'))}</code>)</div>
            <div><strong>Retrieval:</strong> <code>{esc(ret.get('method'))}</code> · top_k=<code>{esc(ret.get('top_k'))}</code> · min_coverage=<code>{esc(ret.get('min_coverage'))}</code> · chunk=<code>{esc(ret.get('chunk_words'))}w</code></div>
            <div><strong>Citation Gate:</strong> <code>{esc(ag.get('enforce_citation'))}</code> · <strong>Output Contract:</strong> <code>{esc((ag.get('output_contract') or {}).get('format', 'json'))}</code></div>
            <div style="margin-top:6px;"><strong>Attached Tools:</strong> {tool_pills}</div>
          </div>
        </div>
        """)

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

        md_html('<div class="fg-card"><div class="fg-card-title"><span>System Prompt &amp; Learned Rules</span></div></div>')
        st.caption("Base System Prompt")
        md_html(f'<div class="fg-mono-box">{esc(base_prompt)}</div>')
        if guidance:
            st.caption("Domain Guidance")
            md_html(f'<div class="fg-mono-box" style="max-height:160px;">{esc(guidance)}</div>')
        if learned:
            st.caption(f"Learned Rules ({len(learned)})")
            for idx, rule in enumerate(learned, 1):
                st.markdown(f"- **Rule {idx}:** {rule}")


def _render_eval_inspector_tab(run: dict):
    cases = (run.get("eval_set") or {}).get("cases", [])
    res_map = {r["judged"]["id"]: r for r in (run.get("final_results") or []) if "judged" in r}
    if not cases:
        st.info("eval_set.json not found.")
        return

    meta = run["eval_set"].get("meta", {})
    mc1, mc2 = st.columns([3, 1])
    mc1.caption(f"{meta.get('n_cases')} cases · split {meta.get('split')} · prompt hash `{meta.get('prompt_hash')}`")
    with mc2:
        st.metric("Eval cases", meta.get("n_cases") or "n/a")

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
        "score": j.get("score") if j.get("score") is not None else 0.0,
        "refused": j.get("refused"),
        "question": c["question"],
        "expected_facts": ", ".join(c.get("key_facts", [])),
    } for c, _, j in joined], column_config={
        "score": st.column_config.ProgressColumn("Judge Score", min_value=0.0, max_value=1.0, format="%.2f"),
    })

    if not joined:
        st.info("No cases match the current filters.")
        return

    pick_id = st.selectbox("Inspect single case", [c["id"] for c, _, _ in joined], key="ev_pick")
    c, r, j = next(item for item in joined if item[0]["id"] == pick_id)

    st.divider()
    p_pill = pill("PASSED", "emerald") if j.get("passed") else (pill("FAILED", "red") if j.get("passed") is False else pill("NO RESULT", "slate"))
    md_html(f"**Case `{esc(c['id'])}`** · {pill(c['stratum'], 'blue')} · {pill(c['split'], 'slate')} · {p_pill}")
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


def render_explorer(dark: bool):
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

    t = st.tabs(["Scorecard & holdout", "Gap diff & conflicts", "Requirements & agent", "Eval set", "Report"])
    with t[0]:
        _render_overview_tab(run, s, dark)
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
    trace_on = c2.toggle("Show retrieval & tool trace", value=False)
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
        md_html(f"""
        <div class="fg-card">
          <div class="fg-card-title"><span>Pipeline Status &amp; Artifacts</span>{pill("IDLE", "slate")}</div>
          <div class="fg-kpi-sub">Configure a brief and corpus on the left, then click <strong>Build agent</strong> to run intake, groundability audit, tool attachment, eval generation, and self-optimization.</div>
        </div>
        """)
        return

    tone = {"running": "blue", "awaiting_approval": "amber", "done": "emerald", "error": "red"}.get(job.status, "slate")
    md_html(f'<div class="fg-card"><div class="fg-card-title"><span>Build {esc(job.id)}</span>{pill(job.status.upper(), tone)}</div></div>')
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
        st.success(f"Built. Opt {pct(s['opt_base'])} → {pct(s['opt_final'])} · Holdout {pct(s['hold_base'])} → {pct(s['hold_final'])} · Canary: {s['canary']}")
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
    cfg, budget, dark = sidebar()
    inject_css(dark)
    render_header(cfg, dark)
    t1, t2, t3 = st.tabs(["📂 Demo Explorer", "💬 Chat Runner", "🏭 Live Agent Factory"])
    with t1:
        render_explorer(dark)
    with t2:
        render_chat(cfg)
    with t3:
        render_factory(cfg, budget)


main()
