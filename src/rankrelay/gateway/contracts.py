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
    Endpoint("POST", "/variance-evidence", "variance_evidence",
             "attribute independent per-head variance from aligned complete blocks"),
    Endpoint("POST", "/independent-variance", "independent_variance",
             "alias of /variance-evidence"),
    Endpoint("POST", "/variance-attribution", "variance_attribution",
             "alias of /variance-evidence"),
    Endpoint("POST", "/variance", "variance", "alias of /variance-evidence"),
    Endpoint("POST", "/attribution", "attribution", "alias of /variance-evidence"),
    Endpoint("POST", "/evidence-variance", "evidence_variance", "alias of /variance-evidence"),
    Endpoint("POST", "/analyze-variance", "analyze_variance", "alias of /variance-evidence"),
    Endpoint("POST", "/evidence-release", "evidence_release",
             "create a cap-bound restricted release from a variance report"),
    Endpoint("POST", "/certify-release", "certify_release", "alias of /evidence-release"),
    Endpoint("POST", "/variance-release", "variance_release", "alias of /evidence-release"),
    Endpoint("POST", "/release-evidence", "release_evidence", "alias of /evidence-release"),
    Endpoint("POST", "/certify", "certify", "alias of /evidence-release"),
    Endpoint("POST", "/evidence-check", "evidence_check",
             "verify evidence, archive and release version consistency"),
    Endpoint("POST", "/verify-evidence", "verify_evidence", "alias of /evidence-check"),
    Endpoint("POST", "/check-evidence", "check_evidence", "alias of /evidence-check"),
    Endpoint("POST", "/archive", "archive", "save immutable candidate scores"),
    Endpoint("POST", "/release", "release", "save an operator plan"),
    Endpoint("POST", "/preview", "preview", "compare the impact of two saved plans"),
    Endpoint("POST", "/activate", "activate", "advance the ranking alias"),
    Endpoint("POST", "/active", "active", "read the ranking alias"),
    Endpoint("POST", "/accept", "accept", "queue a ranking request and bind its release"),
    Endpoint("POST", "/complete", "complete", "compute or retrieve a ranking result"),
    Endpoint("POST", "/receipt", "receipt", "read a completed ranking"),
    Endpoint("POST", "/commitment", "commitment", "read the release commitment for a request"),
    Endpoint("POST", "/acceptance", "acceptance", "alias of /commitment"),
    Endpoint("POST", "/legacy-requests", "legacy_requests",
             "list pre-commitment pending requests and migration guidance"),
    Endpoint("POST", "/migrate-request", "migrate_request",
             "attest the original release for a legacy pending request"),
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
