"""Public route surface and translated error classes."""
from dataclasses import dataclass
from json import JSONDecodeError, loads

from rankrelay.custody.contracts import Conflict

MAX_REQUEST_BYTES = 6_000_000


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    action: str
    purpose: str


ENDPOINTS = (
    Endpoint("GET", "/healthz", "health", "verify that the service responds"),
    Endpoint("GET", "/routes", "routes", "list operations"),
    Endpoint("POST", "/capture", "capture", "commit an experiment capture"),
    Endpoint("POST", "/inspect", "inspect", "read accepted and excluded experiment rows"),
    Endpoint("POST", "/summary", "summary", "publish a descriptive audit"),
    Endpoint("POST", "/archive", "archive", "save immutable candidate scores"),
    Endpoint("POST", "/release", "release", "save an operator plan"),
    Endpoint("POST", "/preview", "preview", "compare the impact of two saved plans"),
    Endpoint("POST", "/activate", "activate", "advance the ranking alias"),
    Endpoint("POST", "/active", "active", "read the ranking alias"),
    Endpoint("POST", "/accept", "accept", "queue a ranking request"),
    Endpoint("POST", "/complete", "complete", "compute or retrieve a ranking result"),
    Endpoint("POST", "/receipt", "receipt", "read a completed ranking"),
    Endpoint("POST", "/events", "events", "read the application journal"),
    Endpoint("POST", "/observed-change", "observed_change", "compare two folded shadow captures"),
    Endpoint("POST", "/candidate-change", "candidate_change", "compare saved candidate archives"),
    Endpoint("POST", "/inspect-extremes", "inspect_extremes", "inspect descriptive extremes"),
    Endpoint("POST", "/switch-impact", "switch_impact", "compare coverage for caller groups"),
    Endpoint("POST", "/receipt-change", "receipt_change", "explain two delivered rankings"),
    Endpoint("POST", "/inventory", "inventory", "show the journal inventory"),
    Endpoint("POST", "/records", "records", "list identifiers in a journal namespace"),
)
ROUTES = {(route.method, route.path): route for route in ENDPOINTS}
ACTIONS = {route.action for route in ENDPOINTS}


def describe():
    return [{"method": route.method, "path": route.path, "action": route.action,
             "purpose": route.purpose} for route in ENDPOINTS]


def decode(raw):
    if not 0 <= len(raw) <= MAX_REQUEST_BYTES:
        raise ValueError("request body too large")
    try:
        body = loads(raw)
    except (UnicodeDecodeError, JSONDecodeError) as exc:
        raise ValueError("invalid JSON body") from exc
    if not isinstance(body, dict):
        raise ValueError("request body must be an object")
    return body


def translate(error):
    if isinstance(error, Conflict):
        return 409, "conflict"
    if isinstance(error, KeyError):
        return 404, "missing"
    if isinstance(error, ValueError):
        return 400, "invalid"
    return 500, "internal"
