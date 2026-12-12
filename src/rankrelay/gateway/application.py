"""Workflow actions used by command line and network service."""
from rankrelay.catalog import service as catalog
from rankrelay.catalog.contracts import Search
from rankrelay.common import name, object_fields
from rankrelay.custody import service as custody
from rankrelay.custody.contracts import Conflict
from rankrelay.diagnostic import service as diagnostic
from rankrelay.evidence import service as evidence
from rankrelay.plans import service as plans
from rankrelay.ranking import service as ranking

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
        with self.storage.transaction() as writer:
            current = writer.active()
            if current is None:
                raise Conflict("no release has been activated")
            writer.save("requests", query.request, entry)
        return {"accepted": True, "request": entry}

    def complete(self, request):
        object_fields(request, ("request",), "completion")
        key = name(request["request"], "request")
        with self.storage.transaction() as writer:
            existing = writer.load("receipts", key)
            if existing:
                return existing.document
            query = custody.require(writer, "requests", key)
            current = writer.active()
            if current is None:
                raise Conflict("no release has been activated")
            release = custody.require(writer, "releases", current["release"])
            archive = custody.require(writer, "archives", release["archive"])
            outcome = ranking.rank(query, release, archive)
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
