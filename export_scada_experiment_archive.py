"""Convert verified inference records to the local SCADA data contract."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

root = Path(__file__).parent
source = root / "evidence/balanced_32_replay/minutes.csv"
groups = defaultdict(list)
with source.open() as stream:
    for row in csv.DictReader(stream):
        groups[row["case_id"], row["profile"]].append(row)
assert len(groups) == 128
experiments = []
for (case, profile), rows in groups.items():
    m = rows[0]
    experiments.append(dict(id=case, profile=profile, tag=m["pt"], kind=m["condition"],
                            expected=m["expected"], duration=int(rows[-1]["minute"])-120,
                            hi=float(m["hi"]), lo=float(m["lo"]),
                            crossing=int(m["crossing"])-90 if m["crossing"] else None,
                            rows=[dict(minute=int(r["minute"])-90, pressure=float(r["pressure"]),
                                       drift=r["drift_proposed"], direction=r["proposed_direction"],
                                       forecast=float(r["trend_proposed"]) if r["trend_proposed"] else None,
                                       reason=r["reason"]) for r in rows]))
assert len({c["tag"] for c in experiments}) == 32
Path(sys.argv[1]).write_text(json.dumps(dict(sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                                          experiments=experiments), separators=(",", ":")))
