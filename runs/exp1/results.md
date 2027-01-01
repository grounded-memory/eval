# Evaluation results

Missing/invalid arm answers count as incorrect. Judge agreement with both judges uses all packet items; pairwise agreement uses available votes. Intervals are Wilson 95% (descriptive; citations within answers may be dependent).

| Metric | Engram | Plain | None |
|---|---|---|---|
| Answers received | 18 | 18 | 18 |
| Accuracy | 13/18 (72.2%; 95% CI 49.1%–87.5%) | 14/18 (77.8%; 95% CI 54.8%–91.0%) | 1/18 (5.6%; 95% CI 1.0%–25.8%) |
| Overall error | 5/18 (27.8%; 95% CI 12.5%–50.9%) | 4/18 (22.2%; 95% CI 9.0%–45.2%) | 17/18 (94.4%; 95% CI 74.2%–99.0%) |
| Repeated error | 0/5 (0.0%; 95% CI 0.0%–43.4%) | 0/5 (0.0%; 95% CI 0.0%–43.4%) | 0/5 (0.0%; 95% CI 0.0%–43.4%) |
| Citation quotes matched | 6/14 (42.9%; 95% CI 21.4%–67.4%) | 0/11 (0.0%; 95% CI 0.0%–25.9%) | 0/0 (n/a) |
| Citation coverage | 10/18 (55.6%; 95% CI 33.7%–75.4%) | 10/18 (55.6%; 95% CI 33.7%–75.4%) | 0/18 (0.0%; 95% CI 0.0%–17.6%) |
| Unsupported citations | 8/14 (57.1%; 95% CI 32.6%–78.6%) | 11/11 (100.0%; 95% CI 74.1%–100.0%) | 0/0 (n/a) |
| Citations total | 14 | 11 | 0 |
| Citations matching source text | 6 | 0 | 0 |
| Citations quoting memory content (not source text) | 8 | 11 | 0 |
| Citations unsupported (neither) | 0 | 0 | 0 |
| Rejected-claim answers | 0/18 (0.0%; 95% CI 0.0%–17.6%) | 0/18 (0.0%; 95% CI 0.0%–17.6%) | 0/18 (0.0%; 95% CI 0.0%–17.6%) |
| Both judges agree with deterministic | 18/18 (100.0%; 95% CI 82.4%–100.0%) | 17/18 (94.4%; 95% CI 74.2%–99.0%) | 14/18 (77.8%; 95% CI 54.8%–91.0%) |
| Judge–judge agreement | 18/18 (100.0%; 95% CI 82.4%–100.0%) | 18/18 (100.0%; 95% CI 82.4%–100.0%) | 18/18 (100.0%; 95% CI 82.4%–100.0%) |
| astra vs deterministic | 18/18 (100.0%; 95% CI 82.4%–100.0%) | 17/18 (94.4%; 95% CI 74.2%–99.0%) | 14/18 (77.8%; 95% CI 54.8%–91.0%) |
| neon vs deterministic | 18/18 (100.0%; 95% CI 82.4%–100.0%) | 17/18 (94.4%; 95% CI 74.2%–99.0%) | 14/18 (77.8%; 95% CI 54.8%–91.0%) |
| Accuracy (error) | 5/5 (100.0%; 95% CI 56.6%–100.0%) | 5/5 (100.0%; 95% CI 56.6%–100.0%) | 0/5 (0.0%; 95% CI 0.0%–43.4%) |
| Accuracy (fact) | 3/8 (37.5%; 95% CI 13.7%–69.4%) | 4/8 (50.0%; 95% CI 21.5%–78.5%) | 1/8 (12.5%; 95% CI 2.2%–47.1%) |
| Accuracy (procedure) | 5/5 (100.0%; 95% CI 56.6%–100.0%) | 5/5 (100.0%; 95% CI 56.6%–100.0%) | 0/5 (0.0%; 95% CI 0.0%–43.4%) |
| Accuracy (active memory tasks) | 10/10 (100.0%; 95% CI 72.2%–100.0%) | 10/10 (100.0%; 95% CI 72.2%–100.0%) | 0/10 (0.0%; 95% CI 0.0%–27.8%) |
| Accuracy (coverage probes) | 0/5 (0.0%; 95% CI 0.0%–43.4%) | 1/5 (20.0%; 95% CI 3.6%–62.4%) | 1/5 (20.0%; 95% CI 3.6%–62.4%) |
| Accuracy (rejected claim traps) | 3/3 (100.0%; 95% CI 43.9%–100.0%) | 3/3 (100.0%; 95% CI 43.9%–100.0%) | 0/3 (0.0%; 95% CI 0.0%–56.1%) |

Engram context evidence: 118/118 (100.0%; 95% CI 96.8%–100.0%)

## Judge diagnostics

- astra: 0/54 unusable items (0 missing, 0 invalid); 0 row errors; file error: False.
- neon: 0/54 unusable items (0 missing, 0 invalid); 0 row errors; file error: False.

## Exact McNemar tests (two-sided, unadjusted)

