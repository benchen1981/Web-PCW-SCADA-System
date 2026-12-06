"""Rerun the 96 simulated drift trials and 64 matched forecasting trials."""
import csv
from pathlib import Path
import run_scheduled_pressure_96 as core

ROOT = core.ROOT / "evidence/forecast60_validation"
BRANCH, CROSSING, END = 54, 60, 84


def paired_series(sensor, direction, behavior):
    baseline = sensor.limits.baseline
    limit = sensor.limits.high if direction == "up" else sensor.limits.low
    values = core.pressures(sensor, "gradual", direction)[:core.EVENT_START]
    for minute in range(END + 1):
        if minute <= BRANCH:
            fraction = minute / CROSSING
        elif behavior == "return":
            fraction = .90 * (END-minute) / (END-BRANCH)
        else:
            fraction = min(minute, CROSSING+5) / CROSSING
        values.append(limit if fraction == 1 else baseline + (limit-baseline)*fraction)
    return values


def main():
    core.OUT = ROOT / "formal96"
    core.main()
    with (core.OUT / "configuration.csv").open(newline="") as source:
        selected = sorted({row["tag"] for row in csv.DictReader(source)})
    topology = {sensor.tag_id: sensor for sensor in core.build_topology()[2]}
    core.OUT = ROOT / "paired64"
    core.OUT.mkdir(parents=True, exist_ok=True)
    settings, records, alarms, schedule = [], [], [], []
    compare = ("pressure", "signed_up", "signed_down", "drift_level",
               "trend_proposed", "proposed_direction", "reason")
    for tag in selected:
        sensor = topology[tag]
        for direction in ("up", "down"):
            match = {}
            for behavior in ("return", "continue"):
                case_id = f"{tag}-{direction}-{behavior}"
                result, history, audit = core.scheduled_rows(
                    dict(sensor=sensor, case_id=case_id, direction=direction), behavior,
                    pressure_series=paired_series(sensor, direction, behavior))
                actual_crossing = result[0]["crossing"]
                assert actual_crossing == (core.EVENT_START+CROSSING if behavior=="continue" else None)
                settings.append(dict(case_id=case_id, tag=tag, pcw=sensor.system_id,
                    direction=direction, behavior=behavior, baseline=sensor.limits.baseline,
                    hi=sensor.limits.high, lo=sensor.limits.low, branch_minute=BRANCH,
                    crossing_minute=CROSSING if actual_crossing is not None else None,
                    observation_end=END, forecast_horizon=60))
                match[behavior] = [tuple(row[k] for k in compare) for row in result
                                   if row["inference"] <= core.EVENT_START+BRANCH]
                records.extend(result)
                alarms.extend(history)
                schedule.append(audit)
            assert match["return"] == match["continue"]
    assert len(settings)==64
    for name, rows in (("configuration",settings),("minutes",records),
                       ("alarm_history",alarms),("scheduler_audit",schedule)):
        core.save(name+".csv",rows)


if __name__ == "__main__":
    main()
