import pytest
from forgeai.textutil import fact_in_text, grounding, tokenize, numbers
from forgeai.tools import calculator, safe_eval
from forgeai.llm import extract_json
from forgeai.docs import load_folder, chunk_documents
from forgeai.retrieval import Index
import os

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "hr")


def test_calculator_correct_and_safe():
    assert safe_eval("12*45.5") == 546
    assert "546" in calculator({}, "12*45.5")
    for evil in ["__import__('os').system('ls')", "9**9**9", "open('x')"]:
        assert "error" in calculator({}, evil)


def test_extract_json_messy():
    assert extract_json('Sure! ```json\n{"a": [1,2]}\n``` hope that helps') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_fact_matching_numbers_strict():
    assert fact_in_text("28 days", "Staff receive 28 days of leave")
    assert not fact_in_text("28 days", "Staff receive 25 days of leave")   # wrong number must fail
    assert fact_in_text("1,500", "cost is 1500 USD")
    assert fact_in_text("medical certificate", "A medical certificate is required")


def test_grounding_detects_fabrication():
    ctx = "Staff receive 28 days of paid annual leave per year."
    assert grounding("Staff receive 28 days of paid annual leave.", ctx)[0]
    ok, bad = grounding("Staff receive 40 days and a company car.", ctx)
    assert not ok and bad


def test_chunking_and_retrieval():
    docs = load_folder(FIX)
    chunks = chunk_documents(docs, 40, 10)
    assert len(chunks) > 2 and all(c.doc for c in chunks)
    idx = Index(chunks)
    top = idx.search("how many days of annual leave", 2)[0]
    assert top.chunk.doc == "leave_policy.txt"
    assert idx.coverage("how many days of annual leave") > 0.6
    assert idx.coverage("who won the football world cup in 1998") < 0.34   # off-topic => low coverage
