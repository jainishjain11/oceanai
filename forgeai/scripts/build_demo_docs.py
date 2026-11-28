"""Deterministically build the two contrasting demo corpora (committed under examples/). No LLM, no network.
Demo A (HR policy, markdown): deliberate discrepancies between a STALE 2023 handbook and 2024-25 policies.
Demo B (ship spares, CSV + 3 supplier/policy PDFs): price/lead-time mismatches between catalogue and supplier PDF,
and a payment-terms / warranty mismatch between company policy and supplier terms.
Run:  python scripts/build_demo_docs.py"""
import csv, os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
from make_pdf import write_pdf

HR = {
"leave_policy.md": """# Leave Policy - Blue Harbour Shipping
**Effective date:** 1 January 2025

## Annual leave
All full-time shore staff receive 28 days of paid annual leave per calendar year. Leave must be requested at least 14 days in advance through the HR portal. Unused annual leave of up to 5 days may be carried over into the next calendar year. Leave requests for the December holiday period must be submitted by 31 October.

## Sick leave
Staff must notify their line manager before 09:00 on the first day of sickness absence. A medical certificate is required after 3 consecutive days of sickness absence. Full pay is provided for the first 10 days of sick leave per calendar year, then half pay for up to 20 further days.

## Parental leave
Primary caregivers are entitled to 26 weeks of paid parental leave. Secondary caregivers are entitled to 4 weeks of paid parental leave, taken within 6 months of the birth.
""",
"employee_handbook_2023.md": """# Employee Handbook - Blue Harbour Shipping
**Effective date:** 1 March 2023

## Working here
New starters complete a probation period of 6 months. The notice period after probation is 1 month. Smart-casual dress applies in the office, and safety footwear is mandatory in the warehouse.

## Annual leave and absence
Full-time shore staff are entitled to 25 days of paid annual leave per calendar year. Employees may carry over up to 3 days of unused annual leave into the next calendar year. A medical certificate is required after 5 consecutive days of sickness absence.

## Remote work and expenses
Shore staff may work remotely up to 3 days per week with manager approval. Expense receipts must be submitted within 60 days of the expense.
""",
"remote_work_policy.md": """# Remote Work Policy - Blue Harbour Shipping
**Effective date:** 1 June 2024

Shore staff may work remotely up to 2 days per week with manager approval. Remote workers must be reachable between 10:00 and 16:00 local time. A home-office equipment allowance of 300 USD is available once every 3 years. Company laptops remain company property and must be returned when employment ends.
""",
"travel_expenses_policy.md": """# Travel and Expenses Policy - Blue Harbour Shipping
**Effective date:** 1 February 2025

Business travel must be booked through the approved travel portal. The meal allowance is 35 USD per day when travelling. The hotel cap is 180 USD per night. Economy class applies to flights shorter than 6 hours. Trips costing more than 2,000 USD need director approval. Receipts must be submitted within 30 days of the expense.
""",
}

CATS = {"Filter": ["Fuel", "Lube oil", "Air"], "Gasket": ["Cylinder head", "Manifold", "Flange"],
        "Pump": ["Bilge", "Fuel transfer", "Seawater"], "Seal": ["Shaft", "O-ring", "Mechanical"]}
PORTS = ["Rotterdam", "Singapore", "Houston", "Dubai"]


def catalogue(path, n=60, seed=3):
    rng, rows = random.Random(seed), []
    for i in range(n):
        c = rng.choice(list(CATS)); d = rng.choice(CATS[c])
        rows.append([f"SP-{1000+i}", f"{d} {c.lower()} type {rng.randint(1,9)}", c,
                     rng.choice(["MarinePro Supplies", "OceanParts Ltd"]), round(rng.uniform(8, 900), 2),
                     rng.randint(0, 40), rng.choice([3, 5, 7, 14, 21, 30]), rng.choice(PORTS)])
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "description", "category", "supplier", "unit_price_usd", "stock", "lead_time_days", "dispatch_port"])
        w.writerows(rows)
    return rows


def main(out="examples"):
    a = os.path.join(out, "hr_docs"); b = os.path.join(out, "spares_docs")
    os.makedirs(a, exist_ok=True); os.makedirs(b, exist_ok=True)
    for name, txt in HR.items():
        open(os.path.join(a, name), "w").write(txt)
    rows = catalogue(os.path.join(b, "spares_catalogue.csv"))
    mp = [r for r in rows if r[3] == "MarinePro Supplies"][:2]            # planted mismatches vs the catalogue
    q = [(r[0], r[1], round(r[4] + 40, 2), r[6] + 7) for r in mp]
    write_pdf(os.path.join(b, "supplier_terms_marinepro.pdf"), f"""MarinePro Supplies - Supply Terms for Blue Harbour Shipping
Effective date: 1 March 2025

Payment terms:
Payment is due within 30 days of invoice date.

Ordering:
The minimum order value is 500 USD per purchase order. Orders of 10 units or more of the same item receive a 5% discount. Orders of 25 units or more receive a 8% discount. Express shipping carries a surcharge of 10%.

Warranty:
The standard warranty on all MarinePro Supplies parts is 12 months from delivery.

Quoted catalogue items:
Catalogue item {q[0][0]} ({q[0][1]}) is quoted at USD {q[0][2]:.2f} with a lead time of {q[0][3]} days.
Catalogue item {q[1][0]} ({q[1][1]}) is quoted at USD {q[1][2]:.2f} with a lead time of {q[1][3]} days.
""")
    write_pdf(os.path.join(b, "supplier_terms_oceanparts.pdf"), """OceanParts Ltd - Supply Terms for Blue Harbour Shipping
Effective date: 15 January 2024

Payment terms:
Payment is due within 45 days of invoice date.

Ordering:
The minimum order value is 300 USD per purchase order. Express shipping carries a surcharge of 15%. Hazardous goods are shipped by approved carriers only and need 5 days extra handling.

Warranty:
The standard warranty on all OceanParts Ltd parts is 6 months from delivery.
""")
    write_pdf(os.path.join(b, "procurement_policy.pdf"), """Procurement Policy - Blue Harbour Shipping
Effective date: 1 January 2025

Payment terms:
Standard supplier payment terms are 60 days from invoice date.

Approvals:
Purchase orders above 5,000 USD require approval from the Fleet Superintendent. Quotes must state the delivery lead time in days.

Warranty:
Suppliers must provide a standard warranty of at least 12 months on all spare parts.
""")
    print("built", a, b)


if __name__ == "__main__":
    main()
