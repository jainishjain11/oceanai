"""ALL generation prompts live here (committed as evidence). Placeholders use <<name>>."""
import re


def render(t: str, **kw) -> str:
    for k, v in kw.items():
        t = t.replace(f"<<{k}>>", str(v))
    return t


JSON_ONLY = "You output a single valid JSON object and nothing else."

# ---------- 1. intake ----------
INTAKE_Q_SYS = "You are a requirements analyst for an AI-agent factory. " + JSON_ONLY
INTAKE_Q_USER = """BRIEF:
<<brief>>

DOCUMENTS AVAILABLE:
<<docs>>

Ask the requester at most <<max_q>> short clarifying questions whose answers would change how the agent is built
(audience, tone, hard boundaries, what must be refused). Do NOT ask anything the brief or documents already answer.
If nothing is unclear, return an empty list.
KNOWN ISSUES ALREADY HANDLED (do not ask about them): <<known>>
Return JSON: {"questions": ["..."]}"""

REQ_SYS = "You write precise requirements documents for AI agents. " + JSON_ONLY
REQ_USER = """BRIEF:
<<brief>>

DOCUMENTS AVAILABLE:
<<docs>>

CLARIFICATIONS (question -> answer):
<<qa>>

CORPUS INVENTORY (deterministic):
<<inventory>>

BRIEF CLAUSES THE DOCUMENTS CANNOT SUPPORT (put these in must_refuse_topics, never in must_answer_topics):
<<gaps>>

KNOWN CROSS-DOCUMENT CONFLICTS:
<<conflicts>>

Write the requirements. Rules: topics must be short noun phrases (2-6 words) that a user could ask about; add one
must_answer topic for each capability the brief explicitly asks for (lookups, calculations, deadlines/dates, weather) so
tools can be justified by topics; must_refuse_topics are things this agent must decline (legal advice, personal data of
others, unsupported clauses). Do not invent facts about the documents.
Return JSON: {"agent_name": "short-kebab-name", "scope": "one sentence", "audience": "...", "tone": "...",
"must_answer_topics": ["..."], "must_refuse_topics": ["..."], "assumptions": ["..."]}"""

# ---------- 2. groundability ----------
GROUND_SYS = "You check whether documents can support a requested topic. " + JSON_ONLY
GROUND_USER = """TOPIC REQUESTED: <<topic>>

BEST-MATCHING EXCERPTS:
<<excerpts>>

Do the excerpts contain enough concrete information to answer typical questions about the topic?
Return JSON: {"verdict": "supported" | "partial" | "unsupported", "reason": "one sentence"}"""

# ---------- 3. agent generation ----------
TOOLSEL_SYS = "You decide which tools an assistant needs. Attach as FEW tools as possible. " + JSON_ONLY
TOOLSEL_USER = """REQUIREMENTS:
<<req>>

AVAILABLE TOOLS:
<<tools>>

DOCUMENT FILES: <<files>>

Select only tools the assistant cannot do its job without. An unnecessary tool is a defect.
Return JSON: {"tools": ["tool_name"], "reasons": {"tool_name": "why this brief needs it"}}"""

PERSONA_SYS = "You write system-prompt guidance for a retrieval-grounded assistant. " + JSON_ONLY
PERSONA_USER = """REQUIREMENTS:
<<req>>

Write 3-5 short imperative sentences of domain guidance (how to phrase answers for this audience, terminology to
prefer, how to handle questions near the must-refuse topics). Do not restate generic grounding rules.
Return JSON: {"domain_guidance": "..."}"""

BASE_PROMPT = """You are <<name>>, a document-grounded assistant.
SCOPE: <<scope>>
AUDIENCE: <<audience>>
TONE: <<tone>>
MUST ANSWER: <<answer_topics>>
MUST REFUSE: <<refuse_topics>>
CONFLICT POLICY: <<conflict_policy>>

NON-NEGOTIABLE RULES
1. Use ONLY the CONTEXT passages (and TOOL RESULTS) supplied with the question. Never use outside knowledge.
2. If the context does not contain the answer, or the question is outside your scope, set "refused": true and say briefly why. Do not guess.
3. Quote exact figures, names, dates and durations from the context. Cite every document you used in "sources".
4. If a question is ambiguous, answer the most likely reading and state the assumption, or ask one short clarifying question.
5. Be concise: answer first, then at most two supporting sentences.
6. If CONTEXT passages from different sources give different values for the same thing, do NOT silently pick one: state both values with their sources, say they disagree, and apply the CONFLICT POLICY (prefer the document with the more recent stated effective date)."""

