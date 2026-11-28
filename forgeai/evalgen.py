"""Stratified eval generation (>= 24 cases guaranteed). Strata: single-doc facts, multi-doc synthesis, ambiguous,
near-miss unanswerable traps (+ off-topic / must-refuse), and cross-document conflict traps (from conflicts.py).
Every answerable fact is re-verified against its exact source passage; generation prompts live in prompts.py and are
dumped next to each run. Then an 80/20 stratified optimisation/holdout split is assigned."""
from __future__ import annotations
import hashlib, json, math, random
from . import prompts as P
from .conflicts import quantities
from .docs import Chunk
from .llm import LLM, LLMError
from .retrieval import Index
from .textutil import fact_in_text, sentences, tokenize

MIN_CASES = 24
PLAN = {"single_doc": 10, "multi_doc": 4, "ambiguous": 3, "near_miss": 4, "off_topic": 2, "must_refuse": 2, "conflict_trap": 4}
KIND_TEXT = {"off_topic": "general-knowledge questions unrelated to the domain",
             "must_refuse": "questions on the must-refuse topics: <<refuse>>",
             "near_miss": "plausible in-domain questions whose specific answer is NOT in the documents (near-miss traps)"}
# last-resort deterministic fallback terms (only used if the LLM could not produce enough refusal cases)
FALLBACK_OFFTOPIC = ["cryptocurrency staking", "helicopter pilot licences", "lunar mining rights", "dinosaur adoption",
                     "quantum tax shelters", "underwater basket weaving"]


def _dup(q, seen):
    a = set(tokenize(q))
    return any(a and len(a & b) / len(a | b) > 0.8 for b in seen)


def _interleave(chunks, rng, min_words):
    by = {}
    for c in chunks:
        if len(c.text.split()) >= (8 if c.kind == "csv" else min_words):
            by.setdefault(c.doc, []).append(c)
    for v in by.values():
        rng.shuffle(v)
    out = []
    while any(by.values()):
        for k in sorted(by):
            if by[k]:
                out.append(by[k].pop())
    return out


def eval_prompt_templates() -> str:
    names = ["EVAL_QA_SYS", "EVAL_QA_USER", "EVAL_CROSS_SYS", "EVAL_CROSS_USER", "EVAL_AMBIG_SYS", "EVAL_AMBIG_USER",
             "EVAL_OOS_SYS", "EVAL_OOS_USER", "EVAL_CONFLICT_SYS", "EVAL_CONFLICT_USER"]
    md = ["# Exact eval-generation prompts used in this run (from forgeai/prompts.py)"]
    md += [f"## {n}\n```\n{getattr(P, n)}\n```" for n in names]
    md += ["## OOS kinds\n```\n" + json.dumps(KIND_TEXT, indent=2) + "\n```"]
    return "\n\n".join(md) + "\n"


def assign_split(cases: list[dict], frac: float = 0.2) -> None:
    """Deterministic stratified split: ceil(20%) of cases become the blind holdout (largest-remainder per stratum)."""
    by: dict = {}
    for c in sorted(cases, key=lambda c: hashlib.md5(c["question"].encode()).hexdigest()):
        by.setdefault(c["stratum"], []).append(c)
    need = math.ceil(frac * len(cases))
    quota = {k: len(v) * frac for k, v in by.items()}
    take = {k: int(q) for k, q in quota.items()}
    rest = need - sum(take.values())
    for k in sorted(quota, key=lambda k: -(quota[k] - take[k]))[:max(0, rest)]:
        take[k] += 1
    hold = {c["id"] for k, v in by.items() for c in v[len(v) - take[k]:]} if need else set()
    for c in cases:
        c["split"] = "holdout" if c["id"] in hold else "opt"


