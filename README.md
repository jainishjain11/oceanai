# ForgeAI: the agent that builds agents
Stdlib-only Python 3.10+. Models via Ollama (default) or any OpenAI-compatible server. `pypdf` optional (PDF input).

## Setup
```bash
pip install -r requirements.txt
ollama pull qwen2.5:3b-instruct && ollama pull llama3.2:3b     # agent model + a *different* judge model
python -m pytest -q tests                                       # offline, uses MockLLM (20 tests)
```
## Run
```bash
# 1. synthesise demo docs (prompts committed in scripts/synthesize_docs.py), or use your own folder
python scripts/synthesize_docs.py --model qwen2.5:7b-instruct
# 2. build (unattended; drop --auto to be interviewed in the CLI; --approve-requirements = human checkpoint)
python -m forgeai build --brief "I need an assistant that answers HR policy questions for shore staff" \
    --docs examples/hr_docs --out runs/hr --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto
# 3. chat with ANY produced definition
python -m forgeai chat runs/hr/agent.json --show-trace
# 4. regression mode: old eval set vs a regenerated agent after documents changed
python -m forgeai eval runs/hr/agent.json runs/hr/eval_set.json
```
Offline smoke test: add `--mock` (verifies plumbing only; report is stamped MOCK RUN).
Budget: `--max-calls N` caps agent-model calls; the loop stops early on exhaustion.

## Artifacts per run (`--out`)
requirements.{json,md} · groundability.json · agent.v0.json (as generated) · agent.json (after optimisation) ·
eval_set.json · judge_selftest.json · iteration_{0..3}.json · iterations.json · scorecard.md · final_results.json · REPORT.md · docs/

## Layout
`intake.py` Q&A + requirements · `groundability.py` guard · `generator.py` definition + tool gate · `evalgen.py` ·
`judge.py` · `optimizer.py` critic loop · `report.py` · `agent.py` generic runtime · `prompts.py` every generation prompt ·
`tools.py` registry · `retrieval.py` BM25 + coverage gate · `llm.py` client/JSON repair/budget.
