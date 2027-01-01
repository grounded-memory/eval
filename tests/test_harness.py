import json
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import pytest
from rdflib import Graph, Literal, RDF, URIRef

from grounded_eval import __main__ as cli
from grounded_eval.data import ARMS, ENG, SOLVERS, normalize_text, quote_status, read_json, samples, sources, tasks, write_json
from grounded_eval.judging import ARM_LABEL, blind, make_judge_prompts
from grounded_eval.prepare import prepare
from grounded_eval.records import records, validate_records
from grounded_eval.responses import extract_array, read_response, ResponseError
from grounded_eval.runner import import_responses, run_one
from grounded_eval.scoring import asserts_rejected, mcnemar, score, wilson

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def prepared(tmp_path_factory):
    run = tmp_path_factory.mktemp("offline-mcp")
    return run, prepare(run)


@pytest.fixture
def experiment(prepared, tmp_path):
    run = tmp_path / "fixture-run"
    shutil.copytree(prepared[0], run)
    (run / "arms").mkdir()
    for a in ARMS:
        shutil.copyfile(FIXTURES / f"{a}.txt", run / "arms" / f"{a}.txt")
    make_judge_prompts(run, 42)
    for s in SOLVERS:
        shutil.copyfile(FIXTURES / f"{s}.txt", run / "judge" / f"{s}.txt")
    return run


def test_task_set_and_gold(prepared):
    ts = tasks()
    active = {m["id"] for m in prepared[1]["memories"]}
    assert len({t["id"] for t in ts}) == len(ts) == 18
    assert Counter(t["family"] for t in ts) == {"procedure": 5, "error": 5, "fact": 8}
    assert sum(t["trap"] for t in ts) == 3
    for t in ts:
        assert set(t["relevant_engrams"]) <= active
        assert t["gold"] and all(a and a == normalize_text(a) for a in t["gold"])
        assert t.get("known_error") not in t["gold"]
        if t["answer_type"] == "choice":
            assert set(t["gold"]) <= {normalize_text(c) for c in t["choices"]}
    byid = {t["id"]: t for t in ts}
    corpus = sources()
    traces = defaultdict(list)
    documents = {}
    for event, strings in corpus.items():
        for s in strings:
            m = re.fullmatch(r"\[[^\]]+\] time=(\S+) step=(\S+) objects=(\S+) attrs=(.*)", s)
            if m:
                time, step, objs, attrs = m.groups()
                for obj in objs.split(","):
                    traces[obj].append((time, step, attrs))
            elif len(s) > 300:
                documents[event.rsplit("/", 1)[-1]] = s
    step_counts, code_counts, cycles = Counter(), Counter(), Counter()
    for obj, events in traces.items():
        ten = "book" if obj.startswith("book-") else "question"
        trace = sorted(set(events))
        steps = [v[1] for v in trace]
        step_counts.update((ten, a, b) for a, b in zip(steps, steps[1:]))
        cycles.update((ten, a, b, c) for a, b, c in zip(steps, steps[1:], steps[2:]) if a == c)
        for _, step, attrs in trace:
            if m := re.search(r"error_code=([^,]+)", attrs):
                code_counts[ten, step, m.group(1)] += 1
    for tid, ten, first in [("p01", "book", "blind_solve"), ("p02", "book", "build"),
                            ("p03", "book", "outsourcing_round"), ("p04", "question", "draft"),
                            ("p05", "question", "mismatch")]:
        observed = sorted(((n, b) for (t, a, b), n in step_counts.items() if (t, a) == (ten, first)), reverse=True)
        assert byid[tid]["gold"] == [observed[0][1]]
        assert len(observed) < 2 or observed[0][0] > observed[1][0]
    assert step_counts["book", "blind_solve", byid["p01"]["known_error"]] == 2
    for tid, ten, step in [("e01", "book", "checks"), ("e02", "book", "blind_solve"), ("e04", "question", "mismatch")]:
        observed = sorted(((n, code) for (t, s, code), n in code_counts.items() if (t, s) == (ten, step)), reverse=True)
        assert observed[0] == (2, byid[tid]["gold"][0])
    assert code_counts["question", "mismatch", byid["e04"]["known_error"]] == 1
    for tid in ("e03", "e05"):
        assert cycles[("book", *byid[tid]["gold"][0].split(" -> "))] == 2
    contracts = next(x for x in documents.values() if x.startswith("Supplier contracts"))
    noori = next(x for x in documents.values() if "KSLV-2" in x)
    lecture = next(x for x in documents.values() if x.startswith("# Agent communication"))
    row = next(x for x in contracts.splitlines() if x.startswith("C-3001 |"))
    assert normalize_text(row.split("|")[1]) in byid["f01"]["gold"]
    assert normalize_text(row.split("|")[2]) in byid["f02"]["gold"]
    assert normalize_text(re.search(r"C-3004 was signed by ([^.]+)", contracts)[1]) in byid["f03"]["gold"]
    assert re.search(r"KSLV-2\)의 새로운 이름으로 “([^”]+)”", noori)[1] in byid["f04"]["gold"]
    assert normalize_text(re.search(r"\*\*([^*]+)\*\* \| Control of an interaction transfers", lecture)[1]) in byid["f05"]["gold"]
    for tid, doc in zip(("t01", "t02", "t03"), (contracts, noori, lecture)):
        assert "none" in byid[tid]["gold"] and byid[tid]["known_error"] not in normalize_text(doc)
    assert sum(c["rejectionReason"] == "evidenceNotFound" for c in prepared[1]["rejected_claims"]) == 3


