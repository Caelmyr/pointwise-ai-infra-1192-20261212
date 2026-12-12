"""Report archive coverage for a manually defined release plan."""
from collections import Counter
from fractions import Fraction


def span(weights, candidates):
    enabled = set(weights)
    counts = Counter()
    groups = Counter()
    blockers = Counter()
    for candidate in candidates:
        if candidate["hold"]:
            counts["held"] += 1
        elif enabled.issubset(candidate["scores"]):
            counts["eligible"] += 1
            groups[candidate["group"]] += 1
        else:
            counts["missing"] += 1
            blockers.update(enabled.difference(candidate["scores"]))
    return {"eligible": counts["eligible"], "held": counts["held"], "missing": counts["missing"],
            "per_group": dict(sorted(groups.items())), "missing_head": dict(sorted(blockers.items()))}


def relative_weights(weights):
    raw = {head: Fraction(value) for head, value in weights.items()}
    mass = sum(raw.values(), Fraction())
    return {head: weight / mass for head, weight in raw.items()}


def changes(old, new):
    old_heads = set(old["weights"])
    new_heads = set(new["weights"])
    return {"archive_changed": old["archive"] != new["archive"],
            "generation_changed": old["generation"] != new["generation"],
            "entered_heads": sorted(new_heads - old_heads), "exited_heads": sorted(old_heads - new_heads),
            "weight_changes": sorted(head for head in old_heads & new_heads
                                     if Fraction(old["weights"][head]) != Fraction(new["weights"][head]))}
