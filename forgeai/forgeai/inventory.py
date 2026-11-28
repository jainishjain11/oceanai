"""Deterministic corpus capability inventory + Supported-vs-Unsupported Gap Diff (no LLM).
Runs BEFORE requirements are written so ungrounded requests are flagged immediately."""
from __future__ import annotations
import csv, io, re
from collections import Counter
from math import log
from .conflicts import DATE_PAT, parse_date, quantities, SKU
from .docs import Document
from .retrieval import Index
from .textutil import tokenize
from .tools import REGISTRY, evidence

SUPPORTED_AT, UNSUPPORTED_BELOW = 0.67, 0.34
BRIEF_STOP = set("""i need needs want wants assistant agent bot tool answer answers answering question questions help helps
find finds tell tells explain explains provide provides give support team users user would like ability able ensure also
general information details regarding related based our my us it its be can must should that who which for with about
include including""".split())
_SPLIT = re.compile(r"[,;:.]|\band\b|\bor\b|\bincluding\b|\bsuch as\b|\bas well as\b|\bplus\b|\balso\b|\bmust\b|\bshould\b|"
                    r"\bable to\b|\bthat\b|\bwho\b|\bwhich\b|\bfor\b|\bto\b", re.I)


def _surface(docs):
    m: dict = {}
    for d in docs:
        for w in re.findall(r"[A-Za-z]{3,}", d.text):
            t = tokenize(w)
            if t:
                m.setdefault(t[0], Counter())[w.lower()] += 1
    return {k: v.most_common(1)[0][0] for k, v in m.items()}


def build_inventory(docs: list[Document]) -> dict:
    surf = _surface(docs)
    tf = {d.name: Counter(t for t in tokenize(d.text) if t.isalpha() and len(t) > 2) for d in docs if d.kind != "csv"}
    df = Counter(t for c in tf.values() for t in c)
    N = max(1, len(tf))
    out = []
    for d in docs:
        rec = {"doc": d.name, "kind": d.kind, "words": len(d.text.split())}
        if d.kind == "csv":
            rows = list(csv.DictReader(io.StringIO(d.text)))
            cols = {}
            for c in (rows[0].keys() if rows else []):
                vals = [r[c] for r in rows if r[c] != ""]
                try:
                    nums = [float(v) for v in vals]
                    cols[c] = {"type": "numeric", "min": min(nums), "max": max(nums)}
                except ValueError:
                    distinct = sorted(set(vals))
                    cols[c] = {"type": "text", "distinct": len(distinct), "values": distinct[:8] if len(distinct) <= 8 else distinct[:3] + ["..."]}
            rec.update(rows=len(rows), columns=cols, sample_skus=[r.get("sku") for r in rows[:5] if r.get("sku")])
        else:
            scored = sorted(tf[d.name].items(), key=lambda kv: -kv[1] * log(1 + N / df[kv[0]]))[:12]
            rec["topics"] = [surf.get(t, t) for t, _ in scored]
            caps = re.findall(r"\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b|\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)+\b|\b[A-Z]{2,6}\b", d.text)
            rec["entities"] = [e for e, _ in Counter(caps).most_common(12)]
            rec["skus"] = sorted(set(SKU.findall(d.text)))[:10]
            rec["dates"] = [x for x in dict.fromkeys(parse_date(m) for m in re.findall(DATE_PAT, d.text)) if x][:8]
            rec["quantities"] = [q["raw"] for q in quantities(d.text)[:8]]
        out.append(rec)
    return {"documents": out}


def inventory_text(inv: dict, limit=900) -> str:
    L = []
    for d in inv["documents"]:
        if d["kind"] == "csv":
            L.append(f"- {d['doc']} (csv, {d['rows']} rows) columns: {', '.join(d['columns'])}")
        else:
            L.append(f"- {d['doc']}: topics {', '.join(d['topics'][:8])}; entities {', '.join(d['entities'][:5])}; dates {', '.join(d['dates'][:3])}")
    return "\n".join(L)[:limit * 3]


def classify_text(index: Index, text: str, has_csv: bool, surf_missing=True):
    """Return (status, coverage, missing_terms, evidence_doc, tool) for one request string."""
    clean = " ".join(w for w in re.findall(r"[A-Za-z0-9$%-]+", text) if w.lower() not in BRIEF_STOP) or text
    hits = index.search(clean, 3)
    cov = round(max((h.coverage for h in hits), default=0.0), 2)
    toks = list(dict.fromkeys(tokenize(clean)))
    missing = [t for t in toks if index.df.get(t, 0) == 0]
    status = "supported" if cov >= SUPPORTED_AT else "unsupported" if cov < UNSUPPORTED_BELOW else "partial"
    tool = None
    if status != "supported":
        for t in REGISTRY.values():
            if (has_csv or not t.needs_csv) and evidence(t, text):
                tool = t.name
                break
    if tool:
        status = "supported_by_tool"
    return status, cov, missing, (hits[0].chunk.doc if hits else None), tool


def brief_clauses(brief: str) -> list[str]:
    out = []
    for part in _SPLIT.split(brief):
        words = [w for w in re.findall(r"[A-Za-z0-9$%-]+", part) if w.lower() not in BRIEF_STOP]
        if words and any(tokenize(w) for w in words):
            out.append(" ".join(words))
    return list(dict.fromkeys(out))


def gap_diff(brief: str, index: Index, docs: list[Document]) -> list[dict]:
    has_csv = any(d.kind == "csv" for d in docs)
    rows = []
    for cl in brief_clauses(brief):
        status, cov, missing, ev, tool = classify_text(index, cl, has_csv)
        rows.append({"request": cl, "status": status, "coverage": cov, "missing_terms": missing,
                     "evidence_doc": ev, "tool": tool})
    return rows


def gap_diff_markdown(rows: list[dict], topic_rows: list[dict] | None = None) -> str:
    def tbl(rs):
        t = ["| request | status | coverage | missing terms | evidence |", "|---|---|---|---|---|"]
        t += [f"| {r.get('request') or r.get('topic')} | {r['status']}{' ('+r['tool']+')' if r.get('tool') else ''} | "
              f"{r['coverage']} | {', '.join(r.get('missing_terms', [])) or '-'} | {r.get('evidence_doc') or '-'} |" for r in rs]
        return "\n".join(t)
    sup = [r for r in rows if r["status"] in ("supported", "supported_by_tool", "partial")]
    uns = [r for r in rows if r["status"] == "unsupported"]
    md = ["# Supported vs. Unsupported Gap Diff", "## Brief clauses: SUPPORTED", tbl(sup) if sup else "- (none)",
          "## Brief clauses: UNSUPPORTED (flagged before requirements)", tbl(uns) if uns else "- none"]
    if topic_rows is not None:
        md += ["## Requirement topics (after requirements stage)", tbl(topic_rows)]
    return "\n\n".join(md) + "\n"
