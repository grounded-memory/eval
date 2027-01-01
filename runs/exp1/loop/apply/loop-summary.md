# Improvement loop: exp1

Mode: apply

- Before: `{"engrams_by_status": {"candidate": 0, "active": 22, "archived": 2}, "engram_versions": 6, "reconsolidations": 6}`
- After: `{"engrams_by_status": {"active": 22, "archived": 2, "candidate": 0}, "engram_versions": 19, "reconsolidations": 19}`
- SHACL: `true`
- Idempotency: {"isomorphic": true}

## Gate outcomes

| Gate | Subject | Decision | Outcome |
|---|---|---|---|
| "https://grounded-memory.org/eval/run/exp1/gate/0" | "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-02" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/1" | "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-03" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/10" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-06" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/11" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-07" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/12" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-08" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/13" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-09" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/14" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-10" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/15" | "https://grounded-memory.org/process-miner/run#engram/proc-question-review-02" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/16" | "https://grounded-memory.org/process-miner/run#engram/proc-question-review-03" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/17" | "https://grounded-memory.org/process-miner/run#engram/proc-question-review-04" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/18" | "https://grounded-memory.org/process-miner/run#engram/proc-question-review-05" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/19" | "https://grounded-memory.org/process-miner/run#engram/proc-question-review-06" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/2" | "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-04" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/3" | "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-05" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/4" | "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-06" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/5" | "https://grounded-memory.org/process-miner/run#engram/err-question-review-02" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/6" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-02" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/7" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-03" | "held" | "held: no change" |
| "https://grounded-memory.org/eval/run/exp1/gate/8" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-04" | "promoted" | "reinforced" |
| "https://grounded-memory.org/eval/run/exp1/gate/9" | "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-05" | "promoted" | "reinforced" |

## MCP diff (status, strength, previous version count)

Full previous versions for changed engrams are in `mcp-diff.json`.

| Engram | Before | After | Changed |
|---|---|---|---|
| "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-02" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-03" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-04" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-05" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-06" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/err-question-review-02" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-02" | {"status": "active", "strength": 0.75, "previousVersionCount": 0} | {"status": "active", "strength": 0.85, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-03" | {"status": "active", "strength": 0.75, "previousVersionCount": 0} | {"status": "active", "strength": 0.75, "previousVersionCount": 0} | false |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-04" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.75, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-05" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.75, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-06" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | false |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-07" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | false |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-08" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | false |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-09" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-book-pipeline-10" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | false |
| "https://grounded-memory.org/process-miner/run#engram/proc-question-review-02" | {"status": "active", "strength": 0.6, "previousVersionCount": 0} | {"status": "active", "strength": 0.7, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-question-review-03" | {"status": "active", "strength": 0.75, "previousVersionCount": 0} | {"status": "active", "strength": 0.85, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-question-review-04" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | false |
| "https://grounded-memory.org/process-miner/run#engram/proc-question-review-05" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.75, "previousVersionCount": 1} | true |
| "https://grounded-memory.org/process-miner/run#engram/proc-question-review-06" | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | {"status": "active", "strength": 0.65, "previousVersionCount": 0} | false |
