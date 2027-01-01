"""Offline scoring of locked, adjudicated Suneung item evaluations."""

from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean, median

from .data import text, write_json
from .scoring import mcnemar, proportion

ARMS = ("with-memory", "without-memory", "plain-notes")
CAUSES = ("item_error", "answer_key_error", "solver_mistake", "ambiguous_human_review")
EVIDENCE = ("pass", "fail", "unverified")
SYNTHETIC_TITLE = "SYNTHETIC DRY RUN — harness verification only"
LIMIT = 1000  # Bound the exact permutation test's integer state space.
FIELDS = {"pair_id", "arm", "answer_key", "review_bot_answer", "independent_answer",
          "mismatch_cause", "revision_count", "evidence_status", "blinding_leak",
          "latency_ms", "cost_usd"}


def read_items(path: Path):
    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON field: {key}")
            result[key] = value
        return result

    def parse(raw):
        return json.loads(raw, object_pairs_hook=unique_fields)

    if path.suffix.lower() == ".json":
        items = parse(path.read_text(encoding="utf-8"))
        return items if isinstance(items, list) else [items]
    if path.suffix.lower() != ".jsonl":
        raise ValueError("input must be .json or .jsonl")
    items = []
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    items.append(parse(line))
                except ValueError as exc:
                    raise ValueError(f"JSONL line {line_no}: {exc}") from exc
    return items


def mismatch(item):
    return (item["review_bot_answer"] != item["answer_key"]
            or item["independent_answer"] != item["answer_key"])


def validate(items):
    by_arm = {arm: {} for arm in ARMS}
    for index, item in enumerate(items, 1):
        prefix = f"record {index}: "
        if not isinstance(item, dict) or item.keys() != FIELDS:
            raise ValueError(prefix + "expected exactly the documented evaluation fields")
        arm, pair_id = item["arm"], item["pair_id"]
        if arm not in ARMS:
            raise ValueError(prefix + "unknown arm")
        if not isinstance(pair_id, str) or not pair_id.strip() or pair_id != pair_id.strip():
            raise ValueError(prefix + "pair_id must be a non-empty string without outer whitespace")
        if pair_id in by_arm[arm]:
            raise ValueError(prefix + "duplicate pair_id within arm")
        for field in ("answer_key", "review_bot_answer", "independent_answer"):
            if type(item[field]) is not int or not 1 <= item[field] <= 5:
                raise ValueError(prefix + f"{field} must be an integer choice 1–5")
        cause = item["mismatch_cause"]
        if (mismatch(item) and cause not in CAUSES) or (not mismatch(item) and cause is not None):
            raise ValueError(prefix + "provide one adjudicated mismatch_cause for a mismatch, otherwise null")
        if type(item["revision_count"]) is not int or not 0 <= item["revision_count"] <= LIMIT:
            raise ValueError(prefix + f"revision_count must be an integer from 0 to {LIMIT}")
        if item["evidence_status"] not in EVIDENCE or type(item["blinding_leak"]) is not bool:
            raise ValueError(prefix + "invalid evidence_status or blinding_leak")
        for field in ("latency_ms", "cost_usd"):
            value = item[field]
            try:
                valid = type(value) in (int, float) and value >= 0 and math.isfinite(value)
            except OverflowError:
                valid = False
            if not valid:
                raise ValueError(prefix + f"{field} must be finite and nonnegative")
        by_arm[arm][pair_id] = item
    if not by_arm[ARMS[0]] or not by_arm[ARMS[1]]:
        raise ValueError("both with-memory and without-memory arms are required")
    by_arm = {arm: rows for arm, rows in by_arm.items() if rows}
    if any(rows.keys() != by_arm[ARMS[0]].keys() for rows in by_arm.values()):
        raise ValueError("incomplete pairs: all included arms must have identical pair_id sets")
    return by_arm


def exact_sign_flip(differences):
    """Count all sign assignments via subset sums, including repeated magnitudes."""
    differences = list(differences)
    magnitudes = [abs(d) for d in differences if d]
    total = sum(magnitudes)
    observed = abs(sum(differences))
    if not observed:
        return 1.0
    # By symmetry, count one tail: total - 2 * subset_sum >= observed.
    bound = (total - observed) // 2
    ways = [1] + [0] * bound
    high = 0
    for weight in magnitudes:
        high = min(bound, high + weight)
        for j in range(high, weight - 1, -1):
            ways[j] += ways[j - weight]
    return 2 * sum(ways) / (1 << len(magnitudes))


