"""Exact scoring, stable ties and bounded top-result selection."""
from fractions import Fraction
from heapq import nsmallest

from .contracts import RankedItem


def distribution(raw):
    pairs = sorted((head, Fraction(value)) for head, value in raw.items())
    mass = sum((weight for _, weight in pairs), Fraction(0))
    if mass <= 0:
        raise ValueError("normalizing mass must be positive")
    return tuple((head, weight / mass) for head, weight in pairs)


def calculate(candidate, weights):
    scores = dict(candidate.scores)
    contributions = tuple((head, weights_for_head * Fraction(scores[head]))
                          for head, weights_for_head in weights)
    total = sum((value for _, value in contributions), Fraction(0))
    return RankedItem(candidate.key, candidate.group, total, contributions)


def take(candidates, weights, count):
    return nsmallest(count, (calculate(candidate, weights) for candidate in candidates),
                     key=lambda result: (-result.value, result.key))


def compare(left, right):
    old_items = {item["key"]: item for item in left["items"]}
    new_items = {item["key"]: item for item in right["items"]}
    common = old_items.keys() & new_items.keys()
    return {"joined": sorted(new_items.keys() - old_items.keys()),
            "left": sorted(old_items.keys() - new_items.keys()),
            "moves": [{"key": key, "before": old_items[key]["rank"], "after": new_items[key]["rank"]}
                      for key in sorted(common) if old_items[key]["rank"] != new_items[key]["rank"]]}


def evaluate_coverage(rows, limit):
    if not rows:
        return "empty"
    if len(rows) < limit:
        return "underfilled"
    return "filled"