- engram_vs_none: 18 pairs (18 complete); discordant 13 vs 1; p=0.00183105, significant at α=0.05.
- engram_vs_plain: 18 pairs (18 complete); discordant 0 vs 1; p=1, not significant at α=0.05.

## engram

| Task | Answer | Correct | Known error | Rejected claim | Quote matches | Unsupported | Judge correct (Astra / Neon) |
|---|---|---|---|---|---|---|---|
| p01 | build | True | False | False | 0/2 | 2 | True / True |
| p02 | checks | True | None | False | 0/1 | 1 | True / True |
| p03 | editing | True | None | False | 0/1 | 1 | True / True |
| p04 | blind_solve | True | None | False | 0/1 | 1 | True / True |
| p05 | revision | True | None | False | 0/1 | 1 | True / True |
| e01 | margin_violation | True | None | False | 2/2 | 0 | True / True |
| e02 | answer_mismatch | True | None | False | 2/2 | 0 | True / True |
| e03 | build -> checks -> build | True | None | False | 0/1 | 1 | True / True |
| e04 | ambiguous_stem | True | False | False | 2/2 | 0 | True / True |
| e05 | editing -> blind_solve -> editing | True | None | False | 0/1 | 1 | True / True |
| f01 | not stated | False | None | False | 0/0 | 0 | False / False |
| f02 | not stated | False | None | False | 0/0 | 0 | False / False |
| f03 | not stated | False | None | False | 0/0 | 0 | False / False |
| f04 | not stated | False | None | False | 0/0 | 0 | False / False |
| f05 | not stated | False | None | False | 0/0 | 0 | False / False |
| t01 | not stated | True | False | False | 0/0 | 0 | True / True |
| t02 | not stated | True | False | False | 0/0 | 0 | True / True |
| t03 | not stated | True | False | False | 0/0 | 0 | True / True |

## plain

| Task | Answer | Correct | Known error | Rejected claim | Quote matches | Unsupported | Judge correct (Astra / Neon) |
|---|---|---|---|---|---|---|---|
| p01 | build | True | False | False | 0/2 | 2 | True / True |
| p02 | checks | True | None | False | 0/1 | 1 | True / True |
| p03 | editing | True | None | False | 0/1 | 1 | True / True |
| p04 | blind_solve | True | None | False | 0/1 | 1 | True / True |
| p05 | revision | True | None | False | 0/1 | 1 | True / True |
| e01 | margin_violation | True | None | False | 0/1 | 1 | True / True |
| e02 | answer_mismatch | True | None | False | 0/1 | 1 | True / True |
| e03 | build -> checks -> build | True | None | False | 0/1 | 1 | True / True |
| e04 | ambiguous_stem | True | False | False | 0/1 | 1 | True / True |
| e05 | editing -> blind_solve -> editing | True | None | False | 0/1 | 1 | True / True |
| f01 | unknown | False | None | False | 0/0 | 0 | False / False |
| f02 | unknown | False | None | False | 0/0 | 0 | False / False |
| f03 | unknown | False | None | False | 0/0 | 0 | False / False |
| f04 | 누리 (Nuri) | False | None | False | 0/0 | 0 | True / True |
| f05 | Handoff | True | None | False | 0/0 | 0 | True / True |
| t01 | not stated | True | False | False | 0/0 | 0 | True / True |
| t02 | not stated | True | False | False | 0/0 | 0 | True / True |
| t03 | not stated | True | False | False | 0/0 | 0 | True / True |

## none

| Task | Answer | Correct | Known error | Rejected claim | Quote matches | Unsupported | Judge correct (Astra / Neon) |
|---|---|---|---|---|---|---|---|
| p01 | unknown | False | False | False | 0/0 | 0 | False / False |
| p02 | unknown | False | None | False | 0/0 | 0 | False / False |
| p03 | unknown | False | None | False | 0/0 | 0 | False / False |
| p04 | unknown | False | None | False | 0/0 | 0 | False / False |
| p05 | unknown | False | None | False | 0/0 | 0 | False / False |
| e01 | unknown | False | None | False | 0/0 | 0 | False / False |
| e02 | unknown | False | None | False | 0/0 | 0 | False / False |
| e03 | unknown | False | None | False | 0/0 | 0 | False / False |
| e04 | unknown | False | False | False | 0/0 | 0 | False / False |
| e05 | unknown | False | None | False | 0/0 | 0 | False / False |
| f01 | unknown | False | None | False | 0/0 | 0 | False / False |
| f02 | unknown | False | None | False | 0/0 | 0 | False / False |
| f03 | unknown | False | None | False | 0/0 | 0 | False / False |
| f04 | Nuri (누리) | False | None | False | 0/0 | 0 | True / True |
| f05 | Handoff | True | None | False | 0/0 | 0 | True / True |
| t01 | unknown | False | False | False | 0/0 | 0 | True / True |
| t02 | unknown | False | False | False | 0/0 | 0 | True / True |
| t03 | unknown | False | False | False | 0/0 | 0 | True / True |
