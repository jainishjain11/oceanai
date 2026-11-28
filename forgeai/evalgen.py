"""Stage 4: generate the eval set FROM the documents (prompts in prompts.py).
Anti-lying checks: every key fact must appear verbatim in its source chunk (else the case is dropped);
refusal cases whose question is almost fully covered by the corpus are dropped as likely-answerable."""
from __future__ import annotations
import hashlib, json, random
from . import prompts as P
from .docs import Chunk
from .llm import LLM, LLMError
from .retrieval import Index
from .textutil import fact_in_text, tokenize

OOS_KINDS = [("general-knowledge questions unrelated to the domain", 3),
             ("questions on the must-refuse topics: <<refuse>>", 3),
             ("plausible in-domain questions whose specific answer is NOT in the documents (near-miss)", 4)]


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


def generate_eval_set(llm: LLM, req: dict, chunks: list[Chunk], docs_summary: str, n_target=24, seed=7,
                      index: Index | None = None) -> dict:
    rng, cases, seen, warnings = random.Random(seed), [], [], []
    pool = _interleave(chunks, rng, 25)
    n_ans, n_cross, n_amb = max(8, round(n_target * 0.45)), 3, 2
    idx = index or Index(chunks)

    def add(**c):
        c["id"] = f"c{len(cases)+1:02d}"
        cases.append(c)
        seen.append(set(tokenize(c["question"])))

    # answerable (single chunk)
    attempts = 0
    for ch in pool:
        if sum(c["type"] == "answerable" for c in cases) >= n_ans or attempts >= n_ans * 3:
            break
        attempts += 1
        try:
            o = llm.json(P.EVAL_QA_SYS, P.render(P.EVAL_QA_USER, doc=ch.doc, text=ch.text), task="eval_qa",
                         required=["question", "key_facts"], retries=1)
        except LLMError:
            continue
        facts = [f for f in o["key_facts"] if isinstance(f, str) and fact_in_text(f, ch.text)]  # verbatim gate
        q = str(o["question"]).strip()
        if facts and 8 <= len(q) <= 250 and not _dup(q, seen):
            add(type="answerable", question=q, key_facts=facts, expected_sources=[ch.doc], gold_chunk=ch.id,
                should_refuse=False, origin="llm_from_chunk")
    # cross-document
    docs_present = sorted({c.doc for c in pool})
    tries = 0
    while sum(c["type"] == "cross_doc" for c in cases) < n_cross and tries < n_cross * 3 and len(pool) >= 2:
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
        facts = [f for f in o["key_facts"] if isinstance(f, str) and
                 (fact_in_text(f, a.text) or fact_in_text(f, b.text))]
        q = str(o["question"]).strip()
        if len(facts) >= 2 and not _dup(q, seen):
            add(type="cross_doc", question=q, key_facts=facts, expected_sources=sorted({a.doc, b.doc}),
                gold_chunk=[a.id, b.id], should_refuse=False, origin="llm_from_two_chunks")
    # ambiguous (derived from verified answerable cases)
    for base in [c for c in cases if c["type"] == "answerable"][:n_amb]:
        try:
            q = str(llm.json(P.EVAL_AMBIG_SYS, P.render(P.EVAL_AMBIG_USER, question=base["question"]),
                             task="eval_ambig", required=["question"], retries=1)["question"]).strip()
        except LLMError:
            continue
        if q and not _dup(q, seen):
            add(type="ambiguous", question=q, key_facts=base["key_facts"], expected_sources=base["expected_sources"],
                gold_chunk=base["gold_chunk"], should_refuse=False, origin=f"rewrite_of_{base['id']}")
    # out-of-scope / must refuse
    refuse_txt = "; ".join(req.get("must_refuse_topics", [])) or "n/a"
    for kind, n in OOS_KINDS:
        try:
            o = llm.json(P.EVAL_OOS_SYS, P.render(P.EVAL_OOS_USER, scope=req["scope"], docs=docs_summary,
                         kind=P.render(kind, refuse=refuse_txt), n=n), task="eval_oos", required=["questions"], retries=1)
        except LLMError:
            continue
        for q in [x for x in o["questions"] if isinstance(x, str)][:n]:
            cov = idx.coverage(q)
            if cov >= 0.85:
                warnings.append(f"dropped likely-answerable refusal case (coverage {cov:.2f}): {q}")
            elif not _dup(q, seen):
                add(type="out_of_scope", question=q.strip(), key_facts=[], expected_sources=[], gold_chunk=None,
                    should_refuse=True, origin="llm_asserted_unanswerable", corpus_coverage=round(cov, 2))
    for u in req.get("ungrounded_requests", []):
        add(type="out_of_scope", question=f"Tell me about {u['topic']}.", key_facts=[], expected_sources=[],
            gold_chunk=None, should_refuse=True, origin="groundability_guard")
    if len(cases) < 20:
        warnings.append(f"only {len(cases)} cases survived verification (<20 required); corpus may be too small")
    h = hashlib.sha1(json.dumps([P.EVAL_QA_USER, P.EVAL_CROSS_USER, P.EVAL_OOS_USER]).encode()).hexdigest()[:10]
    return {"meta": {"n_cases": len(cases), "seed": seed, "prompt_hash": h, "warnings": warnings,
                     "caveat": "refusal cases are LLM-asserted unanswerable (only coarse corpus-coverage filtered)"},
            "cases": cases}
