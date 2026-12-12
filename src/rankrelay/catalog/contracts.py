"""Candidate archive and query contract types."""
from dataclasses import dataclass

from rankrelay.common import as_decimal, integer, name, object_fields, scalar


@dataclass(frozen=True)
class Candidate:
    key: str
    scores: tuple[tuple[str, str], ...]
    group: str
    hold: bool

    @classmethod
    def parse(cls, raw, heads):
        object_fields(raw, ("key", "scores"), "candidate", ("group", "hold"))
        if not isinstance(raw["scores"], dict):
            raise ValueError("scores must be an object")
        if not set(raw["scores"]).issubset(heads):
            raise ValueError("candidate score refers to an unknown head")
        hold = raw.get("hold", False)
        if type(hold) is not bool:
            raise ValueError("hold must be true or false")
        scores = sorted((head, as_decimal(scalar(value, "score")))
                        for head, value in raw["scores"].items())
        return cls(name(raw["key"], "candidate key"), tuple(scores),
                   name(raw.get("group", "general"), "candidate group"), hold)

    def document(self):
        return {"key": self.key, "scores": dict(self.scores),
                "group": self.group, "hold": self.hold}


@dataclass(frozen=True)
class Search:
    request: str
    min_heads: int
    top: int
    group: str | None
    omit: tuple[str, ...]

    @classmethod
    def parse(cls, raw):
        object_fields(raw, ("request", "min_heads"), "search", ("top", "group", "omit"))
        group = raw.get("group")
        omitted = raw.get("omit", [])
        if not isinstance(omitted, list):
            raise ValueError("omit must be an array")
        integer(len(omitted), "omit", 0, 100)
        return cls(name(raw["request"], "request"),
                   integer(raw["min_heads"], "minimum heads", 1, 8),
                   integer(raw.get("top", 3), "top", 1, 100),
                   name(group, "group") if group is not None else None,
                   tuple(sorted(set(name(item, "omitted candidate") for item in omitted))))

    def document(self):
        return {"request": self.request, "min_heads": self.min_heads,
                "top": self.top, "group": self.group, "omit": list(self.omit)}
