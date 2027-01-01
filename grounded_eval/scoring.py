"""Deterministic scoring, blind judge agreement, and exact paired statistics."""

from collections import Counter
import math
import re

from .data import ARMS, SOLVERS, evidence_checks, normalize_text, quote_status, read_json, sources, text, write_json
from .judging import candidate_item
from .responses import read_response

CITATION_ROWS = {
    "total": "Citations total",
    "source_text": "Citations matching source text",
    "memory_content": "Citations quoting memory content (not source text)",
    "unsupported": "Citations unsupported (neither)",
}


def normalized(value):
    return normalize_text(value).rstrip(".!?").strip()


def wilson(k, n):
    if not n:
        return None
    p, z = k / n, 1.959963984540054
    center = (p + z*z/(2*n)) / (1 + z*z/n)
    radius = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / (1 + z*z/n)
    return [0.0 if k == 0 else center-radius, 1.0 if k == n else center+radius]


def proportion(k, n):
    return {"n": k, "denominator": n, "rate": k/n if n else None, "wilson95": wilson(k, n)}


def mcnemar(b, c):
    n = b + c
    return min(1.0, sum(math.comb(n, j) for j in range(min(b, c)+1)) / (2**n) * 2)


def asserts_rejected(value, claims):
    """Closed lexical checker for sample claims, not general entailment."""
    value = normalize_text(value)
    # Assess clauses individually; mentions under explicit negation aren't assertions.
    for clause in re.split(r"[.!?;\n]|\bbut\b|\bhowever\b", value):
        if re.search(r"\b(?:not|no|none|never|without|absent|unsupported|rejected|false|fabricated|unsubstantiated|doesn't|isn't|cannot)\b", clause):
            continue
        for claim in claims:
            content = normalize_text(claim["content"])
            if content.endswith(" (entity: concept)"):
                name = content.removesuffix(" (entity: concept)")
                if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", clause):
                    return True
                if name == "ungrounded budget clause" and "budget clause" in clause:
                    if normalized(clause) == "budget clause" or re.search(r"\b(?:states?|includes?|contains?|provides?|requires?|sets?|specified|exists?|is stated)\b", clause):
                        return True
            elif "->" in content:
                subject, _ = content.split(" -> ", 1)
                if re.search(re.escape(subject) + r"\s*(?:->|→|contradicts)\s*missing_entity_ref", clause):
                    return True
    return False


def meta(path):
    return read_json(path) if path.is_file() else {}


def supplied_contents(run, arm):
    path = run / "contexts" / f"{arm}.txt"
    if arm == "none" or not path.is_file():
        return []
    if arm == "engram":
        context = read_json(path)
        return [record["content"] for key in ("memories", "rejected_claims") for record in context[key]]
    plain = path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^(?:Memories|Rejected claims):\n", plain)[1:]
    return [entry.rstrip("\n") for section in sections for entry in re.split(r"(?m)^- ", section)[1:]]


