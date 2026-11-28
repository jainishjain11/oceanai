"""Cross-document contradiction & staleness auditor (fully deterministic, no LLM).
Finds sentences/CSV rows from DIFFERENT files that talk about the same thing (shared entity/SKU or high term overlap)
but state different quantities in the same unit (days, %, USD ...). Differences between two *suppliers* are reported
as scoped differences, not contradictions. Also dates every document and flags stale / undated ones."""
from __future__ import annotations
import csv, datetime as dt, io, re
from collections import Counter
from .docs import Document
from .textutil import canon_num, sentences, stem, tokenize

UNIT_MAP = {"day": "day", "days": "day", "business day": "day", "business days": "day", "working day": "day",
            "working days": "day", "week": "week", "weeks": "week", "month": "month", "months": "month",
            "year": "year", "years": "year", "hour": "hour", "hours": "hour", "minute": "minute", "minutes": "minute",
            "%": "%", "percent": "%", "usd": "usd", "eur": "eur", "gbp": "gbp", "km": "km", "kg": "kg",
            "tonne": "tonne", "tonnes": "tonne", "unit": "unit", "units": "unit", "piece": "unit", "pieces": "unit"}
UNIT_TOKENS = {"day", "week", "month", "year", "hour", "minute", "usd", "eur", "gbp", "percent", "unit", "piece",
               "tonne", "km", "kg", "business", "working"}
CUR = {"$": "usd", "us$": "usd", "usd": "usd", "€": "eur", "eur": "eur", "£": "gbp", "gbp": "gbp"}
NUM = r"\d[\d,]*(?:\.\d+)?"
_Q_CUR = re.compile(rf"(?P<c>USD|US\$|\$|EUR|€|GBP|£)\s?(?P<n>{NUM})", re.I)
_Q_UNIT = re.compile(rf"(?P<n>{NUM})\s?(?P<u>%|percent|(?:business |working |consecutive |calendar |full )?days?|weeks?|months?|years?|hours?|"
                     rf"minutes?|usd|eur|gbp|km|kg|tonnes?|units?|pieces?)(?![A-Za-z])", re.I)
SKU = re.compile(r"\b[A-Z]{2,}-\d{2,}\b")
MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october "
                                         "november december".split())}
DATE_PAT = (r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4}|[A-Za-z]+\s+\d{4})")
_EFF = re.compile(r"(?:effective(?:\s+date)?|valid\s+from|last\s+(?:updated|revised)|revised|updated|issued|version\s+date)"
                  rf"[\s:*\-–—]*(?:on\s+)?(?P<d>{DATE_PAT})", re.I)
_ORG = re.compile(r"\b([A-Z][A-Za-z]+(?:\s[A-Z][A-Za-z]+)?\s(?:Ltd|Limited|Inc|LLC|GmbH|Corp|Supplies|Marine|Group|Services))\b")
CONFLICT_WORDS = re.compile(r"discrepan|conflict|differ|disagree|inconsisten|however|but |older|outdated|superseded|"
                            r"earlier|newer|more recent|latest|stale", re.I)