def summary(items):
    n = len(items)
    misses = sum(map(mismatch, items))
    causes = Counter(item["mismatch_cause"] for item in items)
    evidence = Counter(item["evidence_status"] for item in items)
    revisions = [item["revision_count"] for item in items]
    return {
        "items": n,
        "mismatch": proportion(misses, n),
        "mismatch_causes": {cause: {"of_items": proportion(causes[cause], n),
                                    "of_mismatches": proportion(causes[cause], misses)}
                            for cause in CAUSES},
        "revisions_per_item": {"total": sum(revisions), "mean": mean(revisions), "median": median(revisions)},
        "evidence_grounding": proportion(evidence["pass"], n),
        "evidence_verified": proportion(evidence["pass"] + evidence["fail"], n),
        "evidence_counts": {status: evidence[status] for status in EVIDENCE},
        "solver_agreement": proportion(sum(i["review_bot_answer"] == i["independent_answer"] for i in items), n),
        "mean_latency_ms": mean(i["latency_ms"] for i in items),
        "mean_cost_usd": mean(i["cost_usd"] for i in items),
        "blinding_leaks": sum(i["blinding_leak"] for i in items),
    }


def compare(memory, other):
    pairs = [(memory[pair_id], other[pair_id]) for pair_id in sorted(memory)]
    b = sum(mismatch(x) and not mismatch(y) for x, y in pairs)
    c = sum(mismatch(y) and not mismatch(x) for x, y in pairs)
    differences = [x["revision_count"] - y["revision_count"] for x, y in pairs]
    return {
        "pairs": len(pairs),
        "mismatch": {"memory_only": b, "comparison_only": c, "rate_delta": (b - c) / len(pairs),
                     "mcnemar_exact_p": mcnemar(b, c)},
        "revisions": {"mean_delta": mean(differences), "nonzero_pairs": sum(d != 0 for d in differences),
                      "permutation_exact_p": exact_sign_flip(differences)},
        "mean_latency_delta_ms": mean(x["latency_ms"] - y["latency_ms"] for x, y in pairs),
        "mean_cost_delta_usd": mean(x["cost_usd"] - y["cost_usd"] for x, y in pairs),
    }


def score_items(items, *, synthetic=False, phase="pilot"):
    if phase not in ("pilot", "confirmatory") or (synthetic and phase != "pilot"):
        raise ValueError("invalid phase for this input")
    by_arm = validate(items)
    n = len(by_arm[ARMS[0]])
    target = 12 if synthetic else {"pilot": 30, "confirmatory": 60}[phase]
    if n > target:
        raise ValueError(f"{phase} accepts at most {target} complete pairs")
    arms = {arm: summary(rows.values()) for arm, rows in by_arm.items()}
    triggers = []
    for arm, metrics in arms.items():
        mistakes = metrics["mismatch_causes"]["solver_mistake"]["of_mismatches"]
        for triggered, rule in (
            (5 * mistakes["n"] > mistakes["denominator"], "solver_mistake_over_20_percent"),
            (metrics["blinding_leaks"] > 0, "blinding_leak"),
            (metrics["evidence_verified"]["n"] < n, "evidence_verification_below_100_percent"),
            (metrics["evidence_grounding"]["n"] < n, "evidence_grounding_below_100_percent"),
        ):
            if triggered:
                triggers.append({"arm": arm, "rule": rule})
    comparisons = {arm: compare(by_arm[ARMS[0]], by_arm[arm]) for arm in ARMS[1:] if arm in by_arm}
    primary = comparisons[ARMS[1]]
    p_m = primary["mismatch"]["mcnemar_exact_p"]
    p_r = primary["revisions"]["permutation_exact_p"]
    low, high = sorted((p_m, p_r))
    adjusted = (min(1.0, 2 * low), min(1.0, max(2 * low, high)))
    primary["holm_adjusted_p"] = dict(zip(("mismatch", "revisions"),
                                         adjusted if p_m <= p_r else adjusted[::-1]))
    return {
        "title": SYNTHETIC_TITLE if synthetic else "수능 국어 출제 평가 — imported evaluations",
        "input_kind": "synthetic" if synthetic else "imported",
        "phase": phase, "planned_pairs": target, "completed_pairs": n,
        "analysis_status": ("confirmatory_candidate" if phase == "confirmatory" and n == target and not triggers
                            else "diagnostic_only"),
        "arms": arms, "with_memory_vs": comparisons,
        "stop_rules": {"pause": bool(triggers), "triggers": triggers},
    }


