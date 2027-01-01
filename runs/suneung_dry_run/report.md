# SYNTHETIC DRY RUN — harness verification only

No real/private exam content, bot calls, or experimental evidence. All inputs are fabricated.

Phase: pilot; complete pairs: 12/12; analysis: diagnostic_only.

| Arm | Mismatch | Revisions mean (median) | Evidence pass | Evidence verified | Solver agreement | Mean ms | Mean USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| with-memory | 1/12 (8.3%) | 1.000 (1) | 12/12 (100.0%) | 12/12 (100.0%) | 11/12 (91.7%) | 136.50 | 0.00285 |
| without-memory | 5/12 (41.7%) | 2.000 (2) | 12/12 (100.0%) | 12/12 (100.0%) | 8/12 (66.7%) | 116.50 | 0.00255 |
| plain-notes | 2/12 (16.7%) | 1.000 (1) | 11/12 (91.7%) | 11/12 (91.7%) | 11/12 (91.7%) | 121.50 | 0.00265 |

## Adjudicated mismatch causes

| Arm | Cause | Of all items | Of mismatches |
|---|---|---:|---:|
| with-memory | item_error | 1/12 (8.3%) | 1/1 (100.0%) |
| with-memory | answer_key_error | 0/12 (0.0%) | 0/1 (0.0%) |
| with-memory | solver_mistake | 0/12 (0.0%) | 0/1 (0.0%) |
| with-memory | ambiguous_human_review | 0/12 (0.0%) | 0/1 (0.0%) |
| without-memory | item_error | 2/12 (16.7%) | 2/5 (40.0%) |
| without-memory | answer_key_error | 1/12 (8.3%) | 1/5 (20.0%) |
| without-memory | solver_mistake | 1/12 (8.3%) | 1/5 (20.0%) |
| without-memory | ambiguous_human_review | 1/12 (8.3%) | 1/5 (20.0%) |
| plain-notes | item_error | 0/12 (0.0%) | 0/2 (0.0%) |
| plain-notes | answer_key_error | 1/12 (8.3%) | 1/2 (50.0%) |
| plain-notes | solver_mistake | 1/12 (8.3%) | 1/2 (50.0%) |
| plain-notes | ambiguous_human_review | 0/12 (0.0%) | 0/2 (0.0%) |

## Paired comparisons (with-memory minus comparison)

- without-memory (primary comparison, 12 pairs): mismatch Δ -33.3 pp (0/4 one-arm mismatches), exact McNemar p=0.125; revisions Δ -1.000, exact sign-flip p=0.0644531; overhead +20.00 ms, +0.0003 USD.
  Holm-adjusted p: mismatch 0.128906; revisions 0.128906.
- plain-notes (exploratory, 12 pairs): mismatch Δ -8.3 pp (1/2 one-arm mismatches), exact McNemar p=1; revisions Δ +0.000, exact sign-flip p=1; overhead +15.00 ms, +0.0002 USD.

## Stop rules

Status: PAUSE (apply to real runs)
- plain-notes: solver_mistake_over_20_percent
- plain-notes: evidence_verification_below_100_percent
- plain-notes: evidence_grounding_below_100_percent

Imported evidence/adjudication flags are aggregated, not independently verified by this harness. A confirmatory candidate still requires protocol and stop-log sign-off.
