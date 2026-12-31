"""python -m prove [--src DIR] [--v01] [--only TEXT]: run all proofs. Exit status 1 if any fails."""

import argparse
import os
import sys

from lib.prove import run_jobs
from prove import engine, parts, roundtrip, top

p = argparse.ArgumentParser()
p.add_argument("--src", default=os.path.join(os.path.dirname(__file__), "..", "..", "src"))
p.add_argument("--v01", action="store_true", help="the chip before the stuffing and clock recovery fixes (a477263)")
p.add_argument("--only", default="")
p.add_argument("--jobs", type=int, help="proofs at the same time")
a = p.parse_args()
src, fixes = os.path.abspath(a.src), not a.v01
engine.load(src)
jobs = roundtrip.jobs(src, fixes) + top.jobs(src) + parts.jobs(src) + engine.jobs(src, fixes)
jobs = [j for j in jobs if a.only in j[0]]
if not jobs:
    sys.exit(f"no proof has {a.only!r} in its name")
sys.exit(0 if run_jobs(jobs, a.jobs) else 1)
