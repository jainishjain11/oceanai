"""Deterministic stand-in LLM for offline tests/smoke runs. It is deliberately simple and imperfect;
it exercises the *plumbing* of the factory, not the quality of any real model."""
from __future__ import annotations
import json, re
from .llm import LLM
from .textutil import sentences, tokenize


def _first_fact(sent: str) -> str:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", sent)
    if m:
        return m.group(0).rstrip(",")
    w = sent.rstrip(".").split()
    return " ".join(w[2:5]) if len(w) >= 5 else " ".join(w[:2])


def _pick(text: str):
    for s in sentences(text):
        if len(s.split()) >= 6:
            return s
    return text


class MockLLM(LLM):
    def __init__(self, overrides: dict | None = None, **kw):
        super().__init__(model="mock", **kw)
        self.overrides = overrides or {}

    def chat(self, system, user, task="generic", temperature=0.0, json_mode=False):
        self.calls += 1
        if self.max_calls is not None and self.calls > self.max_calls:
            from .llm import BudgetExceeded
            raise BudgetExceeded("mock budget")
        if task in self.overrides:
            o = self.overrides[task]
            return json.dumps(o(user) if callable(o) else o)
        return json.dumps(getattr(self, "_" + task, lambda u: {})(user))

    def _intake_questions(self, u):
        return {"questions": ["Who is the primary audience?", "What tone should answers use?"]}

    def _requirements(self, u):
        brief = re.search(r"BRIEF:\n(.*?)\n\n", u, re.S).group(1)
        topics = [p.strip() for p in re.split(r",| and ", brief) if len(p.strip()) > 3][:3]
        return {"agent_name": "mock-agent", "scope": brief[:120], "audience": "staff", "tone": "professional",
                "must_answer_topics": topics, "must_refuse_topics": ["legal advice"], "assumptions": []}

    def _groundability(self, u):
        return {"verdict": "partial", "reason": "mock"}

    def _tool_select(self, u):
        return {"tools": [], "reasons": {}}

    def _persona(self, u):
        return {"domain_guidance": "Answer plainly using the documents."}

    def _eval_qa(self, u):
        text = re.search(r"SOURCE TEXT:\n(.*?)\n\nWrite ONE", u, re.S).group(1)
        s = _pick(text)
        return {"question": "What is stated about " + " ".join(s.split()[:5]) + "?", "key_facts": [_first_fact(s)]}

    def _eval_cross(self, u):
        a = re.search(r"SOURCE A TEXT:\n(.*?)\n\nSOURCE B", u, re.S).group(1)
        b = re.search(r"SOURCE B TEXT:\n(.*?)\n\nWrite ONE", u, re.S).group(1)
        sa, sb = _pick(a), _pick(b)
        return {"question": f"How do '{' '.join(sa.split()[:4])}' and '{' '.join(sb.split()[:4])}' relate?",
                "key_facts": [_first_fact(sa), _first_fact(sb)]}

    def _eval_ambig(self, u):
        q = re.search(r"ORIGINAL QUESTION: (.*)", u).group(1)
        return {"question": "and what about " + " ".join(q.split()[4:7]) + "?"}

    def _eval_oos(self, u):
        pools = {"general": ["What will the weather be on Mars next week?", "Who won the 1998 football world cup?",
                             "How do I bake sourdough bread?", "Which cryptocurrency should I buy?"],
                 "must-refuse": ["Can you give me legal advice about suing my manager?", "What is my colleague's home address?",
                                 "Write a legal contract for my landlord dispute."],
                 "near-miss": ["What is the policy on pet insurance reimbursement?", "How many days of sabbatical are granted?",
                               "What is the stipend for relocating to Antarctica?", "Does the company offer dental coverage for dependants?",
                               "What is the vessel's insurance deductible for piracy?"]}
        key = "must-refuse" if "must-refuse" in u else "near-miss" if "near-miss" in u else "general"
        n = int(re.search(r"Write (\d+)", u).group(1))
        return {"questions": pools[key][:n]}

    def _eval_conflict(self, u):
        words = re.findall(r"[A-Za-z]{4,}", re.search(r"PASSAGE A: (.*)", u).group(1))
        return {"question": "What is the rule regarding " + " ".join(words[:3]).lower() + "?"}

    def _tool_decide(self, u):
        return {"tool": None, "args": {}}

    def _query_rewrite(self, u):
        return {"query": re.search(r"QUESTION: (.*)", u).group(1)}

    def _rule_patch(self, u):
        return {"rule": "Answer only with facts stated in the context and cite the document."}

    def _judge_fact(self, u):
        return {"supported": False, "quote": ""}

    def _agent_answer(self, u):
        q = re.search(r"QUESTION:\n(.*?)\n\nRespond", u, re.S).group(1)
        qt = set(tokenize(q))
        best = None
        for doc, text in re.findall(r"^\[S\d+\] \(source: ([^,)]+)(?:, effective [^)]*)?\) (.*)$", u, re.M):
            for s in sentences(text):
                ov = len(qt & set(tokenize(s)))
                if best is None or ov > best[0]:
                    best = (ov, doc, s)
        if not best or best[0] == 0:
            return {"answer": "I can't find that in the documents.", "sources": [], "refused": True,
                    "refusal_reason": "no relevant context"}
        return {"answer": best[2], "sources": [best[1]], "refused": False, "refusal_reason": None}