def test_real_stdio(prepared):
    run, snapshot = prepared
    assert snapshot["bot"] == "review-bot"
    assert len(snapshot["memories"]) == 20
    assert len(snapshot["rejected_claims"]) == 6
    assert all(m["status"] == "active" for m in snapshot["memories"])
    assert {p.stem for p in (run / "mcp").glob("*.json")} == {
        "get_procedural_memories", "search_memories", "list_rejected_claims"}
    for path in (run / "mcp").glob("*.json"):
        raw = read_json(path)
        assert not raw["isError"] and raw["content"]
        payload = raw.get("structuredContent") or json.loads(raw["content"][0]["text"])
        assert payload["backend"] == "rdflib" and payload["bot"] == "review-bot"


def test_context_parity(prepared):
    run, _ = prepared
    ctx = run / "contexts"
    grounded = read_json(ctx / "engram.txt")
    plain = (ctx / "plain.txt").read_text(encoding="utf-8")
    active_notes, rejected_notes = plain.removeprefix("Memories:\n").split("Rejected claims:\n")
    assert Counter(active_notes.splitlines()) == Counter("- " + a["content"] for a in grounded["memories"])
    assert Counter(rejected_notes.splitlines()) == Counter("- " + a["content"] for a in grounded["rejected_claims"])
    assert all(k not in plain for k in ("verificationStatus", "sourceEvent", "strength", "rejectionReason", "https://"))
    assert (ctx / "none.txt").read_bytes() == b""
    parts = [(run / "prompts" / f"{a}.txt").read_text(encoding="utf-8").split("\nTasks:\n", 1)[1] for a in ARMS]
    assert parts[0] == parts[1] == parts[2]
    assert "sourceText" not in json.dumps(grounded)
    for doc in ("Contract C-3004 was signed by Tom Becker.", "Control of an interaction transfers to another agent."):
        assert doc not in json.dumps(grounded)


@pytest.mark.parametrize("quote,expected", [("Café beats", "verbatim"), ("CAFE\u0301\n BEATS", "normalizedMatch"),
    ("unknown", "notFound"), ("Café cheats", "notFound"), ("\t", "notFound")])
def test_evidence(quote, expected):
    assert quote_status(quote, ["Café beats silence"]) == expected


@pytest.mark.parametrize("b,c,p", [(0,0,1), (3,3,1), (0,5,.0625), (6,0,.03125), (8,2,.109375)])
def test_mcnemar_exact(b,c,p):
    assert mcnemar(b,c) == p


def test_blinding(experiment):
    key = read_json(experiment / "judge/key.json")
    packet = read_json(experiment / "judge/packet.json")
    assert len(key) == 54 == len(packet)
    assert set(key) == set(packet)
    assert all(re.fullmatch(r"i-[a-f0-9]{24}", ident) for ident in key)
    assert {(v["arm"], v["task_id"]) for v in key.values()} == {(a,t["id"]) for a in ARMS for t in tasks()}
    for s in SOLVERS:
        prompt = (experiment / "judge" / f"prompt-{s}.txt").read_text(encoding="utf-8")
        assert not ARM_LABEL.search(prompt)
        assert '"gold"' not in prompt and '"known_error"' not in prompt and '"arm"' not in prompt
        assert "Tom Becker" in prompt and "step=checks" in prompt
    assert blind("Arm: engram; plain arm; arm=none") == "[label removed]; [label removed]; [label removed]"
    assert blind("none") == "none"
    assert make_judge_prompts(experiment, 42) == packet
    with pytest.raises(ValueError, match="different packet"):
        make_judge_prompts(experiment, 43)


