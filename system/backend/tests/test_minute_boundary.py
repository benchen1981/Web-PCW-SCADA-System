"""A boundary sample must not become part of the previous Historian minute."""
import tempfile
import unittest
from pathlib import Path

from app.simulator.engine import ScadaRuntime


class TestMinuteBoundary(unittest.TestCase):
    def test_rollover_separates_samples_and_preserves_next_minute(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = ScadaRuntime(Path(folder) / "boundary.db")
            runtime._current_minute = 2
            runtime._sample_tag = lambda cfg, previous, stamp: (float(stamp // 60000), "GOOD")
            recorded = []
            runtime.repo.insert_historian_batch = recorded.extend
            rounds = []
            runtime.evaluate_predictions = lambda ts, **kwargs: rounds.append((ts, kwargs))

            runtime.process_tick(178000)
            runtime.process_tick(179000)
            runtime.process_tick(180000)
            runtime.process_tick(240000)

            first_tag = runtime.sensor_defs[0].tag_id
            actual = [(row[1], row[3], row[4]) for row in recorded if row[0] == first_tag]
            self.assertEqual(actual, [(120000, 2.0, "GOOD"), (180000, 3.0, "GOOD")])
            self.assertEqual([row[1] for row in recorded if row[0] == f"{first_tag}_Raw1s"],
                             [178000, 179000, 180000, 240000])
            self.assertEqual(rounds, [(runtime._iso(ts), {"record_log": True}) for ts in (180000, 240000)])
