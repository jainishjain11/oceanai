# ForgeAI — Zero-Trust Agent Factory: scorecard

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
