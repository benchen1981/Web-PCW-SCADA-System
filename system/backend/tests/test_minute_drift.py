from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.database.sqlite_repo import SqliteRepository
from app.engine.drift_forecast import WindowPoint
from app.engine.minute_drift import MODEL_VERSION, evaluate_minute_drift
from app.historian.store import HistorianStore
from app.simulator.engine import qualified_minute_median


def make_window(x1: int, y: int):
    """Build a reference whose median is zero and requested counts exceed it."""
    if x1 == 0:
        reference = [0.0] * 60
    else:
        reference = [1.0] * x1 + [-1.0] * x1 + [0.0] * (60 - 2 * x1)
    recent = [1.0] * y + [0.0] * (10 - y)
    return [WindowPoint(v=v, good=True) for v in reference + recent]


class MinuteDriftTests(unittest.TestCase):
    def test_minute_aggregation_uses_median_and_fifty_percent_good_rule(self):
        values = [10.0] * 29 + [40.0]
        self.assertEqual(qualified_minute_median(values, 60), 10.0)
        self.assertIsNone(qualified_minute_median(values[:-1], 60))

    def test_boundaries_are_inclusive_and_hihi_is_first(self):
        self.assertEqual(evaluate_minute_drift(make_window(13, 4)).level, "NONE")
        hi = evaluate_minute_drift(make_window(12, 4))
        self.assertEqual((hi.n, hi.level), (2.0, "HI"))
        hihi = evaluate_minute_drift(make_window(12, 5))
        self.assertEqual((hihi.n, hihi.level), (2.5, "HIHI"))

    def test_strict_greater_than_does_not_count_values_equal_to_avg60(self):
        result = evaluate_minute_drift(make_window(12, 0))
        self.assertEqual(result.y, 0)
        self.assertEqual(result.level, "NONE")

    def test_zero_denominator_rules(self):
        none = evaluate_minute_drift(make_window(0, 0))
        self.assertEqual((none.n, none.level, none.zero_denominator), (0.0, "NONE", True))
        saturated = evaluate_minute_drift(make_window(0, 1))
        self.assertEqual((saturated.n, saturated.level, saturated.zero_denominator), (999.0, "NONE", True))

    def test_configurable_threshold_is_shared_by_drift_classification(self):
        exact_two = make_window(12, 4)
        self.assertEqual(evaluate_minute_drift(exact_two, 2.0, 2.5).level, "HI")
        self.assertEqual(evaluate_minute_drift(exact_two, 2.1, 2.5).level, "NONE")

    def test_any_bad_or_missing_minute_is_insufficient(self):
        window = make_window(12, 4)
        window[7] = WindowPoint(v=window[7].v, good=False)
        self.assertEqual(evaluate_minute_drift(window).level, "INSUFFICIENT_DATA")
        self.assertEqual(evaluate_minute_drift(window[:-1]).level, "INSUFFICIENT_DATA")

    def test_each_pt_uses_its_own_exact_past_only_window(self):
        store = HistorianStore()
        evaluation_ms = 100 * 60_000
        for i, p in enumerate(make_window(12, 4), start=30):
            store.append("PT-001", i * 60_000, p.v, "GOOD")
        for i, p in enumerate(make_window(12, 5), start=30):
            store.append("PT-002", i * 60_000, p.v, "GOOD")
        # A future point must not leak into the [t-70,t) window.
        store.append("PT-001", evaluation_ms, 999.0, "GOOD")
        self.assertEqual(evaluate_minute_drift(store.minute_window_points("PT-001", evaluation_ms)).level, "HI")
        self.assertEqual(evaluate_minute_drift(store.minute_window_points("PT-002", evaluation_ms)).level, "HIHI")

    def test_prediction_log_is_idempotent_for_same_pt_time_and_model(self):
        with TemporaryDirectory() as tmp:
            repo = SqliteRepository(Path(tmp) / "test.db")
            row = (
                "2026-11-20T00:00:00+00:00", "PT-001", "PCW01", "SM01", "PRESSURE", "NONE",
                1.5, 1.4, 12, 4, 2.0, 0.0, 0.0, 1.0, None,
                "NORMAL", "NONE", 10, "test", 4, 12, 2.0, 2.0, "HI", "GOOD", 0, MODEL_VERSION,
                "HI", 1.7, 10.0, 1.65, 0.001, "SAME_DIRECTION_N_AND_TTL_RANGE", "OUTPUT", "message", 2.0, 0.5,
                2.0, 2.0,
                "HI", "NORMAL",
            )
            repo.insert_prediction_batch([row])
            repo.insert_prediction_batch([row])
            self.assertEqual(repo.count_prediction_logs()["totalRows"], 1)


if __name__ == "__main__":
    unittest.main()
