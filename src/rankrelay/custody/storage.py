"""Serialize updates to records and alias at the database transaction boundary."""
from contextlib import contextmanager
import json
import sqlite3

from rankrelay.common import canonical, fingerprint
from .contracts import Conflict, Event, SCHEMA, StoredDocument


class Writer:
    def __init__(self, db):
        self.db = db

    def load(self, namespace, key):
        row = self.db.execute("SELECT digest,body FROM documents WHERE namespace=? AND key=?",
                              (namespace, key)).fetchone()
        if not row:
            return None
        result = StoredDocument(namespace, key, row[0], json.loads(row[1]))
        result.verify()
        return result

    def save(self, namespace, key, document):
        value = StoredDocument.make(namespace, key, document)
        existing = self.load(namespace, key)
        if existing:
            if existing.digest != value.digest:
                raise Conflict(f"record {namespace}/{key} is immutable")
            return existing
        self.db.execute("INSERT INTO documents VALUES (?,?,?,?)",
                        (namespace, key, value.digest, canonical(document)))
        self.add_event("store", f"{namespace}/{key}", value.digest)
        return value

    def active(self):
        row = self.db.execute("SELECT serial,body FROM alias WHERE scope='ranking'").fetchone()
        if row is None:
            return None
        body = json.loads(row[1])
        if row[0] != body["serial"]:
            raise Conflict("active alias serial differs from its persisted body")
        return body

    def activate(self, record):
        current = self.active()
        if record["serial"] != (current["serial"] + 1 if current else 1):
            raise Conflict("active alias revision did not advance exactly once")
        self.db.execute("INSERT INTO alias VALUES ('ranking',?,?) "
                        "ON CONFLICT(scope) DO UPDATE SET serial=excluded.serial, body=excluded.body",
                        (record["serial"], canonical(record)))
        self.add_event("activate", record["release"], fingerprint(record))

    def add_event(self, action, key, digest):
        self.db.execute("INSERT INTO events(action,key,digest) VALUES (?,?,?)", (action, key, digest))

    def events(self, after, limit):
        rows = self.db.execute("SELECT serial,action,key,digest FROM events WHERE serial > ? "
                               "ORDER BY serial LIMIT ?", (after, limit))
        return [Event(*row) for row in rows]

    def list_documents(self, namespace):
        """Load and checksum every document in one namespace, key ordered."""
        rows = self.db.execute(
            "SELECT namespace,key,digest,body FROM documents WHERE namespace=? ORDER BY key",
            (namespace,)).fetchall()
        documents = []
        for namespace_name, key, digest, body in rows:
            document = StoredDocument(namespace_name, key, digest, json.loads(body))
            document.verify()
            documents.append(document)
        return documents

    def replace_document(self, namespace, key, document, action):
        """Explicit operator-mediated migration rewrite, journaled once.

        Normal workflow records are immutable; this exists solely to attach a
        provenance commitment to a legacy request after the operator attests its
        original release.  The rewrite and its journal event commit together.
        """
        value = StoredDocument.make(namespace, key, document)
        self.db.execute("UPDATE documents SET digest=?, body=? WHERE namespace=? AND key=?",
                        (value.digest, canonical(document), namespace, key))
        self.add_event(action, f"{namespace}/{key}", value.digest)
        return value


class Storage:
    def __init__(self, path):
        self.path = path
        self.memory = None
        if str(path) == ":memory:":
            self.memory = self.connection()
        with self.transaction() as writer:
            for statement in SCHEMA:
                writer.db.execute(statement)

    def connection(self):
        return sqlite3.connect(self.path, timeout=4, isolation_level=None)

    @contextmanager
    def transaction(self, *, mutate=True):
        db = self.memory or self.connection()
        try:
            db.execute("BEGIN IMMEDIATE" if mutate else "BEGIN")
            yield Writer(db)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            if self.memory is None:
                db.close()


def record_keys(writer, namespace, cursor, limit):
    rows = writer.db.execute("SELECT key,digest FROM documents"
                             " WHERE namespace = ? AND key > ? ORDER BY key LIMIT ?",
                             (namespace, cursor, limit))
    return [{"key": key, "digest": digest} for key, digest in rows]


def status_counts(writer):
    """Read the durable object inventory from one read transaction."""
    rows = writer.db.execute("SELECT namespace,count(*) FROM documents GROUP BY namespace ORDER BY namespace")
    counts = dict(rows)
    serial = writer.db.execute("SELECT max(serial) FROM events").fetchone()[0]
    return {"documents": counts, "last_event": serial or 0, "alias": writer.active()}
