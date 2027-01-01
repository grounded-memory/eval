"""Parse model output, retaining missing and invalid identifiers explicitly."""

import json
import re


class ResponseError(ValueError):
    pass


def extract_array(text):
    decoder = json.JSONDecoder()
    stripped = text.strip()
    try:
        decoded = json.loads(stripped)
    except ValueError:
        decoded = None
    else:
        if isinstance(decoded, list):
            return decoded
        raise ResponseError("expected a JSON array, not a JSON object/scalar")
    candidates = re.findall(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    for candidate in candidates + [text]:
        match = re.search(r"\[\s*(?=[{\]])", candidate)
        if match:
            try:
                value, _ = decoder.raw_decode(candidate, match.start())
                return value
            except ValueError:
                continue
    raise ResponseError("no parseable JSON array")


def is_arm_row(row):
    return (isinstance(row.get("answer"), str) and bool(row["answer"].strip())
            and isinstance(row.get("citations"), list)
            and all(isinstance(c, dict) and isinstance(c.get("quote"), str)
                    and ("source" not in c or isinstance(c["source"], str))
                    for c in row["citations"]))


def is_judge_row(row):
    return (type(row.get("answer_correct")) is bool
            and row.get("citations_supported") in ("all", "some", "none", "no_citations")
            and isinstance(row.get("note"), str))


def read_response(path, expected, *, judge=False):
    field, check = ("item_id", is_judge_row) if judge else ("task_id", is_arm_row)
    valid, invalid, seen = {}, set(), set()
    errors = []
    try:
        rows = extract_array(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ResponseError) as exc:
        return {}, {"file_error": str(exc), "missing": sorted(expected), "invalid": [],
                    "row_errors": []}
    expected = set(expected)
    for i, row in enumerate(rows):
        ident = row.get(field) if isinstance(row, dict) else None
        if not isinstance(ident, str) or ident not in expected:
            errors.append(f"row {i}: absent or unexpected {field}")
            continue
        if ident in seen or not check(row):
            invalid.add(ident)
            valid.pop(ident, None)
            errors.append(f"row {i}: duplicate or invalid {ident}")
        else:
            valid[ident] = row
        seen.add(ident)
    return valid, {"file_error": None, "missing": sorted(expected - seen),
                   "invalid": sorted(invalid), "row_errors": errors}