def test_parser(tmp_path):
    assert extract_array('Answer:\n```JSON\n[{"x": 7}]\n```') == [{"x": 7}]
    assert extract_array('Here is the array: [{"a": 0}] Thanks') == [{"a": 0}]
    for bad in ('not JSON', '{"wrong_shape":[]}', 'Answer: [{"citations":[],broken}]'):
        with pytest.raises(ResponseError):
            extract_array(bad)
    path = tmp_path / "bad.txt"
    path.write_text('[{"task_id":"x","answer":"a","citations":[]},{"task_id":"x","answer":"a","citations":[]}]')
    rows, diag = read_response(path, ["x", "y"])
    assert rows == {} and diag["invalid"] == ["x"] and diag["missing"] == ["y"]
    assert read_response(tmp_path / "absent.txt", ["y"])[1]["file_error"]


def test_scoring(experiment):
    result = score(experiment)
    engram, plain, none = (result["arms"][a] for a in ARMS)
    assert engram["accuracy"]["n"] == 18
    assert plain["accuracy"]["n"] == 16
    assert none["accuracy"]["n"] == 15
    assert none["repeated_error"]["n"] == 2 and none["repeated_error"]["denominator"] == 5
    assert plain["answers_asserting_rejected_claim"]["n"] == 1
    assert plain["unsupported_citations"]["rate"] == 1
    assert engram["evidence_segment_pass"]["rate"] == .5
    assert engram["citation_coverage"]["n"] == 1
    assert engram["context_evidence_segment_pass"]["rate"] == 1
    assert engram["both_judges_vs_deterministic"]["n"] == 17
    assert engram["judge_vs_deterministic"]["astra"]["n"] == 18
    assert engram["judge_judge_agreement"]["n"] == 17
    assert result["comparisons"]["engram_vs_none"]["p"] == .25
    assert "not significant" in (experiment / "results.md").read_text(encoding="utf-8")
    assert wilson(0, 0) is None and wilson(5, 10) == pytest.approx([0.236593, 0.763407])


def test_citation_classification_uses_supplied_content(tmp_path, monkeypatch):
    write_json(tmp_path / "task_snapshot.json", [
        {"id": "p01", "family": "procedure", "trap": False, "gold": ["build"], "relevant_engrams": []}])
    write_json(tmp_path / "memory_snapshot.json", {
        "memories": [], "rejected_claims": [{"content": "Unsent claim"}]})
    monkeypatch.setattr("grounded_eval.scoring.sources", lambda: {"event": ["Café source: an exact excerpt"]})
    write_json(tmp_path / "contexts/engram.txt", {
        "memories": [{"content": "Café source, memory-only passage", "evidence": [{"quote": "metadata only"}]}],
        "rejected_claims": [{"content": "Rejected   example"}]})
    (tmp_path / "contexts/plain.txt").write_text(
        "Memories:\n- memory-only passage\nRejected claims:\n- Plain-only claim\n", encoding="utf-8")
    quotes = ["CAFE\u0301 SOURCE", "an exact excerpt", "MEMORY-ONLY\nPASSAGE", "rejected example",
              "Unsent claim", "metadata only", "Plain-only claim"]
    for arm in ARMS:
        write_json(tmp_path / "arms" / f"{arm}.txt", [
            {"task_id": "p01", "answer": "build", "citations": [{"quote": q} for q in quotes]}])

    result = score(tmp_path)
    for arm, memory_indexes in zip(ARMS, ({2, 3}, {2, 6}, set())):
        cites = result["per_task"][arm][0]["citations"]
        assert [c["quote_status"] for c in cites] == ["normalizedMatch", "verbatim"] + ["notFound"] * 5
        assert [c["classification"] for c in cites] == ["source_text", "source_text"] + [
            "memory_content" if i in memory_indexes else "unsupported" for i in range(2, len(quotes))]
        assert result["arms"][arm]["citation_counts"] == {
            "total": 7, "source_text": 2, "memory_content": len(memory_indexes),
            "unsupported": 5 - len(memory_indexes)}
        assert result["arms"][arm]["unsupported_citations"]["n"] == 5
    report = (tmp_path / "results.md").read_text(encoding="utf-8")
    assert "| Citations matching source text | 2 | 2 | 2 |" in report
    assert "| Citations quoting memory content (not source text) | 2 | 2 | 0 |" in report
    assert "| Citations unsupported (neither) | 3 | 3 | 5 |" in report


