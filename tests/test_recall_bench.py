from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import importlib.util
import pytest

HAS_MEMORY_STORE = importlib.util.find_spec("grounded_memory_store") is not None
REQUIRES_MEMORY_STORE = pytest.mark.skipif(not HAS_MEMORY_STORE, reason="grounded_memory_store is not installed")

from grounded_eval import recall_bench as rb

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def cases():
    return rb.generate_recall_bench_cases()


@pytest.fixture(scope="module")
def results():
    return rb.run_recall_bench()


def lineage_labels(case):
    """Derive the labels independently, from source text and the derivation closure."""
    event = case.event
    texts = {(doc.tenant_id, doc.source_id): doc.text for doc in case.documents}
    text = texts[event.tenant_id, event.source_id]
    if event.new_text is not None:
        remaining = event.new_text
    elif event.span is not None:
        remaining = text[:event.span[0]] + text[event.span[1]:]
    else:
        remaining = ""
    texts[event.tenant_id, event.source_id] = remaining
    gone = {claim.key for claim in case.claims if claim.quote not in texts[claim.tenant_id, claim.source_id]}
    while True:
        more = {claim.key for claim in case.claims
                if any((claim.tenant_id, parent) in gone for parent in claim.derived_from)} - gone
        if not more:
            return gone
        gone |= more


def test_generation_is_deterministic(cases):
    assert cases == rb.generate_recall_bench_cases(100, 42)
    assert rb.dataset_sha256(cases) != rb.dataset_sha256(rb.generate_recall_bench_cases(100, 43))
    assert len(cases) == len({case.case_id for case in cases}) == 100
    assert Counter(case.category for case in cases) == {
        rb.FULL: 36, rb.PARTIAL: 24, rb.GRAPH: 16, rb.TENANT: 12, rb.CONTROL: 12}
    assert len({case.domain for case in cases}) == 6
    with pytest.raises(ValueError):
        rb.generate_recall_bench_cases(0)


@pytest.mark.parametrize("seed", [1, 42, 99])
def test_labels_match_independent_lineage_closure(seed):
    for case in rb.generate_recall_bench_cases(100, seed):
        assert {claim.key for claim in case.claims if claim.expected == rb.RETRACTED} == lineage_labels(case), case


def test_claims_are_grounded_and_parents_exist(cases):
    for case in cases:
        texts = {(doc.tenant_id, doc.source_id): doc.text for doc in case.documents}
        keys = {claim.key for claim in case.claims}
        assert len(keys) == len(case.claims)
        for claim in case.claims:
            assert texts[claim.tenant_id, claim.source_id].count(claim.quote) == 1
            assert all((claim.tenant_id, parent) in keys for parent in claim.derived_from)


def test_full_retractions_cover_one_to_three_hops(cases):
    full = [case for case in cases if case.category == rb.FULL]
    assert Counter(case.variant for case in full) == {"1-hop": 12, "2-hop": 12, "3-hop": 12}
    for case in full:
        chain = sorted((c for c in case.claims if c.expected == rb.RETRACTED), key=lambda c: c.hop)
        assert [c.hop for c in chain] == list(range(int(case.variant[0]) + 1))
        assert all(child.derived_from == (parent.claim_id,) for parent, child in zip(chain, chain[1:]))


def test_partial_edits_keep_sibling_clauses(cases):
    partial = [case for case in cases if case.category == rb.PARTIAL]
    assert Counter(case.variant for case in partial) == {"span-retraction": 12, "text-revision": 12}
    for case in partial:
        direct = [c for c in case.claims if c.source_id == case.event.source_id]
        assert Counter(c.expected for c in direct) == {rb.SUPPORTED: 2, rb.RETRACTED: 1}
        assert (case.event.span is None) != (case.event.new_text is None)


def test_graph_cases_contain_diamonds_and_cycles(cases):
    graphs = [case for case in cases if case.category == rb.GRAPH]
    assert set(Counter(case.variant for case in graphs).values()) == {4}
    for case in graphs:
        parents = {c.claim_id.rsplit("/", 1)[1]: {p.rsplit("/", 1)[1] for p in c.derived_from} for c in case.claims}
        if "diamond" in case.variant:
            assert parents["d"] == {"b", "c"}
        else:
            assert "c" in parents["b"] and "b" in parents["c"]


def test_tenant_cases_share_names_and_text(cases):
    for case in (case for case in cases if case.category == rb.TENANT):
        tenants = {doc.tenant_id for doc in case.documents}
        assert len(tenants) == 2
        mine, theirs = ({(c.claim_id, c.source_id, c.content) for c in case.claims if c.tenant_id == tenant}
                        for tenant in tenants)
        assert mine == theirs
        assert all(c.expected == rb.SUPPORTED for c in case.claims if c.tenant_id != case.event.tenant_id)


def test_controls_keep_every_policy_claim(cases):
    for case in (case for case in cases if case.category == rb.CONTROL):
        for claim in case.claims:
            unrelated = case.variant == "unrelated-retraction" and claim.source_id == case.event.source_id
            assert claim.expected == (rb.RETRACTED if unrelated else rb.SUPPORTED)


@REQUIRES_MEMORY_STORE
def test_recall_memory_has_no_errors(results):
    arm = results["arms"]["recall-memory"]
    assert arm["cases"] == 100
    assert arm["total_retracted_expected"] > 0 and arm["total_supported_expected"] > 0
    assert arm["retracted_claims_left"] == arm["supported_claims_wrongly_lost"] == 0
    assert arm["recall_precision"] == arm["recall_recall"] == arm["recall_f1"] == 1
    latency = arm["recall_latency_ms"]
    assert 0 < latency["p50"] <= latency["p95"] <= latency["max"]
    assert 0 < latency["mean"] <= latency["max"]


