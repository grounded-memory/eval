"""Command-line entry point for Stage 4."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys

from .data import ARM_MODEL, PACKAGE, read_json
from .judging import make_judge_prompts
from .loop import loop
from .prepare import prepare
from .records import records
from .runner import import_responses, run_arms, run_judges
from .scoring import score
from .suneung_pilot import run_pilot


def repository_root():
    override = os.environ.get("GROUNDED_EVAL_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    for parent in PACKAGE.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "tasks").is_dir():
            return parent
    raise ValueError("repository root not found; set GROUNDED_EVAL_ROOT")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="grounded-eval")
    commands = parser.add_subparsers(dest="command", required=True)
    pilot = commands.add_parser("suneung-pilot", help="score adjudicated Suneung items offline")
    source = pilot.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="JSON or JSONL evaluation records")
    source.add_argument("--dry-run", action="store_true", help="use only the built-in synthetic records")
    pilot.add_argument("--out-dir", type=Path, help="directory for report.json and report.md")
    pilot.add_argument("--phase", choices=("pilot", "confirmatory"), default="pilot")
    for name in ("prepare", "run-arms", "make-judge-prompts", "run-judges", "score", "records", "loop"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--run", required=True, help="run directory name within runs/")
        if name in ("run-arms", "run-judges"):
            cmd.add_argument("--import-response", action="append", default=[], metavar="NAME=PATH")
            if name == "run-arms":
                cmd.add_argument("--model", help=f"model ID (live default: {ARM_MODEL})")
        if name == "make-judge-prompts":
            cmd.add_argument("--seed", type=int, default=42)
        if name == "records":
            cmd.add_argument("--feedback", type=Path, help="JSON array of untrusted feedback")
        if name == "loop":
            cmd.add_argument("--memory", type=Path, action="append", help="input Turtle (repeatable)")
            cmd.add_argument("--records", type=Path, help="evaluation records Turtle")
            cmd.add_argument("--out-dir", type=Path, help="output directory (default: runs/<run>/loop)")
            cmd.add_argument("--apply", action="store_true", help="write and verify updated Turtle")
            cmd.add_argument("--process-miner-python", help="Python executable with grounded_process_miner")
            cmd.add_argument("--timestamp", help="ISO timestamp passed to apply-gates")
    args = parser.parse_args(argv)
    if args.command == "suneung-pilot":
        if not args.dry_run and args.out_dir is None:
            pilot.error("--input requires an explicit --out-dir")
        if args.dry_run and args.phase != "pilot":
            pilot.error("--dry-run is diagnostic only; use --phase pilot")
        try:
            out = args.out_dir or repository_root() / "runs" / "suneung_dry_run"
            report = run_pilot(out, input_path=args.input, dry_run=args.dry_run, phase=args.phase)
            print(report["title"])
            print(f"Wrote {out / 'report.json'} and {out / 'report.md'}")
            if report["stop_rules"]["pause"]:
                print("PAUSE: stop rules triggered; see reports.")
        except (OSError, ValueError) as exc:
            print(f"{args.command}: {exc}", file=sys.stderr)
            return 1
        return 0
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.run):
        parser.error("--run must be a simple directory name")
    try:
        run = repository_root() / "runs" / args.run
        if args.command == "prepare":
            snap = prepare(run)
            print(json.dumps({"run": str(run), "tasks_by_family": Counter(t["family"] for t in read_json(run / "task_snapshot.json")),
                              "active_memories": len(snap["memories"]), "rejected_claims": len(snap["rejected_claims"])}))
        elif args.command == "make-judge-prompts":
            print(f"Wrote {len(make_judge_prompts(run, args.seed))} blinded items to {run / 'judge'}")
        elif args.command == "score":
            score(run)
            print(f"Wrote {run / 'results.json'} and {run / 'results.md'}")
        elif args.command == "records":
            print(json.dumps(records(run, args.feedback)))
        elif args.command == "loop":
            out = loop(run, memory=args.memory, records=args.records, out_dir=args.out_dir, apply=args.apply,
                       process_miner_python=args.process_miner_python, timestamp=args.timestamp)
            print(f"Wrote {out / 'loop-summary.json'} and {out / 'loop-summary.md'}")
        else:
            judges = args.command == "run-judges"
            if args.import_response:
                ok = import_responses(run, args.import_response, getattr(args, "model", None), judge=judges)
            else:
                ok = run_judges(run) if judges else run_arms(run, args.model or ARM_MODEL)
            if not ok:
                print("One or more responses failed; see per-response metadata.", file=sys.stderr)
                return 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
