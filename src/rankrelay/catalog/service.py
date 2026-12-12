"""Build, verify and query generation-bound candidate archives."""
from rankrelay.common import fingerprint, integer, name, object_fields
from .contracts import Candidate, Search
from .index import CandidateIndex, eligible


def build(raw, heads):
    object_fields(raw, ("generation", "serial", "items"), "candidate archive")
    generation = name(raw["generation"], "generation")
    serial = integer(raw["serial"], "archive serial", 1)
    if not isinstance(raw["items"], list):
        raise ValueError("archive items must be a list")
    integer(len(raw["items"]), "item count", 1, 20_000)
    if len(set(heads)) != len(heads) or not heads:
        raise ValueError("candidate archive requires distinct declared heads")
    entries = [Candidate.parse(item, heads) for item in raw["items"]]
    index = CandidateIndex.build(entries)
    body = {"generation": generation, "serial": serial, "heads": list(sorted(heads)),
            "items": [item.document() for _, item in sorted(index.by_id.items())]}
    return body | {"digest": fingerprint(body), "summary": index.describe()}


def validate_document(body):
    rebuilt = build({key: body[key] for key in ("generation", "serial", "items")}, body["heads"])
    if rebuilt["digest"] != body["digest"]:
        raise ValueError("candidate archive digest mismatch")
    return rebuilt


def selection(body, request, heads):
    """Return the normalized request plus rows visible to the selected plan."""
    query = request if isinstance(request, Search) else Search.parse(request)
    index = CandidateIndex.build([Candidate.parse(raw, body["heads"]) for raw in body["items"]])
    kept, counts, exclusions = eligible(index, query, heads)
    return query, kept, counts, exclusions


def differences(previous, current):
    """Inspect stored candidate eligibility and score changes before a cutover."""
    previous = validate_document(previous)
    current = validate_document(current)
    left = {item["key"]: item for item in previous["items"]}
    right = {item["key"]: item for item in current["items"]}
    shared = left.keys() & right.keys()
    moved = [key for key in sorted(shared) if left[key]["group"] != right[key]["group"]]
    holds = [key for key in sorted(shared) if left[key]["hold"] != right[key]["hold"]]
    score_changes = {}
    for key in sorted(shared):
        old, new = left[key]["scores"], right[key]["scores"]
        touched = sorted(head for head in old.keys() | new.keys() if old.get(head) != new.get(head))
        if touched:
            score_changes[key] = touched
    return {"from": previous["digest"], "to": current["digest"],
            "added": sorted(right.keys() - left.keys()), "removed": sorted(left.keys() - right.keys()),
            "group_changes": moved, "hold_changes": holds, "score_changes": score_changes}
