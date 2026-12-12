"""Exact online accumulators for the descriptive score display."""
from dataclasses import dataclass
from fractions import Fraction

from .contracts import Snapshot


@dataclass
class Moments:
    count: int = 0
    origin: Fraction = Fraction(0)
    sum_deviation: Fraction = Fraction(0)
    square_deviation: Fraction = Fraction(0)
    low: Fraction | None = None
    high: Fraction | None = None

    def put(self, value):
        if self.count == 0:
            self.origin = self.low = self.high = value
        self.low = min(value, self.low)
        self.high = max(value, self.high)
        delta = value - self.origin
        self.sum_deviation += delta
        self.square_deviation += delta * delta
        self.count += 1

    def merge(self, other):
        if not other.count:
            return
        if not self.count:
            self.count, self.origin = other.count, other.origin
            self.sum_deviation, self.square_deviation = other.sum_deviation, other.square_deviation
            self.low, self.high = other.low, other.high
            return
        delta = other.origin - self.origin
        self.square_deviation += (other.square_deviation + 2 * delta * other.sum_deviation
                                  + other.count * delta * delta)
        self.sum_deviation += other.sum_deviation + other.count * delta
        self.count += other.count
        self.low = min(self.low, other.low)
        self.high = max(self.high, other.high)

    def snapshot(self):
        if not self.count:
            return Snapshot(0, None, None, None, None)
        center = self.sum_deviation / self.count
        variance = self.square_deviation / self.count - center * center
        return Snapshot(self.count, self.low, self.high, self.origin + center, variance)


def distributions(heads, views):
    by_head = {head: Moments() for head in heads}
    for view in views:
        for head, entry in view["accepted"].items():
            by_head[head].put(Fraction(entry["value"]))
    return by_head
