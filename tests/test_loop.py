import asyncio
import importlib.util
from pathlib import Path
import os
import subprocess
import sys

import pytest
from rdflib import Graph, Literal, RDF, URIRef

from grounded_eval import __main__ as cli
from grounded_eval import loop as driver
from grounded_eval.data import ENG, read_json
from grounded_eval.records import EVAL

SUBJECT = "https://grounded-memory.org/process-miner/run#engram/err-book-pipeline-02"
TIMESTAMP = "2027-01-01T00:00:00Z"


def test_cli_wires_loop_options(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setenv("GROUNDED_EVAL_ROOT", str(tmp_path))
    monkeypatch.setattr(cli, "loop", lambda run, **options: seen.append((run, options)) or tmp_path)
    assert cli.main(["loop", "--run", "exp1", "--memory", "a.ttl", "--memory", "b.ttl",
                     "--records", "gates.ttl", "--out-dir", "out", "--apply",
                     "--process-miner-python", "other-python", "--timestamp", TIMESTAMP]) == 0
    assert seen == [(tmp_path / "runs/exp1",
                     {"memory": [Path("a.ttl"), Path("b.ttl")], "records": Path("gates.ttl"),
                      "out_dir": Path("out"), "apply": True, "process_miner_python": "other-python",
                      "timestamp": TIMESTAMP})]


@pytest.mark.parametrize("apply", [False, True])
def test_process_miner_arguments(tmp_path, monkeypatch, apply):
    out = tmp_path / "output.ttl"
    report = tmp_path / "report.json"
    expected = ["chosen-python", "-m", "grounded_process_miner", "apply-gates",
                "--memory", "a.ttl", "--memory", "b.ttl", "--records", "gates.ttl",
                "--out", str(out), "--report", str(report)]
    if apply:
        expected.extend(["--apply", "--timestamp", TIMESTAMP])

    def run(command, **kwargs):
        assert command == expected
        assert kwargs == {"capture_output": True, "text": True}
        if apply:
            out.touch()
        report.write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(driver.subprocess, "run", run)
    driver.apply_gates("chosen-python", [Path("a.ttl"), Path("b.ttl")], Path("gates.ttl"),
                       out, report, apply=apply, timestamp=TIMESTAMP if apply else None)
    assert out.exists() is apply


def test_refuses_to_overwrite_hardlinked_input(tmp_path):
    records = tmp_path / "records.ttl"
    records.write_text("# unchanged\n", encoding="utf-8")
    os.link(records, tmp_path / "memory-after.ttl")
    with pytest.raises(ValueError, match="would overwrite an input"):
        driver.loop(tmp_path, records=records, out_dir=tmp_path, apply=True)
    assert records.read_text(encoding="utf-8") == "# unchanged\n"


def test_before_mcp_uses_dev_agent_and_full_ids(tmp_path, monkeypatch):
    monkeypatch.setenv(driver.DEV_TOKEN_ENV, "synthetic-loop-test-token")
    for path in driver.DEFAULT_MEMORY:
        (tmp_path / path.name).write_bytes(path.read_bytes())
    missing = "urn:engram:missing"
    raw, memories = asyncio.run(driver.snapshot(tmp_path, [SUBJECT, missing]))
    assert memories[SUBJECT]["status"] == "active"
    assert memories[SUBJECT]["bot"] == "dev-agent"
    assert memories[missing] is None
    assert set(raw) == {SUBJECT, missing}
    assert "synthetic-loop-test-token" not in repr(raw)
    assert not driver.mcp_diff(memories, memories)[SUBJECT]["changed"]


def test_before_counts_fall_back_without_report_counts(tmp_path, monkeypatch):
    records = tmp_path / "records.ttl"
    Graph().serialize(records, format="turtle")

    async def snapshot(*args):
        return {}, {}

    monkeypatch.setattr(driver, "snapshot", snapshot)
    monkeypatch.setattr(driver, "apply_gates", lambda *args, **kwargs: {
        "after": {}, "gates": [], "shacl_conforms": True,
    })
    out = driver.loop(tmp_path, memory=driver.DEFAULT_MEMORY[:1], records=records)
    assert read_json(out / "loop-summary.json")["counts"]["before"] == {
        "engrams_by_status": {"active": 15, "archived": 1, "candidate": 0},
        "engram_versions": 3,
        "reconsolidations": 3,
    }


@pytest.fixture(scope="module")
def process_miner_python():
    python = os.environ.get("GROUNDED_PROCESS_MINER_PYTHON") or sys.executable
    if python == sys.executable and importlib.util.find_spec("grounded_process_miner") is None:
        pytest.skip("grounded_process_miner is not importable")
    installed = subprocess.run([python, "-c", "import grounded_process_miner"], capture_output=True, text=True)
    if installed.returncode:
        pytest.skip("grounded_process_miner is not importable in the selected Python")
    commands = subprocess.run([python, "-m", "grounded_process_miner", "--help"],
                              capture_output=True, text=True, check=True)
    if "apply-gates" not in commands.stdout:
        pytest.skip("installed process-miner does not provide apply-gates yet")
    return python


@pytest.mark.parametrize("memory_count", [1, 2], ids=["single-file", "colliding-history"])
def test_real_process_miner_loop(tmp_path, monkeypatch, process_miner_python, memory_count):
    monkeypatch.setenv("GROUNDED_EVAL_ROOT", str(tmp_path))
    monkeypatch.setenv("GROUNDED_PROCESS_MINER_PYTHON", process_miner_python)
    run = tmp_path / "runs/integration"
    run.mkdir(parents=True)
    records = run / "evaluation-records.ttl"
    gate, evaluation, subject = map(URIRef, ("urn:loop:gate", "urn:loop:evaluation", SUBJECT))
    graph = Graph()
    for triple in ((gate, RDF.type, ENG.EvalGate), (gate, ENG.gateSubject, subject),
                   (gate, ENG.gateDecision, ENG.promoted), (gate, ENG.usedEvaluation, evaluation),
                   (evaluation, RDF.type, ENG.Evaluation), (evaluation, ENG.evaluationOf, subject),
                   (evaluation, ENG.evaluationPassed, Literal(True)), (evaluation, EVAL.reviewed, Literal(True))):
        graph.add(triple)
    graph.serialize(records, format="turtle")
    inputs = {path: path.read_bytes() for path in (*driver.DEFAULT_MEMORY, records)}

    args = ["loop", "--run", run.name, "--timestamp", TIMESTAMP]
    for path in driver.DEFAULT_MEMORY[:memory_count]:
        args.extend(["--memory", str(path)])
    assert cli.main(args) == 0
    out = run / "loop"
    assert {p.name for p in out.iterdir()} == set(driver.DRY_ARTIFACTS)
    dry = read_json(out / "loop-summary.json")
    assert dry["mode"] == "dry-run"
    assert dry["mcp_diff"] is None and dry["idempotency"] is None
    before = dry["counts"]["before"]
    assert before == read_json(out / "dry-run-report.json")["before"]
    if memory_count == 1:
        assert before["engrams_by_status"] == {"active": 15, "archived": 1, "candidate": 0}
    else:
        # The samples reuse history URIs; a naive RDF union counts only 3 of each.
        assert before["engram_versions"] == before["reconsolidations"] == 6

    assert cli.main([*args, "--apply"]) == 0
    summary = read_json(out / "loop-summary.json")
    assert summary["mode"] == "apply"
    assert read_json(out / "idempotency.json") == summary["idempotency"] == {"isomorphic": True}
    assert [row["gate"] for row in summary["gates"]] == [str(gate)]
    assert summary["counts"]["before"] == read_json(out / "apply-report.json")["before"]
    assert summary["counts"] == dry["counts"]
    assert summary["counts"]["after"]["engram_versions"] == dry["counts"]["before"]["engram_versions"] + 1
    shacl = summary["shacl"]
    assert (shacl.get("conforms") if isinstance(shacl, dict) else shacl) is True
    diff = read_json(out / "mcp-diff.json")[SUBJECT]
    assert diff["changed"] and diff["before"]["status"] == diff["after"]["status"] == "active"
    assert diff["after"]["strength"] > diff["before"]["strength"]
    assert diff["after"]["previousVersionCount"] == diff["before"]["previousVersionCount"] + 1
    assert any(version["strength"] == diff["before"]["strength"] and version["content"]
               for version in diff["previousVersions"]["after"])
    assert {path: path.read_bytes() for path in inputs} == inputs
