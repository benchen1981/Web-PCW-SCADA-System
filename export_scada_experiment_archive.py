"""Convert verified inference records to the local SCADA data contract."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

root = Path(__file__).parent
source = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "evidence/scheduled_96/minutes.csv"
new_design = source.parent.name in {"pressure_96", "scheduled_96", "formal96"}
paired = source.parent.name == "paired64"
groups = defaultdict(list)
with source.open() as stream:
    for row in csv.DictReader(stream):
        if not paired or row["interval"] not in ("pre", "followup"):
            groups[row["case_id"], row["profile"]].append(row)
assert len(groups) == (64 if paired else 96 if new_design else 128)
experiments = []
for (case, profile), rows in groups.items():
    m = rows[0]
    experiments.append(dict(id=case, profile=profile, tag=m["pt"], kind=m["condition"],
                            expected=m["expected"], duration=int(rows[-1]["minute"])-(90 if paired or new_design else 120),
                            hi=float(m["hi"]), lo=float(m["lo"]),
                            crossing=int(m["crossing"])-90 if m["crossing"] else None,
                            rows=[dict(minute=int(r["minute"])-90, decisionMinute=int(r["inference"])-90, pressure=float(r["pressure"]),
                                       drift=r["drift_proposed"], direction=r["proposed_direction"],
                                       forecast=float(r["trend_proposed"]) if r["trend_proposed"] else None,
                                       reason=r["reason"]) for r in rows]))
assert len({c["tag"] for c in experiments}) == (16 if paired or new_design else 8)
Path(sys.argv[1]).write_text(json.dumps(dict(sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                                          experiments=experiments), separators=(",", ":")))
