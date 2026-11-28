# ForgeAI — Zero-Trust Agent Factory (v2): analysis, design and defence

## 1. Requirement breakdown (from OceanAI.pdf)
**Problem:** build *ForgeAI*: input = one-paragraph brief + document folder; output = a working, tested agent
(system prompt, retrieval config, tool selection, output contract, generated eval set) that improves itself until
evals pass or budget ends. Every stage runs on a small open model; the system must still be trustworthy. Reviewed live
on an **unseen** brief+folder, unattended.

**Nine mandatory requirements:** (1) intake interviewer, <=5 questions -> requirements doc (scope, audience, tone,
must-answer, must-refuse); (2) groundability guard; (3) agent generator incl. *minimal* tool selection from a 3-4 tool
registry + output contract; (4) generated (not hand-written) eval set >=20 cases: answerable w/ grounding, out-of-scope
refusals, edge cases (ambiguous, cross-document), generation prompts committed; (5) judge: grounded/correct/refused,
defended against position, self-preference, verbosity bias or combined with deterministic checks; (6) critic-optimizer,
failure taxonomy (retrieval miss / prompt defect / hallucination / wrong refusal), targeted fixes, max 3 iterations,
full change log with before/after; (7) honest report (what still fails and why; 100% is suspicious); (8) generic
runnable chat runner; (9) two full demo runs on very different briefs, all artifacts committed.
**Stretch:** prompt tournament, budget enforcement, human checkpoint, factory-vs-human baseline, regression mode, UI+hosting.
**Evaluation signals (stated/implied):** works on unseen input; distrusts own pipeline; honest reporting; right tools only;
orchestration under small-model uncertainty. **Constraints:** small imperfect open model; any AI tools allowed; do not share/copy.
**Deadline:** NOT stated in the PDF.

## 2. Ambiguities and my assumptions
| Gap in PDF | Assumption |
|---|---|
| No deadline / submission channel / format | Ask recruiter; I assume a git repo + README. |
| "Small open model" unspecified | Ollama `qwen2.5:3b-instruct` (agent) + `llama3.2:3b` (judge); backend swappable. |
| "Fix, not full regeneration" | Fixes = parameter nudges + at most 1 appended learned rule per category; base prompt never regenerated. |
| Does iteration 0 count toward "max 3"? | No: baseline + up to 3 fix iterations (on the 80% split). |
| Pass criterion for ambiguous cases | Answer with all key facts OR a clarifying question (score 0.7). |
| Where do demo docs come from | Deterministic builder script (`scripts/build_demo_docs.py`): markdown HR policies, seeded CSV, real PDFs from a stdlib writer; no LLM needed. |
| "Unattended" vs "interviews requester" | `--auto` answers questions with a neutral default; interactive CLI otherwise. |
| Who is the "agent under test" model | Same small model as the factory; judge may differ. |
| Tool registry content | calculator, csv_lookup, current_date, weather (open-meteo, keyless). |
| Pass target | 0.9 pass-rate stops the loop (configurable). |

## 3. v2 architecture ("zero trust": verify every LLM output in code)
```
brief + docs -> [1 inventory + conflict audit + gap diff (deterministic)] -> [2 intake <=5 Qs, conflict Q first]
-> [3 groundability guard] -> [4 generator + strict tool gate] -> [5 stratified evals >=24, 80/20 split]
-> [6 judge self-test] -> [7 optimiser on 80% (canary-gated, max 3)] -> [8 holdout @ baseline+final + report]
```
### v1 -> v2 file-by-file
| File | v2 change |
|---|---|
| `inventory.py` (new) | corpus inventory; brief-clause gap diff with statuses supported / supported_by_tool / partial / unsupported, missing terms, evidence doc |
| `conflicts.py` (new) | contradiction + staleness auditor: sentence/CSV-row pairs from different files, shared entity/SKU or term overlap, same unit, different value; mutual-best pairing; supplier-vs-supplier = scoped difference; effective-date parsing decides "newer" |
| `groundability.py` | tool-aware (`supported_by_tool`), merges brief-level gaps into `ungrounded_requests` |
| `intake.py` | conflict question first, inventory/gaps/conflicts fed to the requirements prompt, `known_conflicts` + `conflict_policy` stored |
| `tools.py`, `generator.py` | word-boundary triggers; tool kept only if proposed AND a must-answer topic evidences it; per-tool `required_by` justification; rejected tools logged |
| `evalgen.py`, `prompts.py` | 7 strata, >=24 guarantee (LLM -> verified -> deterministic top-up), conflict traps, exact-source re-verification, stratified 80/20 split, prompts dumped per run |
| `judge.py` | conflict-trap scoring, two live canaries, self-test covers conflicts |
| `optimizer.py` | sees only the opt split; canary drift halts; conflict-specific fallback rule |
| `agent.py` | effective dates in context, conflict policy in prompt, source names count as grounded text |
| `factory.py`, `report.py`, `cli.py` | 8-stage flow, holdout + overfit verdict, JUDGE_DRIFT / OVERFIT_SUSPECTED in scorecard, `eval --split`, branding |
| `scripts/build_demo_docs.py`, `make_pdf.py`, `examples/` | deterministic demo corpora (real PDFs via stdlib writer) with planted discrepancies; replaces LLM synthesis |

