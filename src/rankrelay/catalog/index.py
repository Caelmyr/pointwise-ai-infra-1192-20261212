"""Index established candidate identities and emit concrete eligibility reasons."""
from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class CandidateIndex:
    by_id: dict
    by_group: dict

    @classmethod
    def build(cls, items):
        by_id, groups = {}, defaultdict(list)
        for item in items:
            if item.key in by_id:
                raise ValueError(f"duplicate candidate {item.key}")
            by_id[item.key] = item
            groups[item.group].append(item.key)
        return cls(by_id, dict(groups))

    def subset(self, group):
        keys = self.by_id if group is None else self.by_group.get(group, ())
        return (self.by_id[key] for key in keys)

    def describe(self):
        score_count = Counter(head for item in self.by_id.values() for head, _ in item.scores)
        holds = Counter(item.group for item in self.by_id.values() if item.hold)
        return {"candidates": len(self.by_id),
                "groups": {k: len(v) for k, v in sorted(self.by_group.items())},
                "scored_by_head": dict(sorted(score_count.items())),
                "holds": dict(sorted(holds.items()))}


def reason(item, heads, omitted):
    if item.hold:
        return "held"
    if item.key in omitted:
        return "omitted"
    if not set(heads).issubset(dict(item.scores)):
        return "missing-score"
    return None


def eligible(index, query, heads):
    visible = list(index.subset(query.group))
    omitted = set(query.omit)
    exclusions = {}
    kept = []
    for item in visible:
        cause = reason(item, heads, omitted)
        if cause:
            exclusions[item.key] = cause
        else:
            kept.append(item)
    counts = Counter(exclusions.values())
    outside = len(index.by_id) - len(visible)
    if outside:
        counts["different-group"] = outside
    return kept, dict(sorted(counts.items())), exclusions
