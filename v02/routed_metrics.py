"""Print area and signoff timing metrics from an unmodified TT GDS_logs artifact."""
import json
import sys
from pathlib import Path

reports = Path(sys.argv[1])
paths = sorted(reports.rglob("metrics.json"))
final = [path for path in paths if "final" in path.parts]
if not final:
    print("Available metric reports:", [str(p) for p in paths][-12:])
    raise SystemExit("No final routed metrics found")
for path in final:
    print(path)
    data = json.loads(path.read_text())
    for key, value in sorted(data.items()):
        if any(metric in key for metric in ("instance__area", "die__area", "instance__utilization",
            "setup__ws", "hold__ws", "setup__tns", "hold__tns", "core__area", "clock__fmax", "power__")):
            print(key, value)
