"""Create releases and compare what a new release makes available."""
from rankrelay.common import fingerprint
from .contracts import Release, activation
from .coverage import changes, relative_weights, span


def prepare(raw, archive):
    release = Release.parse(raw, archive)
    body = release.document()
    body["generation"] = archive["generation"]
    body["archive_serial"] = archive["serial"]
    body["coverage"] = span(body["weights"], archive["items"])
    if not body["coverage"]["eligible"]:
        raise ValueError("release cannot rank any unheld candidate")
    return body | {"digest": fingerprint(body)}


def capabilities(body, min_heads):
    enabled = sorted(body["weights"])
    available = len(enabled) >= min_heads
    return {"available": available, "requested_heads": min_heads, "heads": enabled,
            "release": body["id"], "generation": body["generation"]}


def preview(old, new):
    left, right = relative_weights(old["weights"]), relative_weights(new["weights"])
    shift = sum(abs(right.get(head, 0) - left.get(head, 0)) for head in left.keys() | right.keys())
    return changes(old, new) | {"relative_weight_shift": str(shift),
                                 "old_coverage": old["coverage"], "new_coverage": new["coverage"]}


def transition(current, requested, release):
    key, expected = activation(requested)
    if release["id"] != key:
        raise ValueError("activation release mismatch")
    current_serial = current["serial"] if current else 0
    if expected is not None and current_serial != expected:
        raise ValueError("active release serial changed")
    return {"serial": current_serial + 1, "release": key,
            "digest": release["digest"], "generation": release["generation"]}


def capacity_by_group(release, archive):
    """Expose which groups can receive an actual result under the saved plan."""
    if archive["digest"] != release["archive"]:
        raise ValueError("selected release and archive do not match")
    groups = {}
    supported = set(release["weights"])
    for row in archive["items"]:
        stats = groups.setdefault(row["group"], {"eligible": 0, "held": 0, "misses": 0})
        if row["hold"]:
            stats["held"] += 1
        elif not supported.issubset(row["scores"]):
            stats["misses"] += 1
        else:
            stats["eligible"] += 1
    coverage = {key: value | {"rankable": value["eligible"] > 0} for key, value in sorted(groups.items())}
    return {"release": release["id"], "generation": release["generation"], "groups": coverage,
            "heads": sorted(supported)}


def simulate_switch(previous, current, prior_archive, next_archive, required_groups, min_heads):
    """Read-only deployment impact for a list of callers' present group requirements."""
    from rankrelay.common import integer, name

    integer(min_heads, "minimum heads", 1, 8)
    if not isinstance(required_groups, list) or len(required_groups) > 100:
        raise ValueError("required groups must be a list of at most 100 groups")
    required = {name(group, "group") for group in required_groups}
    ordered_groups = sorted(required)
    prior = capacity_by_group(previous, prior_archive)
    following = capacity_by_group(current, next_archive)
    old_capable = len(prior["heads"]) >= min_heads
    new_capable = len(following["heads"]) >= min_heads
    checks = []
    for group in ordered_groups:
        old = prior["groups"].get(group, {}).get("eligible", 0) if old_capable else 0
        new = following["groups"].get(group, {}).get("eligible", 0) if new_capable else 0
        checks.append({"group": group, "before": old, "after": new,
                       "would_stop": old > 0 and new == 0, "would_start": old == 0 and new > 0})
    return {"prior": prior["release"], "next": following["release"], "groups": checks}
