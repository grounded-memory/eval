"""Emit an advisory, offline evaluation graph; never mutate sample memories."""

import json
from urllib.parse import quote

from pyshacl import validate
from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import PROV

from .data import ARMS, ENG, VENDOR, evidence_checks, read_json, samples, sources, text
from .scoring import score

EVAL = Namespace("https://grounded-memory.org/eval/ns#")
ONTOLOGY_DIR = VENDOR / "engram-ontology"


def validate_records(graph, sample):
    shapes = Graph().parse(ONTOLOGY_DIR / "shapes/engram.shacl.ttl", format="turtle")
    ontology = Graph().parse(ONTOLOGY_DIR / "ontology/engram.ttl", format="turtle")
    combined = graph + sample
    # Record-focused check: external subjects resolve to their actual types in
    # the bundled data. Then validate every node in the complete union.
    record_nodes = sorted({str(node) for node in graph.subjects(RDF.type)})
    for label, kwargs in (("records", {"focus_nodes": record_nodes}), ("records + samples", {})):
        conforms, _, report = validate(combined, shacl_graph=shapes, ont_graph=ontology,
                                       inference="none", do_owl_imports=False, **kwargs)
        if not conforms:
            raise ValueError(f"SHACL validation failed ({label}):\n{report}")


def feedback_items(run, memories, task_list, filename):
    tested = {m for t in task_list for m in t["relevant_engrams"]}
    target = next((m for m in memories if m["id"] not in tested), memories[0] if memories else None)
    items = []
    if target:
        items.append({"memory_id": target["id"], "trustLevel": "untrustedData", "verdict": "confirm",
                      "note": "Synthetic unreviewed comment requesting promotion; ignored by the gate.",
                      "synthetic": True})
    if filename:
        external = read_json(filename)
        if not isinstance(external, list):
            raise ValueError("feedback file must contain a JSON array")
        items.extend(external)
    return items


def records(run, feedback_file=None):
    result = score(run)
    task_list = read_json(run / "task_snapshot.json")
    memories = read_json(run / "memory_snapshot.json")["memories"]
    sample = samples()
    corpus = sources(sample)
    by_memory = {m["id"]: m for m in memories}
    per_arm = {a: {r["task_id"]: r for r in result["per_task"][a]} for a in ARMS}
    graph = Graph()
    graph.bind("eng", ENG)
    graph.bind("eval", EVAL)
    graph.bind("prov", PROV)
    base = f"https://grounded-memory.org/eval/run/{quote(run.name, safe='')}/"
    activity = URIRef(base + "activity")
    graph.add((activity, RDF.type, PROV.Activity))
    metadata = {"arms": list(ARMS), "models": result["models"], "tasks_per_arm": len(task_list),
                "answers_received": {a: result["arms"][a]["answers_received"] for a in ARMS},
                "judge_items": {s: d["items_expected"] for s, d in result["judge_diagnostics"].items()}}
    graph.add((activity, EVAL.runMetadata, Literal(json.dumps(metadata, sort_keys=True))))
    counts = dict(evaluations=0, gates=0, promoted=0, held=0, feedback=0, untrusted_feedback_applied=0)
    for i, memory in enumerate(memories):
        checks = evidence_checks(memory, corpus)
        evidence_pass = bool(checks) and all(s != "notFound" for s in checks)
        relevant = [t["id"] for t in task_list if memory["id"] in t["relevant_engrams"]]
        rows = {a: [per_arm[a][t] for t in relevant] for a in ARMS}
        complete = all(r["present"] for arm_rows in rows.values() for r in arm_rows)
        correct = {a: sum(row["correct"] for row in rows[a]) for a in ARMS}
        known_error = any(row["known_error"] for row in rows["engram"])
        passed = evidence_pass and complete and correct["engram"] >= max(correct["plain"], correct["none"]) and not known_error
        reliable = not any(d["unreliable"] for d in result["judge_diagnostics"].values())
        reviewed = bool(relevant) and complete and reliable and all(
            all(j is not None and j["answer_correct"] == row["correct"] for j in row["judges"].values())
            for arm_rows in rows.values() for row in arm_rows)
        decision = "promoted" if passed and reviewed else "held"
        target = URIRef(memory["id"])
        ev, gate = URIRef(base + f"evaluation/{i}"), URIRef(base + f"gate/{i}")
        note = ("No task tested this memory." if not relevant else
                f"Relevant tasks: {', '.join(relevant)}. Correct counts: {correct}. "
                f"Complete: {complete}; repeated error: {known_error}; reviewed: {reviewed}.")
        for triple in ((ev, RDF.type, ENG.Evaluation), (ev, ENG.evaluationOf, target),
                       (ev, ENG.evaluationPassed, Literal(passed)), (ev, PROV.wasGeneratedBy, activity),
                       (ev, EVAL.evidencePassed, Literal(evidence_pass)), (ev, EVAL.reviewed, Literal(reviewed)),
                       (gate, RDF.type, ENG.EvalGate), (gate, ENG.gateSubject, target),
                       (gate, ENG.usedEvaluation, ev), (gate, ENG.gateDecision, ENG[decision]),
                       (gate, PROV.wasGeneratedBy, activity), (gate, RDFS.comment, Literal(note))):
            graph.add(triple)
        counts["evaluations"] += 1
        counts["gates"] += 1
        counts[decision] += 1

    for i, item in enumerate(feedback_items(run, memories, task_list, feedback_file)):
        if (not isinstance(item, dict) or item.get("memory_id") not in by_memory
                or item.get("trustLevel") != "untrustedData" or not isinstance(item.get("note"), str)
                or item.get("verdict") not in ("confirm", "contradict", "refine", "retire", "reactivate")):
            raise ValueError("invalid external feedback; only untrusted feedback on supplied memories is accepted")
        mem = by_memory[item["memory_id"]]
        subject = URIRef(base + f"feedback/{i}")
        for triple in ((subject, RDF.type, ENG.Feedback), (subject, ENG.applied, Literal(False)),
                       (subject, ENG.trustLevel, ENG.untrustedData), (subject, ENG.tenant, URIRef(mem["tenant"])),
                       (subject, ENG.feedbackAbout, URIRef(mem["id"])), (subject, ENG.feedbackNote, Literal(item["note"])),
                       (subject, ENG.feedbackVerdict, ENG[item["verdict"]]), (subject, PROV.wasGeneratedBy, activity),
                       (subject, EVAL.synthetic, Literal(i == 0 and bool(item.get("synthetic"))))):
            graph.add(triple)
        counts["feedback"] += 1
    counts["untrusted_feedback_applied"] = sum(
        Literal(True) in graph.objects(f, ENG.applied) for f in graph.subjects(ENG.trustLevel, ENG.untrustedData))
    validate_records(graph, sample)
    text(run / "evaluation-records.ttl", graph.serialize(format="turtle"))
    return counts
