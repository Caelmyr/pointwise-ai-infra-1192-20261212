"""Stable score audit envelope used by the release workbench."""
from dataclasses import dataclass
from fractions import Fraction

from rankrelay.common import as_decimal, integer, object_fields, scalar


@dataclass(frozen=True)
class Limits:
    minimum: int
    allowed_variance: Fraction
    sample_cap: int

    @classmethod
    def parse(cls, raw):
        object_fields(raw, ("minimum", "allowed_variance"), "audit limits", ("sample_cap",))
        minimum = integer(raw["minimum"], "minimum observations", 2, 50_000)
        cap = integer(raw.get("sample_cap", 50_000), "sample cap", minimum, 50_000)
        threshold = scalar(raw["allowed_variance"], "allowed variance")
        if threshold < 0:
            raise ValueError("allowed variance must be nonnegative")
        return cls(minimum, threshold, cap)

    def document(self):
        return {"minimum": self.minimum, "allowed_variance": as_decimal(self.allowed_variance),
                "sample_cap": self.sample_cap}


@dataclass(frozen=True)
class Snapshot:
    observations: int
    minimum: Fraction | None
    maximum: Fraction | None
    mean: Fraction | None
    variance: Fraction | None

    @property
    def span(self):
        if self.observations == 0:
            return None
        return self.maximum - self.minimum

    def as_document(self):
        result = {"observations": self.observations}
        for attr in ("minimum", "maximum", "mean", "variance", "span"):
            value = getattr(self, attr)
            result[attr] = as_decimal(value) if value is not None else None
        return result


def state(snapshot, limits):
    if snapshot.observations > limits.sample_cap:
        return "oversized"
    if snapshot.observations < limits.minimum:
        return "insufficient"
    if snapshot.variance > limits.allowed_variance:
        return "above-limit"
    return "within-limit"
