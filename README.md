# ForgeAI — Zero-Trust Agent Factory (v2)
Give it a one-paragraph brief and a document folder. It audits the corpus, interviews the requester, generates an agent,
generates its own stratified tests, judges them with a canary-guarded judge, fixes failures on an 80% split, and proves
(or disproves) the fixes on a blind 20% holdout. Python stdlib only (3.10+); Ollama or any OpenAI-compatible server.
The package and CLI are still `forgeai`.

**Zero-trust means:** no LLM output is believed until code verifies it (verbatim facts, whitelisted tools, quote-verified judge upgrades,
judge self-test + live canaries, holdout against overfitting, deterministic conflict audit).

## Setup
```bash
pip install -r requirements.txt            # pypdf (PDF input) + pytest
ollama pull qwen2.5:3b-instruct && ollama pull llama3.2:3b
python scripts/build_demo_docs.py          # (re)builds examples/hr_docs and examples/spares_docs (already committed)
python -m pytest -q tests                  # 35 offline tests (MockLLM)
```
## Run
```bash
python -m forgeai build --brief "..." --docs examples/hr_docs --out runs/hr \
    --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto        # exact demo commands: examples/briefs.md
python -m forgeai chat runs/hr/agent.json --show-trace                    # generic runner for ANY produced definition
python -m forgeai eval runs/hr/agent.json runs/hr/eval_set.json --split holdout   # regression mode (all|opt|holdout)
```
Flags: `--mock` offline plumbing run · `--max-calls N` agent-LLM budget (loop stops early) · `--approve-requirements` human checkpoint ·
`--strict` abort on any ungrounded request · `--iters N` (default 3).

## Pipeline (8 stages)
1. **Corpus inventory + conflict audit + gap diff** (`inventory.py`, `conflicts.py`): topics, entities, dates, CSV columns; contradictions and stale/undated docs; brief clauses split into supported / supported-by-tool / unsupported, *before* requirements are written.
2. **Intake** (`intake.py`): <=5 questions (capped in code); the first is a deterministic question about the top document conflict.
3. **Groundability guard** (`groundability.py`): unsupported topics become must-refuse + refusal tests; abort if nothing is supported.
4. **Generator** (`generator.py`, `tools.py`): prompt parts, retrieval config, output contract; a tool survives only if the model proposed it AND a must-answer topic needs it (CSV tool also needs a CSV).
5. **Stratified evals** (`evalgen.py`): >=24 cases: single-doc, multi-doc, ambiguous, near-miss traps, off-topic/must-refuse, conflict traps. Facts verified verbatim; prompts in `prompts.py` and dumped per run. Deterministic 80/20 split.
6. **Judge** (`judge.py`): deterministic facts/grounding/citations (+ quote-verified LLM upgrade), self-test, and **2 canaries on every pass** (subtle unsupported claim, false refusal) -> `JUDGE_DRIFT` halts the loop.
7. **Critic-optimizer** (`optimizer.py`): optimises on the 80% only; 4 failure categories; targeted fixes; revert on regression; max 3 iterations.
8. **Report** (`report.py`): iteration scorecard, **blind holdout at baseline and final** (`OVERFIT_SUSPECTED` flag), remaining failures + why, tools justified/stripped, conflicts, limitations.

## Artifacts per run
`inventory.json` · `conflicts.json` · `gap_diff.{json,md}` · `requirements.{json,md}` · `agent.v0.json` · `agent.json` · `eval_set.json` (each case has `split`, `stratum`, source passages) ·
`eval_generation_prompts.md` · `judge_selftest.json` · `iteration_{0..3}.json` · `iterations.json` · `final_results.json` · `holdout_results.json` · `scorecard.md` · `REPORT.md` · `docs/`
