"""Bundled inputs and comparison helpers."""

import json
from pathlib import Path
import sys

from rdflib import Graph, Namespace, RDF

PACKAGE = Path(__file__).resolve().parent
DATA = PACKAGE / "_data" if (PACKAGE / "_data").is_dir() else PACKAGE.parent
VENDOR = DATA / "vendor"
SERVER = VENDOR / "mcp-server"
# Use the pinned implementation for both local re-checks and the server subprocess.
sys.path.insert(0, str(SERVER / "src"))
_previous_bytecode_setting = sys.dont_write_bytecode
try:
    sys.dont_write_bytecode = True  # Keep the vendored tree free of caches.
    from grounded_mcp_server.evidence import normalize_text, verify_evidence_quote
finally:
    sys.dont_write_bytecode = _previous_bytecode_setting
    sys.path.pop(0)

ENG = Namespace("https://kairose-master.github.io/engram-ontology/ns#")
ARMS = ("engram", "plain", "none")
ARM_MODEL = "pplx_asi_opus_5_6"
SOLVERS = {"astra": "pplx_asi_gpt_6_3_astra", "neon": "pplx_asi_gemini_neon"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def text(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def write_json(path, value):
    text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def tasks():
    return read_json(DATA / "tasks/tasks.json")


def samples():
    graph = Graph()
    for file in sorted((SERVER / "examples/rdf").glob("*.ttl")):
        graph.parse(file, format="turtle")
    return graph


def sources(graph=None):
    graph = samples() if graph is None else graph
    return {str(event): sorted({str(value) for prop in (ENG.content, ENG.summary)
                               for value in graph.objects(event, prop)})
            for event in sorted(graph.subjects(RDF.type, ENG.RawEvent))}


def quote_status(quote, source_texts):
    if not quote or not quote.strip():
        return "notFound"
    checks = {verify_evidence_quote(s, quote)["checkedStatus"] for s in source_texts}
    return next((s for s in ("verbatim", "normalizedMatch") if s in checks), "notFound")


def evidence_checks(memory, corpus):
    return [quote_status(e.get("quote"), corpus.get(e.get("sourceEvent"), []))
            for e in memory["evidence"]]
