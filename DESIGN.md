# OceanAI Jr. GenAI Engineer assignment: analysis, design and defence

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
| Does iteration 0 count toward "max 3"? | No: baseline + up to 3 fix iterations. |
| Pass criterion for ambiguous cases | Answer with all key facts OR a clarifying question (score 0.7). |
| Where do PDFs for demos come from | LLM-synthesised (prompts committed) + seeded CSV; PDFs/TXT/MD/CSV all load. |
| "Unattended" vs "interviews requester" | `--auto` answers questions with a neutral default; interactive CLI otherwise. |
| Who is the "agent under test" model | Same small model as the factory; judge may differ. |
| Tool registry content | calculator, csv_lookup, current_date, weather (open-meteo, keyless). |
| Pass target | 0.9 pass-rate stops the loop (configurable). |

## 3. Architecture and data flow
```
brief + docs -> [1 intake: <=5 Qs -> requirements] -> [2 groundability guard] -> [3 generator: prompt parts,
retrieval params, tool gate, contract] -> [4 evalgen from 60-word gold passages] -> [5 judge self-test]
-> [6 loop: run evals -> judge -> classify -> targeted fix -> rerun, revert if worse, <=3] -> [7 report]
```
**Key design choices (all aimed at small-model unreliability)**
- *Code owns the guarantees, LLM owns the prose.* Question cap, tool whitelist, JSON contract, source validation, and refusal gate are code.
- **Groundability:** IDF-weighted lexical coverage decides clear cases; LLM only arbitrates the grey zone. Unsupported topics are moved to must-refuse + become refusal eval cases; if *nothing* is supported the factory aborts.
- **Tool gate:** LLM proposes, regex-evidence gate + CSV-presence check disposes -> an HR agent cannot get weather.
- **Runtime:** BM25 (no embeddings: deterministic, no deps, works in review). Coverage gate refuses before the LLM is called when the corpus lacks the question's terms. Output contract enforced with JSON repair; invalid -> safe refusal. Uncited answers get deterministic source attribution or are suppressed.
- **Eval generation:** key facts must appear *verbatim* in the source passage or the case is dropped (kills hallucinated test cases). Refusal questions with corpus coverage >=0.85 are dropped as probably answerable. Cross-doc cases pair passages from different documents.
- **Judge:** deterministic per-fact match (numbers must match exactly) + sentence-level grounding vs retrieved context + citation check. LLM is optional and may only *upgrade* a missed fact if it returns a quote that really occurs in the answer. Pointwise per-fact yes/no => no position bias, little verbosity bias; separate judge model => less self-preference. **Judge self-test** feeds synthetic gold/bad/fabricated answers and flags the run if the judge errs.
- **Optimizer:** classify -> top-2 categories -> one ladder rung each (query rewrite -> top_k+2 -> smaller chunks; min_coverage +-0.1; one learned rule). Same-parameter conflicts (wrong_refusal vs hallucination) are skipped, not oscillated. Revert on regression; stop on target, no fix left, two flat iterations, or budget.
- **Report:** per-iteration scorecard, remaining failures grouped by category with examples, tool rejections, groundability flags, judge self-test, explicit limitations.

**Edge cases handled:** empty/unreadable docs (error), single-document corpus (cross-doc falls back to two passages), <20 surviving cases (warning in report, not silent), malformed model JSON (repair then safe refusal), runtime exception on one case (logged, run continues), contradictory fix pressure, budget exhaustion, calculator injection (AST whitelist), citations to non-retrieved docs (stripped).

## 4. Testing
`pytest tests` (20 tests, offline via MockLLM): calculator safety; JSON extraction; number-strict fact matching; grounding catches fabrication; chunking/BM25/coverage gate; question cap; HR agent never gets weather; csv tool needs a CSV; groundability flags/aborts; eval generator drops fabricated facts; judge self-test; LLM judge cannot invent quotes; failure classification for all 4 categories; optimizer improves/logs/reverts; runtime refuses off-topic, cites on-topic, survives garbage output; full end-to-end artifact check.
**Validate with real models (you must run this; I could not in my sandbox, no Ollama):** run both demos, then (a) read 10 random eval cases by hand, (b) check judge verdicts on 10 cases, (c) rerun with a different seed (`evalgen seed`) to see score variance, (d) record latency/calls from REPORT.md "Cost".
Sample (mock, 2-doc fixture): 14 cases, baseline 78.6% -> optimizer stops after two flat iterations, report lists the 3 remaining prompt_defect cases. Mock numbers prove plumbing, **not** model quality.

## 5. Interview talking points
- **Thesis:** "distrust the pipeline": every LLM output that matters is validated by code (verbatim facts, whitelisted tools, quote-verified judge upgrades, judge self-test).
- **Why BM25 not embeddings:** deterministic, zero-dependency, debuggable; the coverage score doubles as a refusal signal. Trade-off: weak on paraphrase; next step is hybrid with a small embedding model, gated by the same eval.
- **Why lexical judge:** reproducible and immune to verbosity/position/self-preference; cost is paraphrase false-negatives (scores lean pessimistic on correctness). Mitigated by quote-verified LLM upgrade.
- **Known bias I disclose:** eval set made by the same model family from the same docs -> optimistic; refusal cases are LLM-asserted unanswerable; n~24 so 1 case ~4%. Hence the report.
- **Bottlenecks:** LLM calls (evalgen ~25, each eval run ~N, rewrite adds N) on CPU 3B models; budget flag + early stop.
- **Overfitting risk:** optimizer tunes to its own eval set. Defences: bounded to 3 iterations, targeted/revertable changes, regression-safe `eval` command; extension: held-out split of the eval set.
- **What I'd do next:** prompt tournament (generate 3 prompts, pick by eval), held-out eval split, hybrid retrieval, Streamlit UI, factory-vs-hand-written baseline.
- **Be ready to explain:** the revert rule, why conflicts on `min_coverage` are skipped, how the self-test works, why `top_k` bump is a ladder.
