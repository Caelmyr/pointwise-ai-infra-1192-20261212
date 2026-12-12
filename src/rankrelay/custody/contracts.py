"""Durable journal wire model."""
from dataclasses import dataclass

from rankrelay.common import fingerprint, name


class Conflict(ValueError):
    """Conflict with an immutable object or current alias state."""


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