### Key mechanics
- **Gap diff:** brief split into clauses; each scored by IDF-weighted coverage against the corpus; clauses the docs lack but a registry tool provides (weather, calculator, date, csv) are `supported_by_tool`, not flagged.
- **Conflict audit:** two sentences conflict if they come from different files, share >=3 terms with >=50% overlap (or the same SKU), use the same unit and share no value; each sentence only pairs with its best match. Confidence high/medium; only high is preferred for traps. The newer dated doc is a *hint*, not truth.
- **Conflict trap pass rule:** answer surfaces both values and cites both docs, OR resolves to the newer doc's value citing it (conflict wording required if the stale value also appears). Silently stating the stale value fails.
- **Holdout:** ceil(20%) cases, largest-remainder per stratum, deterministic hash order. Never classified, never used for fixes. `OVERFIT_SUSPECTED` if opt gain minus holdout gain > 15 pts, or holdout drops > 15 pts.
- **Canaries:** every judge pass (each iteration, holdout baseline/final) scores two synthetic cases that must FAIL; any pass => `JUDGE_DRIFT`; baseline drift = no optimisation, iteration drift = revert + stop.
- **Tool gate:** `weather` on an HR agent is impossible: the topic text must contain evidence. Brief-only mentions do not count.

## 4. Testing (35 offline tests, `pytest tests`)
Core: registry has the 4 tools, safe calculator, word-boundary triggers, number-canonical fact matching, grounding, BM25/coverage gate, PDF loading+unwrap.
Pipeline: question cap, optimiser improve/revert, agent refusal/citation/garbage output, end-to-end both demos.
v2: inventory contents, gap diff (dental flagged, weather credited to tool), planted HR conflicts found (+stale, newer doc), CSV-vs-PDF mismatches found, supplier-vs-supplier scoped, no false positive on consistent docs, tool stripping, >=24 cases + strata + verbatim verification for both demos, guarantee with a dead model, no value leakage in conflict questions, conflict-trap scoring, 80/20 split, holdout artifacts, overfit verdict, canary pass/drift, optimiser halts on drift, CLI flags preserved.
**Not testable offline:** real small-model quality. Run both demos, read 10 generated cases and 10 judge verdicts by hand, and check `Cost` in REPORT.md.

## 5. Interview talking points
- **Thesis:** the LLM proposes, code disposes. Everything that gates trust is deterministic and unit-tested.
- **Why conflicts matter:** real corpora contain stale duplicates; a RAG agent that silently picks one is the most realistic failure. The auditor makes the corpus's own inconsistencies a test stratum.
- **Why a holdout with ~6 cases is still useful:** it cannot prove generalisation, but it can reveal when the loop tuned to its own set; report says it is noisy.
- **Why canaries:** judge self-test runs once; canaries run on every pass, so a judge/model/config change that starts passing bad answers is caught mid-run.
- **Known weaknesses (say them first):** lexical grounding can be fooled by copy-paste; BM25 misses paraphrase; "newer wins" is wrong for buyer-policy vs supplier-terms (only a hint, and surfacing both values also passes); conflict detection is heuristic (medium items can be false positives); eval cases come from the same model family; refusal cases are LLM-asserted unanswerable.
- **Next steps:** prompt tournament scored on the opt split, hybrid retrieval, held-out docs for regression mode, Streamlit UI, hand-written baseline agent.
