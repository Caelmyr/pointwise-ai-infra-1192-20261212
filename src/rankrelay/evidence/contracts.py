"""Experiment and observation wire types."""
from dataclasses import dataclass

from rankrelay.common import as_decimal, integer, name, object_fields, scalar


@dataclass(frozen=True)
class Run:
    generation: str
    capture: str
    protocol: str
    heads: tuple[str, ...]
    width: int

    @classmethod
    def parse(cls, raw):
        object_fields(raw, ("generation", "capture", "protocol", "heads"), "run", ("width",))
        heads = raw["heads"]
        if not isinstance(heads, list) or not 2 <= len(heads) <= 8:
            raise ValueError("run must include between two and eight scoring heads")
        validated = tuple(name(item, "head") for item in heads)
        if len(set(validated)) != len(validated):
            raise ValueError("run heads must be distinct")
        return cls(name(raw["generation"], "generation"), name(raw["capture"], "capture"),
                   name(raw["protocol"], "protocol"), tuple(sorted(validated)),
                   integer(raw.get("width", 0), "width", 0, 1_000_000))

    def document(self):
        return {"generation": self.generation, "capture": self.capture,
                "protocol": self.protocol, "heads": list(self.heads), "width": self.width}


@dataclass(frozen=True)
class Observation:
    capture: str
    block: str
    head: str
    revision: int
    value: str | None
    verdict: str

    @property
    def key(self):
        return self.capture, self.block, self.head

    @classmethod
    def parse(cls, raw, run):
        object_fields(raw, ("capture", "block", "head", "revision", "value"), "observation", ("verdict",))
        capture = name(raw["capture"], "capture")
        if capture != run.capture:
            raise ValueError("observation capture is not part of this run")
        head = name(raw["head"], "head")
        if head not in run.heads:
            raise ValueError("observation belongs to an undeclared head")
        verdict = raw.get("verdict", "valid")
        if verdict not in ("valid", "withdrawn", "rejected"):
            raise ValueError("unknown observation verdict")
        if verdict == "valid":
            value = as_decimal(scalar(raw["value"], "score"))
        else:
            if raw["value"] is not None:
                raise ValueError("non-valid observations cannot carry a score")
            value = None
        return cls(capture, name(raw["block"], "block"), head,
                   integer(raw["revision"], "revision"), value, verdict)

    def document(self):
        return {"capture": self.capture, "block": self.block, "head": self.head,
                "revision": self.revision, "value": self.value, "verdict": self.verdict}
