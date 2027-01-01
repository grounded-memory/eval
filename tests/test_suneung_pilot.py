import itertools
import json
import subprocess
import sys

import pytest

from grounded_eval.__main__ import main
from grounded_eval.suneung_pilot import SYNTHETIC_TITLE, exact_sign_flip, score_items, synthetic_items


def test_arm_metrics_and_cause_breakdown():
    result = score_items(synthetic_items(), synthetic=True)
    memory, control, plain = (result["arms"][arm] for arm in ("with-memory", "without-memory", "plain-notes"))
    assert [m["mismatch"]["n"] for m in (memory, control, plain)] == [1, 5, 2]
    assert control["mismatch"]["rate"] == 5 / 12
    assert control["revisions_per_item"] == {"total": 24, "mean": 2, "median": 2}
    assert control["solver_agreement"]["n"] == 8  # Both solvers agree on the wrong choice in one case.
    assert memory["evidence_grounding"]["rate"] == 1
    assert plain["evidence_grounding"]["rate"] == 11 / 12
    causes = control["mismatch_causes"]
    assert {cause: data["of_items"]["n"] for cause, data in causes.items()} == {
        "item_error": 2, "answer_key_error": 1, "solver_mistake": 1, "ambiguous_human_review": 1,
    }
    assert causes["item_error"]["of_mismatches"]["rate"] == 2 / 5
    assert causes["item_error"]["of_items"]["rate"] == 2 / 12


def test_paired_comparisons_are_keyed_by_pair_id():
    items = list(synthetic_items())
    result = score_items(reversed(items))
    assert result == score_items(items)
    control = result["with_memory_vs"]["without-memory"]
    assert control["mismatch"] == {"memory_only": 0, "comparison_only": 4,
                                   "rate_delta": -4 / 12, "mcnemar_exact_p": 0.125}
    assert control["revisions"] == {"mean_delta": -1, "nonzero_pairs": 12, "permutation_exact_p": 264 / 4096}
    assert control["holm_adjusted_p"] == {"mismatch": 528 / 4096, "revisions": 528 / 4096}
    assert control["mean_latency_delta_ms"] == 20
    assert control["mean_cost_delta_usd"] == pytest.approx(0.0003)
    plain = result["with_memory_vs"]["plain-notes"]
    assert plain["mismatch"]["mcnemar_exact_p"] == 1
    assert plain["revisions"]["permutation_exact_p"] == 1
    assert "holm_adjusted_p" not in plain


@pytest.mark.parametrize("diffs", [[], [0, 0], [1, 2, -3], [1, 3, 3, -2, 0], [-1, -3, 1, -3], [4, 4, 4]])
def test_exact_permutation_matches_enumeration(diffs):
    signs = list(itertools.product((-1, 1), repeat=len(diffs)))
    expected = sum(abs(sum(d*s for d, s in zip(diffs, row))) >= abs(sum(diffs)) for row in signs) / len(signs)
    assert exact_sign_flip(diffs) == expected


def test_stop_triggers_and_strict_solver_threshold():
    rows = list(synthetic_items())
    result = score_items(rows)
    assert result["stop_rules"] == {"pause": True, "triggers": [
        {"arm": "plain-notes", "rule": "solver_mistake_over_20_percent"},
        {"arm": "plain-notes", "rule": "evidence_verification_below_100_percent"},
        {"arm": "plain-notes", "rule": "evidence_grounding_below_100_percent"},
    ]}  # Control is exactly 20% and does not trigger.
    assert not score_items(rows[:24])["stop_rules"]["pause"]
    rows[0].update(blinding_leak=True, evidence_status="fail")
    assert score_items(rows[:24])["stop_rules"]["triggers"] == [
        {"arm": "with-memory", "rule": "blinding_leak"},
        {"arm": "with-memory", "rule": "evidence_grounding_below_100_percent"},
    ]  # Failed but verified is not unverified.


def matched_zero_rows(n):
    base = list(synthetic_items())[1]
    return [dict(base, arm=arm, pair_id=f"pair-{i}", revision_count=0)
            for i in range(n) for arm in ("with-memory", "without-memory")]


