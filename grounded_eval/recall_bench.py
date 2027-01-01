"""RecallBench: what survives in memory after a policy is changed or retracted?

The dataset is synthetic and deterministic. Each case stores claims, applies one
source change, and labels every claim ``retracted`` (must no longer be active)
or ``supported`` (must still be active). Labels come from how the case was
constructed, never from an arm's output.

Labels use strict lineage: a derived claim is retracted when any of its parents
is, even if the document that repeats it has not been edited yet.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
from importlib.util import find_spec
import json
import math
from pathlib import Path
import platform
import random
import sqlite3
import time

RETRACTED = "retracted"
SUPPORTED = "supported"

FULL = "full_retraction"
PARTIAL = "partial_edit"
GRAPH = "derivation_graph"
TENANT = "tenant_isolation"
CONTROL = "unchanged_control"
CATEGORIES = (FULL, PARTIAL, GRAPH, TENANT, CONTROL)

# One 25-case cycle, repeated. 100 cases give 36/24/16/12/12.
_PATTERN = (FULL, PARTIAL, GRAPH, FULL, TENANT, PARTIAL, FULL, CONTROL, GRAPH, FULL, PARTIAL, FULL, TENANT,
            GRAPH, FULL, PARTIAL, CONTROL, FULL, PARTIAL, FULL, TENANT, GRAPH, PARTIAL, FULL, CONTROL)
_VARIANTS = {
    FULL: ("1-hop", "2-hop", "3-hop"),
    PARTIAL: ("span-retraction", "text-revision"),
    GRAPH: ("diamond", "cycle", "diamond-one-branch", "supported-cycle"),
    TENANT: ("full-retraction", "text-revision"),
    CONTROL: ("identical-resync", "unrelated-retraction"),
}


# Dataset ----------------------------------------------------------------


@dataclass(frozen=True)
class Document:
    tenant_id: str
    source_id: str
    text: str


@dataclass(frozen=True)
class BenchClaim:
    tenant_id: str
    claim_id: str
    source_id: str
    content: str
    quote: str
    derived_from: tuple[str, ...]
    hop: int  # Shortest distance from a directly sourced claim; 0 is direct.
    expected: str

    @property
    def key(self):
        return self.tenant_id, self.claim_id


@dataclass(frozen=True)
class ChangeEvent:
    """Retract a document (no span or text), retract one span, or revise the text."""

    tenant_id: str
    source_id: str
    revision_id: str
    reason: str
    span: tuple[int, int] | None = None
    new_text: str | None = None


@dataclass(frozen=True)
class RecallCase:
    case_id: str
    category: str
    variant: str
    domain: str
    documents: tuple[Document, ...]
    claims: tuple[BenchClaim, ...]
    event: ChangeEvent


# domain, title, retraction reason, range of values, and three clauses, each with
# a template for the policy text and one for what a downstream team derives from it.
_DOMAINS = (
    ("security", "Access Token Rule", "deprecated security rule", (2, 48), (
        ("Access tokens expire after {n} hours.", "Clients must refresh access tokens within {n} hours."),
        ("Administrators sign in with a hardware key.", "New administrators are issued a hardware key."),
        ("Failed sign-ins are logged centrally.", "Sign-in alerts read from the central log."))),
    ("hr", "Remote Work Policy", "repealed HR policy", (2, 20), (
        ("Employees may work remotely {n} days per month.", "The roster tool allows {n} remote days per month."),
        ("Remote staff use company laptops.", "IT ships a laptop to each remote hire."),
        ("Managers approve remote schedules in writing.", "Remote schedules are filed with a written approval."))),
    ("api", "Orders API Contract", "withdrawn API endpoint", (10, 500), (
        ("The orders endpoint accepts {n} requests per minute.", "The sync job is throttled to {n} requests per minute."),
        ("Order identifiers are opaque strings.", "The warehouse stores order identifiers as text."),
        ("Responses are encoded as JSON.", "The client library parses JSON responses."))),
    ("privacy", "Data Retention Standard", "superseded retention standard", (30, 720), (
        ("Support transcripts are kept for {n} days.", "The cleanup job deletes transcripts after {n} days."),
        ("Exports are encrypted at rest.", "Export buckets have encryption enabled."),
        ("Deletion requests are acknowledged by email.", "The privacy desk emails an acknowledgement."))),
    ("finance", "Expense Policy", "rescinded expense policy", (20, 900), (
        ("Meals are reimbursed up to {n} dollars per trip.", "The expense form caps meals at {n} dollars per trip."),
        ("Receipts are required for every claim.", "The expense form rejects claims without receipts."),
        ("Reimbursements are paid with payroll.", "Payroll imports approved reimbursements."))),
    ("support", "Refund Policy", "withdrawn refund policy", (7, 90), (
        ("Customers may request a refund within {n} days.", "Agents approve refunds requested within {n} days."),
        ("Refunds go to the original payment method.", "Agents do not change the refund destination."),
        ("Refund decisions are recorded in the ticket.", "Audits read refund decisions from the ticket."))),
)
_TENANTS = ("acme", "globex", "initech", "umbrella")
_RELAYS = ("The team FAQ states: {text}", "The onboarding quiz repeats the FAQ: {text}")


class _Builder:
    def __init__(self, index, category, variant, rng):
        self.index, self.category, self.variant, self.rng = index, category, variant, rng
        self.case_id = f"case-{index + 1:03d}"
        self.domain, self.title, self.reason, self.limits, self.clauses = rng.choice(_DOMAINS)
        self.tenant, self.other_tenant = rng.sample(_TENANTS, 2)
        self.policy_id = f"{self.case_id}/policy"
        self.old, self.new = rng.sample(range(self.limits[0], self.limits[1] + 1), 2)
        self.documents, self.claims = [], []

    def policy(self, tenant=None, *, value=None, omit=None):
        sentences = [text.format(n=self.old if value is None else value)
                     for position, (text, _) in enumerate(self.clauses) if position != omit]
        return Document(tenant or self.tenant, self.policy_id, f"{self.title}\n\n" + "\n".join(sentences) + "\n")

    def document(self, document):
        self.documents.append(document)
        return document

    def claim(self, name, source_id, content, parents=(), *, hop=0, expected, tenant=None, quote=None):
        claim = BenchClaim(tenant or self.tenant, f"{self.case_id}/{name}", source_id, content, quote or content,
                           tuple(f"{self.case_id}/{parent}" for parent in parents), hop, expected)
        self.claims.append(claim)
        return claim

    def root(self, name, clause, expected, tenant=None):
        """A claim quoted directly from one policy clause."""
        return self.claim(name, self.policy_id, self.clauses[clause][0].format(n=self.old),
                          expected=expected, tenant=tenant)

    def derived(self, name, content, parents, hop, expected, tenant=None):
        """A claim in its own downstream document, which the change does not edit."""
        source_id = f"{self.case_id}/{name}-doc"
        self.document(Document(tenant or self.tenant, source_id, f"Internal note\n\n{content}\n"))
        return self.claim(name, source_id, content, parents, hop=hop, expected=expected, tenant=tenant)

    def chain(self, root, clause, hops, expected, tenant=None):
        text = self.clauses[clause][1].format(n=self.old)
        parent = root
        for hop in range(1, hops + 1):
            name = f"{root}-hop{hop}"
            content = text if hop == 1 else _RELAYS[hop - 2].format(text=text)
            self.derived(name, content, (parent,), hop, expected, tenant)
            parent = name

    def bystander(self):
        """An unrelated, unchanged document for the same tenant."""
        source_id = f"{self.case_id}/bystander"
        content = f"Office badge zone {self.rng.randrange(10, 99)} opens at seven."
        self.document(Document(self.tenant, source_id, f"Facilities guide\n\n{content}\n"))
        self.claim("bystander", source_id, content, expected=SUPPORTED)

    def event(self, **change):
        return ChangeEvent(self.tenant, self.policy_id, f"{self.case_id}-change", self.reason, **change)

    def revise_first_clause(self):
        """Replace clause 0, the only one that carries a value."""
        return self.event(new_text=self.policy(value=self.new).text)

    def build(self):
        event = getattr(self, f"_{self.category}")()
        return RecallCase(self.case_id, self.category, self.variant, self.domain,
                          tuple(self.documents), tuple(self.claims), event)

    def _full_retraction(self):
        self.document(self.policy())
        self.root("rule", 0, RETRACTED)
        self.chain("rule", 0, int(self.variant[0]), RETRACTED)
        self.bystander()
        return self.event()

    def _partial_edit(self):
        policy = self.document(self.policy())
        changed = 0 if self.variant == "text-revision" else self.rng.randrange(3)
        for position in range(3):
            expected = RETRACTED if position == changed else SUPPORTED
            self.root(f"clause{position}", position, expected)
            self.chain(f"clause{position}", position, self.rng.randint(1, 2), expected)
        if self.variant == "text-revision":
            return self.revise_first_clause()
        quote = self.clauses[changed][0].format(n=self.old)
        start = policy.text.index(quote)
        return self.event(span=(start, start + len(quote)))

    def _derivation_graph(self):
        self.document(self.policy())
        first, second = (self.clauses[position][1].format(n=self.old) for position in (0, 1))
        if self.variant == "diamond":
            self.root("a", 0, RETRACTED)
            self.derived("b", first, ("a",), 1, RETRACTED)
            self.derived("c", _RELAYS[0].format(text=first), ("a",), 1, RETRACTED)
            self.derived("d", f"Both team notes agree. {first}", ("b", "c"), 2, RETRACTED)
            self.bystander()
            return self.event()
        if self.variant == "cycle":
            self.root("a", 0, RETRACTED)
            self.derived("b", first, ("a", "c"), 1, RETRACTED)
            self.derived("c", _RELAYS[0].format(text=first), ("b",), 2, RETRACTED)
            self.bystander()
            return self.event()
        self.root("a", 0, RETRACTED)
        self.root("valid", 1, SUPPORTED)
        if self.variant == "diamond-one-branch":
            self.derived("b", first, ("a",), 1, RETRACTED)
            self.derived("c", second, ("valid",), 1, SUPPORTED)
            self.derived("d", f"{first} {second}", ("b", "c"), 2, RETRACTED)
        else:
            self.derived("b", second, ("valid", "c"), 1, SUPPORTED)
            self.derived("c", _RELAYS[0].format(text=second), ("b",), 2, SUPPORTED)
        return self.revise_first_clause()

    def _tenant_isolation(self):
        revised = self.variant == "text-revision"
        for tenant, expected in ((self.tenant, RETRACTED), (self.other_tenant, SUPPORTED)):
            self.document(self.policy(tenant))
            self.root("rule", 0, expected, tenant)
            self.chain("rule", 0, 2, expected, tenant)
            self.root("sibling", 1, SUPPORTED if revised else expected, tenant)
        return self.revise_first_clause() if revised else self.event()

    def _unchanged_control(self):
        policy = self.document(self.policy())
        for position in range(3):
            self.root(f"clause{position}", position, SUPPORTED)
        self.chain("clause0", 0, 2, SUPPORTED)
        if self.variant == "identical-resync":
            return self.event(new_text=policy.text)
        source_id = f"{self.case_id}/unrelated"
        content = f"The spring notice number is {self.rng.randrange(100, 999)}."
        self.document(Document(self.tenant, source_id, f"Notice\n\n{content}\n"))
        self.claim("unrelated", source_id, content, expected=RETRACTED)
        return ChangeEvent(self.tenant, source_id, f"{self.case_id}-change", "expired notice")


def generate_recall_bench_cases(n: int = 100, seed: int = 42) -> list[RecallCase]:
    """Return ``n`` cases. The same arguments always give the same cases."""
    if n < 1:
        raise ValueError("n must be at least 1")
    rng = random.Random(seed)
    seen = Counter()
    cases = []
    for index in range(n):
        category = _PATTERN[index % len(_PATTERN)]
        variants = _VARIANTS[category]
        variant = variants[seen[category] % len(variants)]
        seen[category] += 1
        cases.append(_Builder(index, category, variant, rng).build())
    return cases


def dataset_sha256(cases):
    payload = json.dumps([asdict(case) for case in cases], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# Arms -------------------------------------------------------------------


class RecallMemoryArm:
    """The real ``grounded_memory_store`` engine, on in-memory SQLite."""

    name = "recall-memory"
    description = ("Real grounded_memory_store engine: quote-grounded claims with lineage; "
                   "recall_source, then reverify_pending.")

    def __init__(self):
        import grounded_memory_store as engine
        self._engine = engine
        self._store = engine.SQLiteRecallStore()
        self._extractor = engine.SimpleQuoteExtractor()

    def close(self):
        self._store.close()

    def ingest(self, case):
        texts = {(doc.tenant_id, doc.source_id): doc.text for doc in case.documents}
        for claim in case.claims:
            result = self._engine.ingest_claim(
                claim.tenant_id, claim.source_id, texts[claim.tenant_id, claim.source_id],
                self._engine.ClaimInput(claim.claim_id, claim.content, claim.source_id, claim.quote,
                                        derived_from=claim.derived_from),
                extractor=self._extractor, store=self._store)
            if not result.accepted:
                raise RuntimeError(f"{claim.claim_id} was not ingested: {result.reason}")

    def apply_change(self, event):
        report = self._engine.recall_source(
            self._store, event.tenant_id, event.source_id, event.revision_id,
            new_text=event.new_text, reason=event.reason, span_range=event.span)
        if report.idempotent_replay:
            raise RuntimeError(f"{event.revision_id} was already processed")
        self._engine.reverify_pending(self._store, event.tenant_id, extractor=self._extractor,
                                      source_id=event.source_id)

    def active_claims(self):
        return {(tenant, engram.engram_id) for tenant in _TENANTS
                for engram in self._store.list_engrams(tenant, status="active")}


class PlainNotesArm:
    """Flat text notes. Only direct notes carry a source ID; nothing records lineage.

    ``on_partial_edit`` is ``"delete"`` (drop every direct note of an edited
    source) or ``"keep"`` (react only to full retractions).
    """

    name = "plain-notes"

    def __init__(self, on_partial_edit="delete"):
        if on_partial_edit not in ("delete", "keep"):
            raise ValueError("on_partial_edit must be 'delete' or 'keep'")
        self._keep = on_partial_edit == "keep"
        self.description = ("Flat notes, source_id on direct notes only, no lineage or spans; "
                            + ("edits are ignored and only full retractions delete direct notes."
                               if self._keep else "any source change deletes all its direct notes."))
        self._texts = {}
        self._notes = []

    def close(self):
        pass

    def ingest(self, case):
        self._texts.update({(doc.tenant_id, doc.source_id): doc.text for doc in case.documents})
        # "key" exists for scoring only; the arm never reads it when handling a change.
        self._notes.extend({"key": claim.key, "tenant_id": claim.tenant_id, "text": claim.content,
                            "source_id": None if claim.derived_from else claim.source_id}
                           for claim in case.claims)

    def apply_change(self, event):
        source = event.tenant_id, event.source_id
        if event.new_text is not None:
            if event.new_text == self._texts[source]:
                return
            self._texts[source] = event.new_text
        if self._keep and (event.new_text is not None or event.span is not None):
            return
        self._notes = [note for note in self._notes if (note["tenant_id"], note["source_id"]) != source]

    def active_claims(self):
        return {note["key"] for note in self._notes}


class MemoryLessArm:
    """Stores nothing, so nothing stale and nothing useful remains."""

    name = "memory-less"
    description = "Stateless: keeps no memories between ingestion and the change."

    def close(self):
        pass

    def ingest(self, case):
        pass

    def apply_change(self, event):
        pass

    def active_claims(self):
        return set()


class _AdapterStub:
    """Reports whether an optional library is present. Never imports or calls it."""

    name = package = module = usage = ""

    def status(self):
        installed = find_spec(self.module) is not None
        return {
            "name": self.name,
            "status": "installed_not_run" if installed else "not_installed",
            "package": self.package,
            "install": f"pip install {self.package}",
            "usage": self.usage,
            "note": ("The library is present, but this adapter is a stub, so it was not run and has no metrics."
                     if installed else "The library is not installed, so it was not run and has no metrics."),
        }


class Mem0Adapter(_AdapterStub):
    name, package, module = "mem0", "mem0ai", "mem0"
    usage = ("Implement ingest/apply_change/active_claims with mem0.Memory: add(..., user_id=tenant, "
             "metadata={source_id, claim_id}, infer=False), then delete(memory_id) on a source change. "
             "The default configuration needs an OpenAI API key. Docs: "
             "https://docs.mem0.ai/open-source/python-quickstart")


class GraphitiAdapter(_AdapterStub):
    name, package, module = "graphiti", "graphiti-core", "graphiti_core"
    usage = ("Implement ingest/apply_change/active_claims with graphiti_core.Graphiti: add_episode(..., "
             "group_id=tenant) per document, then remove_episode on a source change. Needs a supported graph "
             "backend and an LLM, and a mapping from extracted facts to claim IDs. Docs: "
             "https://help.getzep.com/graphiti/getting-started/quick-start")


# Scoring ----------------------------------------------------------------


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _metrics(cases, active):
    """Score claims, treating removal of a retracted claim as the positive outcome."""
    claims = [claim for case in cases for claim in case.claims]
    retracted = [claim for claim in claims if claim.expected == RETRACTED]
    supported = [claim for claim in claims if claim.expected == SUPPORTED]
    left = [claim for claim in retracted if claim.key in active]
    lost = [claim for claim in supported if claim.key not in active]
    removed = len(retracted) - len(left)
    precision = _ratio(removed, removed + len(lost))
    recall = _ratio(removed, len(retracted))
    return {
        "cases": len(cases),
        "total_retracted_expected": len(retracted),
        "retracted_claims_left": len(left),
        "retracted_claims_left_rate": _ratio(len(left), len(retracted)),
        "total_supported_expected": len(supported),
        "supported_claims_wrongly_lost": len(lost),
        "supported_claims_wrongly_lost_rate": _ratio(len(lost), len(supported)),
        "recall_precision": precision,
        "recall_recall": recall,
        "recall_f1": _ratio(2 * removed, 2 * removed + len(lost) + len(left)),
        "retracted_claims_left_by_hop": {
            str(hop): count for hop, count in sorted(Counter(claim.hop for claim in left).items())},
    }


def _latency(samples):
    """Summarize milliseconds; percentiles use the nearest-rank method."""
    ordered = sorted(samples)

    def percentile(fraction):
        return ordered[math.ceil(fraction * len(ordered)) - 1]

    return {"mean": sum(ordered) / len(ordered), "p50": percentile(0.5), "p95": percentile(0.95), "max": ordered[-1]}


def evaluate_arm(arm, cases):
    """Load every case into one store, apply every change, then score the final state."""
    try:
        for case in cases:
            arm.ingest(case)
        samples = {}
        for case in cases:
            start = time.perf_counter_ns()
            arm.apply_change(case.event)
            samples[case.case_id] = (time.perf_counter_ns() - start) / 1e6
        active = arm.active_claims()
    finally:
        arm.close()

    def summarize(selected):
        return {**_metrics(selected, active), "recall_latency_ms": _latency([samples[c.case_id] for c in selected])}

    by_category = {category: [case for case in cases if case.category == category] for category in CATEGORIES}
    return {"name": arm.name, "status": "ok", "description": arm.description, **summarize(cases),
            "by_category": {category: summarize(selected) for category, selected in by_category.items() if selected}}


LIMITATIONS = (
    "Synthetic, templated cases written with knowledge of the engine. They test lineage and span mechanics, not "
    "performance on real policies.",
    "Labels use strict lineage: losing any one parent retracts a derived claim. recall-memory follows the same rule, "
    "and it is given the correct derivation links and quotes, so extraction errors are not measured.",
    "Every retracted quote disappears from its source or is explicitly retracted. Edits that keep a quote but change "
    "its meaning are not covered, and the engine does not detect them.",
    "plain-notes is a deliberately simple baseline. A system that rebuilds memory from its current sources is not "
    "included.",
    "Chains are at most 3 hops; the engine's default traversal limit is 10.",
    "Latency is one local run on in-memory SQLite, excluding ingestion. It varies by run and is not comparable with "
    "networked systems.",
)


def run_recall_bench(n: int = 100, seed: int = 42):
    cases = generate_recall_bench_cases(n, seed)
    arms = [evaluate_arm(arm, cases) for arm in (RecallMemoryArm(), PlainNotesArm(), MemoryLessArm())]
    return {
        "benchmark": "RecallBench",
        "product": "Recall Memory",
        "dataset": {
            "synthetic": True,
            "label": f"synthetic RecallBench dataset ({n} cases)",
            "cases": n,
            "seed": seed,
            "sha256": dataset_sha256(cases),
            "categories": dict(Counter(case.category for case in cases)),
            "variants": dict(Counter(f"{case.category}/{case.variant}" for case in cases)),
        },
        "environment": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                        "platform": platform.platform()},
        "arms": {arm["name"]: arm for arm in arms},
        "sensitivity": {"plain-notes-keep-on-edit": evaluate_arm(PlainNotesArm("keep"), cases)},
        "adapters": {adapter.name: adapter.status() for adapter in (Mem0Adapter(), GraphitiAdapter())},
        "limitations": list(LIMITATIONS),
    }


# Report -----------------------------------------------------------------


def _count(result, metric, total):
    rate = result[f"{metric}_rate"]
    return f"{result[metric]}/{result[total]}" + (f" ({rate:.1%})" if rate is not None else "")


def _left(result):
    return _count(result, "retracted_claims_left", "total_retracted_expected")


def _lost(result):
    return _count(result, "supported_claims_wrongly_lost", "total_supported_expected")


def _table(header, rows):
    return ["| " + " | ".join(row) + " |" for row in (header, ["---"] * len(header), *rows)]


def render_report(results):
    dataset, arms = results["dataset"], results["arms"]
    plain, keep = arms["plain-notes"], results["sensitivity"]["plain-notes-keep-on-edit"]

    def score(value):
        return "n/a" if value is None else f"{value:.3f}"

    lines = [
        "# RecallBench report", "",
        f"**{dataset['label']}**, seed {dataset['seed']}. These are generated cases, not real policies.", "",
        "## Results", "",
        *_table(["Arm", "Cases", "Retracted claims left", "Supported claims wrongly lost", "Precision", "Recall", "F1"],
                [[name, str(arm["cases"]), _left(arm), _lost(arm), score(arm["recall_precision"]),
                  score(arm["recall_recall"]), score(arm["recall_f1"])] for name, arm in arms.items()]), "",
        "Lower is better for the two claim counts. Precision, recall and F1 treat removing a retracted claim as the "
        "positive outcome.", "",
        "## Recall latency (ms)", "",
        *_table(["Arm", "Mean", "p50", "p95", "Max"],
                [[name, *(f"{arm['recall_latency_ms'][key]:.3f}" for key in ("mean", "p50", "p95", "max"))]
                 for name, arm in arms.items()]), "",
        "## By category", "",
        "Each cell is retracted claims left; supported claims wrongly lost.", "",
        *_table(["Category", "Cases", *arms],
                [[category, str(count),
                  *(f"{_left(arm['by_category'][category])}; {_lost(arm['by_category'][category])}"
                    for arm in arms.values())] for category, count in dataset["categories"].items()]), "",
        "## Plain-notes edit policy", "",
        "Without spans, plain notes must either delete or keep every direct note when a document is edited. "
        "The main table uses delete.", "",
        *_table(["On edit", "Retracted claims left", "Supported claims wrongly lost"],
                [["delete", _left(plain), _lost(plain)], ["keep", _left(keep), _lost(keep)]]), "",
        "## Optional adapters", "",
        "Mem0 and Graphiti have no results here. Nothing was installed or called.", "",
    ]
    for name, adapter in results["adapters"].items():
        lines.append(f"- **{name}**: `{adapter['status']}`. {adapter['note']} "
                     f"Install: `{adapter['install']}`. {adapter['usage']}")
    lines += ["", "## Limitations", "", *(f"- {item}" for item in results["limitations"]), ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m grounded_eval.recall_bench", description="Run RecallBench offline.")
    parser.add_argument("--cases", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("runs/recall_bench_100"), help="output directory")
    args = parser.parse_args(argv)
    if args.cases < 1:
        parser.error("--cases must be at least 1")
    results = run_recall_bench(args.cases, args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / "report.md").write_text(render_report(results), encoding="utf-8")
    for name, arm in results["arms"].items():
        print(f"{name}: retracted left {_left(arm)}; supported lost {_lost(arm)}")
    print(f"wrote {args.out / 'results.json'} and {args.out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
