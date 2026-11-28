# Demo briefs (two deliberately different runs)

## Run A: HR policy assistant (prose documents, NO tools expected)
Brief: "I need an assistant that answers HR policy questions for shore staff: leave, sick pay, remote work, expenses."
Docs:  examples/hr_docs/   (3 synthesised policy documents)
Run:   python -m forgeai build --brief "<brief>" --docs examples/hr_docs --out runs/hr --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto

## Run B: Ship-spares procurement assistant (CSV + supplier terms, csv_lookup + calculator expected, NO weather)
Brief: "An assistant for the procurement team that finds spare parts, quotes totals for quantities, and explains supplier payment terms and lead times. It must also be able to tell me about dental insurance claims."   <- deliberate ungrounded request to exercise the groundability guard
Docs:  examples/spares_docs/
Run:   python -m forgeai build --brief "<brief>" --docs examples/spares_docs --out runs/spares --model qwen2.5:3b-instruct --judge-model llama3.2:3b --auto
