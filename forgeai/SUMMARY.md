# ForgeAI — Zero-Trust Agent Factory (v2): work summary

## Delivered
`forgeai.zip` (code, 35 tests, README, DESIGN, demo corpora, exact Ollama commands in `examples/briefs.md`). CLI/package still `forgeai`; flags `--mock --max-calls --approve-requirements` and `forgeai eval` preserved (`eval` gains `--split`).

## v2 upgrades
1. Branding: README, DESIGN, REPORT, scorecard, CLI help.
2. `inventory.py`: deterministic topics/entities/dates/CSV columns + Supported-vs-Unsupported gap diff before requirements.
3. Tool gate: 4-tool registry (csv_lookup, calculator, Open-Meteo weather, current_date); a tool is kept only if proposed AND a must-answer topic evidences it; justification + stripped list logged.
4. `evalgen.py`: >=24 cases guaranteed (LLM -> verified -> deterministic top-up); strata single-doc, multi-doc, ambiguous, near-miss, off-topic/must-refuse, conflict traps; facts re-verified vs source passages; prompts dumped per run.
5. `conflicts.py`: cross-file contradiction + stale/undated audit (supplier-vs-supplier = scoped difference); surfaced at intake (first question) and injected as 3-4 conflict traps.
6. 80/20 stratified split: optimiser sees 80%; blind 20% scored at baseline and final (`OVERFIT_SUSPECTED`); 2 canaries per judge pass (`JUDGE_DRIFT` halts loop).
7. Demos: A (HR, 4 markdown policies, 5 planted conflicts, `current_date`), B (CSV + 3 PDFs, price/lead-time/payment/warranty mismatches, csv_lookup + calculator + weather, deliberate dental-insurance gap).

## Verification
35/35 offline tests pass; both demos run end-to-end in `--mock` (all artifacts produced; 27-29 cases, opt/holdout 21-23/6). Auditor finds exactly the 5 planted HR conflicts and the planted CSV/PDF mismatches.
**Not verified:** real-model quality (no Ollama in sandbox). `runs/` folders are yours to generate and commit.

## Known limits
Medium-confidence conflicts may be false positives; "newer doc wins" is only a hint; lexical grounding/BM25 limits; ~6-case holdout is noisy; eval cases share model family with the agent.