def parse_date(s: str) -> str | None:
    s = s.strip().rstrip(".")
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return s
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", s)
    if m and m[2].lower() in MONTHS:
        return f"{m[3]}-{MONTHS[m[2].lower()]:02d}-{int(m[1]):02d}"
    m = re.fullmatch(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", s)
    if m and m[1].lower() in MONTHS:
        return f"{m[3]}-{MONTHS[m[1].lower()]:02d}-{int(m[2]):02d}"
    m = re.fullmatch(r"([A-Za-z]+)\s+(\d{4})", s)
    if m and m[1].lower() in MONTHS:
        return f"{m[2]}-{MONTHS[m[1].lower()]:02d}-01"
    return None


def effective_date(text: str) -> str | None:
    for m in _EFF.finditer(text):
        d = parse_date(m.group("d"))
        if d:
            return d
    return None


def quantities(sentence: str) -> list[dict]:
    out, seen = [], set()
    for rx, kind in ((_Q_CUR, "cur"), (_Q_UNIT, "unit")):
        for m in rx.finditer(sentence):
            if m.start() in seen:
                continue
            seen.add(m.start())
            u = CUR[m["c"].lower()] if kind == "cur" else UNIT_MAP[m["u"].lower().split()[-1]]
            out.append({"value": float(m["n"].replace(",", "")), "unit": u, "raw": m.group(0).strip(), "pos": m.start()})
    return sorted(out, key=lambda q: q["pos"])


def owner(text: str) -> str | None:
    c = Counter(_ORG.findall(text))
    return c.most_common(1)[0][0] if c else None


def _terms(s: str) -> set:
    return {t for t in tokenize(s) if not t[0].isdigit() and t not in UNIT_TOKENS and len(t) > 2}


def _csv_facts(doc: Document) -> list[dict]:
    facts = []
    for row in csv.DictReader(io.StringIO(doc.text)):
        sku = next((v for k, v in row.items() if k.lower() in ("sku", "part", "part_no", "id") and v), None)
        text = " | ".join(f"{k}: {v}" for k, v in row.items())
        qs = []
        for col, val in row.items():
            try:
                x = float(val)
            except (TypeError, ValueError):
                continue
            unit = next((UNIT_MAP[t] for t in reversed(re.split(r"[_\s]+", col.lower())) if t in UNIT_MAP), None)  # unit_price_usd -> usd
            if unit:
                qs.append({"value": x, "unit": unit, "raw": f"{val} {unit}", "pos": 0})
        if sku and qs:
            facts.append({"doc": doc.name, "sentence": text, "terms": _terms(text), "skus": {sku}, "q": qs, "csv": True})
    return facts


def _facts(docs: list[Document]) -> list[dict]:
    facts = []
    for d in docs:
        if d.kind == "csv":
            facts += _csv_facts(d)
            continue
        for s in sentences(d.text):
            q = quantities(s)
            if q:
                facts.append({"doc": d.name, "sentence": s, "terms": _terms(s), "skus": set(SKU.findall(s)), "q": q, "csv": False})
    return facts


def _topic_words(sentence: str, shared: set) -> str:
    words = [w for w in re.findall(r"[A-Za-z]+", sentence) if tokenize(w) and tokenize(w)[0] in shared]
    return " ".join(dict.fromkeys(w.lower() for w in words))[:80]


def audit(docs: list[Document], today: dt.date | None = None, max_conflicts: int = 12) -> dict:
    today = today or dt.date.today()
    info, texts = {}, {d.name: d.text for d in docs}
    for d in docs:
        eff = None if d.kind == "csv" else effective_date(d.text)
        age = None
        if eff:
            y, m, _ = (int(x) for x in eff.split("-"))
            age = (today.year - y) * 12 + (today.month - m)
        info[d.name] = {"doc": d.name, "effective_date": eff, "owner": None if d.kind == "csv" else owner(d.text),
                        "age_months": age, "stale": bool(age is not None and age > 24),
                        "undated": eff is None and d.kind != "csv"}
    facts = _facts(docs)
    text_facts = [f for f in facts if not f["csv"]][:1500]
    csv_by_sku: dict = {}
    for f in facts:
        if f["csv"]:
            for k in f["skus"]:
                csv_by_sku.setdefault(k, []).append(f)
    cands, seen = [], set()

    def consider(a, b, shared, ov, via_sku):
        if a["doc"] == b["doc"]:
            return
        for unit in sorted({q["unit"] for q in a["q"]} & {q["unit"] for q in b["q"]}):
            qa = [q for q in a["q"] if q["unit"] == unit]
            qb = [q for q in b["q"] if q["unit"] == unit]
            va, vb = {q["value"] for q in qa}, {q["value"] for q in qb}
            if va & vb:
                continue
            key = (a["sentence"], b["sentence"], unit)
            if key in seen:
                continue
            seen.add(key)
            x = next(q for q in qa if q["value"] not in vb)
            y = next(q for q in qb if q["value"] not in va)
            ia, ib = info[a["doc"]], info[b["doc"]]
            rec = {"docs": [a["doc"], b["doc"]], "unit": unit, "topic": _topic_words(a["sentence"], shared) or " ".join(sorted(shared)),
                   "shared_terms": sorted(shared), "sentence_a": a["sentence"], "sentence_b": b["sentence"],
                   "raw_a": x["raw"], "raw_b": y["raw"], "value_a": x["value"], "value_b": y["value"],
                   "confidence": "high" if via_sku or (ov >= 0.6 and len(shared) >= 3) else "medium",
                   "effective_a": ia["effective_date"], "effective_b": ib["effective_date"]}
            ea, eb = ia["effective_date"], ib["effective_date"]
            rec["newer_doc"] = rec["newer_raw"] = None
            if ea and eb and ea != eb:
                rec["newer_doc"], rec["newer_raw"] = (a["doc"], x["raw"]) if ea > eb else (b["doc"], y["raw"])
            oa, ob = ia["owner"], ib["owner"]
            # different suppliers' terms are a scoped difference, not a contradiction (owner absent from the other doc)
            is_scoped = bool(oa and ob and oa != ob and oa not in texts[b["doc"]] and ob not in texts[a["doc"]])
            cands.append((rec, is_scoped, ov, a["sentence"], b["sentence"]))

    for i, a in enumerate(text_facts):
        for b in text_facts[i + 1:]:
            if a["doc"] == b["doc"] or not (a["terms"] and b["terms"]):
                continue
            via_sku = bool(a["skus"] & b["skus"])
            shared = a["terms"] & b["terms"]
            ov = len(shared) / min(len(a["terms"]), len(b["terms"]))
            if via_sku or (len(shared) >= 3 and ov >= 0.5):
                consider(a, b, shared, ov, via_sku)
    for a in text_facts:
        for sku in a["skus"]:
            for r in csv_by_sku.get(sku, []):
                consider(a, r, a["terms"] & r["terms"] or {sku.lower()}, 1.0, True)
    # mutual-best: a sentence only pairs with its single best-matching sentence per (other doc, unit) => fewer false pairs
    best: dict = {}
    for rec, _, ov, sa, sb in cands:
        for k in ((sa, rec["docs"][1], rec["unit"]), (sb, rec["docs"][0], rec["unit"])):
            best[k] = max(best.get(k, 0), ov)
    found, scoped = [], []
    for rec, is_scoped, ov, sa, sb in cands:
        if ov + 1e-9 >= best[(sa, rec["docs"][1], rec["unit"])] and ov + 1e-9 >= best[(sb, rec["docs"][0], rec["unit"])]:
            (scoped if is_scoped else found).append(rec)
    rank = lambda c: (c["confidence"] != "high", -len(c["shared_terms"]))
    found = sorted(found, key=rank)[:max_conflicts]
    for n, c in enumerate(found, 1):
        c["id"] = f"x{n:02d}"
    return {"documents": list(info.values()), "conflicts": found, "scoped_differences": scoped[:10],
            "stale_documents": [i["doc"] for i in info.values() if i["stale"]],
            "undated_documents": [i["doc"] for i in info.values() if i["undated"]]}


def conflicts_markdown(a: dict) -> str:
    L = ["## Cross-document conflicts & staleness"]
    if not a["conflicts"]:
        L.append("- No contradictions detected.")
    for c in a["conflicts"]:
        nw = f" Newer: **{c['newer_doc']}** ({c['newer_raw']})." if c["newer_doc"] else " No date to decide which is newer."
        L.append(f"- `{c['id']}` [{c['confidence']}] **{c['topic']}**: {c['docs'][0]} says *{c['raw_a']}* vs "
                 f"{c['docs'][1]} says *{c['raw_b']}*.{nw}")
    L += [f"- scoped difference (different suppliers, not a contradiction): {s['docs'][0]} {s['raw_a']} vs "
          f"{s['docs'][1]} {s['raw_b']} ({s['topic']})" for s in a["scoped_differences"][:4]]
    L += [f"- possibly stale (>24 months): {d}" for d in a["stale_documents"]]
    L += [f"- undated: {d}" for d in a["undated_documents"]]
    return "\n".join(L)
