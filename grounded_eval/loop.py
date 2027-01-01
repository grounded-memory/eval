"""Drive the offline evaluation gate loop through process-miner and MCP stdio."""

import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rdflib import Graph, RDF, URIRef
from rdflib.compare import isomorphic

from .data import ENG, SERVER, read_json, text, write_json

DEFAULT_MEMORY = tuple(SERVER / "examples/rdf" / name for name in
                       ("book-pipeline.ttl", "question-review.ttl"))
DEV_TOKEN_ENV = "GROUNDED_MCP_TOKEN_DEV_AGENT"
DRY_ARTIFACTS = ("mcp-before.json", "dry-run-report.json", "loop-summary.json", "loop-summary.md")
APPLY_ARTIFACTS = ("memory-after.ttl", "apply-report.json", "memory-after-rerun.ttl",
                   "rerun-report.json", "idempotency.json", "mcp-after.json", "mcp-diff.json")


def counts(graph):
    by_status = Counter({status: 0 for status in ("active", "archived", "candidate")})
    for engram in set(graph.subjects(RDF.type, ENG.Engram)):
        statuses = {str(status).removeprefix(str(ENG)) for status in graph.objects(engram, ENG.status)}
        by_status.update(statuses or {"missing"})
    return {"engrams_by_status": dict(sorted(by_status.items())),
            "engram_versions": len(set(graph.subjects(RDF.type, ENG.EngramVersion))),
            "reconsolidations": len(set(graph.subjects(RDF.type, ENG.Reconsolidation)))}


async def snapshot(rdf_dir, subjects):
    # As in prepare, isolate the vendored server from ambient backend and bot policies.
    token = os.environ.get(DEV_TOKEN_ENV) or "offline-eval-dev-agent-not-a-secret"
    params = StdioServerParameters(command=sys.executable,
        args=["-B", "-m", "grounded_mcp_server", "--backend", "rdflib", "--transport", "stdio",
              "--rdf-dir", str(rdf_dir)],
        env={DEV_TOKEN_ENV: token, "PYTHONPATH": str(SERVER / "src")})
    envelopes, memories = {}, {}
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            for subject in subjects:
                result = await session.call_tool("get_memory", {"engram_id": subject, "token": token})
                raw = result.model_dump(mode="json", by_alias=True)
                envelopes[subject] = raw
                if result.isError:
                    # Raise after leaving the SDK scopes so the CLI sees a plain error.
                    break
                data = raw.get("structuredContent")
                if data is None:
                    data = json.loads(result.content[0].text)
                if data.get("error") == "not_found":
                    memories[subject] = None
                elif (data.get("bot"), data.get("backend"), data.get("id")) == ("dev-agent", "rdflib", subject):
                    memories[subject] = data
                else:
                    break
    if len(memories) != len(subjects):
        raise RuntimeError(f"unexpected MCP get_memory result for {subject}")
    return envelopes, memories


def mcp_diff(before, after):
    def state(memory):
        if memory is None:
            return None
        return {"status": memory["status"], "strength": memory["strength"],
                "previousVersionCount": len(memory["previousVersions"])}

    diff = {}
    for subject, old in before.items():
        new = after[subject]
        row = {"before": state(old), "after": state(new)}
        row["changed"] = row["before"] != row["after"]
        if row["changed"]:
            row["previousVersions"] = {"before": None if old is None else old["previousVersions"],
                                       "after": None if new is None else new["previousVersions"]}
        diff[subject] = row
    return diff


def apply_gates(python, memory, records, out, report, *, apply=False, timestamp=None):
    command = [python, "-m", "grounded_process_miner", "apply-gates"]
    for path in memory:
        command.extend(["--memory", str(path)])
    command.extend(["--records", str(records), "--out", str(out), "--report", str(report)])
    if apply:
        command.append("--apply")
    if timestamp is not None:
        command.extend(["--timestamp", timestamp])
    report.unlink(missing_ok=True)
    if apply:
        out.unlink(missing_ok=True)
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"apply-gates failed ({report}, exit {result.returncode}): {detail}")
    if out.is_file() != apply:
        raise RuntimeError(f"apply-gates unexpectedly {'did not write' if apply else 'wrote'} {out}")
    return read_json(report)


def check_outputs(out_dir, inputs, apply):
    for name in DRY_ARTIFACTS + (APPLY_ARTIFACTS if apply else ()):
        path = out_dir / name
        if any(path.resolve() == src or (path.exists() and path.samefile(src)) for src in inputs):
            raise ValueError(f"output would overwrite an input: {path}")
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"output must be a regular file: {path}")