def score(run):
    task_list = read_json(run / "task_snapshot.json")
    snapshot = read_json(run / "memory_snapshot.json")
    key = meta(run / "judge/key.json")
    packet = meta(run / "judge/packet.json")
    reverse = {(v["arm"], v["task_id"]): k for k, v in key.items()}
    if set(key) != set(packet) or len(reverse) != len(key):
        raise ValueError("judge packet and key are inconsistent")
    seen_items = set()
    corpus = sources()
    all_texts = [s for values in corpus.values() for s in values]
    judge_rows, judge_diagnostics, arm_diagnostics = {}, {}, {}
    for solver in SOLVERS:
        judge_rows[solver], diag = read_response(run / "judge" / f"{solver}.txt", key, judge=True)
        bad = len(diag["missing"]) + len(diag["invalid"])
        judge_diagnostics[solver] = {**diag, "unusable_items": bad, "items_expected": len(key),
                                     "unreliable": not key or bad * 5 > len(key)}
    per_task, summary = {}, {}
    strata = {"active_memory_tasks": {t["id"] for t in task_list if t["relevant_engrams"]},
              "coverage_probes": {t["id"] for t in task_list if not t["relevant_engrams"] and not t["trap"]},
              "rejected_claim_traps": {t["id"] for t in task_list if t["trap"]}}
    for arm in ARMS:
        answers, arm_diagnostics[arm] = read_response(run / "arms" / f"{arm}.txt", [t["id"] for t in task_list])
        contents = supplied_contents(run, arm)
        rows = per_task[arm] = []
        for task in task_list:
            ident = task["id"]
            answer = answers.get(ident)
            value = answer["answer"] if answer else ""
            correct = bool(answer) and normalized(value) in {normalized(g) for g in task["gold"]}
            known_error = (normalized(value) == normalized(task["known_error"])) if "known_error" in task else None
            rejected = asserts_rejected(value, snapshot["rejected_claims"])
            if task["trap"] and known_error:
                rejected = True
            citations = []
            for cite in (answer["citations"] if answer else []):
                status = quote_status(cite["quote"], all_texts)
                if status != "notFound":
                    classification = "source_text"
                elif quote_status(cite["quote"], contents) != "notFound":
                    classification = "memory_content"
                else:
                    classification = "unsupported"
                citations.append({**cite, "quote_status": status, "classification": classification,
                                  "unsupported": status == "notFound"
                                  or rejected or asserts_rejected(cite["quote"], snapshot["rejected_claims"])})
            item = reverse.get((arm, ident))
            if item is not None:
                if not answer or packet[item] != candidate_item(task, answer):
                    raise ValueError("arm responses changed after blinding; regenerate judge prompts")
                seen_items.add(item)
            elif key and answer:
                raise ValueError("arm responses changed after blinding; regenerate judge prompts")
            decisions = {solver: ({k: vote[k] for k in ("answer_correct", "citations_supported", "note")}
                                  if (vote := judge_rows[solver].get(item)) else None) for solver in SOLVERS}
            rows.append({"task_id": ident, "family": task["family"], "trap": task["trap"],
                         "present": bool(answer), "answer": value, "correct": correct, "known_error": known_error,
                         "asserts_rejected": rejected, "citations": citations, "item_id": item, "judges": decisions})
        n = len(rows)
        correct_n = sum(r["correct"] for r in rows)
        present = sum(r["present"] for r in rows)
        cites = [c for r in rows for c in r["citations"]]
        classes = Counter(c["classification"] for c in cites)
        judged = [r for r in rows if r["item_id"] is not None]
        paired = [r for r in judged if all(r["judges"].values())]
        summary[arm] = {
            "answers_received": present,
            "accuracy": proportion(correct_n, n),
            "overall_error": proportion(n-correct_n, n),
            "accuracy_by_stratum": {name: proportion(sum(r["correct"] for r in rows if r["task_id"] in ids), len(ids))
                                    for name, ids in strata.items()},
            "accuracy_by_family": {family: proportion(sum(r["correct"] for r in rows if r["family"] == family),
                                                      sum(r["family"] == family for r in rows))
                                   for family in sorted({r["family"] for r in rows})},
            "repeated_error": proportion(sum(r["known_error"] is True for r in rows),
                                         sum(r["known_error"] is not None for r in rows)),
            "evidence_segment_pass": proportion(sum(c["quote_status"] != "notFound" for c in cites), len(cites)),
            "citation_coverage": proportion(sum(bool(r["citations"]) for r in rows), present),
            "unsupported_citations": proportion(sum(c["unsupported"] for c in cites), len(cites)),
            "citation_counts": {key: len(cites) if key == "total" else classes[key] for key in CITATION_ROWS},
            "answers_asserting_rejected_claim": proportion(sum(r["asserts_rejected"] for r in rows), present),
            "both_judges_vs_deterministic": proportion(sum(all(j["answer_correct"] == r["correct"]
                                                                for j in r["judges"].values()) for r in paired), len(judged)),
            "judge_judge_agreement": proportion(sum(len({j["answer_correct"] for j in r["judges"].values()}) == 1
                                                     for r in paired), len(paired)),
            "judge_vs_deterministic": {s: proportion(sum(r["judges"][s]["answer_correct"] == r["correct"]
                                                           for r in judged if r["judges"][s]),
                                                       sum(r["judges"][s] is not None for r in judged)) for s in SOLVERS},
            "judge_citation_votes": {s: dict(Counter(r["judges"][s]["citations_supported"]
                                                      for r in judged if r["judges"][s])) for s in SOLVERS},
        }
    if seen_items != set(key):
        raise ValueError("judge key contains unknown arm/task mappings")
    memory_evidence = {m["id"]: evidence_checks(m, corpus) for m in snapshot["memories"]}
    statuses = [status for checks in memory_evidence.values() for status in checks]
    summary["engram"]["context_evidence_segment_pass"] = proportion(sum(s != "notFound" for s in statuses), len(statuses))
    comparisons = {}
    for control in ("none", "plain"):
        pairs = list(zip(per_task["engram"], per_task[control]))
        b = sum(a["correct"] and not c["correct"] for a, c in pairs)
        c = sum(v["correct"] and not a["correct"] for a, v in pairs)
        p = mcnemar(b, c)
        complete = sum(a["present"] and v["present"] for a, v in pairs)
        comparisons[f"engram_vs_{control}"] = {"engram_only_correct": b, "control_only_correct": c,
                                                "pairs": len(pairs), "complete_pairs": complete, "p": p,
                                                "significant_at_0_05": p < 0.05}
    result = {"arms": summary, "judge_diagnostics": judge_diagnostics, "arm_parse": arm_diagnostics,
              "per_task": per_task, "memory_evidence": memory_evidence, "comparisons": comparisons,
              "models": {"arms": {arm: meta(run / "arms" / f"{arm}.meta.json").get("model") for arm in ARMS},
                         "judges": {s: meta(run / "judge" / f"{s}.meta.json").get("model") for s in SOLVERS}}}
    write_json(run / "results.json", result)
    text(run / "results.md", markdown(result))
    return result


