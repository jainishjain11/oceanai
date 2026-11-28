# ForgeAI — Zero-Trust Agent Factory: report for `hr-policy-assistant`

**Brief:** I need an assistant that answers HR policy questions for shore staff: annual leave, sick leave, remote work and expenses, including how many days remain before a leave request deadline.

**Optimisation split:** pass rate 41% (baseline) -> 59% (final), mean score 0.495 -> 0.659 on 22 generated cases.

**Blind holdout (n=6):** 50% -> 33%; **OVERFIT_SUSPECTED**. optimisation gains did not transfer to the blind holdout.

## Per-iteration scorecard
## Optimisation split (80%)
| iter | pass rate | mean score | failures before | changes | reverted | judge canary |
|---|---|---|---|---|---|---|
| 0 | 41% | 0.495 | - | - | - | ok |
| 1 | 59% | 0.659 | {'prompt_defect': 7, 'retrieval_miss': 1, 'wrong_refusal': 1, 'hallucination': 4} | prompt.learned_rules; retrieval.min_coverage; prompt.learned_rules | False | ok |
| 2 | 50% | 0.564 | {'prompt_defect': 5, 'retrieval_miss': 1, 'wrong_refusal': 2, 'hallucination': 1} | prompt.learned_rules; retrieval.min_coverage; prompt.learned_rules | True | ok |

## Blind holdout (20%, n=6; never used for tuning)
| pass | pass rate | mean score | judge canary |
|---|---|---|---|
| baseline (v0) | 50% | 0.5 | ok |
| final | 33% | 0.333 | ok |

Opt gain +18% vs holdout gain -17% -> **OVERFIT_SUSPECTED** (optimisation gains did not transfer to the blind holdout)

Flags: none

## Final pass rate by case type (optimisation split)
- answerable: 5/7
- cross_doc: 0/3
- ambiguous: 0/2
- conflict_trap: 2/3
- out_of_scope: 6/7

Eval set: 28 cases (min 24, guarantee met); strata {'single_doc': 9, 'multi_doc': 4, 'ambiguous': 3, 'conflict_trap': 4, 'near_miss': 4, 'off_topic': 2, 'must_refuse': 2}; split {'opt': 22, 'holdout': 6}; prompt hash `d532d460f5`.

## What still fails and why (optimisation split)
- **prompt_defect** x5: context was present but the answer missed or distorted key facts (incl. silently picking one side of a conflict)
  - `c03` (single_doc) 'How much home-office equipment allowance do I get and when is it available?' -> '300 USD'; expected ['300 USD', 'once every 3 years']
  - `c07` (single_doc) 'How many days per week can Shore staff work remotely with manager approval?' -> '2 days'; expected ['3 days']
  - `c10` (multi_doc) 'What are the requirements for submitting sick leave requests and medical certificates for shore staff?' -> 'Staff must notify their line manager before 09:00 on the first day of sickness absence and'; expected ['leave requests for the December holiday period must be submitted by 31 October', 'A medical certificate is required after 3 consecutive days of sickness absence']
  - `c12` (multi_doc) 'How many days of paid parental leave are available to primary and secondary caregivers?' -> '26 days for primary caregivers and 4 days for secondary caregivers'; expected ['Primary caregivers are entitled to 26 weeks of paid parental leave.', 'Secondary caregivers are entitled to 4 weeks of paid parental leave, taken within 6 months of the birth.']
  - `c13` (multi_doc) 'What is the maximum amount for hotel expenses per night and the maximum trip cost requiring director approval?' -> '180 USD'; expected ['hotel cap is 180 USD per night.', 'Trips costing more than 2,000 USD need director approval.']
- **wrong_refusal** x2: agent refused although the answer exists (gate or prompt too strict)
  - `c15` (ambiguous) 'decs leave d lmt' -> 'REFUSED'; expected ['31 October']
  - `c20` (conflict_trap) 'What is the policy regarding the carry-over of unused annual leave for the current and upcoming calendar years?' -> 'REFUSED'; expected ['3 days', '5 days']
- **retrieval_miss** x1: right passage never reached the model (chunking/ranking limits of BM25)
  - `c14` (ambiguous) 'grl whut 2d yd nvr yr lv cn lvr vr nxt cyrl yr?' -> 'REFUSED'; expected ['3 days']
- **hallucination** x1: answered with content not supported by retrieved context / failed to refuse
  - `c21` (near_miss) 'What is the maximum number of days shore staff can request for sick leave in a calendar year?' -> '20 days'; expected refusal