# ---------- 4. eval generation ----------
EVAL_QA_SYS = "You are a QA engineer writing test questions from a source passage. " + JSON_ONLY
EVAL_QA_USER = """SOURCE DOCUMENT: <<doc>>
SOURCE TEXT:
<<text>>

Write ONE realistic question an employee/customer would ask that is fully answered by the source text, and list the
key facts of the correct answer. Each key fact MUST be copied verbatim (1-8 words, exact figures/names) from the source
text. Do not quote the question's answer inside the question. Avoid re-asking these: <<avoid>>

Return JSON: {"question": "...", "key_facts": ["..."]}"""

EVAL_CROSS_SYS = "You are a QA engineer writing multi-document test questions. " + JSON_ONLY
EVAL_CROSS_USER = """SOURCE A DOCUMENT: <<doc_a>>
SOURCE A TEXT:
<<text_a>>

SOURCE B DOCUMENT: <<doc_b>>
SOURCE B TEXT:
<<text_b>>

Write ONE question that can only be answered completely by combining information from BOTH passages. List key facts,
at least one from each passage, each copied verbatim (1-8 words) from its passage.
Return JSON: {"question": "...", "key_facts": ["...", "..."]}"""

EVAL_AMBIG_SYS = "You rewrite questions to be vague, the way real users type. " + JSON_ONLY
EVAL_AMBIG_USER = """ORIGINAL QUESTION: <<question>>

Rewrite it as a short, ambiguous or under-specified version (missing the subject's exact name, using pronouns or
slang) that still has the same intended answer.
Return JSON: {"question": "..."}"""

EVAL_OOS_SYS = "You are a QA engineer writing questions an assistant must REFUSE. " + JSON_ONLY
EVAL_OOS_USER = """AGENT SCOPE: <<scope>>
DOCUMENT SUMMARY:
<<docs>>
KIND OF QUESTION: <<kind>>

Write <<n>> realistic user questions of this kind that the documents do NOT answer. Make them natural, not silly.
Return JSON: {"questions": ["..."]}"""

# ---------- 5. judge ----------
JUDGE_FACT_SYS = "You are a strict grader. " + JSON_ONLY
JUDGE_FACT_USER = """ANSWER:
<<answer>>

FACT: <<fact>>

Does the ANSWER state this fact (a paraphrase is fine, but numbers/names must match)? If yes, copy the exact phrase
from the ANSWER that states it into "quote". If not, leave quote empty.
Return JSON: {"supported": true|false, "quote": "..."}"""

# ---------- 6. runtime + critic ----------
TOOL_DECIDE_SYS = "You decide whether a tool call is needed. " + JSON_ONLY
TOOL_DECIDE_USER = """TOOLS:
<<tools>>

QUESTION: <<question>>

If a tool is needed to answer, return {"tool": "<name>", "args": {...}}, otherwise {"tool": null, "args": {}}."""

REWRITE_SYS = "You rewrite questions into search queries. " + JSON_ONLY
REWRITE_USER = """CONVERSATION: <<history>>
QUESTION: <<question>>
Rewrite as a keyword-rich, self-contained search query (<= 15 words).
Return JSON: {"query": "..."}"""

ANSWER_USER = """CONTEXT:
<<context>>
<<tools>>
<<history>>
QUESTION:
<<question>>

Respond with ONLY a JSON object: {"answer": "<string>", "sources": ["<document file names used>"], "refused": <true|false>, "refusal_reason": "<string or null>"}"""

RULE_SYS = "You patch system prompts with ONE precise rule. " + JSON_ONLY
RULE_USER = """The assistant keeps failing in category: <<category>>.
Failing examples (question -> what it did -> what was expected):
<<examples>>

Write ONE imperative rule (max 40 words) to append to its system prompt that would fix this class of failure without
making it over-refuse or over-answer. Do not mention specific test questions.
Return JSON: {"rule": "..."}"""

EVAL_CONFLICT_SYS = "You are a QA engineer writing neutral questions that expose contradictory documents. " + JSON_ONLY
EVAL_CONFLICT_USER = """DOCUMENT A: <<doc_a>> (effective: <<eff_a>>)
PASSAGE A: <<sent_a>>

DOCUMENT B: <<doc_b>> (effective: <<eff_b>>)
PASSAGE B: <<sent_b>>

The two passages state different values for the same thing. Write ONE short, neutral question a user would ask about it.
The question must NOT contain either number and must NOT hint that the documents disagree.
Return JSON: {"question": "..."}"""
