"""Release plan and alias contracts."""
from dataclasses import dataclass

from rankrelay.common import as_decimal, integer, name, object_fields, scalar


@dataclass(frozen=True)
class Weights:
    values: tuple[tuple[str, str], ...]

    @classmethod
    def parse(cls, raw, supported):
        if not isinstance(raw, dict) or not raw:
            raise ValueError("weights must be a nonempty object")
        values = []
        for head, raw_weight in raw.items():
            name(head, "head")
            if head not in supported:
                raise ValueError("weight for unknown head")
            weight = scalar(raw_weight, "head weight")
            if weight <= 0:
                raise ValueError("weights must be strictly positive")
            values.append((head, as_decimal(weight)))
        return cls(tuple(sorted(values)))

    def document(self):
        return dict(self.values)


@dataclass(frozen=True)
class Release:
    identifier: str
    archive: str
    label: str
    weights: Weights

    @classmethod
    def parse(cls, raw, archive):
        object_fields(raw, ("id", "archive", "weights"), "release", ("label",))
        archive_key = raw["archive"]
        if archive_key != archive["digest"]:
            raise ValueError("release refers to a different archive")
        weights = Weights.parse(raw["weights"], archive["heads"])
        return cls(name(raw["id"], "id"), archive_key,
                   name(raw.get("label", "default"), "release label"), weights)

    def document(self):
        return {"id": self.identifier, "archive": self.archive,
                "label": self.label, "weights": self.weights.document()}


def activation(raw):
    object_fields(raw, ("release",), "activation", ("previous_serial",))
    serial = raw.get("previous_serial")
    if serial is not None:
        integer(serial, "previous serial")
    return name(raw["release"], "release"), serial
