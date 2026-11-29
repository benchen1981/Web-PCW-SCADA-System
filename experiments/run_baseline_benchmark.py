"""128 deterministic pressure experiments across four background conditions."""
import csv
import math
import random
import sys
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system" / "backend"))

from app.config.topology import build_topology
from app.engine.drift_forecast import EngineParams, WindowPoint, evaluate_window

EVENT_START = 90
OUT = ROOT / "evidence" / "balanced_32_replay"
PROFILES = ("stationary", "cyclic", "step_load", "slow_load")
METHODS = {
    "drift": ("proposed", "median_shift", "fixed_limit"),
    "trend": ("proposed", "ols"),
}


def pressure_inputs(case, profile):
    sensor = case["sensor"]
    limits = sensor.limits
    span = limits.high - limits.low
    sign = 1 if case["direction"] == "up" else -1
    duration = case["duration"]
    phase = (int(sensor.system_id[-2:]) - 1) * math.pi / 4
    values = []
    for i in range(EVENT_START + duration + 31):
        baseline = {
            "stationary": 0.0,
            "cyclic": .05 * math.sin(2 * math.pi * i / 39 + phase),
            "step_load": .04 * (((i + int(phase * 4)) // 16) % 3 - 1),
            "slow_load": .05 * max(-1.0, min(1.0, (i - 75) / 60)),
        }[profile]
        age = i - EVENT_START
        if case["case_type"] == "gradual":
            change = .60 * min(1, max(0, age + 1) / duration)
        else:
            change = case["magnitude_pct"] if 0 <= age < duration else 0
        values.append(limits.baseline + span * (baseline + sign * change))

    return values


def replay(case, profile, params=None):
    params = params if params is not None else EngineParams()
    sensor = case["sensor"]
    limits = sensor.limits
    span = limits.high - limits.low
    duration = case["duration"]
    sign = 1 if case["direction"] == "up" else -1
    values = pressure_inputs(case, profile)
    crossing = next((i for i, v in enumerate(values) if v >= limits.high or v <= limits.low), None)
    assert (crossing is not None) == (case["case_type"] == "gradual")
    expected = "HI" if sign == 1 else "LO"
    for t in range(70, len(values) + 1):
        i = t - 1
        window = values[t-70:t]
        last = window[-10:]
        result = evaluate_window(sensor.tag_id, [WindowPoint(v, True) for v in window],
                                 last[-1], limits, params, str(t))
        slope = sum((j - 4.5) * v for j, v in enumerate(last)) / 82.5
        fitted = mean(last) + 5.5 * slope
        direction = "HI" if slope > 0 else "LO"
        target = limits.high if slope > 0 else limits.low
        ttl = (target - fitted) / slope if slope else None
        shift = median(last) - median(window[:60])
        static = "HI" if last[-1] >= limits.high else "LO" if last[-1] <= limits.low else ""
        drift = {"proposed": result.drift_state[:2] if result.drift_state != "NORMAL" else "",
                 "median_shift": ("HI" if shift > 0 else "LO") if abs(shift) >= .08 * span else "",
                 "fixed_limit": static}
        trend = {"proposed": result.integrated_minutes,
                 "ols": ttl if ttl is not None and 5 <= ttl <= 30 else None}
        end = crossing if crossing is not None else EVENT_START + duration
        yield dict(case_id=case["case_id"], pt=sensor.tag_id, pcw=sensor.system_id,
                   profile=profile, condition=case["case_type"], minute=i, inference=t,
                   pressure=last[-1], hi=limits.high, lo=limits.low, crossing=crossing,
                   expected=expected, interval="pre" if i < EVENT_START else "event" if i < end else "after",
                   drift_proposed=drift["proposed"], drift_median=drift["median_shift"],
                   drift_static=drift["fixed_limit"], trend_proposed=trend["proposed"],
                   proposed_direction=result.integrated_direction, trend_ols=trend["ols"],
                   ols_direction=direction, reason=result.integrated_reason)


def score(rows, model, method):
    if model == "drift":
        col = dict(proposed="drift_proposed", median_shift="drift_median", fixed_limit="drift_static")[method]
        alerts = [(r, r[col], None) for r in rows if r[col]]
        eligible = rows[0]["interval"] == "event"
    else:
        col = {"proposed": "trend_proposed", "ols": "trend_ols"}.get(method)
        direction = "proposed_direction" if method == "proposed" else "ols_direction"
        alerts = [(r, r[direction], r[col]) for r in rows if col and r[col] is not None]
        eligible = rows[0]["interval"] == "event" and rows[0]["crossing"] is not None
    first = next((a for a in alerts if a[1] == a[0]["expected"]), None) if eligible else None
    lead = first[0]["crossing"] + 1 - first[0]["inference"] if first and model == "trend" else None
    return dict(tp=int(first is not None), fn=int(eligible and not first),
                fp=int(any(not eligible or d != r["expected"] for r, d, _ in alerts)),
                negative=int(not eligible), negative_alert=int(not eligible and bool(alerts)),
                lead=lead, error=first[2] - lead if lead is not None else None)


def save_csv(name, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pts = [s for s in build_topology()[2] if s.measurement_type == "PRESSURE"]
    cases = []
    for system in sorted({p.system_id for p in pts}):
        pool = sorted((p for p in pts if p.system_id == system), key=lambda p: p.tag_id)
        rng = random.Random(f"20261126:{system}")
        for i, sensor in enumerate(rng.sample(pool, 4)):
            kind = "gradual" if i < 2 else "sudden"
            cases.append(dict(sensor=sensor, case_id=f"{system}-{i+1:02}",
                              case_type=kind, direction="up" if i % 2 == 0 else "down",
                              duration=rng.randint(15, 45) if i < 2 else rng.randint(3, 5),
                              magnitude_pct=rng.choice((.22, .26, .30, .34))))
    assert len({c["sensor"].tag_id for c in cases}) == 32
    minutes, outcomes = [], []
    for case in cases:
        for profile in PROFILES:
            rows = list(replay(case, profile))
            minutes.extend(rows)
            for interval in ("pre", "event"):
                subset = [r for r in rows if r["interval"] == interval]
                for model, methods in METHODS.items():
                    for method in methods:
                        outcomes.append({k: subset[0][k] for k in
                                         ("case_id", "pt", "pcw", "profile", "condition", "interval")}
                                        | dict(model=model, method=method,
                                               profile_condition=f"{profile}/{case['case_type']}")
                                        | score(subset, model, method))
    save_csv("minutes.csv", minutes)
    save_csv("outcomes.csv", outcomes)
    groups = []
    for dimension, labels in (("profile", PROFILES), ("condition", ("gradual", "sudden")),
                              ("profile_condition", tuple(f"{p}/{c}" for p in PROFILES for c in ("gradual", "sudden"))),
                              ("pcw", tuple(f"PCW{i:02}" for i in range(1, 9))), ("all", ("all",))):
        for label in labels:
            for model, methods in METHODS.items():
                for method in methods:
                    subset = [r for r in outcomes if r["model"] == model and r["method"] == method
                              and (dimension == "all" or r[dimension] == label)]
                    totals = {k: sum(r[k] for r in subset) for k in ("tp", "fp", "fn", "negative", "negative_alert")}
                    tp, fp, fn = (totals[k] for k in ("tp", "fp", "fn"))
                    errors = [abs(r["error"]) for r in subset if r["error"] is not None]
                    groups.append(dict(dimension=dimension, group=label, model=model, method=method,
                                       **totals, precision=tp/(tp+fp) if tp+fp else None,
                                       recall=tp/(tp+fn) if tp+fn else None,
                                       f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
                                       mae=mean(errors) if errors else None))
    save_csv("groups.csv", groups)


if __name__ == "__main__":
    main()
