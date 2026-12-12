"""Fold deliveries into a stable view of valid, dropped and conflicted blocks."""
from collections import Counter, defaultdict


def observation_index(source):
    by_key = defaultdict(dict)
    for observation in source:
        revisions = by_key[observation.key]
        entries = revisions.setdefault(observation.revision, set())
        entries.add(observation)
    return by_key


def select_latest(index):
    states = {}
    for key, revisions in index.items():
        revision = max(revisions)
        observations = revisions[revision]
        if len(observations) == 1:
            states[key] = (revision, next(iter(observations)), False)
        else:
            states[key] = (revision, None, True)
    return states


def block_views(states, heads):
    blocks = defaultdict(dict)
    blocked = defaultdict(dict)
    for (_, block, head), (revision, observation, conflict) in states.items():
        blocks.setdefault(block, {})
        if conflict:
            blocked[block][head] = {"reason": "conflict", "revision": revision}
        elif observation.verdict != "valid":
            blocked[block][head] = {"reason": observation.verdict, "revision": revision}
        else:
            blocks[block][head] = {"value": observation.value, "revision": revision}
    result = []
    for block, accepted in sorted(blocks.items()):
        rejected = blocked.get(block, {})
        missing = [head for head in heads if head not in rejected and head not in accepted]
        result.append({"block": block, "accepted": accepted, "excluded": rejected,
                       "missing": missing, "complete": len(accepted) == len(heads)})
    return result


def totals(views, heads):
    accepted = Counter(head for view in views for head in view["accepted"])
    exclusions = Counter(item["reason"] for view in views for item in view["excluded"].values())
    return {"blocks": len(views), "complete": sum(view["complete"] for view in views),
            "accepted_by_head": dict.fromkeys(heads, 0) | dict(sorted(accepted.items())),
            "exclusions": dict(sorted(exclusions.items())),
            "expected_missing": sum(len(view["missing"]) for view in views)}
