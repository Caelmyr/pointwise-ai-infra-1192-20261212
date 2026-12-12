"""Display descriptive per-head measurements without inferring causes."""
from rankrelay.common import fingerprint
from .contracts import Limits, state
from .moments import distributions


def summarize(view, limits_raw):
    limits = Limits.parse(limits_raw)
    moments = distributions(view["run"]["heads"], view["blocks"])
    heads = {}
    for head, accumulator in sorted(moments.items()):
        snapshot = accumulator.snapshot()
        heads[head] = snapshot.as_document() | {"state": state(snapshot, limits)}
    payload = {"generation": view["run"]["generation"], "capture": view["run"]["capture"],
               "protocol": view["run"]["protocol"], "capture_digest": view["digest"],
               "limits": limits.document(), "heads": heads, "complete_blocks": view["counts"]["complete"],
               "method": "descriptive-score-variance"}
    return payload | {"digest": fingerprint(payload)}


def differences(current, previous):
    if current["protocol"] != previous["protocol"]:
        raise ValueError("different protocols do not have comparable summaries")
    current_heads = current["heads"]
    previous_heads = previous["heads"]
    if set(current_heads) != set(previous_heads):
        raise ValueError("score head definitions changed")
    out = {}
    for head in sorted(current_heads):
        before, after = previous_heads[head], current_heads[head]
        out[head] = {"old_state": before["state"], "new_state": after["state"],
                     "old_variance": before["variance"], "new_variance": after["variance"],
                     "data_present": min(before["observations"], after["observations"]) > 0}
    return out


def quality_banner(summary):
    counts = {kind: 0 for kind in ("within-limit", "above-limit", "insufficient", "oversized")}
    for head in summary["heads"].values():
        counts[head["state"]] += 1
    return {"counts": counts, "complete_blocks": summary["complete_blocks"],
            "complete_observation": summary["complete_blocks"] > 0}


def outliers(view, limits_raw, multiplier):
    """Report descriptive extreme points without changing accepted observations."""
    from fractions import Fraction
    from rankrelay.common import as_decimal, scalar

    limits = Limits.parse(limits_raw)
    k = scalar(multiplier, "deviation multiplier")
    if k <= 0:
        raise ValueError("deviation multiplier must be strictly positive")
    moments = distributions(view["run"]["heads"], view["blocks"])
    snapshots = {head: acc.snapshot() for head, acc in moments.items()}
    out = []
    for block in view["blocks"]:
        for head, item in sorted(block["accepted"].items()):
            distribution = snapshots[head]
            if distribution.observations < limits.minimum or distribution.variance == 0:
                continue
            signed = Fraction(item["value"]) - distribution.mean
            if signed * signed > k * k * distribution.variance:
                out.append({"block": block["block"], "head": head, "value": item["value"],
                            "revision": item["revision"], "delta": as_decimal(signed)})
    seen = {head: snap.observations >= limits.minimum for head, snap in snapshots.items()}
    return {"capture": view["digest"], "descriptive_only": True, "head_coverage": seen,
            "multiplier": as_decimal(k), "outliers": out}