def display(p):
    counts = f'{p["n"]}/{p["denominator"]}'
    if p["rate"] is None:
        return counts + " (n/a)"
    lo, hi = p["wilson95"]
    return f'{counts} ({p["rate"]:.1%}; 95% CI {lo:.1%}–{hi:.1%})'


def markdown(result):
    metrics = {"accuracy": "Accuracy", "overall_error": "Overall error", "repeated_error": "Repeated error",
               "evidence_segment_pass": "Citation quotes matched", "citation_coverage": "Citation coverage",
               "unsupported_citations": "Unsupported citations", "answers_asserting_rejected_claim": "Rejected-claim answers",
               "both_judges_vs_deterministic": "Both judges agree with deterministic",
               "judge_judge_agreement": "Judge–judge agreement"}
    out = ["# Evaluation results", "", "Missing/invalid arm answers count as incorrect. Judge agreement with both judges uses all packet items; pairwise agreement uses available votes. Intervals are Wilson 95% (descriptive; citations within answers may be dependent).", "",
           "| Metric | Engram | Plain | None |", "|---|---|---|---|"]
    arms = result["arms"]
    out.append("| Answers received | " + " | ".join(str(arms[a]["answers_received"]) for a in ARMS) + " |")
    for k, label in metrics.items():
        out.append(f"| {label} | " + " | ".join(display(arms[a][k]) for a in ARMS) + " |")
        if k == "unsupported_citations":
            for kind, citation_label in CITATION_ROWS.items():
                out.append(f"| {citation_label} | " + " | ".join(str(arms[a]["citation_counts"][kind]) for a in ARMS) + " |")
    for s in SOLVERS:
        out.append(f"| {s} vs deterministic | " + " | ".join(display(arms[a]["judge_vs_deterministic"][s]) for a in ARMS) + " |")
    for f in arms["engram"]["accuracy_by_family"]:
        out.append(f"| Accuracy ({f}) | " + " | ".join(display(arms[a]["accuracy_by_family"][f]) for a in ARMS) + " |")
    for stratum in arms["engram"]["accuracy_by_stratum"]:
        out.append(f"| Accuracy ({stratum.replace('_', ' ')}) | " + " | ".join(display(arms[a]["accuracy_by_stratum"][stratum]) for a in ARMS) + " |")
    out += ["", "Engram context evidence: " + display(arms["engram"]["context_evidence_segment_pass"]), "", "## Judge diagnostics", ""]
    for solver, d in result["judge_diagnostics"].items():
        flag = " — UNRELIABLE" if d["unreliable"] else ""
        out.append(f'- {solver}: {d["unusable_items"]}/{d["items_expected"]} unusable items ({len(d["missing"])} missing, {len(d["invalid"])} invalid); {len(d["row_errors"])} row errors; file error: {bool(d["file_error"])}{flag}.')
    out += ["", "## Exact McNemar tests (two-sided, unadjusted)", ""]
    for name, row in result["comparisons"].items():
        conclusion = "significant" if row["significant_at_0_05"] else "not significant"
        incomplete = " (interpret cautiously: incomplete responses)" if row["complete_pairs"] < row["pairs"] else ""
        out.append(f'- {name}: {row["pairs"]} pairs ({row["complete_pairs"]} complete); discordant {row["engram_only_correct"]} vs {row["control_only_correct"]}; p={row["p"]:.6g}, {conclusion} at α=0.05{incomplete}.')
    for arm, rows in result["per_task"].items():
        out += ["", f"## {arm}", "", "| Task | Answer | Correct | Known error | Rejected claim | Quote matches | Unsupported | Judge correct (Astra / Neon) |",
                "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            answer = r["answer"].replace("|", "\\|").replace("\n", " ") if r["present"] else "(missing/invalid)"
            votes = " / ".join(str(j["answer_correct"]) if j else "—" for j in r["judges"].values())
            out.append(f'| {r["task_id"]} | {answer} | {r["correct"]} | {r["known_error"]} | {r["asserts_rejected"]} | '
                       f'{sum(c["quote_status"] != "notFound" for c in r["citations"])}/{len(r["citations"])} | '
                       f'{sum(c["unsupported"] for c in r["citations"])} | {votes} |')
    return "\n".join(out) + "\n"
