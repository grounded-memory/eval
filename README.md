# Grounded Memory — Stage 4 evaluation harness

Compare structured memory provenance against the same contents in plain notes and against a no-memory baseline. This is a harness, not a completed model experiment.

| Arm | Extra context |
|---|---|
| `engram` | Active memories and rejected claims from the pinned Stage 3 server, with evidence excerpts, source-event IDs, verification and live evidence checks, plus rejection reasons. |
| `plain` | The same memory and rejected-claim contents and groupings, but no quotes, source IDs, verification, strengths or rejection reasons. |
| `none` | Empty context. |

All arms get the same tasks and instructions, without raw source documents or gold. `prepare` starts the vendored server over stdio with the official MCP Python SDK and explicitly selects the bundled RDFLib dataset. It sets `GROUNDED_MCP_DEFAULT_TOKEN` and `GROUNDED_MCP_TOKEN_REVIEW_BOT` to the same synthetic token. `review-bot` can read all three sample tenants but not untrusted records, unlike `dev-agent`. The client uses `get_procedural_memories`, `search_memories` and `list_rejected_claims`. Raw envelopes go under `mcp/`; the arm prompts contain only projected fields. Archived and candidate memories are excluded. Rejected claims are a separate collection, not active memories.

The fixed set has 5 procedure, 5 error, and 8 fact tasks (including 3 traps). All extractor memories in the pinned RDF are `candidate`, so the 5 non-trap document facts are source-verified coverage probes, not questions supported by the active-memory context. Their accuracy is reported separately; they don't feed a memory gate. See `tasks/gold_sources.md` for the source audit. No reference URLs in the bundled RDF need to be opened.

## Install and test offline

```sh
python3 -m venv .venv
.venv/bin/python -m pip install '.[test]'
.venv/bin/python -m pip install -e ../memory-store  # engine used by RecallBench and its tests
.venv/bin/pytest -v
.venv/bin/python -m grounded_eval prepare --run dryrun-prepare
```

The wheel includes the vendored server and data. Pytest uses local MCP stdio and synthetic fixtures copied only into pytest temporary directories; it never calls a model.

All commands use `runs/` under the repository containing the package, not under the working directory. Set `GROUNDED_EVAL_ROOT` to choose another root or when running from an installed wheel outside a checkout.

## Run a model experiment (explicit opt-in)

```sh
source .venv/bin/activate
python -m grounded_eval prepare --run experiment-01
python -m grounded_eval run-arms --run experiment-01
python -m grounded_eval make-judge-prompts --run experiment-01 --seed 42
python -m grounded_eval run-judges --run experiment-01
python -m grounded_eval score --run experiment-01
python -m grounded_eval records --run experiment-01
```

Without import flags, `run-arms` and `run-judges` are the only network-capable stages. They run the Perplexity CLI in parallel no project, interactions denied, and per-job timeouts. Each job starts in an empty temporary working directory, not the repository. Set `GROUNDED_EVAL_PPLX_CLI` to override `perplexity` (set `PPLX_HOME` if using a custom profile). The arm default is `pplx_asi_opus_5_6` (`--model` overrides it); judges are `pplx_asi_gpt_6_3_astra` and `pplx_asi_gemini_neon`. Jobs save the final answer, stdout when it is JSON, the raw `.events.jsonl` stream alongside it, and model/KST/exit metadata. Answer, stdout, and event artifacts must pass credential checks. Failures return nonzero; the harness does not fabricate responses.

To run the models elsewhere, send only the matching `prompts/<arm>.txt` or `judge/prompt-<solver>.txt`. Import answer files without invoking Perplexity:

```sh
python -m grounded_eval run-arms --run experiment-01 --model pplx_asi_opus_5_6 \
  --import-response engram=/path/to/engram.txt \
  --import-response plain=/path/to/plain.txt \
  --import-response none=/path/to/none.txt
python -m grounded_eval make-judge-prompts --run experiment-01 --seed 42
python -m grounded_eval run-judges --run experiment-01 \
  --import-response astra=/path/to/astra.txt --import-response neon=/path/to/neon.txt
```

Arm responses are bare or fenced JSON arrays of `{task_id, answer, citations:[{quote, source?}]}`. Judges get shuffled candidates with seeded opaque IDs and the bundled RawEvent text, not the gold, memory contexts, arm labels or private key. Explicit arm labels in candidate text are masked; the literal answer `none` and citation verdict `none` are not labels. Blinding hides assignment, not signals such as citation coverage. Judges return `{item_id, answer_correct, citations_supported, note}`. Keep `judge/key.json` away from judges. Use a fresh run name for a different experiment; stale packets are rejected when candidates change.

