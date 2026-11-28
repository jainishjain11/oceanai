"""Deterministic text helpers shared by retrieval, agent runtime and judge."""
from __future__ import annotations
import re

STOP = set("""a an the of to in on for and or but is are was were be been being it its this that these those
with as by at from about into over under than then so if not no do does did can could should would will
may might must i you we they he she them his her our your their what which who whom whose when where why how
any all some each per also there here according stated say says document documents policy please tell me
many much get got give long need take know want like use""".split())


def stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    elif w.endswith("ed") and len(w) > 4:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w


def canon_num(n: str) -> str:
    try:
        return ("%f" % float(n)).rstrip("0").rstrip(".")
    except ValueError:
        return n


def tokenize(text: str) -> list[str]:
    text = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
    out = []
    for w in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text):
        if w in STOP:
            continue
        out.append(canon_num(w) if w[0].isdigit() and re.fullmatch(r"\d+(?:\.\d+)?", w) else stem(w))
    return out


def norm(s: str) -> str:
    s = re.sub(r"(?<=\d),(?=\d)", "", s.lower())
    s = re.sub(r"[^a-z0-9.]+", " ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def numbers(s: str) -> list[str]:
    return [canon_num(n) for n in re.findall(r"\d+(?:\.\d+)?", norm(s))]


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if p and p.strip()]


def fact_in_text(fact: str, text: str) -> bool:
    """Deterministic fact check: exact (normalised) substring, else strict token recall
    with the requirement that every number in the fact appears in the text."""
    f, t = norm(fact), norm(text)
    if not f:
        return False
    if f" {f} " in f" {t} ":
        return True
    nums = numbers(f)
    if nums and not set(nums) <= set(numbers(t)):
        return False
    ft = set(tokenize(f))
    if not ft:
        return False
    return len(ft & set(tokenize(t))) / len(ft) >= 0.8


def grounding(answer: str, context: str, sent_thresh: float = 0.6, doc_thresh: float = 0.8):
    """Sentence-level support of an answer by its context. Returns (grounded, unsupported)."""
    ctx_tok, ctx_num = set(tokenize(context)), set(numbers(context))
    sents = sentences(answer)
    if not sents:
        return False, []
    unsupported = []
    for s in sents:
        toks = set(tokenize(s))
        if not toks:
            continue
        ratio = len(toks & ctx_tok) / len(toks)
        if ratio < sent_thresh or not set(numbers(s)) <= ctx_num:
            unsupported.append(s)
    return (1 - len(unsupported) / len(sents)) >= doc_thresh, unsupported
