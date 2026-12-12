"""Independent per-head fluctuation variance for a aligned three-head shadow run.

The folded capture already applies the revision rules (latest revision wins,
conflicting/currently withdrawn rows excluded).  This module consumes the
*complete aligned blocks* only: a block participates when every declared head
has one valid latest observation.

Statistical model inside one measurement protocol::

    y[b, h] = mu + block_difficulty[b] + head_level[h] + eps[b, h]

``block_difficulty[b]`` is the shared, never directly observed difficulty of
trial block ``b`` (it may be an arbitrarily large integer common offset).  The
protocol constrains the head disturbances ``eps[b, h]`` to be mutually
uncorrelated, each with its own population variance ``theta[h]``.  No head has
a noise-free reference.

For exactly three heads the three pairwise within-block differences cancel the
block term exactly::

    d[b, h, j] = y[b, h] - y[b, j] = head_level[h] - head_level[j] + eps[b, h] - eps[b, j]

and, after centering away constant head levels, their population variances are

    V[h, j] = theta[h] + theta[j].

The three equations are exactly identified, so the head variances are recovered
by the linear inversion below.  A strictly negative solved variance means the
observations are incompatible with the non-negative independent-variance
model (for example because the protocol's uncorrelated-disturbance constraint
is violated).  Such reports are never clamped to zero: the evidence is marked
``incompatible`` and must not drive a release.

All arithmetic is exact ``Fraction``; rendered values are exact decimal or
``numerator/denominator`` strings through :mod:`rankrelay.common`.
"""
from fractions import Fraction

from rankrelay.common import as_decimal, fingerprint, integer, scalar

MIN_COMPLETE_BLOCKS = 8
HEAD_COUNT = 3
ESTIMATOR_ID = "paired-difference-moments-3head-v1"
EVIDENCE_KIND = "rankrelay-independent-variance-evidence/1"

VERDICT_COMPATIBLE = "compatible"
VERDICT_INCOMPATIBLE = "incompatible"
VERDICT_INSUFFICIENT = "insufficient-blocks"
VERDICT_HEAD_COUNT = "unsupported-head-count"


def complete_blocks(view):
    """Return the folded blocks in which every declared head is valid."""
    return [block for block in view.get("blocks", []) if block.get("complete")]


def population_variance(values):
    """Population variance (denominator = number of participating blocks)."""
    count = len(values)
    mean = sum(values, Fraction(0)) / count
    return sum((value - mean) ** 2 for value in values) / count


def difference_rows(blocks, heads):
    """Exact ``{head: Fraction(value)}`` rows for aligned complete blocks."""
    return [{head: Fraction(block["accepted"][head]["value"]) for head in heads}
            for block in blocks]


def pairwise_variances(rows, heads):
    """Population variance of every pairwise within-block head difference."""
    result = {}
    for index, head_a in enumerate(heads):
        for head_b in heads[index + 1:]:
            differences = [row[head_a] - row[head_b] for row in rows]
            result[(head_a, head_b)] = population_variance(differences)
    return result


def invert_three_head_variances(pairwise, heads):
    """Invert ``V[h,j] = theta[h] + theta[j]`` for the sorted three heads."""
    h0, h1, h2 = heads
    v01 = pairwise[(h0, h1)]
    v02 = pairwise[(h0, h2)]
    v12 = pairwise[(h1, h2)]
    return {
        h0: (v01 + v02 - v12) / 2,
        h1: (v01 + v12 - v02) / 2,
        h2: (v02 + v12 - v01) / 2,
    }


def _reason(code, message, **details):
    item = {"code": code, "message": message}
    item.update(details)
    return item


def _finalize(core):
    report = dict(core)
    report["digest"] = fingerprint(core)
    return report


def report_digest(report):
    """Recompute the content digest of a stored evidence report."""
    core = {key: value for key, value in report.items() if key != "digest"}
    return fingerprint(core)


def validate_report(report):
    if not isinstance(report, dict) or report.get("kind") != EVIDENCE_KIND:
        raise ValueError("not an independent-variance evidence report")
    if report.get("digest") != report_digest(report):
        raise ValueError("variance evidence report checksum mismatch")
    return report


def _model_document():
    return {
        "equation": "y[b,h] = mu + block_difficulty[b] + head_level[h] + eps[b,h]",
        "shared_block_term_removed_by": "within-block pairwise head differences",
        "disturbance_constraint": "mutually uncorrelated head disturbances (protocol)",
        "identification": "three pairwise difference variances invert to three head variances",
        "negative_estimates_clamped": False,
    }


