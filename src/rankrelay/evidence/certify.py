"""Bind a variance evidence report to an immutable candidate archive and plan.

The governed cutover path is::

    capture -> variance_evidence -> evidence_release -> activate

The created release carries an ``evidence_binding`` that records the evidence
digest, generation, capture identity, block count, cap and the exact per-head
variances used for the healthy-head decision.  Consistency is checked before
the release is saved: the report generation must equal the archive generation,
and the release's actual weight heads must be exactly the report's cap-passing
heads.  The alias still publishes only one plan at a time through the existing
activation serial transition.
"""
from rankrelay.common import fingerprint, name
from rankrelay.plans.service import prepare

from .variance import EVIDENCE_KIND, validate_report


def build_binding(report, archive, release):
    identity = report["identity"]
    return {
        "kind": "rankrelay.evidence-binding/1",
        "evidence": report["digest"],
        "evidence_kind": EVIDENCE_KIND,
        "evidence_verdict": report["verdict"],
        "evidence_capture": identity["capture"],
        "evidence_capture_id": identity["capture_id"],
        "evidence_generation": identity["generation"],
        "evidence_protocol": identity["protocol"],
        "evidence_block_count": identity["aligned_block_count"],
        "evidence_limit": identity["limit"],
        "evidence_variances": {
            head: item["variance"] for head, item in sorted(report["variances"].items())
        },
        "healthy_heads": list(report["healthy_heads"]),
        "archive": archive["digest"],
        "archive_generation": archive["generation"],
        "release_heads": sorted(release["weights"]),
        "release_weights": dict(release["weights"]),
        "head_set_matches": sorted(release["weights"]) == sorted(report["healthy_heads"]),
    }


def consistency_check(report, archive, release=None):
    """Return machine-checkable version consistency between the three records."""
    validate_report(report)
    checks = {
        "evidence_report_valid": True,
        "generation_matches_archive": report["identity"]["generation"] == archive["generation"],
        "evidence_capture_present": bool(report["identity"].get("capture")),
        "archive_has_heads": all(head in archive["heads"]
                                 for head in report["identity"]["run_heads"]),
        "healthy_heads_in_archive": all(head in archive["heads"] for head in report["healthy_heads"]),
        "evidence_compatible": report.get("evidence_valid") is True,
        "evidence_releasable": report.get("releasable") is True,
    }
    if release is not None:
        binding = release.get("evidence_binding") or {}
        checks.update({
            "release_archive_matches": release.get("archive") == archive["digest"],
            "release_generation_matches": release.get("generation") == archive["generation"],
            "release_binds_evidence": binding.get("evidence") == report["digest"],
            "release_head_set_matches_evidence": sorted(release.get("weights", {}))
            == sorted(report["healthy_heads"]),
            "release_weights_recorded": bool(release.get("weights")),
        })
    checks["consistent"] = all(value for key, value in checks.items()
                               if key != "consistent")
    return {"consistent": checks["consistent"], "checks": checks}


def create_evidence_release(*, release_id, report, archive, weights=None, label=None):
    """Validate and build an evidence-bound immutable release document."""
    release_id = name(release_id, "release id")
    validate_report(report)
    precheck = consistency_check(report, archive)["checks"]
    if not precheck["generation_matches_archive"]:
        raise ValueError(
            f"evidence generation {report['identity']['generation']!r} does not match "
            f"candidate archive generation {archive['generation']!r}; generations must not be merged")
    if not report.get("evidence_valid"):
        raise ValueError(
            f"evidence {report['digest']} verdict {report.get('verdict')} is not a valid "
            "independent variance conclusion; no evidence-bound plan may be published")
    healthy = list(report["healthy_heads"])
    if not healthy:
        raise ValueError("evidence names no cap-passing head; cannot publish a restricted plan")
    if not precheck["healthy_heads_in_archive"]:
        raise ValueError("candidate archive does not declare every healthy evidence head")

    if weights is None:
        weights = {head: 1 for head in healthy}
    if isinstance(weights, list):
        # Convenience form: ["audio", "visual"] means equal positive weights.
        weights = {head: 1 for head in weights}

    raw = {
        "id": release_id,
        "archive": archive["digest"],
        "weights": weights,
        "label": label or "variance-evidence-restricted",
    }
    release = prepare(raw, archive)
    used_heads = sorted(release["weights"])
    if set(used_heads) != set(healthy):
        raise ValueError(
            f"evidence-bound release heads {used_heads} must be exactly the cap-passing "
            f"evidence heads {sorted(healthy)}; mixed generations or extra heads are not allowed")

    release["evidence_binding"] = build_binding(report, archive, release)
    release["consistency"] = consistency_check(report, archive, release)
    core = {key: value for key, value in release.items() if key != "digest"}
    release["digest"] = fingerprint(core)
    return release