def synthetic_items():
    """Deterministic numeric stand-ins; no passages, questions or model output."""
    cases = (
        {0: "item_error"},
        {0: "item_error", 2: "answer_key_error", 4: "solver_mistake",
         7: "ambiguous_human_review", 8: "item_error"},
        {2: "solver_mistake", 7: "answer_key_error"},
    )
    for arm_index, arm in enumerate(ARMS):
        for j in range(12):
            key = 1 + j % 5
            cause = cases[arm_index].get(j)
            wrong = key % 5 + 1
            yield {"pair_id": f"SYNTHETIC-{j + 1:02}", "arm": arm, "answer_key": key,
                   "review_bot_answer": wrong if cause else key,
                   "independent_answer": wrong if cause and j % 2 else key,
                   "mismatch_cause": cause, "revision_count": (j + arm_index) % 3 + (arm_index == 1),
                   "evidence_status": "unverified" if arm_index == 2 and j == 0 else "pass",
                   "blinding_leak": False, "latency_ms": 100 + 3*j + (20, 0, 5)[arm_index],
                   "cost_usd": (20 + j + (3, 0, 1)[arm_index]) / 10000}


def render_report(report):
    def ratio(value):
        rate = value["rate"]
        return "—" if rate is None else f'{value["n"]}/{value["denominator"]} ({rate:.1%})'

    lines = [f'# {report["title"]}', ""]
    if report["input_kind"] == "synthetic":
        lines += ["No real/private exam content, bot calls, or experimental evidence. All inputs are fabricated.", ""]
    lines += [f'Phase: {report["phase"]}; complete pairs: {report["completed_pairs"]}/{report["planned_pairs"]}; '
              f'analysis: {report["analysis_status"]}.', "",
              "| Arm | Mismatch | Revisions mean (median) | Evidence pass | Evidence verified | Solver agreement | Mean ms | Mean USD |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for arm, m in report["arms"].items():
        r = m["revisions_per_item"]
        lines.append(f'| {arm} | {ratio(m["mismatch"])} | {r["mean"]:.3f} ({r["median"]:g}) | '
                     f'{ratio(m["evidence_grounding"])} | {ratio(m["evidence_verified"])} | '
                     f'{ratio(m["solver_agreement"])} | {m["mean_latency_ms"]:.2f} | {m["mean_cost_usd"]:.6g} |')
    lines += ["", "## Adjudicated mismatch causes", "", "| Arm | Cause | Of all items | Of mismatches |",
              "|---|---|---:|---:|"]
    for arm, m in report["arms"].items():
        for cause, values in m["mismatch_causes"].items():
            lines.append(f'| {arm} | {cause} | {ratio(values["of_items"])} | {ratio(values["of_mismatches"])} |')
    lines += ["", "## Paired comparisons (with-memory minus comparison)", ""]
    for arm, result in report["with_memory_vs"].items():
        m, r = result["mismatch"], result["revisions"]
        label = "exploratory" if arm == "plain-notes" else "primary comparison"
        lines += [f'- {arm} ({label}, {result["pairs"]} pairs): mismatch Δ {100*m["rate_delta"]:+.1f} pp '
                  f'({m["memory_only"]}/{m["comparison_only"]} one-arm mismatches), exact McNemar p={m["mcnemar_exact_p"]:.6g}; '
                  f'revisions Δ {r["mean_delta"]:+.3f}, exact sign-flip p={r["permutation_exact_p"]:.6g}; '
                  f'overhead {result["mean_latency_delta_ms"]:+.2f} ms, {result["mean_cost_delta_usd"]:+.6g} USD.']
        if "holm_adjusted_p" in result:
            p = result["holm_adjusted_p"]
            lines.append(f'  Holm-adjusted p: mismatch {p["mismatch"]:.6g}; revisions {p["revisions"]:.6g}.')
    stop = report["stop_rules"]
    lines += ["", "## Stop rules", "", "Status: PAUSE (apply to real runs)" if stop["pause"] else "Status: no trigger"]
    lines.extend(f'- {trigger["arm"]}: {trigger["rule"]}' for trigger in stop["triggers"])
    lines += ["", "Imported evidence/adjudication flags are aggregated, not independently verified by this harness. "
              "A confirmatory candidate still requires protocol and stop-log sign-off.", ""]
    return "\n".join(lines)


def run_pilot(out_dir, *, input_path=None, dry_run=False, phase="pilot"):
    if dry_run == (input_path is not None):
        raise ValueError("choose exactly one of --input or --dry-run")
    json_out, md_out = out_dir / "report.json", out_dir / "report.md"
    if input_path is not None:
        source = input_path.resolve(strict=True)
        if any(path.resolve() == source or (path.exists() and path.samefile(source)) for path in (json_out, md_out)):
            raise ValueError("output must not overwrite input")
    items = synthetic_items() if dry_run else read_items(input_path)
    report = score_items(items, synthetic=dry_run, phase=phase)
    write_json(json_out, report)
    text(md_out, render_report(report))
    return report
