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
from .prepare import prepare
from .records import records
from .runner import import_responses, run_arms, run_judges
from .scoring import score


def repository_root():
    override = os.environ.get("GROUNDED_EVAL_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    for parent in PACKAGE.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "tasks").is_dir():
            return parent
    raise ValueError("repository root not found; set GROUNDED_EVAL_ROOT")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m grounded_eval")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "run-arms", "make-judge-prompts", "run-judges", "score", "records"):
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
    args = parser.parse_args(argv)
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
