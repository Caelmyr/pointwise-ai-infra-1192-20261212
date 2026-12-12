"""Workflow actions used by command line and network service."""
from rankrelay.catalog import service as catalog
from rankrelay.catalog.contracts import Search
from rankrelay.common import name, object_fields
from rankrelay.custody import service as custody
from rankrelay.custody.contracts import Conflict, HistoricalCommitmentMissing
from rankrelay.diagnostic import service as diagnostic
from rankrelay.evidence import service as evidence
from rankrelay.evidence import certify as evidence_certify
from rankrelay.evidence.variance import evaluate as evaluate_variance
from rankrelay.plans import service as plans
from rankrelay.ranking import service as ranking
from rankrelay.ranking.commitment import (LEGACY_MIGRATION, build_commitment,
                                         envelope, is_commitment)

from .contracts import ACTIONS, describe


class Workbench:
    def __init__(self, path):
        self.storage = custody.Storage(path)

    def action(self, action, request):
        if action not in ACTIONS:
            raise KeyError(f"unknown action {action}")
        return getattr(self, action)(request)

    def health(self, request):
        return {"healthy": True, "service": "rankrelay"}

    def routes(self, request):
        return {"routes": describe()}

    def capture(self, request):
        object_fields(request, ("run", "deliveries"), "capture")
        view = evidence.capture(request["run"], request["deliveries"])
        receipt_counts = view["counts"].copy()
        stable_counts = {key: value for key, value in receipt_counts.items()
                         if key not in ("deliveries", "unique_observations")}
        persisted = view | {"counts": stable_counts}
        with self.storage.transaction() as writer:
            writer.save("captures", view["digest"], persisted)
        return {"capture": view["digest"], "counts": receipt_counts}

    def inspect(self, request):
        object_fields(request, ("capture",), "inspect", ("block",))
        document = custody.lookup(self.storage, "captures", name(request["capture"], "capture"))
        if "block" in request:
            return evidence.describe_block(document, name(request["block"], "block"))
        return document

    def summary(self, request):
        object_fields(request, ("capture", "limits"), "summary")
        with self.storage.transaction() as writer:
            view = custody.require(writer, "captures", name(request["capture"], "capture"))
            result = diagnostic.summarize(view, request["limits"])
            writer.save("summaries", result["digest"], result)
        return result

    def archive(self, request):
        object_fields(request, ("archive", "heads"), "archive operation")
        body = catalog.build(request["archive"], request["heads"])
        with self.storage.transaction() as writer:
            writer.save("archives", body["digest"], body)
        return {key: body[key] for key in ("digest", "summary", "generation", "serial")}

    def release(self, request):
        with self.storage.transaction() as writer:
            archive = custody.require(writer, "archives", name(request.get("archive"), "archive"))
            release = plans.prepare(request, archive)
            writer.save("releases", release["id"], release)
        return release

    def preview(self, request):
        object_fields(request, ("from", "to"), "preview")
        with self.storage.transaction(mutate=False) as writer:
            old = custody.require(writer, "releases", name(request["from"], "from"))
            new = custody.require(writer, "releases", name(request["to"], "to"))
        return plans.preview(old, new)

    def activate(self, request):
        with self.storage.transaction() as writer:
            release = custody.require(writer, "releases", name(request.get("release"), "release"))
            activated = plans.transition(writer.active(), request, release)
            writer.activate(activated)
        return activated

    def active(self, request):
        return {"active": custody.active(self.storage)}

    def accept(self, request):
        query = Search.parse(request)
        entry = query.document()
        key = query.request
        with self.storage.transaction() as writer:
            existing = writer.load("requests", key)
            if existing is not None:
                stored = existing.document
                if is_commitment(stored):
                    if stored["query"] != entry:
                        raise Conflict(
                            f"request {key} was already accepted with a different payload")
                    receipt = writer.load("receipts", key)
                    result = {"accepted": True, "request": entry, "replayed": True,
                              "commitment": stored["commitment"],
                              "completed": receipt is not None}
                    if receipt is not None:
                        result["result"] = receipt.document
                    return result
                if stored == entry:
                    # A pre-commitment record cannot be retroactively bound: the
                    # current alias is not evidence of its original release.
                    raise HistoricalCommitmentMissing(key, stored)
                raise Conflict(f"request {key} was already saved with a different payload")
            current = writer.active()
            if current is None:
                raise Conflict("no release has been activated")
            release = custody.require(writer, "releases", current["release"])
            if release["id"] != current["release"] or release["digest"] != current["digest"]:
                raise Conflict("active alias points at an inconsistent release record")
            archive = custody.require(writer, "archives", release["archive"])
            commitment = build_commitment(release, archive, current["serial"])
            writer.save("requests", key, envelope(entry, commitment))
        return {"accepted": True, "request": entry, "replayed": False, "commitment": commitment}

    def complete(self, request):
        object_fields(request, ("request",), "completion")
        key = name(request["request"], "request")
        with self.storage.transaction() as writer:
            existing = writer.load("receipts", key)
            if existing:
                # Completed receipts are immutable and stay readable across upgrades.
                return existing.document
            stored_request = writer.load("requests", key)
            if stored_request is None:
                raise KeyError(f"unknown request {key}")
            record = stored_request.document
            if is_commitment(record):
                query_document = record["query"]
                commitment = record["commitment"]
            elif isinstance(record, dict) and isinstance(record.get("request"), str) \
                    and "min_heads" in record:
                raise HistoricalCommitmentMissing(key, record)
            else:
                raise Conflict(f"request {key} has an unrecognized acceptance record")
            release = custody.require(writer, "releases", commitment["release"])
            if release["digest"] != commitment.get("release_digest"):
                raise Conflict(f"commitment {key} points at a mutated release record")
            archive = custody.require(writer, "archives", release["archive"])
            if archive["digest"] != commitment.get("archive_digest", commitment.get("archive")):
                raise Conflict(f"commitment {key} points at a mutated candidate archive")
            # Rank against the release plan fixed at acceptance, never the current alias.
            outcome = ranking.rank(query_document, release, archive)
            writer.save("receipts", key, outcome)
        return outcome

    def receipt(self, request):
        object_fields(request, ("request",), "receipt")
        return custody.lookup(self.storage, "receipts", name(request["request"], "request"))

    def events(self, request):
        object_fields(request, (), "events", ("after", "limit"))
        return custody.log(self.storage, request.get("after", 0), request.get("limit", 50))

    def observed_change(self, request):
        object_fields(request, ("from", "to"), "capture comparison")
        with self.storage.transaction(mutate=False) as writer:
            previous = custody.require(writer, "captures", name(request["from"], "from"))
            current = custody.require(writer, "captures", name(request["to"], "to"))
            return evidence.differences(previous, current)

    def candidate_change(self, request):
        object_fields(request, ("from", "to"), "archive comparison")
        with self.storage.transaction(mutate=False) as writer:
            previous = custody.require(writer, "archives", name(request["from"], "from"))
            current = custody.require(writer, "archives", name(request["to"], "to"))
            return catalog.differences(previous, current)

    def inspect_extremes(self, request):
        object_fields(request, ("capture", "limits", "multiplier"), "extremes")
        current = custody.lookup(self.storage, "captures", name(request["capture"], "capture"))
        return diagnostic.outliers(current, request["limits"], request["multiplier"])

    def switch_impact(self, request):
        object_fields(request, ("from", "to", "groups", "min_heads"), "release impact")
        with self.storage.transaction(mutate=False) as writer:
            old = custody.require(writer, "releases", name(request["from"], "from"))
            new = custody.require(writer, "releases", name(request["to"], "to"))
            a = custody.require(writer, "archives", old["archive"])
            b = custody.require(writer, "archives", new["archive"])
            return plans.simulate_switch(old, new, a, b, request["groups"], request["min_heads"])

    def receipt_change(self, request):
        object_fields(request, ("from", "to"), "receipt change")
        with self.storage.transaction(mutate=False) as writer:
            before = custody.require(writer, "receipts", name(request["from"], "from"))
            after = custody.require(writer, "receipts", name(request["to"], "to"))
            return ranking.compare_scores(before, after)

    def inventory(self, request):
        object_fields(request, (), "inventory")
        return custody.inventory(self.storage)

    def records(self, request):
        object_fields(request, ("namespace",), "records", ("cursor", "limit"))
        return custody.paginate(self.storage, request["namespace"], request.get("cursor", ""),
                                request.get("limit", 50))

    # ------------------------------------------------------------------
    # Part A: independent fluctuation variance evidence
    # ------------------------------------------------------------------

    @staticmethod
    def _variance_cap(request):
        for key in ("max_variance", "variance_limit", "allowed_variance",
                   "upper_bound", "cap", "limit"):
            if request.get(key) is not None:
                return request[key]
        limits = request.get("limits")
        if isinstance(limits, dict) and limits.get("allowed_variance") is not None:
            return limits["allowed_variance"]
        raise ValueError(
            "variance evidence requires a nonnegative variance cap "
            "(max_variance / allowed_variance / limit)")

    def variance_evidence(self, request):
        object_fields(request, ("capture",), "variance evidence",
                      ("max_variance", "variance_limit", "allowed_variance",
                       "upper_bound", "cap", "limit", "limits",
                       "min_blocks", "minimum_blocks"))
        capture_key = name(request["capture"], "capture")
        min_blocks = request.get("min_blocks", request.get("minimum_blocks", 8))
        with self.storage.transaction() as writer:
            view = custody.require(writer, "captures", capture_key)
            report = evaluate_variance(view, self._variance_cap(request), min_blocks)
            writer.save("variance_evidence", report["digest"], report)
        return report

    def evidence_release(self, request):
        object_fields(request, ("archive",), "evidence release",
                      ("evidence", "report", "evidence_digest", "id", "release",
                       "release_id", "weights", "heads", "label"))
        evidence_key = request.get("evidence") or request.get("report") \
            or request.get("evidence_digest")
        if not evidence_key:
            raise ValueError("evidence release requires the variance evidence digest")
        release_id = request.get("id") or request.get("release") or request.get("release_id")
        if not release_id:
            raise ValueError("evidence release requires an immutable release id")
        weights = request.get("weights")
        if weights is None and request.get("heads") is not None:
            heads = request["heads"]
            if not isinstance(heads, list) or not heads:
                raise ValueError("heads must be a nonempty list of head names")
            weights = {head: 1 for head in heads}
        with self.storage.transaction() as writer:
            report = custody.require(writer, "variance_evidence",
                                     name(evidence_key, "evidence"))
            archive = custody.require(writer, "archives", name(request["archive"], "archive"))
            release = evidence_certify.create_evidence_release(
                release_id=release_id, report=report, archive=archive,
                weights=weights, label=request.get("label"))
            writer.save("releases", release["id"], release)
        return release

    def evidence_check(self, request):
        object_fields(request, ("evidence", "archive"), "evidence consistency",
                      ("release",))
        with self.storage.transaction(mutate=False) as writer:
            report = custody.require(writer, "variance_evidence",
                                     name(request["evidence"], "evidence"))
            archive = custody.require(writer, "archives", name(request["archive"], "archive"))
            release = None
            if request.get("release"):
                release = custody.require(writer, "releases",
                                          name(request["release"], "release"))
            return evidence_certify.consistency_check(report, archive, release)

    # ------------------------------------------------------------------
    # Part B: durable commitments and legacy migration
    # ------------------------------------------------------------------

    def commitment(self, request):
        object_fields(request, ("request",), "commitment")
        key = name(request["request"], "request")
        with self.storage.transaction(mutate=False) as writer:
            record = writer.load("requests", key)
            if record is None:
                raise KeyError(f"unknown request {key}")
            document = record.document
            receipt = writer.load("receipts", key)
            if is_commitment(document):
                return {"request": key, "commitment": document["commitment"],
                        "query": document["query"],
                        "receipt_present": receipt is not None,
                        "receipt": receipt.document if receipt is not None else None}
            return {"request": key, "legacy": True, "payload": document,
                    "receipt_present": receipt is not None,
                    "receipt": receipt.document if receipt is not None else None,
                    "migration": LEGACY_MIGRATION}

    def legacy_requests(self, request):
        object_fields(request, (), "legacy requests")
        with self.storage.transaction(mutate=False) as writer:
            request_rows = writer.list_documents("requests")
            receipt_keys = {row.key for row in writer.list_documents("receipts")}
        items = []
        for row in request_rows:
            document = row.document
            if is_commitment(document):
                continue
            items.append({"request": row.key, "payload": document,
                          "has_receipt": row.key in receipt_keys,
                          "state": "completed" if row.key in receipt_keys else "pending-legacy"})
        return {"legacy_requests": items, "count": len(items),
                "migration_strategy": LEGACY_MIGRATION,
                "migrate_action": "migrate_request",
                "migrate_example": {"request": "<request-id>",
                                    "release": "<operator-attested-release-id>"}}

    def migrate_request(self, request):
        object_fields(request, ("request", "release"), "migrate request", ("note",))
        key = name(request["request"], "request")
        release_id = name(request["release"], "release")
        note = request.get("note")
        if note is not None and not isinstance(note, str):
            raise ValueError("migration note must be a string")
        with self.storage.transaction() as writer:
            record = writer.load("requests", key)
            if record is None:
                raise KeyError(f"unknown request {key}")
            document = record.document
            if is_commitment(document):
                return {"migrated": False, "request": key,
                        "reason": "request already bound to a release commitment",
                        "commitment": document["commitment"]}
            if writer.load("receipts", key) is not None:
                raise Conflict(
                    f"request {key} already has a completed receipt; it stays readable")
            release = custody.require(writer, "releases", release_id)
            archive = custody.require(writer, "archives", release["archive"])
            commitment = build_commitment(release, archive, None, migrated=True,
                                          attested_release=release_id)
            migrated = envelope(document, commitment,
                                migration={"attested_release": release_id, "note": note})
            writer.replace_document("requests", key, migrated, "migrate-request")
        return {"migrated": True, "request": key, "commitment": commitment}

    # Action/route aliases kept for discoverability and alternative CLI names.
    independent_variance = variance_evidence
    variance_attribution = variance_evidence
    variance = variance_evidence
    attribution = variance_evidence
    evidence_variance = variance_evidence
    analyze_variance = variance_evidence
    certify_release = evidence_release
    variance_release = evidence_release
    release_evidence = evidence_release
    certify = evidence_release
    verify_evidence = evidence_check
    check_evidence = evidence_check
    acceptance = commitment
