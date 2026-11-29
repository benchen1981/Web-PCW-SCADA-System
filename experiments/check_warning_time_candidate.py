"""Compare one candidate setting using pressure transmitters outside the formal sample."""
import csv
import random
from dataclasses import replace
from pathlib import Path
from statistics import mean, median

from run_baseline_benchmark import EngineParams, PROFILES, build_topology, replay, score

root = Path(__file__).resolve().parents[1]
with (root / "evidence/balanced_32_replay/minutes.csv").open() as stream:
    used = {r["pt"] for r in csv.DictReader(stream)}
transmitters = [p for p in build_topology()[2] if p.measurement_type == "PRESSURE" and p.tag_id not in used]
cases = []
for loop in sorted({p.system_id for p in transmitters}):
    rng = random.Random(f"independent-timing-review:{loop}")
    candidates = sorted((p for p in transmitters if p.system_id == loop), key=lambda p: p.tag_id)
    for i, sensor in enumerate(rng.sample(candidates, 4)):
        cases.append(dict(sensor=sensor, case_id=f"{loop}-CHECK-{i+1}",
                          case_type="gradual" if i < 2 else "sudden",
                          direction="up" if i % 2 == 0 else "down",
                          duration=rng.randint(15,45) if i < 2 else rng.randint(3,5),
                          magnitude_pct=rng.choice((.22,.26,.30,.34))))
assert len({r["sensor"].tag_id for r in cases}) == 32
results = []
summary = []
for minimum in (5.0, 4.0):
    params = replace(EngineParams(), minimum_ttl_minutes=minimum)
    rows = []
    for case in cases:
        for profile in PROFILES:
            minutes = list(replay(case, profile, params))
            for interval in ("pre", "event"):
                block = [r for r in minutes if r["interval"] == interval]
                rows.append(dict(minutes=minimum, case=case["case_id"], sensor=case["sensor"].tag_id,
                                 profile=profile, kind=case["case_type"], interval=interval,
                                 **score(block, "trend", "proposed")))
    results.extend(rows)
    hits = [r for r in rows if r["tp"]]
    summary.append(dict(minimum=minimum, hits=len(hits), misses=sum(r["fn"] for r in rows),
                        abrupt_outputs=sum(r["negative_alert"] for r in rows if r["kind"]=="sudden" and r["interval"]=="event"),
                        pre_outputs=sum(r["negative_alert"] for r in rows if r["interval"]=="pre"),
                        under_five=sum(r["lead"]<5 for r in hits),
                        lead_median=median(r["lead"] for r in hits),
                        mae=mean(abs(r["error"]) for r in hits)))
for filename, data in (("candidate-cases.csv", results), ("candidate-summary.csv", summary)):
    with (root/"evidence"/filename).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)
for row in summary:
    print(row)