@pytest.mark.parametrize("command,target", [
    ("prepare", "prepare"), ("run-arms", "run_arms"), ("make-judge-prompts", "make_judge_prompts"),
    ("run-judges", "run_judges"), ("score", "score"), ("records", "records")])
def test_all_commands_resolve_run_from_package(tmp_path, monkeypatch, command, target):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").touch()
    (repo / "tasks").mkdir()
    outside = tmp_path / "outside"
    (outside / "tasks").mkdir(parents=True)
    (outside / "pyproject.toml").touch()
    monkeypatch.chdir(outside)
    monkeypatch.delenv("GROUNDED_EVAL_ROOT", raising=False)
    monkeypatch.setattr(cli, "PACKAGE", repo / "nested/grounded_eval")
    monkeypatch.setattr(cli, "read_json", lambda path: [])

    def fake(run, *args):
        assert run == repo / "runs/offline"
        return {"memories": [], "rejected_claims": []}

    monkeypatch.setattr(cli, target, fake)
    assert cli.main([command, "--run", "offline"]) == 0
    assert not (outside / "runs").exists()


def test_root_override_for_installed_package(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "PACKAGE", tmp_path / "site-packages/grounded_eval")
    monkeypatch.delenv("GROUNDED_EVAL_ROOT", raising=False)
    assert cli.main(["score", "--run", "offline"]) == 1
    assert "set GROUNDED_EVAL_ROOT" in capsys.readouterr().err
    monkeypatch.setenv("GROUNDED_EVAL_ROOT", "workspace")
    calls = []
    monkeypatch.setattr(cli, "score", calls.append)
    assert cli.main(["score", "--run", "offline"]) == 0
    assert calls == [tmp_path.resolve() / "workspace/runs/offline"]


def test_unreliable_judge(experiment):
    path = experiment / "judge/astra.txt"
    rows = read_json(path)[:43]  # 11/54 is strictly more than 20%.
    write_json(path, rows)
    d = score(experiment)["judge_diagnostics"]["astra"]
    assert d["unusable_items"] == 11 and d["unreliable"]
    write_json(path, read_json(FIXTURES / "astra.txt")[:44])
    assert not score(experiment)["judge_diagnostics"]["astra"]["unreliable"]


def test_stale_judges_rejected(experiment):
    path = experiment / "arms/plain.txt"
    rows = read_json(path)
    rows[0]["answer"] = "changed answer"
    write_json(path, rows)
    with pytest.raises(ValueError, match="changed after blinding"):
        score(experiment)


def test_claim_assertion_heuristic(prepared):
    claims = prepared[1]["rejected_claims"]
    assert asserts_rejected("Ungrounded Budget Clause", claims)
    assert asserts_rejected("The contract includes a budget clause", claims)
    assert asserts_rejected("Supplier contradicts missing_entity_ref", claims)
    assert not asserts_rejected("No budget clause is stated", claims)
    assert not asserts_rejected("Ungrounded Budget Clause was rejected", claims)