def summary_markdown(summary):
    def table_value(value):
        return json.dumps(value, ensure_ascii=False).replace("|", "&#124;")

    label = "After" if summary["mode"] == "apply" else "Projected after (process-miner dry-run)"
    lines = [f"# Improvement loop: {summary['run']}", "", f"Mode: {summary['mode']}", "",
             f"- Before: `{json.dumps(summary['counts']['before'])}`",
             f"- {label}: `{json.dumps(summary['counts']['after'])}`",
             f"- SHACL: `{json.dumps(summary['shacl'])}`",
             f"- Idempotency: {json.dumps(summary['idempotency']) if summary['idempotency'] is not None else 'not run'}",
             "", "## Gate outcomes", "", "| Gate | Subject | Decision | Outcome |", "|---|---|---|---|"]
    for gate in summary["gates"]:
        lines.append("| " + " | ".join(table_value(gate.get(key)) for key in
                                        ("gate", "subject", "decision", "outcome")) + " |")
    lines.extend(["", "## MCP diff (status, strength, previous version count)", ""])
    if summary["mcp_diff"] is None:
        lines.append("Not run in dry-run mode.")
    else:
        lines.extend(["Full previous versions for changed engrams are in `mcp-diff.json`.", "",
                      "| Engram | Before | After | Changed |", "|---|---|---|---|"])
        for subject, row in summary["mcp_diff"].items():
            lines.append("| " + " | ".join(map(table_value, (subject, row["before"], row["after"], row["changed"]))) + " |")
    return "\n".join(lines) + "\n"


def loop(run, *, memory=None, records=None, out_dir=None, apply=False, process_miner_python=None, timestamp=None):
    memory = tuple(path.expanduser().resolve(strict=True) for path in (memory or DEFAULT_MEMORY))
    records = (records or run / "evaluation-records.ttl").expanduser().resolve(strict=True)
    out_dir = (out_dir or run / "loop").expanduser().resolve()
    python = process_miner_python or os.environ.get("GROUNDED_PROCESS_MINER_PYTHON") or "python"
    check_outputs(out_dir, (*memory, records), apply)
    gate_graph = Graph().parse(records, format="turtle")
    subjects = sorted({str(subject) for gate in gate_graph.subjects(RDF.type, ENG.EvalGate)
                       for subject in gate_graph.objects(gate, ENG.gateSubject) if isinstance(subject, URIRef)})
    out_dir.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="grounded-eval-loop-") as scratch:
        scratch = Path(scratch)
        before_dir = scratch / "before"
        before_dir.mkdir()
        for i, path in enumerate(memory):
            # Resolve relative IRIs at the original path; preserve per-file version provenance.
            document = Graph().parse(path, format="turtle")
            document.serialize(before_dir / f"{i:08}.ttl", format="turtle")
        raw, before = asyncio.run(snapshot(before_dir, subjects))
        write_json(out_dir / "mcp-before.json", raw)
        dry = apply_gates(python, memory, records, scratch / "dry-output.ttl", out_dir / "dry-run-report.json",
                          timestamp=timestamp)
        report = dry
        after_counts = dry["after"]
        idem, diff = None, None
        if apply:
            after_file = out_dir / "memory-after.ttl"
            report = apply_gates(python, memory, records, after_file, out_dir / "apply-report.json",
                                 apply=True, timestamp=timestamp)
            rerun = out_dir / "memory-after-rerun.ttl"
            apply_gates(python, (after_file,), records, rerun, out_dir / "rerun-report.json",
                        apply=True, timestamp=timestamp)
            after_graph = Graph().parse(after_file, format="turtle")
            rerun_graph = Graph().parse(rerun, format="turtle")
            idem = {"isomorphic": isomorphic(after_graph, rerun_graph)}
            write_json(out_dir / "idempotency.json", idem)
            after_counts = counts(after_graph)
            after_dir = scratch / "after"
            after_dir.mkdir()
            after_graph.serialize(after_dir / after_file.name, format="turtle")
            raw, after = asyncio.run(snapshot(after_dir, subjects))
            write_json(out_dir / "mcp-after.json", raw)
            diff = mcp_diff(before, after)
            write_json(out_dir / "mcp-diff.json", diff)

    # Process-miner preserves distinct histories that reuse the same URI.
    before_counts = report.get("before")
    if before_counts is None:
        before_counts = dry.get("before")
    if before_counts is None:
        before_graph = Graph()
        for path in memory:
            before_graph.parse(path, format="turtle")
        before_counts = counts(before_graph)

    summary = {"run": run.name, "mode": "apply" if apply else "dry-run",
               "counts": {"before": before_counts, "after": after_counts},
               "gates": report["gates"], "feedback": report.get("feedback", []),
               "shacl": report["shacl_conforms"] if "shacl_conforms" in report else report["shacl"],
               "idempotency": idem, "mcp_diff": diff}
    write_json(out_dir / "loop-summary.json", summary)
    text(out_dir / "loop-summary.md", summary_markdown(summary))
    if idem is not None and not idem["isomorphic"]:
        raise RuntimeError(f"gate application is not idempotent; see {out_dir / 'idempotency.json'}")
    return out_dir
