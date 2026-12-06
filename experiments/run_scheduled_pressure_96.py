"""Drive the production scheduler with deterministic one-second simulated pressure."""
import csv
import math
import random
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system" / "backend"))
from app.config.topology import build_topology
from app.database.sqlite_repo import SqliteRepository
from app.engine.alarm_engine import is_open_alarm
from app.simulator.engine import ScadaRuntime

EVENT_START = 90
OUT = ROOT / "evidence" / "scheduled_96"
PROFILES = {"cyclic": 90, "step": 90, "gradual": 95}
SEED = "20261206-pressure-96"


def save(name, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def pressures(sensor, profile, direction):
    limits = sensor.limits
    base = limits.baseline
    endpoint = limits.high if direction == "up" else limits.low
    distance = endpoint - base
    # Fixed, repeatable 10-minute variation in the preparation period.
    history = [base + abs(distance) * .01 * math.sin(2 * math.pi * i / 10)
               for i in range(EVENT_START)]
    series = []
    for minute in range(PROFILES[profile] + 1):
        if profile == "cyclic":
            change = .20 * math.sin(2 * math.pi * minute / 30)
        elif profile == "step":
            change = .20 * (1 + min(minute // 15, 5))
        else:
            change = minute / 90
        series.append(endpoint if change == 1 else base + distance * change)
    return history + series


class ExperimentRepository(SqliteRepository):
    """Keep the production SQL paths while isolating each simulated experiment."""

    def __init__(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        super().__init__(Path(":memory:"))

    def _connect(self):
        return self.connection


def scheduled_rows(case, profile, *, pressure_series=None):
    sensor = case["sensor"]
    limits = sensor.limits
    series = pressures(sensor, profile, case["direction"]) if pressure_series is None else pressure_series
    direction = "HI" if case["direction"] == "up" else "LO"
    crossing = next((i for i, value in enumerate(series)
                     if value >= limits.high or value <= limits.low), None)
    repository = ExperimentRepository()
    try:
        runtime = ScadaRuntime(Path(":memory:"), sensor_tags={sensor.tag_id},
                              clock_ms=0, initialize_history=False, repository=repository)
        runtime._sample_tag = lambda config, prior, ms: (
            series[ms // 60000] if ms // 60000 < len(series) else limits.baseline, "GOOD"
        )
        def alarm_minute(value):
            return int(datetime.fromisoformat(value).timestamp()) // 60 if value else None

        rounds = []
        runtime.process_tick(0)
        # Include ten recovery minutes after the final designated pressure sample.
        for minute in range(1, len(series) + 11):
            runtime.advance_minutes(1)
            p = runtime.predictions[sensor.tag_id]
            assert runtime._sim_clock_ms == minute * 60000
            assert alarm_minute(p.evaluation_time) == minute
            last = minute - 1
            pressure = series[last] if last < len(series) else limits.baseline
            point = runtime.historian.minute_window_points(sensor.tag_id, minute * 60000, 1)[0]
            assert point.good and point.v == pressure
            drift = next((a for a in runtime.alarms if a.alarm_type.startswith("DRIFT_")
                          and is_open_alarm(a.state)), None)
            trend = next((a for a in runtime.alarms if a.alarm_type == "FORECAST"
                          and is_open_alarm(a.state)), None)
            fixed = [a for a in runtime.alarms if a.alarm_type in {"HIGH", "LOW", "HIGH_HIGH", "LOW_LOW"}
                     and is_open_alarm(a.state)]
            rounds.append(dict(case_id=case["case_id"], pt=sensor.tag_id, pcw=sensor.system_id,
                profile=profile, condition=profile, minute=last, inference=minute, pressure=pressure,
                historical_median=p.base_avg_60, trend_slope=p.integrated_slope,
                fitted_at_inference=p.integrated_fitted_at_t,
                observed_remaining=(crossing-minute if crossing is not None and minute<=crossing else None),
                drift_level=p.drift_level, drift_alarm_id=drift.alarm_id if drift else None,
                drift_alarm_start=alarm_minute(drift.activated_at) if drift else None,
                trend_alarm_id=trend.alarm_id if trend else None,
                trend_alarm_start=alarm_minute(trend.activated_at) if trend else None,
                fixed_alarm_ids="|".join(a.alarm_id for a in fixed),
                signed_up=p.n_up, signed_down=-p.n_down if p.n_down is not None else None,
                hi=limits.high, lo=limits.low, crossing=crossing, expected=direction,
                interval="pre" if last < EVENT_START else "followup" if last >= len(series) else
                    "event" if crossing is None or minute < crossing else "after",
                drift_proposed=p.drift_state[:2] if p.drift_alert else "",
                trend_proposed=p.integrated_minutes, proposed_direction=p.integrated_direction,
                reason=p.integrated_reason))
        logged = repository.connection.execute("SELECT COUNT(*) FROM prediction_results").fetchone()[0]
        assert logged == len(rounds)
        raw = runtime.iteration
        assert raw == len(rounds)*60+1
        alarm_rows = [dict(case_id=case["case_id"], alarm_id=a.alarm_id, alarm_type=a.alarm_type,
                          state=a.state, activated_at=a.activated_at, cleared_at=a.cleared_at)
                      for a in runtime.alarms]
        schedule = dict(case_id=case["case_id"], acquisition_ticks=raw, scheduled_rounds=len(rounds),
                        persisted_rounds=logged, followup_rounds=10)
        return rounds, alarm_rows, schedule
    finally:
        repository.connection.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sensors = [p for p in build_topology()[2] if p.measurement_type == "PRESSURE"]
    configurations, minutes, preparation, results = [], [], [], []
    followup, alarms, schedules = [], [], []
    for system in sorted({sensor.system_id for sensor in sensors}):
        pool = sorted((p for p in sensors if p.system_id == system), key=lambda p: p.tag_id)
        assert len(pool) == 20
        for sensor in random.Random(f"{SEED}:{system}").sample(pool, 2):
            for profile, duration in PROFILES.items():
                for direction in ("up", "down"):
                    case_id = f"{sensor.tag_id}-{profile}-{direction}"
                    case = dict(sensor=sensor, case_id=case_id, case_type=profile,
                                direction=direction, duration=duration)
                    rows, recorded_alarms, schedule = scheduled_rows(case, profile)
                    active = [row for row in rows if row["interval"] not in ("pre", "followup")]
                    followup.extend(row for row in rows if row["interval"] == "followup")
                    alarms.extend(recorded_alarms)
                    schedules.append(schedule)
                    crossing = active[0]["crossing"]
                    assert crossing == {"cyclic": None, "step": EVENT_START+60,
                                        "gradual": EVENT_START+90}[profile]
                    eligible = [r for r in active if crossing is None or r["inference"] < crossing]
                    expected = active[0]["expected"]
                    drift = [r for r in eligible if r["drift_proposed"] == expected]
                    forecast = [r for r in eligible if r["proposed_direction"] == expected
                                and r["trend_proposed"] is not None]
                    first = forecast[0] if forecast else None
                    lead = crossing - first["inference"] if first and crossing is not None else None
                    configurations.append(dict(case_id=case_id, pcw=system, tag=sensor.tag_id,
                        side=sensor.position, profile=profile, direction=direction, duration=duration,
                        baseline=sensor.limits.baseline, hi=sensor.limits.high, lo=sensor.limits.low,
                        slope=((sensor.limits.high if direction == "up" else sensor.limits.low)
                               - sensor.limits.baseline)/90 if profile=="gradual" else None,
                        first_threshold=2.0, second_threshold=2.5, seed=f"{SEED}:{system}"))
                    error = abs(first["trend_proposed"] - lead) if lead is not None else None
                    results.append(dict(case_id=case_id, profile=profile, direction=direction,
                        crossing=crossing-EVENT_START if crossing is not None else None,
                        drift_rounds=len(drift), drift_any_rounds=sum(bool(r["drift_proposed"]) for r in eligible),
                        trend_rounds=len(forecast), trend_any_rounds=sum(r["trend_proposed"] is not None for r in eligible),
                        first_lead=lead, first_error=error,
                        median_error=median(abs(r["trend_proposed"]-r["observed_remaining"])
                                            for r in forecast) if lead is not None else None))
                    preparation.extend(row for row in rows if row["minute"] < EVENT_START)
                    minutes.extend(active)
    assert len(configurations) == 96 and len({r["tag"] for r in configurations}) == 16
    save("configuration.csv", configurations)
    save("minutes.csv", minutes)
    save("outcomes.csv", results)
    save("preparation_inferences.csv", preparation)
    save("followup.csv", followup)
    save("alarm_history.csv", alarms)
    save("scheduler_audit.csv", schedules)


if __name__ == "__main__":
    main()
