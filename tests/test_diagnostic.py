from fractions import Fraction
import unittest

from rankrelay.diagnostic.moments import Moments
from rankrelay.diagnostic.service import differences, quality_banner, summarize
from rankrelay.evidence.service import capture
from rankrelay.example import trial


class TestDiagnostic(unittest.TestCase):
    def setUp(self):
        self.limits = {"minimum":4, "allowed_variance": "1"}
        self.sample = trial()

    def summary(self):
        return summarize(capture(self.sample["run"], self.sample["deliveries"]), self.limits)

    def test_single_measurement_does_not_meet_threshold(self):
        self.sample["deliveries"] = self.sample["deliveries"][:1]
        self.assertEqual(self.summary()["heads"]["audio"]["state"], "insufficient")

    def test_empty_is_distinct_from_constant(self):
        self.sample["deliveries"] = []
        report = self.summary()
        self.assertIsNone(report["heads"]["audio"]["variance"])
        self.assertFalse(quality_banner(report)["complete_observation"])

    def test_large_common_constant_preserves_variance(self):
        result = self.summary()
        self.sample["deliveries"] = [row | {"value": row["value"] + 10**150}
                                     for row in self.sample["deliveries"]]
        self.assertEqual(self.summary()["heads"]["audio"]["variance"],
                         result["heads"]["audio"]["variance"])

    def test_merge_independent_accumulators(self):
        parts = [Moments(), Moments()]
        for part, sequence in zip(parts, ((-10, 3, 5), (11, -5, 6))):
            for value in sequence:
                part.put(Fraction(value))
        parts[0].merge(parts[1])
        actual = parts[0].snapshot()
        self.assertEqual(actual.mean, Fraction(5,3))
        self.assertEqual(actual.variance, Fraction(449,9))

    def test_comparison_requires_same_protocol(self):
        old = self.summary()
        new = old | {"protocol":"foreign"}
        with self.assertRaisesRegex(ValueError, "different protocols"):
            differences(new, old)

    def test_upper_cap_is_an_explicit_state(self):
        self.limits["sample_cap"] = 7
        self.assertEqual(self.summary()["heads"]["blend"]["state"], "oversized")

    def test_extreme_inspection_reports_dates_and_signed_difference(self):
        from rankrelay.diagnostic.service import outliers
        rows = []
        for i, value in enumerate((6,6,6,6,22)):
            rows.append(self.sample["deliveries"][0] | {"block":f"b{i}","value":value})
        view = capture(self.sample["run"], rows)
        result = outliers(view, self.limits, "1.5")
        self.assertTrue(result["descriptive_only"])
        self.assertEqual(result["head_coverage"], {"audio":True, "blend":False, "visual":False})
        self.assertEqual(result["outliers"], [{"block":"b4", "head":"audio",
                                                "value":"22", "revision":1, "delta":"12.8"}])

    def test_constant_distribution_remains_valid_zero(self):
        self.sample["deliveries"] = [row | {"value":"1.23e100"} for row in self.sample["deliveries"]]
        report = self.summary()
        self.assertEqual(report["heads"]["audio"]["state"], "within-limit")
        self.assertEqual(report["heads"]["audio"]["variance"], "0")
        self.assertEqual(report["heads"]["audio"]["span"], "0")
        self.assertEqual(report["heads"]["audio"]["observations"], 8)
        self.assertEqual(quality_banner(report)["counts"]["within-limit"], 3)

    def test_order_independence_with_uneven_multi_stage_merge(self):
        values = [Fraction(value, 10) + 10**120 for value in range(9)]
        expected = Moments()
        for value in values:
            expected.put(value)
        actual = Moments()
        for chunk in (values[6:], values[4:6], values[:4]):
            partial = Moments()
            for value in reversed(chunk):
                partial.put(value)
            actual.merge(partial)
        self.assertEqual(expected.snapshot(), actual.snapshot())
