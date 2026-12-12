"""Score application and readback contract."""
from dataclasses import dataclass
from fractions import Fraction

from rankrelay.common import as_decimal, fingerprint


@dataclass(frozen=True)
class RankedItem:
    key: str
    group: str
    value: Fraction
    used: tuple[tuple[str, Fraction], ...]

    def document(self, position):
        return {"key": self.key, "group": self.group, "score": as_decimal(self.value),
                "rank": position,
                "head_contributions": {head: as_decimal(value) for head, value in self.used}}


def response(request, release, archive, results, status, details, evidence=None):
    body = {"request": request, "release": release["id"], "release_digest": release["digest"],
            "generation": release["generation"], "archive": archive["digest"],
            "archive_serial": archive["serial"], "heads": sorted(release["weights"]),
            "status": status, "items": results, "details": details,
            "evidence": evidence}
    return body | {"receipt": fingerprint(body)}


def validate_receipt(document):
    body = {key: value for key, value in document.items() if key != "receipt"}
    if fingerprint(body) != document.get("receipt"):
        raise ValueError("ranking receipt checksum mismatch")
    if len(body["items"]) > body["request"]["top"]:
        raise ValueError("receipt contains too many items")
    ranks = [item["rank"] for item in body["items"]]
    if ranks != list(range(1, len(ranks) + 1)):
        raise ValueError("receipt contains invalid ordinal ranks")
    identities = [item["key"] for item in body["items"]]
    if len(identities) != len(set(identities)):
        raise ValueError("receipt contains repeated candidates")
    return body
