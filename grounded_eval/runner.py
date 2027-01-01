"""Opt-in Perplexity CLI runner; not used by offline prepare or scoring."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from .data import ARM_MODEL, ARMS, SOLVERS, text, write_json
from .responses import extract_array, ResponseError

CLI = "perplexity"
KST = ZoneInfo("Asia/Seoul")
SECRET = re.compile(r'(?i)(?:"(?:access[_-]?token|refresh[_-]?token|api[_-]?key|authorization|password|cookie|secret)"\s*:\s*"[^"\s]+|Bearer\s+[\w.\-]{8,}|(?:pplx|sk)-[A-Za-z0-9_-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)')


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


def safe(value):
    if SECRET.search(value):
        return False
    return not any(len(v) >= 8 and v in value for k, v in os.environ.items()
                   if re.search(r"TOKEN|SECRET|API.?KEY|PASSWORD", k, re.I))


def run_one(prefix, prompt, model):
    final = prefix.with_suffix(".txt")
    raw = prefix.with_suffix(".raw.json")
    events = prefix.with_suffix(".events.jsonl")
    for stale in (final, raw, events):
        stale.unlink(missing_ok=True)
    meta = {"model": model, "start_kst": now(), "exit_code": None, "raw_saved": False, "events_saved": False}
    prefix.parent.mkdir(parents=True, exist_ok=True)
    try:
        cli = os.path.expanduser(os.environ.get("GROUNDED_EVAL_PPLX_CLI") or CLI)
        if os.path.dirname(cli):
            cli = str(Path(cli).absolute())
        with TemporaryDirectory() as directory:
            workdir = Path(directory).resolve()
            output = workdir / "answer.txt"
            event_log = workdir / "events.jsonl"
            env = {**os.environ, "PPLX_HOME": str(Path.home() / ".pplx-profiles/default-profile")}
            options = dict(cwd=workdir, capture_output=True, text=True, encoding="utf-8", env=env)
            command = [cli, "computer", "exec"]
            help_result = subprocess.run([*command, "--help"], stdin=subprocess.DEVNULL, timeout=10, **options)
            invocation = [*command, "--json", "--device", "here", "--no-project", "--on-interaction", "deny",
                          "--model", model, "--timeout", "15m", "-o", str(output), "--events-file", str(event_log)]
            if help_result.returncode == 0 and re.search(r"^\s*-C(?:,|\s)", help_result.stdout, re.M):
                invocation.extend(["-C", str(workdir)])
            try:
                result = subprocess.run(invocation, input=prompt.read_text(encoding="utf-8"), timeout=960, **options)
                meta["exit_code"] = result.returncode
            finally:
                if event_log.is_file():
                    audit = event_log.read_text(encoding="utf-8")
                    if safe(audit):
                        text(events, audit)
                        meta["events_saved"] = True
                    else:
                        meta["events_status"] = "withheld: possible secret"
            try:
                json.loads(result.stdout)
            except ValueError:
                meta["raw_status"] = "stdout not JSON"
            else:
                if safe(result.stdout):
                    text(raw, result.stdout)
                    meta["raw_saved"] = True
                else:
                    meta["raw_status"] = "withheld: possible secret"
            if result.returncode:
                meta["error"] = "Perplexity exited nonzero"
            elif not output.is_file():
                meta["error"] = "Perplexity did not write the requested answer file"
            else:
                answer = output.read_text(encoding="utf-8")
                if not safe(answer):
                    meta["error"] = "answer withheld: possible secret"
                else:
                    text(final, answer)
                    try:
                        extract_array(answer)
                    except ResponseError:
                        meta["error"] = "final answer has no parseable array"
    except subprocess.TimeoutExpired:
        meta["error"] = "Perplexity invocation timed out"
    except (OSError, UnicodeError) as exc:
        meta["error"] = f"invocation failed: {type(exc).__name__}"
    finally:
        meta["end_kst"] = now()
        write_json(prefix.with_suffix(".meta.json"), meta)
    return "error" not in meta


def run_parallel(jobs):
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return all(list(pool.map(lambda job: run_one(*job), jobs)))


def import_responses(run, specs, model=None, *, judge=False):
    directory = run / ("judge" if judge else "arms")
    allowed = SOLVERS if judge else ARMS
    imports = {}
    for spec in specs:
        name, sep, filename = spec.partition("=")
        if not sep or name not in allowed or not filename or name in imports:
            raise ValueError(f"expected unique NAME=PATH for {', '.join(allowed)}")
        source = Path(filename).resolve()
        if any(parent.name == "fixtures" and parent.parent.name == "tests" for parent in source.parents):
            raise ValueError("test fixtures must not be imported as experiment responses")
        answer = source.read_text(encoding="utf-8")
        if not safe(answer):
            raise ValueError(f"{name}: possible secret in import")
        imports[name] = answer
    ok = True
    for name, answer in imports.items():
        for suffix in ("raw.json", "events.jsonl"):
            (directory / f"{name}.{suffix}").unlink(missing_ok=True)
        text(directory / f"{name}.txt", answer)
        meta = {"model": (model or SOLVERS[name]) if judge else model,
                "imported_at_kst": now(), "exit_code": None, "imported": True}
        try:
            extract_array(answer)
        except ResponseError as exc:
            ok = False
            meta["error"] = str(exc)
        write_json(directory / f"{name}.meta.json", meta)
    return ok


def run_arms(run, model=ARM_MODEL):
    return run_parallel([(run / "arms" / arm, run / "prompts" / f"{arm}.txt", model) for arm in ARMS])


def run_judges(run):
    return run_parallel([(run / "judge" / solver, run / "judge" / f"prompt-{solver}.txt", model)
                         for solver, model in SOLVERS.items()])