def test_zero_mismatches_and_confirmatory_guard():
    result = score_items(matched_zero_rows(59), phase="confirmatory")
    cause_ratio = result["arms"]["with-memory"]["mismatch_causes"]["solver_mistake"]["of_mismatches"]
    assert cause_ratio == {"n": 0, "denominator": 0, "rate": None, "wilson95": None}
    assert result["with_memory_vs"]["without-memory"]["mismatch"]["mcnemar_exact_p"] == 1
    assert result["analysis_status"] == "diagnostic_only"
    rows = matched_zero_rows(60)
    assert score_items(rows, phase="confirmatory")["analysis_status"] == "confirmatory_candidate"
    rows[0]["blinding_leak"] = True
    assert score_items(rows, phase="confirmatory")["analysis_status"] == "diagnostic_only"
    with pytest.raises(ValueError, match="at most 30"):
        score_items(matched_zero_rows(31))


@pytest.mark.parametrize(("changes", "error"), [
    ({"mismatch_cause": "item_error"}, "mismatch_cause"),
    ({"independent_answer": 5}, "mismatch_cause"),
    ({"review_bot_answer": None}, "review_bot_answer"),
    ({"revision_count": True}, "revision_count"),
    ({"cost_usd": float("nan")}, "cost_usd"),
    ({"latency_ms": -1}, "latency_ms"),
    ({"pair_id": "elsewhere"}, "incomplete pairs"),
    ({"pair_id": "pair-1"}, "duplicate pair_id"),
    ({"passage": "excluded by schema"}, "evaluation fields"),
])
def test_invalid_records_are_rejected(changes, error):
    rows = matched_zero_rows(2)
    rows[0].update(changes)
    with pytest.raises(ValueError, match=error):
        score_items(rows)


@pytest.mark.parametrize("extension", ["json", "jsonl"])
def test_cli_import(extension, tmp_path):
    items = matched_zero_rows(3)
    src = tmp_path / f"items.{extension}"
    content = json.dumps(items) if extension == "json" else "\n".join(map(json.dumps, items)) + "\n"
    src.write_text(content, encoding="utf-8")
    out = tmp_path / "output"
    assert main(["suneung-pilot", "--input", str(src), "--out-dir", str(out)]) == 0
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["input_kind"] == "imported"
    assert report["completed_pairs"] == 3
    assert "exact McNemar p=1" in (out / "report.md").read_text(encoding="utf-8")
    assert src.read_text(encoding="utf-8") == content


def test_cli_rejects_bad_input_without_writing_report(tmp_path, capsys):
    src = tmp_path / "items.jsonl"
    src.write_text('\n{"pair_id":"a","pair_id":"b"}\n', encoding="utf-8")
    out = tmp_path / "output"
    assert main(["suneung-pilot", "--input", str(src), "--out-dir", str(out)]) == 1
    assert "JSONL line 2: duplicate JSON field" in capsys.readouterr().err
    assert not out.exists()


def test_cli_dry_run_writes_labeled_reproducible_reports(tmp_path, monkeypatch):
    monkeypatch.setenv("GROUNDED_EVAL_ROOT", str(tmp_path))
    result = subprocess.run([sys.executable, "-m", "grounded_eval", "suneung-pilot", "--dry-run"],
                            check=True, capture_output=True, text=True)
    assert SYNTHETIC_TITLE in result.stdout
    assert "PAUSE" in result.stdout
    out = tmp_path / "runs/suneung_dry_run"
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report == score_items(synthetic_items(), synthetic=True)
    assert report["title"] == SYNTHETIC_TITLE
    assert report["analysis_status"] == "diagnostic_only"
    assert [arm["items"] for arm in report["arms"].values()] == [12, 12, 12]
    md = (out / "report.md").read_text(encoding="utf-8")
    assert md.startswith(f"# {SYNTHETIC_TITLE}\n")
    assert "No real/private exam content" in md
    assert "Holm-adjusted p" in md
    assert "PAUSE" in md


def test_cli_refuses_hardlinked_input(tmp_path, capsys):
    src = tmp_path / "input.json"
    content = json.dumps(matched_zero_rows(1))
    src.write_text(content, encoding="utf-8")
    (tmp_path / "report.json").hardlink_to(src)
    assert main(["suneung-pilot", "--input", str(src), "--out-dir", str(tmp_path)]) == 1
    assert "output must not overwrite input" in capsys.readouterr().err
    assert src.read_text(encoding="utf-8") == content
