"""Stable journal read and audit surface."""
from rankrelay.common import integer
from .storage import Storage


def require(writer, namespace, key):
    item = writer.load(namespace, key)
    if item is None:
        raise KeyError(f"unknown {namespace} record {key}")
    return item.document


def lookup(storage, namespace, key):
    with storage.transaction(mutate=False) as writer:
        return require(writer, namespace, key)


def active(storage):
    with storage.transaction(mutate=False) as writer:
        return writer.active()


def log(storage, after=0, limit=50):
    integer(after, "after", 0, 2**63 - 1)
    integer(limit, "limit", 1, 500)
    with storage.transaction(mutate=False) as writer:
        rows = writer.events(after, limit)
    return {"events": [row.document() for row in rows],
            "next": rows[-1].serial if rows else after}


def inventory(storage):
    from .storage import status_counts

    with storage.transaction(mutate=False) as writer:
        return status_counts(writer)


def paginate(storage, namespace, cursor="", limit=50):
    from rankrelay.common import name
    from .storage import record_keys

    name(namespace, "namespace")
    if cursor:
        name(cursor, "cursor")
    integer(limit, "limit", 1, 500)
    with storage.transaction(mutate=False) as writer:
        rows = record_keys(writer, namespace, cursor, limit)
    return {"namespace": namespace, "records": rows, "next": rows[-1]["key"] if rows else cursor}