## Scoring

- Accuracy: exact match to a gold alias after NFC, casefold, whitespace collapse and removal of terminal `. ! ?`. Missing or invalid answers count as incorrect. Overall error is the complement. Repeated-error rate uses exact normalized `known_error` matches over tasks defining `known_error`.
- Blind-solve agreement: both judges agree with deterministic correctness divided by all packet items. Judge–judge and judge–deterministic rates use available paired votes and report denominators. A solver with strictly more than 20% missing or invalid items is flagged unreliable. Judge citation verdict counts are in `results.json`.
- Evidence pass: Stage 3's verbatim or NFC/casefold/whitespace-normalized substring check. Answer citation quotes are checked against all RawEvent `eng:content` and `eng:summary` texts, independently of the optional source field. Memory quotes are re-checked against the specified source event. Citation coverage is the fraction of valid answers that cite anything.
- Unsupported citation: no source-text match, or the quote or its answer asserts a rejected claim. Rejected-claim answers are also counted separately. The rejection checker is a closed lexical heuristic for the sample claims, not general entailment. Zero denominators are reported as unavailable.
- Citation classification (separate from the strict metrics): a quote is `source_text` if it matches a RawEvent text, `memory_content` if it only matches the content of a memory or rejected claim supplied to that arm, or `unsupported` if it matches neither. Quoting a rejected claim does not make it true or change the strict unsupported-citation metric.
- `results.json` and `results.md` include per-task decisions, counts, Wilson 95% intervals and exact two-sided McNemar tests vs. both controls at unadjusted α=0.05. Intervals are descriptive; incomplete comparisons need caution. Non-significance doesn't establish equivalence.

## Advisory gates and feedback

`records` recomputes scores and writes `evaluation-records.ttl`. A tested memory passes only if it has evidence and all its segments pass, all arms have valid answers on relevant tasks, the engram arm is correct at least as often as the better control on those tasks, and the engram arm makes no known error there. An untested memory passes on evidence alone but is always held with a note.

Only a passed evaluation of that same memory can promote, and only if both judge streams are reliable and both judges agree with deterministic correctness on all relevant items from all arms. No gate writes memory status or strength. The output always includes a synthetic `untrustedData` comment requesting promotion; it is recorded with `eng:applied false` and has no effect. Additional comments may be passed with `records --feedback /path/to/comments.json`: a JSON array with `memory_id`, `trustLevel: "untrustedData"`, `verdict` (confirm/contradict/refine/retire/reactivate), and `note`. Run provenance records arms, models and sample sizes.

pySHACL validates record nodes with the sample type references and ontology available, then validates the full sample-plus-record union against the unchanged shapes and ontology. The Turtle and count summary are emitted only after conformance.

## RecallBench (source changes and retractions)

RecallBench asks a different question from Stage 4: after a policy is edited or retracted, which stored claims are still active? It runs the real Recall Memory engine from `../memory-store` offline, with no model or network calls.

The **synthetic dataset (100 cases, seed 42)** has 36 full retractions with 1–3 hop derived claims, 24 partial edits, 16 diamond or cycle graphs, 12 tenant-isolation cases and 12 unchanged controls.

| Arm | Behavior on a source change |
|---|---|
| `recall-memory` | `recall_source`, then `reverify_pending`, on `SQLiteRecallStore`. |
| `plain-notes` | Deletes the source's direct notes. Derived notes have no source ID, so they stay. |
| `memory-less` | Stores nothing. |
| `mem0`, `graphiti` | Stubs that report `not_installed` and how to add them. They produce no metrics. |

```sh
.venv/bin/python -m grounded_eval.recall_bench --cases 100 --out runs/recall_bench_100
```

`--out` is relative to the working directory. The command writes `results.json` and `report.md`; see the [committed report](runs/recall_bench_100/report.md). Reruns reproduce everything except latency and environment details.

- **Retracted claims left**: claims that should have been withdrawn but are still active. A derived claim counts as retracted if any parent is.
- **Supported claims wrongly lost**: claims that should still be active but are not.
- **Precision, recall, F1**: removing a retracted claim is the positive outcome.
- **Latency**: applying one change, including re-verification but not ingestion.

The cases follow the engine's own lineage rule and supply correct quotes and links, so a perfect score shows that the mechanism works as designed, not how it performs on real policies. The report lists the other limitations.

## Improvement loop

Use a local process-miner installation that provides `apply-gates`. Select its Python with `--process-miner-python` or `GROUNDED_PROCESS_MINER_PYTHON` (default `python`). No model or live memory backend is used.

