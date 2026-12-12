"""Public interface to immutable run records."""
from rankrelay.common import fingerprint, integer
from .contracts import Observation, Run
from .revisions import block_views, observation_index, select_latest, totals
from .variance import evaluate as independent_variance_report

MAX_ENTRIES = 50_000


def normalize(run_raw, deliveries):
    run = Run.parse(run_raw)
    if not isinstance(deliveries, list):
        raise ValueError("deliveries must be a list")
    integer(len(deliveries), "deliveries", 0, MAX_ENTRIES)
    records = [Observation.parse(record, run) for record in deliveries]
    blocks = {record.block for record in records}
    if run.width and len(blocks) > run.width:
        raise ValueError("capture contains more blocks than declared")
    index = observation_index(records)
    return run, records, index


def capture(run_raw, deliveries):
    run, records, index = normalize(run_raw, deliveries)
    latest = select_latest(index)
    views = block_views(latest, run.heads)
    counts = totals(views, run.heads)
    counts["deliveries"] = len(records)
    counts["unique_observations"] = sum(len(entries) for revisions in index.values() for entries in revisions.values())
    return {"run": run.document(), "blocks": views, "counts": counts,
            "digest": fingerprint({"run": run.document(), "blocks": views})}


def append(capture_raw, extra):
    """Reject capture metadata drift without silently dropping old evidence."""
    if not isinstance(extra, list):
        raise ValueError("deliveries must be a list")
    merged = capture_raw["deliveries"] + extra
    run, records, _ = normalize(capture_raw["run"], merged)
    return {"run": run.document(), "deliveries": [record.document() for record in records]}


def describe_block(view, block):
    for item in view["blocks"]:
        if item["block"] == block:
            return item
    raise KeyError(f"unknown block {block}")


def differences(previous, current):
    """Summarize changes in the folded views without comparing score distributions."""
    if previous["run"]["protocol"] != current["run"]["protocol"]:
        raise ValueError("cannot compare capture identities from different protocols")
    before = {block["block"]: block for block in previous["blocks"]}
    after = {block["block"]: block for block in current["blocks"]}
    changes = []
    for block in sorted(before.keys() & after.keys()):
        old, new = before[block], after[block]
        accepted_old, accepted_new = set(old["accepted"]), set(new["accepted"])
        state_changed = sorted(head for head in accepted_old & accepted_new
                               if old["accepted"][head] != new["accepted"][head])
        removed = sorted(accepted_old - accepted_new)
        added = sorted(accepted_new - accepted_old)
        if removed or added or state_changed or old["complete"] != new["complete"]:
            changes.append({"block": block, "lost_heads": removed, "gained_heads": added,
                            "changed_heads": state_changed, "complete": new["complete"]})
    return {"from": previous["digest"], "to": current["digest"], "changed": changes,
            "added_blocks": sorted(after.keys() - before.keys()),
            "removed_blocks": sorted(before.keys() - after.keys())}