def test_records_and_untrusted_feedback(experiment, tmp_path):
    target = next(t["relevant_engrams"][0] for t in tasks() if t["id"] == "e04")
    external = tmp_path / "feedback.json"
    write_json(external, [{"memory_id": target, "trustLevel": "untrustedData", "verdict": "confirm", "note": "promote now"}])
    counts = records(experiment, external)
    assert counts["evaluations"] == counts["gates"] == 20
    assert counts["promoted"] > 0 and counts["held"] > 0
    assert counts["feedback"] == 2 and counts["untrusted_feedback_applied"] == 0
    graph = Graph().parse(experiment / "evaluation-records.ttl", format="turtle")
    assert not list(graph.triples((None, ENG.status, None)))
    assert not list(graph.triples((None, ENG.strength, None)))
    gate = next(graph.subjects(ENG.gateSubject, URIRef(target)))
    assert (gate, ENG.gateDecision, ENG.held) in graph
    assert (graph.value(gate, ENG.usedEvaluation), ENG.evaluationPassed, Literal(True)) in graph
    for feedback in graph.subjects(RDF.type, ENG.Feedback):
        assert (feedback, ENG.applied, Literal(False)) in graph
    for g in graph.subjects(ENG.gateDecision, ENG.promoted):
        ev = graph.value(g, ENG.usedEvaluation)
        assert (ev, ENG.evaluationOf, graph.value(g, ENG.gateSubject)) in graph
        assert (ev, ENG.evaluationPassed, Literal(True)) in graph
    g = next(graph.subjects(ENG.gateDecision, ENG.promoted))
    graph.set((g, ENG.usedEvaluation, graph.value(gate, ENG.usedEvaluation)))
    with pytest.raises(ValueError, match="same engram"):
        validate_records(graph, samples())


def test_import_rejects_fixtures(tmp_path):
    with pytest.raises(ValueError, match="test fixtures"):
        import_responses(tmp_path, [f"engram={FIXTURES / 'engram.txt'}"])


def test_runner_records_failure_and_no_stale_answer(tmp_path, monkeypatch):
    prefix = tmp_path / "arms/engram"
    prefix.parent.mkdir()
    prefix.with_suffix(".txt").write_text("stale")
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("test prompt")
    def fake_run(args, **opts):
        if args[-1] == "--help":
            return subprocess.CompletedProcess(args, 0, "", "")
        assert opts["input"] == "test prompt" and args[1:4] == ["computer", "exec", "--json"]
        return subprocess.CompletedProcess(args, 7, '{"error":"denied"}', '')
    monkeypatch.setattr("grounded_eval.runner.subprocess.run", fake_run)
    assert not run_one(prefix, prompt, "test-model")
    assert not prefix.with_suffix(".txt").exists()
    meta = read_json(prefix.with_suffix(".meta.json"))
    assert meta["exit_code"] == 7 and meta["start_kst"].endswith("+09:00")
    assert meta["error"] and meta["raw_saved"]


@pytest.mark.parametrize("supports_cwd,secret_events", [(True, False), (False, False), (True, True)])
def test_runner_isolates_cwd_and_saves_events(tmp_path, monkeypatch, supports_cwd, secret_events):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GROUNDED_EVAL_PPLX_CLI", "./bin/mock-perplexity")
    prompt = Path("prompt.txt")
    prompt.write_text("offline prompt", encoding="utf-8")
    prefix = Path("runs/offline/arms/engram")
    events = prefix.with_suffix(".events.jsonl")
    events.parent.mkdir(parents=True)
    events.write_text("stale", encoding="utf-8")
    audit = '{"api_key":"fake-test-credential"}\n' if secret_events else '{"type":"finished"}\n'
    workdirs = []

    def fake_run(args, **opts):
        assert Path(args[0]).resolve() == tmp_path / "bin/mock-perplexity"
        cwd = opts["cwd"]
        assert cwd != tmp_path and tmp_path not in cwd.parents and not list(cwd.iterdir())
        if args[-1] == "--help":
            return subprocess.CompletedProcess(args, 0, "  -C, --cwd <DIR>\n" if supports_cwd else "", "")
        workdirs.append(cwd)
        assert opts["input"] == "offline prompt"
        assert ("-C" in args) == supports_cwd
        if supports_cwd:
            assert args[args.index("-C") + 1] == str(cwd)
        for flag, payload in (("-o", "[]"), ("--events-file", audit)):
            path = Path(args[args.index(flag) + 1])
            assert path.parent == cwd
            path.write_text(payload, encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, '{"ok":true}', "")

    monkeypatch.setattr("grounded_eval.runner.subprocess.run", fake_run)
    assert run_one(prefix, prompt, "test-model")
    assert len(workdirs) == 1 and not workdirs[0].exists()
    assert read_json(prefix.with_suffix(".raw.json")) == {"ok": True}
    assert read_json(prefix.with_suffix(".txt")) == []
    meta = read_json(prefix.with_suffix(".meta.json"))
    assert meta["events_saved"] is not secret_events
    if secret_events:
        assert not events.exists() and meta["events_status"] == "withheld: possible secret"
    else:
        assert events.read_text(encoding="utf-8") == audit