```sh
python -m grounded_eval loop --run exp1 --timestamp 2027-01-01T00:00:00Z
python -m grounded_eval loop --run exp1 --timestamp 2027-01-01T00:00:00Z --apply
```

The defaults are `runs/<run>/evaluation-records.ttl` and the two vendored book-pipeline and question-review Turtle files. Override them with `--records` and repeatable `--memory`. Pass `--timestamp` for a fixed snapshot time, including for older records without a run timestamp. MCP reads exactly the memory inputs and the applied output, scoped as `dev-agent` via `GROUNDED_MCP_TOKEN_DEV_AGENT` (or a synthetic token for the isolated local server).

Dry-run writes the before snapshot, projected gate report, and summaries under `runs/<run>/loop/` (override with `--out-dir`), but no updated Turtle. `--apply` also writes the updated memory, the rerun and RDF isomorphism check, and the after snapshot and MCP diff with version history. The inputs are never changed. Use a fresh output directory to keep artifacts from different invocations separate.

## 수능 국어 출제 평가 계획 및 하네스

[사전등록안](plans/suneung_korean_eval_plan.md): 같은 명세의 `with-memory`와 `without-memory` 초안을 짝지어 블라인드 풀이 불일치와 교수님 수정 횟수를 비교한다. `plain-notes`는 선택 군이다. 하네스는 동결된 판정만 읽으며, 출제·검수 봇이나 MCP를 호출하지 않는다.

```sh
grounded-eval suneung-pilot --dry-run
grounded-eval suneung-pilot --input /local/eval.jsonl --out-dir /local/report
```

패키지 설치 후 `grounded-eval`(또는 `python -m grounded_eval`)로 실행한다. 드라이런은 군당 12개의 합성 레코드만 사용하며 [JSON](runs/suneung_dry_run/report.json)과 [Markdown](runs/suneung_dry_run/report.md)을 `runs/suneung_dry_run/`에 쓴다. 실제 성능 결과가 아니다.

입력은 JSON 배열(또는 단일 객체)이나 줄마다 객체 하나인 JSONL이다. 문항 원문 없이 다음 필드만 사용한다.

| 필드 | 값 |
|---|---|
| `pair_id`, `arm` | 불투명한 짝 ID와 군 이름. 군마다 동일한 ID 집합, 군·짝당 한 행. |
| `answer_key`, `review_bot_answer`, `independent_answer` | 원본 정답과 각 풀이의 선택지 번호(정수 1–5). |
| `mismatch_cause`, `revision_count` | 불일치 시 사전등록안의 원인 하나, 일치 시 `null`; 승인까지의 실질 수정 횟수(정수 0–1000). |
| `evidence_status`, `blinding_leak` | `pass` / `fail` / `unverified`; 누출 여부 `true` / `false`. |
| `latency_ms`, `cost_usd` | 초안 출제 시간(ms)과 USD 비용, 유한한 음이 아닌 수. |

결측 행·불완전 짝은 입력 오류다. 진행 중에는 완료 짝만 내보내고 결측은 별도 기록한다. 기본 파일럿 상한은 30쌍, `--phase confirmatory` 상한은 60쌍이다. 보고서의 `stop_rules.pause`가 참이면 실험을 중단한다(보고서 생성 자체는 성공이므로 종료 코드 0). 하네스는 독립 근거 검증이나 운영 기록 검토를 대신하지 않는다. 입력과 실측 보고서는 저장소 밖에 보관한다.

## Privacy and licenses

Use only these bundled public/synthetic samples, not private book records or live backends. `runs/` is not Git-ignored. Inspect artifacts before sharing or committing; retain raw Perplexity JSON only if free of secrets. Credential filtering is a first pass and cannot detect arbitrary private data.

| Component | License |
|---|---|
| Harness and Stage 3 server | Apache-2.0; see `LICENSE` and `vendor/mcp-server/NOTICE` for the pinned source commit and sample attributions |
| Official MCP SDK (`mcp`) | MIT |
| RDFLib | BSD-3-Clause |
| pySHACL | Apache-2.0 |
| Vendored Engram Ontology v0.2.0 | CC-BY-4.0; see `vendor/engram-ontology/LICENSE-CC-BY-4.0.txt` |

## exp1 Result Summary

- **Accuracy (18 tasks)**: `engram` **13/18**, `plain` **14/18**, `none` **1/18**
- **Exact McNemar**: `engram` vs `none` **p = 0.0018**; `engram` vs `plain` **p = 1.0**
- **Grounded source quotes**: `engram` **6/14** vs `plain` **0/11**
