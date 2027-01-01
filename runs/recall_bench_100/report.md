# RecallBench report

**synthetic RecallBench dataset (100 cases)**, seed 42. These are generated cases, not real policies.

## Results

| Arm | Cases | Retracted claims left | Supported claims wrongly lost | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- |
| recall-memory | 100 | 0/259 (0.0%) | 0/305 (0.0%) | 1.000 | 1.000 | 1.000 |
| plain-notes | 100 | 159/259 (61.4%) | 62/305 (20.3%) | 0.617 | 0.386 | 0.475 |
| memory-less | 100 | 0/259 (0.0%) | 305/305 (100.0%) | 0.459 | 1.000 | 0.629 |

Lower is better for the two claim counts. Precision, recall and F1 treat removing a retracted claim as the positive outcome.

## Recall latency (ms)

| Arm | Mean | p50 | p95 | Max |
| --- | --- | --- | --- | --- |
| recall-memory | 0.631 | 0.630 | 1.231 | 1.383 |
| plain-notes | 0.025 | 0.026 | 0.030 | 0.033 |
| memory-less | 0.000 | 0.000 | 0.000 | 0.000 |

## By category

Each cell is retracted claims left; supported claims wrongly lost.

| Category | Cases | recall-memory | plain-notes | memory-less |
| --- | --- | --- | --- | --- |
| full_retraction | 36 | 0/108 (0.0%); 0/36 (0.0%) | 72/108 (66.7%); 0/36 (0.0%) | 0/108 (0.0%); 36/36 (100.0%) |
| partial_edit | 24 | 0/59 (0.0%); 0/127 (0.0%) | 35/59 (59.3%); 48/127 (37.8%) | 0/59 (0.0%); 127/127 (100.0%) |
| derivation_graph | 16 | 0/44 (0.0%); 0/28 (0.0%) | 28/44 (63.6%); 8/28 (28.6%) | 0/44 (0.0%); 28/28 (100.0%) |
| tenant_isolation | 12 | 0/42 (0.0%); 0/54 (0.0%) | 24/42 (57.1%); 6/54 (11.1%) | 0/42 (0.0%); 54/54 (100.0%) |
| unchanged_control | 12 | 0/6 (0.0%); 0/60 (0.0%) | 0/6 (0.0%); 0/60 (0.0%) | 0/6 (0.0%); 60/60 (100.0%) |

## Plain-notes edit policy

Without spans, plain notes must either delete or keep every direct note when a document is edited. The main table uses delete.

| On edit | Retracted claims left | Supported claims wrongly lost |
| --- | --- | --- |
| delete | 159/259 (61.4%) | 62/305 (20.3%) |
| keep | 197/259 (76.1%) | 0/305 (0.0%) |

## Optional adapters

Mem0 and Graphiti have no results here. Nothing was installed or called.

- **mem0**: `not_installed`. The library is not installed, so it was not run and has no metrics. Install: `pip install mem0ai`. Implement ingest/apply_change/active_claims with mem0.Memory: add(..., user_id=tenant, metadata={source_id, claim_id}, infer=False), then delete(memory_id) on a source change. The default configuration needs an OpenAI API key. Docs: https://docs.mem0.ai/open-source/python-quickstart
- **graphiti**: `not_installed`. The library is not installed, so it was not run and has no metrics. Install: `pip install graphiti-core`. Implement ingest/apply_change/active_claims with graphiti_core.Graphiti: add_episode(..., group_id=tenant) per document, then remove_episode on a source change. Needs a supported graph backend and an LLM, and a mapping from extracted facts to claim IDs. Docs: https://help.getzep.com/graphiti/getting-started/quick-start

## Limitations

- Synthetic, templated cases written with knowledge of the engine. They test lineage and span mechanics, not performance on real policies.
- Labels use strict lineage: losing any one parent retracts a derived claim. recall-memory follows the same rule, and it is given the correct derivation links and quotes, so extraction errors are not measured.
- Every retracted quote disappears from its source or is explicitly retracted. Edits that keep a quote but change its meaning are not covered, and the engine does not detect them.
- plain-notes is a deliberately simple baseline. A system that rebuilds memory from its current sources is not included.
- Chains are at most 3 hops; the engine's default traversal limit is 10.
- Latency is one local run on in-memory SQLite, excluding ingestion. It varies by run and is not comparable with networked systems.
