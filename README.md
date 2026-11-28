# ForgeAI — Zero-Trust Agent Factory

**Brief + documents in; tested agent + honest evidence out.**  
Give ForgeAI a one-paragraph brief and a document corpus. It audits the corpus for contradictions and unsupported claims, interviews the requester, builds a grounded agent with strictly justified tools, generates its own stratified evaluation suite, judges outputs with a canary-guarded evaluator, optimizes on an 80% split, and proves—or honestly disproves—generalization on a blind 20% holdout.

> **Live Web Console:** [oceanai-forgeai.streamlit.app](https://oceanai-forgeai.streamlit.app)  
> **Core Principle:** *No LLM output is trusted until deterministic code verifies it.*

---

## Why Zero-Trust? (Verification Guarantees)

| Risk | Zero-Trust Mechanism | Implementation |
| :--- | :--- | :--- |
| **Hallucinated capabilities** | Pre-requirements **Groundability Audit** flags unsupported brief clauses (e.g., *dental insurance claims*) as `must_refuse` or aborts under `--strict`. | `inventory.py`, `groundability.py` |
| **Unnecessary / unsafe tools** | **Tool Whitelist Gate** attaches a tool only if the LLM proposes it **and** a `must_answer` topic provides lexical evidence (`csv_lookup` also requires a CSV in corpus). | `tools.py`, `generator.py` |
| **Silent document contradictions** | **Deterministic Conflict Audit** detects cross-document numeric/date discrepancies and stale files (>24 months), surfacing them at intake and injecting conflict-trap evals. | `conflicts.py`, `intake.py` |
| **Self-grading / judge drift** | **Canary-Guarded Judge** runs deterministic fact/grounding/citation checks, a 72-check synthetic self-test, and **2 live canaries on every pass** (`JUDGE_DRIFT` halts optimization). | `judge.py` |
| **Overfitting to evals** | **Stratified 80/20 Split**: the critic-optimizer only sees 80% (`opt`), reverts regressions, and scores the unseen 20% (`holdout`) at baseline and final, flagging `OVERFIT_SUSPECTED`. | `evalgen.py`, `optimizer.py`, `report.py` |

---

## 8-Stage Pipeline Architecture

```mermaid
flowchart LR
    A["1. Inventory & Conflict Audit"] --> B["2. Intake (<=5 Qs)"]
    B --> C["3. Groundability Guard"]
    C --> D["4. Agent & Tool Gate"]
    D --> E["5. Stratified Eval Gen (80/20)"]
    E --> F["6. Canary-Guarded Judge"]
    F --> G["7. Critic-Optimizer (80% only)"]
    G -->|Revert on regression| G
    G --> H["8. Blind Holdout & Report"]
```

1. **Corpus Inventory & Conflict Audit** (`inventory.py`, `conflicts.py`): Extracts topics, entities, dates, quantities, and CSV schemas; flags cross-document contradictions (distinguishing supplier-vs-supplier scoped differences from true conflicts) and stale/undated docs.
2. **Intake** (`intake.py`): Generates at most 5 clarifying questions (capped in code), deterministically leading with the top document conflict.
3. **Groundability Guard** (`groundability.py`): Maps brief clauses against the corpus into `SUPPORTED`, `SUPPORTED_BY_TOOL`, `PARTIAL`, or `UNSUPPORTED` (quarantined to `must_refuse`).
4. **Generator & Tool Gate** (`generator.py`, `tools.py`): Builds `agent.json` (system prompt, BM25 + coverage-gate retrieval config, output contract) and filters the 4-tool registry (`csv_lookup`, `calculator`, `weather_forecast`, `current_date`) with logged rationale and rejected tools.
5. **Stratified Eval Generation** (`evalgen.py`, `prompts.py`): Guarantees `>= 24` test cases across 7 strata (`single_doc`, `multi_doc`, `ambiguous`, `conflict_trap`, `near_miss`, `off_topic`, `must_refuse`). Key facts are verbatim-verified against source passages; split deterministically 80/20.
6. **Canary-Guarded Judge** (`judge.py`): Verifies expected facts, grounding, citations, and refusal behavior. Runs a 72-check synthetic self-test plus 2 live canary traps on every iteration.
7. **Critic-Optimizer** (`optimizer.py`): Tunes `prompt.learned_rules` and `retrieval.min_coverage` on the 80% split only (up to 3 iterations), automatically reverting any iteration that regresses pass rate.
8. **Blind Holdout & Reporting** (`report.py`): Evaluates baseline (`v0`) and final agents on the unseen 20% holdout, surfacing `OVERFIT_SUSPECTED` honestly alongside remaining failure modes (`prompt_defect`, `wrong_refusal`, `retrieval_miss`, `hallucination`).

---

## Committed Evaluation Benchmarks

Two end-to-end runs built with `qwen2.5:3b-instruct` (and deterministic judge) are committed under `runs/` for immediate inspection:

| Run | Cases (Opt / Holdout) | Opt Pass Rate | Blind Holdout (20%) | Canary & Self-Test | Attached Tools | Key Audit Findings |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`runs/hr`** | 28 (22 / 6) | `41% → 59%` (**+18%**) | `50% → 33%` (`OVERFIT_SUSPECTED`) | `ok` · 72/72 passed | `none` | Detects all 5 planted HR policy conflicts across 4 markdown docs |
| **`runs/spares`** | 29 (23 / 6) | `26% → 35%` (**+9%**) | `67% → 50%` (`OVERFIT_SUSPECTED`) | `ok` · 72/72 passed | `calculator`, `csv_lookup`, `weather_forecast` | Quarantines unsupported `dental insurance claims` (`0%` coverage); flags CSV/PDF price & lead-time conflicts + stale supplier terms |

> **Why `OVERFIT_SUSPECTED` is a feature, not a bug:** When prompt rules tuned on 22–23 optimization cases fail to transfer to 6 unseen holdout cases, ForgeAI refuses to hide the regression and explicitly flags `OVERFIT_SUSPECTED` in `REPORT.md`, `scorecard.md`, and the UI KPI strip.

---

## Web Evaluation Console (`app.py`)

The Streamlit console ([app.py](file:///d:/forgeai/app.py)) wraps the zero-trust pipeline without coupling `forgeai/` to Streamlit:
- **Night / Day Theme Toggle:** Defaults to high-contrast Obsidian Slate (**Night**) with an instant **Day** studio light switch in the sidebar.
- **Demo Explorer:** 4-card KPI strip, Altair charts (Iteration Score & Pass Rate Trajectory, Optimization vs. Blind Holdout, Performance by Eval Stratum, Failure Mode Distribution), Groundability & Conflict tables with coverage progress bars, Agent Blueprint & Prompt viewer, and filterable per-case Eval Inspector.
- **Chat Runner:** Interactive testing for any built agent with **1-click evaluator prompts** (answerable lookup, tool/calculation, and refusal trap) and collapsible retrieval/tool verification traces.
- **Live Agent Factory:** 2-column builder supporting custom briefs, 1–5 document uploads (`.pdf`, `.txt`, `.md`, `.csv`), `--strict`, `--approve-requirements` human checkpoint, real-time logs, and `.zip` artifact export.

---

## Quickstart

### 1. Install & Run Tests
```bash
pip install -r requirements.txt
python -m pytest -q tests
```
*(Core `forgeai/` requires Python 3.10+ stdlib only; `requirements.txt` adds `pypdf` for PDF parsing, `pytest` for tests, and `streamlit` for the web UI.)*

### 2. Launch the Web Console
```bash
streamlit run app.py
```
If no `OPENAI_API_KEY` is configured, the UI automatically falls back to `MockLLM` with a Demo Mode banner so committed runs remain 100% inspectable and the app never crashes.

### 3. Run the CLI
```bash
# Build an agent from a brief and document folder (exact demo commands in examples/briefs.md)
python -m forgeai build --brief "..." --docs examples/hr_docs --out runs/hr \
    --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto

# Chat with any generated agent definition (with retrieval & tool trace)
python -m forgeai chat runs/hr/agent.json --show-trace

# Run regression evaluation on a specific split (all | opt | holdout)
python -m forgeai eval runs/hr/agent.json runs/hr/eval_set.json --split holdout
```
Useful CLI flags: `--mock` (offline plumbing run), `--max-calls N` (LLM call budget), `--approve-requirements` (human checkpoint), `--strict` (abort on any ungrounded clause), `--iters N` (default `3`).

---

## Configuration & Deployment

- **LLM Resolution Priority:** Sidebar overrides > `.streamlit/secrets.toml` > Environment variables (`OPENAI_API_KEY`, `OPENAI_BASE_URL` defaulting to Groq `https://api.groq.com/openai/v1`, `FORGEAI_MODEL` defaulting to `llama-3.1-8b-instant`, `FORGEAI_JUDGE_MODEL`).
- **Storage Env Vars:** `FORGEAI_RUNS_DIR` (default `runs`), `FORGEAI_WORKDIR` (live builds, default system temp).
- **Cloud Deployment:** Ready for **Streamlit Community Cloud** (`app.py` entrypoint, `.streamlit/secrets.toml.example`) and **Hugging Face Spaces / Docker** (`Dockerfile` serving port `7860`, `README_HF.md`).

---

## Repository Structure & Run Artifacts

```text
forgeai/                  # Core zero-trust package (no Streamlit dependency)
  inventory.py            # Corpus indexing & gap diff
  conflicts.py            # Cross-doc contradiction & staleness audit
  intake.py               # <=5 clarifying questions
  groundability.py        # Must-refuse quarantine & --strict guard
  generator.py, tools.py  # Agent spec & 4-tool whitelist gate
  evalgen.py, prompts.py  # Stratified >=24 case generator & 80/20 split
  judge.py                # Deterministic + canary-guarded evaluator
  optimizer.py, report.py # Critic-optimizer & honest holdout reporting
  agent.py, cli.py        # Runtime agent & CLI (build, chat, eval)
app.py                    # Streamlit evaluation console
ui_helpers.py             # UI-independent helpers (unit-tested)
examples/                 # hr_docs, spares_docs, briefs.md
runs/                     # Committed benchmark runs (hr, spares)
tests/                    # 46 automated tests (core + UI)
```

Each run directory outputs: `inventory.json`, `conflicts.json`, `gap_diff.{json,md}`, `requirements.{json,md}`, `agent.v0.json`, `agent.json`, `eval_set.json`, `eval_generation_prompts.md`, `judge_selftest.json`, `iteration_{0..3}.json`, `iterations.json`, `final_results.json`, `holdout_results.json`, `scorecard.md`, `REPORT.md`, and `docs/`.

---

## Known Limitations
- **Lexical Retrieval & Grounding:** BM25 + coverage gating can miss semantic paraphrases; medium-confidence conflict heuristics may occasionally flag non-conflicting numeric spans.
- **Small Holdout Variance:** A ~6-case 20% blind holdout is noisy (a single case flips pass rate by ~17%), which is why `OVERFIT_SUSPECTED` is surfaced transparently rather than hidden.
- **Same-Family Eval Bias:** When `FORGEAI_JUDGE_MODEL` is unset, evaluation falls back to deterministic checks only; setting an independent judge model is recommended for production runs.
