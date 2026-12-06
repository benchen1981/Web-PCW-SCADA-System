import unittest
from dataclasses import replace

from app.engine.alarm_engine import AlarmEngine, SensorRuntimeState
from app.engine.drift_forecast import EngineParams, WindowPoint, evaluate_window
from test_integrated_inference import LIMITS, linear_recent, reference


class PredictionAlarmLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.engine = AlarmEngine()
        self.alarms = []
        self.sensor = SensorRuntimeState("PT", "PT", "PCW01", "01", "PRESSURE", "SUPPLY", 1.5, "bar", LIMITS)

    def test_downward_alarm_keeps_first_time_and_returns_unacknowledged(self):
        window = reference() + [WindowPoint(1.49)] * 10
        hit = evaluate_window("PT", window, 1.49, LIMITS, EngineParams(), "100")
        self.engine.evaluate_prediction(self.alarms, self.sensor, hit, "100")
        self.engine.evaluate_prediction(self.alarms, self.sensor, hit, "101")
        self.assertEqual(len(self.alarms), 1)
        alarm = self.alarms[0]
        self.assertEqual((alarm.alarm_type, alarm.activated_at, alarm.limit), ("DRIFT_LOLO", "100", -3.0))
        self.engine.evaluate_prediction(self.alarms, self.sensor, replace(hit, n_down=0.0), "102")
        self.assertEqual((alarm.state, alarm.cleared_at), ("CLEARED_UNACK", "102"))
        self.engine.evaluate_prediction(self.alarms, self.sensor, hit, "103")
        self.assertNotEqual(alarm.alarm_id, self.alarms[-1].alarm_id)

    def test_trend_updates_value_without_creating_duplicate_alarm(self):
        hit = evaluate_window("PT", reference() + linear_recent(1.65, 0.005),
                              1.645, LIMITS, EngineParams(), "100")
        self.assertTrue(hit.forecast_alert)
        self.engine.evaluate_prediction(self.alarms, self.sensor, hit, "100")
        self.engine.evaluate_prediction(self.alarms, self.sensor,
            replace(hit, ttl_minutes=8.0, integrated_message="8 min"), "101")
        forecasts = [a for a in self.alarms if a.alarm_type == "FORECAST"]
        self.assertEqual(len(forecasts), 1)
        self.assertEqual((forecasts[0].activated_at, forecasts[0].message), ("100", "8 min"))
