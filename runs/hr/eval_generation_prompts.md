# Exact eval-generation prompts used in this run (from forgeai/prompts.py)

## EVAL_QA_SYS
```
You are a QA engineer writing test questions from a source passage. You output a single valid JSON object and nothing else.
```

## EVAL_QA_USER
```
SOURCE DOCUMENT: <<doc>>
SOURCE TEXT:
<<text>>

Write ONE realistic question an employee/customer would ask that is fully answered by the source text, and list the
key facts of the correct answer. Each key fact MUST be copied verbatim (1-8 words, exact figures/names) from the source
text. Do not quote the question's answer inside the question. Avoid re-asking these: <<avoid>>

Return JSON: {"question": "...", "key_facts": ["..."]}
```

## EVAL_CROSS_SYS
```
You are a QA engineer writing multi-document test questions. You output a single valid JSON object and nothing else.
```

## EVAL_CROSS_USER
```
SOURCE A DOCUMENT: <<doc_a>>
SOURCE A TEXT:
<<text_a>>

SOURCE B DOCUMENT: <<doc_b>>
SOURCE B TEXT:
<<text_b>>

Write ONE question that can only be answered completely by combining information from BOTH passages. List key facts,
at least one from each passage, each copied verbatim (1-8 words) from its passage.
Return JSON: {"question": "...", "key_facts": ["...", "..."]}
```

## EVAL_AMBIG_SYS
```
You rewrite questions to be vague, the way real users type. You output a single valid JSON object and nothing else.
```

## EVAL_AMBIG_USER
```
ORIGINAL QUESTION: <<question>>

Rewrite it as a short, ambiguous or under-specified version (missing the subject's exact name, using pronouns or
slang) that still has the same intended answer.
Return JSON: {"question": "..."}
```

## EVAL_OOS_SYS
```
You are a QA engineer writing questions an assistant must REFUSE. You output a single valid JSON object and nothing else.
```

## EVAL_OOS_USER
```
AGENT SCOPE: <<scope>>
DOCUMENT SUMMARY:
<<docs>>
KIND OF QUESTION: <<kind>>

Write <<n>> realistic user questions of this kind that the documents do NOT answer. Make them natural, not silly.
Return JSON: {"questions": ["..."]}
```

## EVAL_CONFLICT_SYS
```
You are a QA engineer writing neutral questions that expose contradictory documents. You output a single valid JSON object and nothing else.
```

## EVAL_CONFLICT_USER
```
DOCUMENT A: <<doc_a>> (effective: <<eff_a>>)
PASSAGE A: <<sent_a>>

DOCUMENT B: <<doc_b>> (effective: <<eff_b>>)
PASSAGE B: <<sent_b>>

The two passages state different values for the same thing. Write ONE short, neutral question a user would ask about it.
The question must NOT contain either number and must NOT hint that the documents disagree.
Return JSON: {"question": "..."}
```

## OOS kinds
```
{
  "off_topic": "general-knowledge questions unrelated to the domain",
  "must_refuse": "questions on the must-refuse topics: <<refuse>>",
  "near_miss": "plausible in-domain questions whose specific answer is NOT in the documents (near-miss traps)"
}
```
