# ForgeAI — Zero-Trust Agent Factory: scorecard

## Optimisation split (80%)
| iter | pass rate | mean score | failures before | changes | reverted | judge canary |
|---|---|---|---|---|---|---|
| 0 | 26% | 0.326 | - | - | - | ok |
| 1 | 35% | 0.348 | {'prompt_defect': 5, 'retrieval_miss': 2, 'wrong_refusal': 5, 'hallucination': 5} | prompt.learned_rules; retrieval.min_coverage; prompt.learned_rules | False | ok |
| 2 | 30% | 0.304 | {'prompt_defect': 6, 'retrieval_miss': 2, 'wrong_refusal': 3, 'hallucination': 4} | prompt.learned_rules; retrieval.min_coverage; prompt.learned_rules | True | ok |

## Blind holdout (20%, n=6; never used for tuning)
| pass | pass rate | mean score | judge canary |
|---|---|---|---|
| baseline (v0) | 67% | 0.667 | ok |
| final | 50% | 0.5 | ok |

Opt gain +9% vs holdout gain -17% -> **OVERFIT_SUSPECTED** (optimisation gains did not transfer to the blind holdout)

Flags: none
