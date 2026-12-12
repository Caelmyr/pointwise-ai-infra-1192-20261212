"""Durable acceptance commitments binding a request to one release version.

When an operator accepts a ranking request the workbench records the exact
release (and therefore the immutable archive, head set, weights and evidence
binding) that must compute it.  Later activations, rollbacks or process restarts
move only the alias pointer; a pending commitment keeps its historical plan.

Records written before this field existed are bare normalized query documents
and have no accepted release version.  They are never inferred from the current
alias; see :class:`rankrelay.custody.contracts.HistoricalCommitmentMissing`
and the explicit ``migrate_request`` operator action.
"""

COMMITMENT_KIND = "rankrelay.request-commitment"
COMMITMENT_VERSION = 1

LEGACY_MIGRATION = (
    "This request was accepted before release-version commitments were persisted, "
    "so its historical release cannot be proven from the current alias pointer. "
    "List such requests with the legacy_requests action, then explicitly attest the "
    "original release with migrate_request {\"request\": <id>, \"release\": <release id>}; "
    "completed receipts already remain readable without migration."
)


def is_commitment(document):
    return (isinstance(document, dict)
            and document.get("kind") == COMMITMENT_KIND
            and isinstance(document.get("query"), dict)
            and isinstance(document.get("commitment"), dict))


def build_commitment(release, archive, alias_serial=None, *, migrated=False,
                     attested_release=None):
    commitment = {
        "release": release["id"],
        "release_digest": release["digest"],
        "archive": release["archive"],
        "archive_digest": archive["digest"],
        "archive_serial": archive["serial"],
        "generation": release["generation"],
        "heads": sorted(release["weights"]),
        "weights": dict(release["weights"]),
        "evidence": (release.get("evidence_binding") or {}).get("evidence"),
        "alias_serial_at_accept": alias_serial,
    }
    if migrated:
        commitment["migrated"] = True
        commitment["attested_release"] = attested_release or release["id"]
    return commitment


def envelope(query_document, commitment, *, migration=None):
    document = {"kind": COMMITMENT_KIND, "version": COMMITMENT_VERSION,
                "query": query_document, "commitment": commitment}
    if migration is not None:
        document["migration"] = migration
    return document
