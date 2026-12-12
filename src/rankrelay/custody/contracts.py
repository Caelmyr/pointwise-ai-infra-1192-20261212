"""Durable journal wire model."""
from dataclasses import dataclass

from rankrelay.common import fingerprint, name


class Conflict(ValueError):
    """Conflict with an immutable object or current alias state."""


class HistoricalCommitmentMissing(Conflict):
    """A pre-commitment pending request has no provable accepted release.

    The current alias pointer must never be used to guess the historical plan.
    The operator must list legacy requests and explicitly attest the original
    release through the migrate_request action.
    """

    code = "historical-commitment-missing"

    def __init__(self, request_key, payload=None):
        self.request_key = request_key
        self.payload = payload
        self.details = {
            "request": request_key,
            "reason": "request accepted before release-version commitments were persisted",
            "migration": "call legacy_requests, then migrate_request with the operator-attested "
                         "original release id; completed receipts remain readable",
        }
        super().__init__(
            f"historical request {request_key!r} has no saved accepted release version; "
            "its historical release affiliation cannot be inferred from the current alias. "
            "Migration: POST /legacy-requests to inspect, then POST /migrate-request with "
            '{"request": %r, "release": "<original release id>"}.' % request_key)


@dataclass(frozen=True)
class StoredDocument:
    namespace: str
    key: str
    digest: str
    document: dict

    @classmethod
    def make(cls, namespace, key, document):
        return cls(name(namespace, "namespace"), name(key, "record key"),
                   fingerprint(document), document)

    def verify(self):
        if fingerprint(self.document) != self.digest:
            raise Conflict(f"stored record {self.namespace}/{self.key} failed checksum")


@dataclass(frozen=True)
class Event:
    serial: int
    action: str
    key: str
    digest: str

    def document(self):
        return {"serial": self.serial, "action": self.action,
                "key": self.key, "digest": self.digest}


SCHEMA = (
    "CREATE TABLE IF NOT EXISTS documents(namespace TEXT, key TEXT, digest TEXT NOT NULL, "
    "body TEXT NOT NULL, PRIMARY KEY(namespace,key))",
    "CREATE TABLE IF NOT EXISTS alias(scope TEXT PRIMARY KEY, serial INTEGER NOT NULL, body TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS events(serial INTEGER PRIMARY KEY, action TEXT NOT NULL, "
    "key TEXT NOT NULL, digest TEXT NOT NULL)",
)
