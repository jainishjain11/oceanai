import pytest
from conftest import HR
from forgeai.textutil import fact_in_text, grounding
from forgeai.tools import calculator, safe_eval, REGISTRY, evidence
from forgeai.llm import extract_json
from forgeai.docs import load_folder, chunk_documents
from forgeai.retrieval import Index


def test_registry_has_the_four_required_tools():
    assert set(REGISTRY) == {"csv_lookup", "calculator", "weather_forecast", "current_date"}
    assert "open-meteo" in REGISTRY["weather_forecast"].fn.__code__.co_consts.__str__()


def test_calculator_correct_and_safe():
    assert safe_eval("12*45.5") == 546 and "546" in calculator({}, "12*45.5")
    for evil in ["__import__('os').system('ls')", "9**9**9", "open('x')"]:
        assert "error" in calculator({}, evil)


def test_tool_triggers_use_word_boundaries():
    assert evidence(REGISTRY["weather_forecast"], "weather at the port")
    assert not evidence(REGISTRY["weather_forecast"], "open the window")        # 'wind' inside 'window'
    assert not evidence(REGISTRY["calculator"], "annual leave and sick pay")


def test_extract_json_messy():
    assert extract_json('Sure! ```json\n{"a": [1,2]}\n``` ok') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("no json")


def test_fact_matching_numbers_strict_and_canonical():
    assert fact_in_text("28 days", "Staff receive 28 days of leave")
    assert not fact_in_text("28 days", "Staff receive 25 days of leave")
    assert fact_in_text("338.0 usd", "The price is USD 338.00")                  # 338.0 == 338.00
    assert fact_in_text("1,500", "cost is 1500 USD")


def test_grounding_detects_fabrication():
    ctx = "Staff receive 28 days of paid annual leave per year."
    assert grounding("Staff receive 28 days of paid annual leave.", ctx)[0]
    ok, bad = grounding("Staff receive 40 days and a company car.", ctx)
    assert not ok and bad


def test_chunking_retrieval_and_coverage_gate():
    idx = Index(chunk_documents(load_folder(HR), 60, 10))
    assert idx.search("how many days of annual leave", 2)[0].chunk.doc in ("leave_policy.md", "employee_handbook_2023.md")
    assert idx.coverage("how many days of annual leave do staff get") > 0.6
    assert idx.coverage("who won the football world cup in 1998") < 0.34


def test_pdf_loading_and_unwrapping():
    from conftest import SPARES
    docs = {d.name: d for d in load_folder(SPARES)}
    assert docs["supplier_terms_marinepro.pdf"].kind == "text"
    assert "Payment is due within 30 days of invoice date." in docs["supplier_terms_marinepro.pdf"].text
    assert docs["spares_catalogue.csv"].kind == "csv"