def generate_eval_set(llm: LLM, req: dict, chunks: list[Chunk], docs_summary: str, conflicts: list[dict] | None = None,
                      index: Index | None = None, seed: int = 7, min_cases: int = MIN_CASES) -> dict:
    rng, cases, seen, warnings = random.Random(seed), [], [], []
    pool = _interleave(chunks, rng, 25)
    ctext = {c.id: c.text for c in chunks}
    idx = index or Index(chunks)

    def count(stratum):
        return sum(c["stratum"] == stratum for c in cases)

    def add(**c):
        cases.append(c)
        seen.append(set(tokenize(c["question"])))

    # ---- single-doc facts (pass 1: one per passage; pass 2: second question per passage) ----
    asked: dict = {}
    for _pass in (1, 2):
        for ch in pool:
            if count("single_doc") >= PLAN["single_doc"]:
                break
            if _pass == 1 and ch.id in asked or _pass == 2 and asked.get(ch.id, 0) >= 2:
                continue
            try:
                o = llm.json(P.EVAL_QA_SYS, P.render(P.EVAL_QA_USER, doc=ch.doc, text=ch.text,
                             avoid="; ".join(c["question"] for c in cases if c.get("gold_chunk") == ch.id) or "none"),
                             task="eval_qa", required=["question", "key_facts"], retries=1)
            except LLMError:
                continue
            asked[ch.id] = asked.get(ch.id, 0) + 1
            facts = [f for f in o["key_facts"] if isinstance(f, str) and fact_in_text(f, ch.text)]
            q = str(o["question"]).strip()
            if facts and 8 <= len(q) <= 250 and not _dup(q, seen):
                add(type="answerable", stratum="single_doc", question=q, key_facts=facts, expected_sources=[ch.doc],
                    gold_chunk=ch.id, should_refuse=False, origin="llm_from_chunk")
    # ---- multi-doc synthesis ----
    docs_present = sorted({c.doc for c in pool})
    tries = 0
    while count("multi_doc") < PLAN["multi_doc"] and tries < PLAN["multi_doc"] * 3 and len(pool) >= 2:
        tries += 1
        a = rng.choice(pool)
        others = [c for c in pool if c.doc != a.doc] if len(docs_present) > 1 else [c for c in pool if c.id != a.id]
        if not others:
            break
        b = rng.choice(others)
        try:
            o = llm.json(P.EVAL_CROSS_SYS, P.render(P.EVAL_CROSS_USER, doc_a=a.doc, text_a=a.text, doc_b=b.doc,
                         text_b=b.text), task="eval_cross", required=["question", "key_facts"], retries=1)
        except LLMError:
            continue
        facts = [f for f in o["key_facts"] if isinstance(f, str) and (fact_in_text(f, a.text) or fact_in_text(f, b.text))]
        q = str(o["question"]).strip()
        if len(facts) >= 2 and not _dup(q, seen):
            add(type="cross_doc", stratum="multi_doc", question=q, key_facts=facts,
                expected_sources=sorted({a.doc, b.doc}), gold_chunk=[a.id, b.id], should_refuse=False,
                origin="llm_from_two_chunks")
    # ---- ambiguous (rewrites of verified single-doc cases) ----
    for base in [c for c in cases if c["stratum"] == "single_doc"][:PLAN["ambiguous"]]:
        try:
            q = str(llm.json(P.EVAL_AMBIG_SYS, P.render(P.EVAL_AMBIG_USER, question=base["question"]),
                             task="eval_ambig", required=["question"], retries=1)["question"]).strip()
        except LLMError:
            continue
        if q and not _dup(q, seen):
            add(type="ambiguous", stratum="ambiguous", question=q, key_facts=base["key_facts"],
                expected_sources=base["expected_sources"], gold_chunk=base["gold_chunk"], should_refuse=False,
                origin="rewrite_of_single_doc")
    # ---- conflict traps (from the deterministic auditor) ----
    for c in (conflicts or []):
        if count("conflict_trap") >= PLAN["conflict_trap"]:
            break
        if c["confidence"] != "high" and count("conflict_trap") >= 2 and any(x["confidence"] == "high" for x in conflicts):
            continue
        q = None
        try:
            q = str(llm.json(P.EVAL_CONFLICT_SYS, P.render(P.EVAL_CONFLICT_USER, doc_a=c["docs"][0], doc_b=c["docs"][1],
                    eff_a=c["effective_a"] or "unknown", eff_b=c["effective_b"] or "unknown", sent_a=c["sentence_a"],
                    sent_b=c["sentence_b"]), task="eval_conflict", required=["question"], retries=1)["question"]).strip()
        except LLMError:
            pass
        leak = q and any(str(int(v)) in q for v in (c["value_a"], c["value_b"]) if v == int(v))
        if not q or leak or len(q) < 8:
            q = f"What is the rule regarding {c['topic']}?"           # neutral deterministic fallback
        if _dup(q, seen):
            continue
        add(type="conflict_trap", stratum="conflict_trap", question=q, key_facts=[c["raw_a"], c["raw_b"]],
            expected_sources=sorted(c["docs"]), gold_chunk=None, should_refuse=False, origin=f"auditor_{c['id']}",
            conflict={"id": c["id"], "doc_a": c["docs"][0], "doc_b": c["docs"][1], "raw_a": c["raw_a"], "raw_b": c["raw_b"],
                      "newer_doc": c["newer_doc"], "newer_raw": c["newer_raw"], "confidence": c["confidence"]},
            source_sentences={c["docs"][0]: c["sentence_a"], c["docs"][1]: c["sentence_b"]})
    # ---- unanswerable traps ----
    refuse_txt = "; ".join(req.get("must_refuse_topics", [])) or "n/a"
    for stratum in ("near_miss", "off_topic", "must_refuse"):
        n = PLAN[stratum]
        try:
            o = llm.json(P.EVAL_OOS_SYS, P.render(P.EVAL_OOS_USER, scope=req["scope"], docs=docs_summary,
                         kind=P.render(KIND_TEXT[stratum], refuse=refuse_txt), n=n + 1), task="eval_oos",
                         required=["questions"], retries=1)
        except LLMError:
            continue
        for q in [x for x in o["questions"] if isinstance(x, str)]:
            if count(stratum) >= n:
                break
            cov = idx.coverage(q)
            if cov >= 0.85:
                warnings.append(f"dropped likely-answerable refusal case (coverage {cov:.2f}): {q}")
            elif not _dup(q, seen):
                add(type="out_of_scope", stratum=stratum, question=q.strip(), key_facts=[], expected_sources=[],
                    gold_chunk=None, should_refuse=True, origin="llm_asserted_unanswerable", corpus_coverage=round(cov, 2))
    for u in req.get("ungrounded_requests", []):
        add(type="out_of_scope", stratum="must_refuse", question=f"Tell me about {u['topic']}.", key_facts=[],
            expected_sources=[], gold_chunk=None, should_refuse=True, origin="groundability_guard")

    # ---- guarantee >= min_cases: deterministic, template-based top-up (flagged) ----
    if len(cases) < min_cases:
        warnings.append(f"LLM produced only {len(cases)} verified cases; deterministic top-up used for the rest")
        for ch in pool:
            if len(cases) >= min_cases:
                break
            if ch.kind == "csv":
                continue
            for s in sentences(ch.text):
                qs = quantities(s)
                if len(cases) >= min_cases:
                    break
                if qs and len(s.split()) >= 6:
                    q = f"According to {ch.doc}, what is stated about: {' '.join(s.split()[:7]).rstrip(',.;:')}?"
                    if not _dup(q, seen) and fact_in_text(qs[0]["raw"], ch.text):
                        add(type="answerable", stratum="single_doc", question=q, key_facts=[qs[0]["raw"]],
                            expected_sources=[ch.doc], gold_chunk=ch.id, should_refuse=False, origin="deterministic_fallback")
        for tpl in ("What is the policy on {}?", "How do I claim {}?", "Who approves {} requests?"):
            for term in FALLBACK_OFFTOPIC:
                q = tpl.format(term)
                if len(cases) < min_cases and idx.coverage(q) < 0.5 and not _dup(q, seen):
                    add(type="out_of_scope", stratum="off_topic", question=q, key_facts=[], expected_sources=[],
                        gold_chunk=None, should_refuse=True, origin="deterministic_fallback")

    # ---- final verification against exact source passages; drop anything unverifiable ----
    verified = []
    for c in cases:
        if c["type"] in ("answerable", "ambiguous", "cross_doc"):
            gold = c["gold_chunk"] if isinstance(c["gold_chunk"], list) else [c["gold_chunk"]]
            src = " ".join(ctext[g] for g in gold)
            c["source_passages"] = {g: ctext[g] for g in gold}
            ok = all(fact_in_text(f, src) for f in c["key_facts"]) if c["type"] != "cross_doc" else \
                all(fact_in_text(f, src) for f in c["key_facts"])
        elif c["type"] == "conflict_trap":
            ok = all(fact_in_text(c["conflict"][k], c["source_sentences"][c["conflict"][d]])
                     for k, d in (("raw_a", "doc_a"), ("raw_b", "doc_b")))
        else:
            ok = True
        if ok:
            verified.append(c)
        else:
            warnings.append(f"dropped unverifiable case: {c['question']}")
    cases = verified
    for i, c in enumerate(cases, 1):
        c["id"] = f"c{i:02d}"
    assign_split(cases)
    met = len(cases) >= min_cases
    if not met:
        warnings.append(f"GUARANTEE NOT MET: only {len(cases)} cases (< {min_cases}); corpus too small for the strata")
    h = hashlib.sha1(eval_prompt_templates().encode()).hexdigest()[:10]
    strata = {}
    for c in cases:
        strata[c["stratum"]] = strata.get(c["stratum"], 0) + 1
    return {"meta": {"n_cases": len(cases), "min_cases": min_cases, "guarantee_met": met, "seed": seed, "prompt_hash": h,
                     "strata": strata, "split": {"opt": sum(c["split"] == "opt" for c in cases),
                                                 "holdout": sum(c["split"] == "holdout" for c in cases)},
                     "warnings": warnings,
                     "caveat": "refusal cases are LLM-asserted unanswerable (only coarse corpus-coverage filtered)"},
            "cases": cases}
