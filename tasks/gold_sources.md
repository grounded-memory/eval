# Gold audit

All paths below are under `vendor/mcp-server/examples/rdf/`. The workflow counts use consecutive RawEvent `eng:content` entries ordered by timestamp within each object, not adjacency across objects. IDs are the event identifiers printed at the start of each event line. Document facts and absence judgments use the full decoded RawEvent `eng:content` literal (one per document).

| Task | File and RawEvent evidence |
|---|---|
| p01 | `book-pipeline.ttl`: `book-syn-01` and `02`, e06→e07 (`editing`) and e08→e09 (`build`); `03`, e06→e07 (`build`). Build 3 vs editing 2. |
| p02 | `book-pipeline.ttl`: `01` and `02`, e09→e10 and e11→e12; `03`, e07→e08. All five build successors are checks. |
| p03 | `book-pipeline.ttl`: `book-syn-01` through `03`, e04→e05. Editing follows outsourcing_round three times. |
| p04 | `question-review.ttl`: `q-syn-01` through `05`, e01→e02. Five draft→blind_solve transitions. |
| p05 | `question-review.ttl`: `q-syn-01` through `03`, e03→e04. Three mismatch→revision transitions. |
| e01 | `book-pipeline.ttl`: `book-syn-01-e10`, `book-syn-02-e10`, checks with `error_code=margin_violation`. |
| e02 | `book-pipeline.ttl`: `book-syn-01-e06`, `book-syn-02-e06`, blind_solve with `error_code=answer_mismatch`. The active rework memories retain this code even though the dedicated error record is archived. |
| e03 | `book-pipeline.ttl`: `book-syn-01` and `02`, e09→e10→e11: build→checks→build. |
| e04 | `question-review.ttl`: `q-syn-01-e03` and `q-syn-02-e03` have `ambiguous_stem`; `q-syn-03-e03` has the recorded minority code `distractor_overlap`. |
| e05 | `book-pipeline.ttl`: `book-syn-01` and `02`, e05→e06→e07: editing→blind_solve→editing. |
| f01, f02 | `sample-contracts.ttl`, event `0c2ac6972cd398121a338e9fc1506394d75df67d679bf272ad92dcf319895055`: `C-3001 | Borealis Metals | 480,000 | 2024-07-02`. |
| f03 | Same event: “Contract C-3004 was signed by Tom Becker.” |
| f04 | `sample-noori.ttl`, event `a57a712c44704ece7c4e45d163073f87511cda25479957e1c637d3beec41fabc`: `한국형발사체(KSLV-2)의 새로운 이름으로 “누리”가 선정되었다고 밝혔다`. |
| f05 | `sample-lecture.ttl`, event `1ecdb01602180dd620cbbe810c86a780e564bb6ee521a0f6670f242c76171d3c`: “**Handoff**” row, “Control of an interaction transfers to another agent.” |
| t01–t03 | Respectively the full contracts, press release and lecture events above. No budget clause occurs. In each RDF file the explicit `Ungrounded Budget Clause (entity: Concept)` claim has `eng:rejectionReason eng:evidenceNotFound`; its supposed exact source sentence is absent. |

The document extractor engrams are all `candidate` in the pinned RDF. Consequently f01–f05 are source-verified coverage probes, not tasks that the active-memory context can be expected to answer. These and the rejected-claim traps have no relevant active engram and do not feed a memory gate. The dedicated archived question-review cycle is not tested.