def evaluate(view, max_variance, min_blocks=MIN_COMPLETE_BLOCKS):
    """Build the immutable independent-variance report for one folded capture.

    ``max_variance`` is the operator supplied cap; a head exactly at the cap
    still passes (``variance <= cap``).  The report is returned even when the
    evidence is insufficient or incompatible so the reason stays auditable;
    callers must gate release creation on ``releasable``.
    """
    limit = max_variance if isinstance(max_variance, Fraction) else scalar(
        max_variance, "variance upper bound")
    if limit < 0:
        raise ValueError("max_variance must be nonnegative")
    required = integer(min_blocks, "minimum complete blocks",
                       MIN_COMPLETE_BLOCKS, 1_000_000)

    run = view["run"]
    heads = tuple(run["heads"])
    blocks = complete_blocks(view)
    block_ids = [block["block"] for block in blocks]

    identity = {
        "estimator": ESTIMATOR_ID,
        "capture": view["digest"],
        "capture_id": run["capture"],
        "generation": run["generation"],
        "protocol": run["protocol"],
        "run_heads": list(heads),
        "aligned_block_count": len(blocks),
        "aligned_blocks": block_ids,
        "required_blocks": required,
        "variance_basis": "population over the aligned complete blocks",
        "limit": as_decimal(limit),
    }
    model = _model_document()
    envelope_core = {"kind": EVIDENCE_KIND, "version": 1, "identity": identity}

    if len(blocks) < required:
        return _finalize(envelope_core | {
            "identity": identity,
            "verdict": VERDICT_INSUFFICIENT,
            "status": VERDICT_INSUFFICIENT,
            "evidence_valid": False,
            "releasable": False,
            "healthy_heads": [],
            "eligible_heads": [],
            "available_heads": [],
            "blocked_heads": [],
            "variances": {},
            "pairwise_variances": {},
            "model": model,
            "reasons": [_reason(
                "not-enough-complete-blocks",
                "at least eight complete blocks with every head valid are required",
                required=required, observed=len(blocks),
                missing=required - len(blocks))],
        })

    if len(heads) != HEAD_COUNT:
        return _finalize(envelope_core | {
            "identity": identity,
            "verdict": VERDICT_HEAD_COUNT,
            "status": VERDICT_HEAD_COUNT,
            "evidence_valid": False,
            "releasable": False,
            "healthy_heads": [],
            "eligible_heads": [],
            "available_heads": [],
            "blocked_heads": [],
            "variances": {},
            "pairwise_variances": {},
            "model": model,
            "reasons": [_reason(
                "three-head-alignment-required",
                "independent variance identification is defined for the three-head shadow run",
                head_count=len(heads))],
        })

    rows = difference_rows(blocks, heads)
    pairwise = pairwise_variances(rows, heads)
    thetas = invert_three_head_variances(pairwise, heads)
    pairwise_document = {
        f"{head_a}~{head_b}": as_decimal(value)
        for (head_a, head_b), value in sorted(pairwise.items())
    }

    negative_heads = [head for head in heads if thetas[head] < 0]
    variance_document = {}
    for head in heads:
        theta = thetas[head]
        variance_document[head] = {
            "variance": as_decimal(theta),
            "independent_variance": as_decimal(theta),
            "limit": as_decimal(limit),
            "at_or_below_limit": theta <= limit,
            "within_cap": theta <= limit,
        }

    if negative_heads:
        return _finalize(envelope_core | {
            "identity": identity,
            "verdict": VERDICT_INCOMPATIBLE,
            "status": VERDICT_INCOMPATIBLE,
            "evidence_valid": False,
            "releasable": False,
            "healthy_heads": [],
            "eligible_heads": [],
            "available_heads": [],
            "blocked_heads": [],
            "variances": variance_document,
            "pairwise_variances": pairwise_document,
            "model": model,
            "reasons": [_reason(
                "negative-independent-variance",
                "the paired-difference inversion yields a negative head variance; "
                "the observations are incompatible with the non-negative independent "
                "variance model and the value must not be clamped to zero",
                negative_heads=negative_heads,
                solved_variances={head: as_decimal(thetas[head]) for head in negative_heads})],
        })

    healthy = [head for head in heads if thetas[head] <= limit]
    blocked = [{
        "head": head,
        "variance": as_decimal(thetas[head]),
        "limit": as_decimal(limit),
        "reason": "above-limit",
    } for head in heads if thetas[head] > limit]
    reasons = []
    if blocked:
        reasons.append(_reason(
            "heads-above-variance-cap",
            "one or more heads exceed the operator variance cap; only cap-passing heads "
            "may enter the restricted release",
            blocked_heads=[item["head"] for item in blocked],
            cap=as_decimal(limit)))
    return _finalize(envelope_core | {
        "verdict": VERDICT_COMPATIBLE,
        "status": VERDICT_COMPATIBLE,
        "evidence_valid": True,
        "releasable": bool(healthy),
        "healthy_heads": healthy,
        "eligible_heads": list(healthy),
        "available_heads": list(healthy),
        "blocked_heads": blocked,
        "variances": variance_document,
        "pairwise_variances": pairwise_document,
        "model": model,
        "reasons": reasons,
    })