@REQUIRES_MEMORY_STORE
def test_recall_memory_arm_calls_the_real_engine(monkeypatch, cases):
    import grounded_memory_store as engine
    calls = Counter()
    for name in ("ingest_claim", "recall_source", "reverify_pending"):
        def spy(*args, _name=name, _real=getattr(engine, name), **kwargs):
            calls[_name] += 1
            return _real(*args, **kwargs)
        monkeypatch.setattr(engine, name, spy)
    rb.evaluate_arm(rb.RecallMemoryArm(), cases)
    assert calls == {"ingest_claim": sum(len(case.claims) for case in cases),
                     "recall_source": 100, "reverify_pending": 100}


@REQUIRES_MEMORY_STORE
def test_scorer_detects_a_broken_engine(monkeypatch, cases):
    """The zero-error result must depend on the engine, not on the scorer."""
    import grounded_memory_store as engine
    monkeypatch.setattr(engine, "reverify_pending", lambda *args, **kwargs: [])
    assert rb.evaluate_arm(rb.RecallMemoryArm(), cases)["supported_claims_wrongly_lost"] > 0
    monkeypatch.undo()
    real = engine.recall_source
    monkeypatch.setattr(engine, "recall_source", lambda *args, **kwargs: real(*args, **kwargs, max_depth=0))
    assert rb.evaluate_arm(rb.RecallMemoryArm(), cases)["retracted_claims_left"] > 0


@REQUIRES_MEMORY_STORE
def test_plain_notes_leaks_derived_claims_and_loses_siblings(results, cases):
    arm = results["arms"]["plain-notes"]
    derived = [c for case in cases for c in case.claims if c.expected == rb.RETRACTED and c.derived_from]
    assert arm["retracted_claims_left"] == len(derived) > 0
    assert set(arm["retracted_claims_left_by_hop"]) == {"1", "2", "3"}
    categories = arm["by_category"]
    assert categories[rb.FULL]["supported_claims_wrongly_lost"] == 0
    assert categories[rb.PARTIAL]["supported_claims_wrongly_lost"] == 48  # Two siblings in each of 24 cases.
    assert categories[rb.CONTROL]["supported_claims_wrongly_lost"] == 0

    keep = results["sensitivity"]["plain-notes-keep-on-edit"]
    assert keep["supported_claims_wrongly_lost"] == 0
    assert keep["retracted_claims_left"] > arm["retracted_claims_left"]
    assert "0" in keep["retracted_claims_left_by_hop"]
    with pytest.raises(ValueError):
        rb.PlainNotesArm("other")


@REQUIRES_MEMORY_STORE
def test_memory_less_loses_everything(results):
    arm = results["arms"]["memory-less"]
    assert arm["retracted_claims_left"] == 0
    assert arm["supported_claims_wrongly_lost"] == arm["total_supported_expected"] > 0
    assert arm["supported_claims_wrongly_lost_rate"] == 1
    assert arm["recall_recall"] == 1


def test_metrics_arithmetic():
    case = next(c for c in rb.generate_recall_bench_cases() if c.variant == "2-hop")
    # Three retracted claims, one supported. Leave one retracted claim and lose the supported one.
    left = next(claim.key for claim in case.claims if claim.hop == 2)
    metrics = rb._metrics([case], {left})
    assert (metrics["retracted_claims_left"], metrics["supported_claims_wrongly_lost"]) == (1, 1)
    assert metrics["recall_precision"] == metrics["recall_recall"] == metrics["recall_f1"] == pytest.approx(2 / 3)
    assert rb._latency([4, 1, 3, 2]) == {"mean": 2.5, "p50": 2, "p95": 4, "max": 4}


@pytest.mark.parametrize("adapter, package", [(rb.Mem0Adapter, "mem0ai"), (rb.GraphitiAdapter, "graphiti-core")])
def test_adapter_stubs(monkeypatch, adapter, package):
    monkeypatch.setattr(rb, "find_spec", lambda name: None)
    status = adapter().status()
    assert status["status"] == "not_installed"
    assert status["install"] == f"pip install {package}"
    assert status["usage"] and "not installed" in status["note"]
    monkeypatch.setattr(rb, "find_spec", lambda name: object())
    assert adapter().status()["status"] == "installed_not_run"


@REQUIRES_MEMORY_STORE
def test_cli_writes_results_and_report(tmp_path):
    out = tmp_path / "nested" / "bench"
    subprocess.run([sys.executable, "-m", "grounded_eval.recall_bench", "--cases", "100", "--out", str(out)],
                   cwd=ROOT, check=True, capture_output=True, text=True, timeout=120)
    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert results["dataset"]["synthetic"] is True
    assert set(results["arms"]) == {"recall-memory", "plain-notes", "memory-less"}
    assert set(results["adapters"]) == {"mem0", "graphiti"}
    for arm in results["arms"].values():
        assert set(arm["by_category"]) == set(rb.CATEGORIES)
        assert sum(part["retracted_claims_left"] for part in arm["by_category"].values()) == arm["retracted_claims_left"]
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "synthetic RecallBench dataset (100 cases)" in report
    for text in (*results["arms"], "mem0", "graphiti", "Retracted claims left"):
        assert text in report


@REQUIRES_MEMORY_STORE
def test_cli_supports_small_runs_and_rejects_zero(tmp_path):
    assert rb.main(["--cases", "1", "--out", str(tmp_path)]) == 0
    with pytest.raises(SystemExit):
        rb.main(["--cases", "0", "--out", str(tmp_path)])
