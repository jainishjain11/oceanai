"""Synthesise the two demo document sets (prompts committed here as required).
Usage: python scripts/synthesize_docs.py --model qwen2.5:7b-instruct   (needs a local Ollama)
The spares catalogue CSV is generated deterministically (seeded) so prices are internally consistent."""
import argparse, csv, os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from forgeai.llm import LLM

HR_PROMPTS = {
    "leave_policy.md": "Write a realistic 450-word HR leave policy for a shipping company's shore staff. Include exact numbers: annual leave days, carry-over limit, notice period, sick leave pay tiers, medical-certificate rule, parental leave weeks. Use headed sections, no placeholders.",
    "code_of_conduct.md": "Write a realistic 400-word code of conduct and expenses policy for a shipping company's shore staff: gifts limit in USD, harassment reporting channel, remote-work days, meal allowance, receipt deadline. Exact numbers, headed sections.",
    "travel_and_expenses.md": "Write a realistic 350-word business-travel policy for shore staff of a shipping company: booking rules, class of travel by flight duration, hotel cap per night in USD, approval thresholds, reimbursement timelines. Exact numbers.",
}
SUPPLIER_PROMPTS = {
    "supplier_terms_marinepro.md": "Write a realistic 350-word supplier terms document from 'MarinePro Supplies' for a ship-spares buyer: payment terms days, lead times by category in days, minimum order value in USD, return window, warranty months, bulk discount tiers. Exact numbers.",
    "supplier_terms_oceanparts.md": "Write a realistic 350-word supplier terms document from 'OceanParts Ltd' for ship spares: payment terms, express shipping surcharge percent, lead times, warranty, hazardous-goods handling rules. Exact numbers, different from other suppliers.",
}


def csv_catalogue(path, n=60, seed=3):
    rng = random.Random(seed)
    cats = {"Filter": ["Fuel", "Lube oil", "Air"], "Gasket": ["Cylinder head", "Manifold", "Flange"],
            "Pump": ["Bilge", "Fuel transfer", "Seawater"], "Seal": ["Shaft", "O-ring", "Mechanical"]}
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "description", "category", "supplier", "unit_price_usd", "stock", "lead_time_days"])
        for i in range(n):
            c = rng.choice(list(cats)); d = rng.choice(cats[c])
            w.writerow([f"SP-{1000+i}", f"{d} {c.lower()} type {rng.randint(1,9)}", c,
                        rng.choice(["MarinePro Supplies", "OceanParts Ltd"]), round(rng.uniform(8, 900), 2),
                        rng.randint(0, 40), rng.choice([3, 5, 7, 14, 21, 30])])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", default="qwen2.5:7b-instruct")
    ap.add_argument("--out", default="examples"); a = ap.parse_args()
    llm = LLM(a.model, timeout=300)
    for folder, prompts in (("hr_docs", HR_PROMPTS), ("spares_docs", SUPPLIER_PROMPTS)):
        os.makedirs(os.path.join(a.out, folder), exist_ok=True)
        for name, pr in prompts.items():
            open(os.path.join(a.out, folder, name), "w").write(llm.chat("You write realistic corporate documents.", pr, temperature=0.7))
    csv_catalogue(os.path.join(a.out, "spares_docs", "spares_catalogue.csv"))


if __name__ == "__main__":
    main()
