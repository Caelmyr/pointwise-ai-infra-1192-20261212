"""Execute the selected release against its immutable score archive."""
from rankrelay.catalog.contracts import Search
from rankrelay.catalog.service import selection
from rankrelay.plans.service import capabilities
from .contracts import response, validate_receipt
from .ordering import compare, distribution, evaluate_coverage, take


def rank(request, release, archive):
    query = Search.parse(request)
    if release["archive"] != archive["digest"] or release["generation"] != archive["generation"]:
        raise ValueError("release and score archive do not match")
    evidence = release.get("evidence_binding")
    availability = capabilities(release, query.min_heads)
    if not availability["available"]:
        return response(query.document(), release, archive, [], "unavailable",
                        {"reason": "not-enough-heads", "required": query.min_heads,
                         "available": len(availability["heads"]),
                         "available_heads": availability["heads"]}, evidence=evidence)
    _, candidates, counts, exclusions = selection(archive, query, availability["heads"])
    ranked = take(candidates, distribution(release["weights"]), query.top)
    rows = [item.document(position) for position, item in enumerate(ranked, 1)]
    return response(query.document(), release, archive, rows, "served",
                    {"eligible": len(candidates), "exclusions": counts,
                     "coverage": evaluate_coverage(rows, query.top)}, evidence=evidence)


def contrast(first, second):
    left, right = validate_receipt(first), validate_receipt(second)
    for field in ("top", "group", "min_heads", "omit"):
        if left["request"][field] != right["request"][field]:
            raise ValueError(f"ranking receipt {field} parameters differ")
    return compare(left, right) | {"from_generation": left["generation"], "to_generation": right["generation"],
                                   "from_status": left["status"], "to_status": right["status"]}


def item(receipt, key):
    body = validate_receipt(receipt)
    for row in body["items"]:
        if row["key"] == key:
            return row
    raise KeyError(f"candidate {key} was not in the delivered result")


def contributors(receipt, key):
    """Read performed arithmetic for one delivered candidate."""
    from fractions import Fraction

    current = item(receipt, key)
    expected = Fraction(current["score"])
    contributions = current["head_contributions"]
    measured = sum((Fraction(value) for value in contributions.values()), Fraction())
    if measured != expected:
        raise ValueError("stored contributions do not add to the candidate score")
    return {"candidate": key, "request": receipt["request"]["request"],
            "generation": receipt["generation"], "score": str(expected),
            "contributions": contributions}


def compare_scores(before, after):
    """Explain a delivered result change that ordinal rank alone may not reveal."""
    from fractions import Fraction

    disposition = contrast(before, after)
    left = {item["key"]: item for item in before["items"]}
    right = {item["key"]: item for item in after["items"]}
    change = []
    for key in sorted(left.keys() & right.keys()):
        old, new = left[key], right[key]
        old_contrib = old["head_contributions"]
        new_contrib = new["head_contributions"]
        delta = Fraction(new["score"]) - Fraction(old["score"])
        per_head = {}
        for head in sorted(old_contrib.keys() | new_contrib.keys()):
            shift = Fraction(new_contrib.get(head, "0")) - Fraction(old_contrib.get(head, "0"))
            if shift:
                per_head[head] = str(shift)
        if delta or per_head:
            change.append({"key": key, "delta": str(delta), "by_head": per_head,
                           "old_rank": old["rank"], "new_rank": new["rank"]})
    return disposition | {"score_changes": change}


def batch_receipts(receipts):
    """Summarize a bounded list of actual results from an external client."""
    from collections import Counter

    status, generations = Counter(), Counter()
    verified = set()
    for receipt in receipts:
        report = validate_receipt(receipt)
        if receipt["receipt"] in verified:
            continue
        verified.add(receipt["receipt"])
        status[report["status"]] += 1
        generations[report["generation"]] += 1
    return {"observed": len(verified), "by_generation": dict(sorted(generations.items())),
            "by_status": dict(sorted(status.items()))}
