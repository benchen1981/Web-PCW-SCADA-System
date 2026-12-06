import unittest

from app.config.topology import EngineeringLimits
from app.engine.drift_forecast import EngineParams, WindowPoint, evaluate_window
from app.engine.integrated_inference import IntegratedParams, compute_shared_features, evaluate_integrated


LIMITS = EngineeringLimits(1.2, 1.3, 1.7, 1.8, 1.5)
PARAMS = IntegratedParams(b_min=0.002, horizon_minutes=30.0)


def reference(missing=False):
    values = [1.48] * 20 + [1.50] * 20 + [1.52] * 20
    points = [WindowPoint(v, True) for v in values]
    if missing:
        points[0] = WindowPoint(points[0].v, False)
    return points


def linear_recent(intercept, slope, residuals=None):
    residuals = residuals or [0.0] * 10
    return [WindowPoint(intercept + slope * x + residuals[i], True) for i, x in enumerate(range(-10, 0))]


class IntegratedInferenceTests(unittest.TestCase):
    def test_drift_uses_ratio_without_pressure_difference_or_abrupt_rule(self):
        window = reference() + [WindowPoint(1.501)] * 10
        result = evaluate_window("PT", window, 1.501, LIMITS, EngineParams(), "t")
        self.assertEqual(result.drift_level, "HIHI")
        self.assertEqual(result.to_camel_dict()["signedDriftUp"], 3.0)
        window = reference() + [WindowPoint(1.50)] * 7 + [WindowPoint(1.60)] * 3
        result = evaluate_window("PT", window, 1.60, LIMITS, EngineParams(), "t")
        self.assertEqual(result.drift_level, "NORMAL")

    def test_forecast_ratio_does_not_follow_drift_sensitivity(self):
        window = reference() + linear_recent(1.63, 0.017)
        results = [
            evaluate_window("PT", window, window[-1].v, LIMITS,
                            EngineParams(drift_threshold=theta), "t")
            for theta in (1.0, 2.0)
        ]
        self.assertEqual(results[0].forecast_alert, results[1].forecast_alert)
        self.assertEqual(results[0].integrated_reason, results[1].integrated_reason)

    def test_bidirectional_counts_are_strict_around_median(self):
        win = reference() + [WindowPoint(1.50, True)] * 4 + [WindowPoint(1.51, True)] * 3 + [WindowPoint(1.49, True)] * 3
        f = compute_shared_features(win)
        self.assertEqual(f.m60, 1.50)
        self.assertEqual((f.y_up, f.y_down), (3, 3))

    def test_hi_and_lo_require_same_direction_n_and_output_continuous_minutes(self):
        hi = evaluate_integrated("PT-HI", reference() + linear_recent(1.65, 0.005), 1.645, LIMITS, PARAMS, "t")
        lo = evaluate_integrated("PT-LO", reference() + linear_recent(1.35, -0.005), 1.355, LIMITS, PARAMS, "t")
        self.assertEqual((hi.direction, hi.output_path), ("HI", "SAME_DIRECTION_N_AND_TTL_RANGE"))
        self.assertAlmostEqual(hi.estimated_minutes, 10.0, places=6)
        self.assertEqual((lo.direction, lo.output_path), ("LO", "SAME_DIRECTION_N_AND_TTL_RANGE"))
        self.assertAlmostEqual(lo.estimated_minutes, 10.0, places=6)

    def test_flat_reverse_and_live_limit_do_not_output(self):
        flat = evaluate_integrated("PT", reference() + linear_recent(1.5, 0.0), 1.5, LIMITS, PARAMS, "t")
        live = evaluate_integrated("PT", reference() + linear_recent(1.65, 0.005), 1.71, LIMITS, PARAMS, "t")
        self.assertEqual(flat.reason, "SLOPE_BELOW_MIN")
        self.assertEqual(live.reason, "LIVE_LIMIT_REACHED")
        self.assertIsNone(live.estimated_minutes)

    def test_ttl_boundaries_use_unrounded_value(self):
        # Disable the separate magnitude gate here so this test isolates the
        # unrounded 5/30-minute TTL boundary contract.
        ttl_params = IntegratedParams(b_min=0.002, horizon_minutes=30.0, shift_gate_pct=0.0)
        at5 = evaluate_integrated("PT", reference() + linear_recent(1.675, 0.005), 1.67, LIMITS, ttl_params, "t")
        below5 = evaluate_integrated("PT", reference() + linear_recent(1.6755, 0.005), 1.67, LIMITS, ttl_params, "t")
        at30 = evaluate_integrated("PT", reference() + linear_recent(1.55, 0.005), 1.545, LIMITS, ttl_params, "t")
        above30 = evaluate_integrated("PT", reference() + linear_recent(1.5495, 0.005), 1.545, LIMITS, ttl_params, "t")
        self.assertAlmostEqual(at5.estimated_minutes, 5.0, places=6)
        self.assertIsNone(below5.estimated_minutes)
        self.assertAlmostEqual(at30.estimated_minutes, 30.0, places=6)
        self.assertIsNone(above30.estimated_minutes)

    def test_baseline_missing_blocks_even_perfect_fit(self):
        strict = evaluate_integrated("PT", reference(True) + linear_recent(1.65, 0.005), 1.645, LIMITS, PARAMS, "t")
        self.assertEqual(strict.reason, "SAME_DIRECTION_N_REQUIRED")
        self.assertIsNone(strict.estimated_minutes)
        self.assertFalse(strict.drift_valid)
        recent_bad = reference() + linear_recent(1.65, 0.005)
        recent_bad[-1] = WindowPoint(recent_bad[-1].v, False)
        invalid = evaluate_integrated("PT", recent_bad, 1.645, LIMITS, PARAMS, "t")
        self.assertEqual(invalid.reason, "RECENT_INSUFFICIENT")

    def test_perfect_fit_cannot_bypass_same_direction_threshold(self):
        ref = [WindowPoint(v, True) for v in ([1.63] * 20 + [1.65] * 20 + [1.67] * 20)]
        result = evaluate_integrated("PT", ref + linear_recent(1.65, 0.005), 1.645, LIMITS, PARAMS, "t")
        self.assertAlmostEqual(result.rmse, 0.0, places=10)
        self.assertEqual(result.features.n_up, 0.0)
        self.assertEqual(result.reason, "SAME_DIRECTION_N_REQUIRED")
        self.assertIsNone(result.estimated_minutes)

    def test_exact_shared_threshold_is_inclusive_and_configurable(self):
        # M60=1.61, X1+=24, X2+=4; eight recent values are strictly above,
        # therefore N+=2.0 exactly and the default shared threshold is met.
        ref = [WindowPoint(v, True) for v in ([1.60] * 18 + [1.61] * 18 + [1.62] * 24)]
        limits = EngineeringLimits(1.2, 1.3, 1.8, 1.9, 1.5)
        win = ref + linear_recent(1.70, 0.01)
        threshold_params = IntegratedParams(b_min=0.002, horizon_minutes=30.0, shift_gate_pct=0.0)
        accepted = evaluate_integrated("PT", win, 1.69, limits, threshold_params, "t")
        self.assertEqual(accepted.features.n_up, 2.0)
        self.assertIsNotNone(accepted.estimated_minutes)
        stricter = IntegratedParams(b_min=0.002, horizon_minutes=30.0, drift_threshold=2.1,
                                    drift_second_threshold=2.5, shift_gate_pct=0.0)
        rejected = evaluate_integrated("PT", win, 1.69, limits, stricter, "t")
        self.assertEqual(rejected.reason, "SAME_DIRECTION_N_REQUIRED")

    def test_shift_magnitude_gate_is_independent_and_configurable(self):
        ref = [WindowPoint(v, True) for v in ([1.60] * 18 + [1.61] * 18 + [1.62] * 24)]
        limits = EngineeringLimits(1.2, 1.3, 1.8, 1.9, 1.5)
        win = ref + linear_recent(1.70, 0.01)
        gated = evaluate_integrated("PT", win, 1.69, limits, PARAMS, "t")
        self.assertEqual(gated.features.n_up, 2.0)
        self.assertEqual(gated.reason, "SHIFT_MAGNITUDE_REQUIRED")
        self.assertIsNone(gated.estimated_minutes)

    def test_only_opposite_direction_threshold_does_not_support_output(self):
        ref = [WindowPoint(v, True) for v in ([1.63] * 20 + [1.65] * 20 + [1.67] * 20)]
        # Increasing fit points toward HI, while all recent points are below M60.
        result = evaluate_integrated("PT", ref + linear_recent(1.65, 0.005), 1.645, LIMITS, PARAMS, "t")
        self.assertIsNotNone(result.features.n_down)
        self.assertGreaterEqual(result.features.n_down, 2.0)
        self.assertEqual(result.reason, "SAME_DIRECTION_N_REQUIRED")

    def test_invalid_parameters_are_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_integrated("PT", reference() + linear_recent(1.65, 0.005), 1.64, LIMITS,
                                IntegratedParams(drift_threshold=2.5, drift_second_threshold=2.0), "t")

    def test_each_pt_minute_exposes_two_separate_results(self):
        result = evaluate_window(
            "PT-001", reference() + linear_recent(1.65, 0.005), 1.645,
            LIMITS, EngineParams(), "2026-11-21T00:00:00+00:00",
        )
        payload = result.to_camel_dict()
        self.assertIn("driftResult", payload)
        self.assertIn("trendResult", payload)
        self.assertIn("upState", payload["driftResult"])
        self.assertIn("downState", payload["driftResult"])
        self.assertEqual(payload["driftResult"]["state"], result.drift_state)
        self.assertEqual(payload["trendResult"]["estimatedMinutes"], result.integrated_minutes)
        self.assertEqual(payload["driftResult"]["threshold"], payload["trendResult"]["threshold"])
        self.assertIsNot(payload["driftResult"], payload["trendResult"])
        self.assertEqual(payload["trendResult"]["state"], "TREND_WARNING")
        self.assertAlmostEqual(payload["trendResult"]["estimatedMinutes"], 10.0, places=6)
        self.assertNotIn("forecast10", payload)
        self.assertNotIn("forecast20", payload)
        self.assertNotIn("forecast30", payload)

    def test_drift_result_remains_when_trend_time_is_unavailable(self):
        window = reference() + [WindowPoint(1.60, True)] * 10
        result = evaluate_window("PT-001", window, 1.60, LIMITS, EngineParams(), "t")
        payload = result.to_camel_dict()
        self.assertIn(payload["driftResult"]["upState"], ("HI", "HIHI"))
        self.assertIsNone(payload["trendResult"]["estimatedMinutes"])
        self.assertEqual(payload["trendResult"]["reason"], "SLOPE_BELOW_MIN")

    def test_three_minute_abrupt_shift_requires_ratio_threshold(self):
        window = reference() + [WindowPoint(1.50, True)] * 7 + [WindowPoint(1.62, True)] * 3
        result = evaluate_window("PT-001", window, 1.62, LIMITS, EngineParams(), "t")
        self.assertEqual(result.drift_state, "NORMAL")
        self.assertFalse(result.drift_alert)
        self.assertIsNone(result.integrated_minutes)
        self.assertFalse(result.forecast_alert)


if __name__ == "__main__":
    unittest.main()
