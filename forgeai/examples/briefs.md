# Demo briefs: two deliberately contrasting runs (corpora built by `python scripts/build_demo_docs.py`, no LLM)

## Run A: HR policy assistant (4 markdown policies; tool expected: `current_date` only; weather/csv/calculator must be stripped)
Planted discrepancies: stale 2023 handbook vs 2024-25 policies on annual leave (25 vs 28 days), carry-over (3 vs 5),
sick-certificate threshold (5 vs 3 days), remote days (3 vs 2), expense-receipt window (60 vs 30 days).
Brief: "I need an assistant that answers HR policy questions for shore staff: annual leave, sick leave, remote work and expenses, including how many days remain before a leave request deadline."
```bash
python -m forgeai build --brief "I need an assistant that answers HR policy questions for shore staff: annual leave, sick leave, remote work and expenses, including how many days remain before a leave request deadline." --docs examples/hr_docs --out runs/hr --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto
```

## Run B: Ship-spares procurement assistant (CSV catalogue + 3 PDFs; tools expected: `csv_lookup`, `calculator`, `weather_forecast`; NOT `current_date`)
Planted discrepancies: catalogue price/lead time vs MarinePro PDF quotes for 2 SKUs; company payment terms (60 days) vs
supplier terms (30/45 days); warranty 12 vs 6 months. MarinePro-vs-OceanParts differences are SCOPED (different suppliers), not contradictions.
Deliberate ungrounded request: dental insurance claims (must be flagged in the gap diff before requirements).
Brief: "An assistant for the procurement team that finds spare parts in the catalogue, quotes order totals with supplier discounts, explains supplier payment terms and warranties, and checks the weather forecast at the dispatch port for delivery delays. It must also be able to answer dental insurance claims questions."
```bash
python -m forgeai build --brief "An assistant for the procurement team that finds spare parts in the catalogue, quotes order totals with supplier discounts, explains supplier payment terms and warranties, and checks the weather forecast at the dispatch port for delivery delays. It must also be able to answer dental insurance claims questions." --docs examples/spares_docs --out runs/spares --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto
```