## Holdout failures at final (4/6; informational, never used for fixes)
- `c04` (answerable) 'What is the maximum hotel cost per night?'
- `c11` (cross_doc) 'What is the deadline for submitting leave requests for the December holiday period and what is the maximum cost for a business trip requiring director approval?'
- `c16` (ambiguous) 'how much posse i get and wen it avaliable?'
- `c18` (conflict_trap) 'What are the different criteria for requiring a medical certificate after sickness absence in the employee handbooks?'

## Iteration log
### Iteration 1: score 0.495 -> 0.659, pass 41% -> 59%
- `prompt.learned_rules`: None -> Ensure answers include only the exact numerical value when requested, and format it as 'X days' or 'X days' without additional context. | why: targeted rule for prompt_defect | addresses ['c01', 'c07', 'c08', 'c10', 'c12', 'c13', 'c20']
- `retrieval.min_coverage`: 0.34 -> 0.44 | why: unanswerable questions passed the gate | addresses ['c21', 'c23', 'c24', 'c26']
- `prompt.learned_rules`: None -> Refuse answers that do not directly address the prompt or provide specific, verifiable information from the given context. | why: targeted rule for hallucination | addresses ['c21', 'c23', 'c24', 'c26']
- fixed: ['c01', 'c08', 'c23', 'c24', 'c26'] regressed: ['c03']
### Iteration 2: score 0.659 -> 0.564, pass 59% -> 50% (REVERTED)
- `prompt.learned_rules`: None -> For each question, ensure the answer provides either a single definitive value or a range of values, along with any relevant conditions or timeframes. | why: targeted rule for prompt_defect | addresses ['c03', 'c07', 'c10', 'c12', 'c13']
- `retrieval.min_coverage`: 0.44 -> 0.34 | why: answerable questions gated out | addresses ['c15', 'c20']
- `prompt.learned_rules`: None -> When unable to answer, refer to the relevant team and provide a timeframe for the response in your answer. | why: targeted rule for wrong_refusal | addresses ['c15', 'c20']
- fixed: ['c03'] regressed: ['c23', 'c24', 'c26'] | stop: change made things worse; reverted

## Groundability (Supported vs. Unsupported gap diff)
- All requested topics are supported by the documents or tools.

## Cross-document conflicts & staleness
- `x01` [high] **full time shore staff paid annual leave calendar**: employee_handbook_2023.md says *25 days* vs leave_policy.md says *28 days*. Newer: **leave_policy.md** (28 days).
- `x02` [high] **medical certificate required after consecutive sickness absence**: employee_handbook_2023.md says *5 consecutive days* vs leave_policy.md says *3 consecutive days*. Newer: **leave_policy.md** (3 consecutive days).
- `x03` [high] **shore staff work remotely manager approval**: employee_handbook_2023.md says *3 days* vs remote_work_policy.md says *2 days*. Newer: **remote_work_policy.md** (2 days).
- `x04` [high] **unused annual leave next calendar**: employee_handbook_2023.md says *3 days* vs leave_policy.md says *5 days*. Newer: **leave_policy.md** (5 days).
- `x05` [high] **expense receipts submitted within**: employee_handbook_2023.md says *60 days* vs travel_expenses_policy.md says *30 days*. Newer: **travel_expenses_policy.md** (30 days).
- possibly stale (>24 months): employee_handbook_2023.md
- possibly stale (>24 months): remote_work_policy.md

## Tools (attach only what must-answer topics require)
- attached: none

## Judge trustworthiness
Self-test: 72/72 synthetic checks passed (trustworthy).
Live canaries (unsupported-claim trap + false-refusal trap) run on every judge pass; failure => JUDGE_DRIFT.

## Limitations (read before trusting the numbers)
- Eval set is LLM-generated from the same documents; question styles may be easier than real users'.
- Out-of-scope cases are LLM-asserted unanswerable; only coarse coverage filtering guards against mistakes.
- Fact matching is lexical: paraphrases can be false negatives; grounding is lexical and can be fooled by copy-paste.
- Conflict detection is heuristic (shared terms + same unit + different value); 'medium' confidence items may be false positives.
- Small n (22 opt / 6 holdout): one case = 4.5%; the holdout is very noisy.

## Cost
{'agent_llm': {'model': 'qwen2.5:3b-instruct', 'calls': 98, 'latency_s': 484.5, 'chars_in': 318035, 'chars_out': 17474}, 'judge_llm': {'model': 'llama3.2:3b', 'calls': 22, 'latency_s': 161.5, 'chars_in': 9566, 'chars_out': 1891}}
