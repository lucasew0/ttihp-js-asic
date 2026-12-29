"""Run every demo, one after the other, and say PASS or FAIL at the end.    python demos/all.py"""

import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
found = sorted(glob.glob(os.path.join(HERE, "[0-9]-*", "run.py")))
bad = [os.path.basename(os.path.dirname(f)) for f in found if subprocess.run([sys.executable, f]).returncode]
print(f"{'FAIL: ' + ', '.join(bad) if bad else 'PASS'} ({len(found) - len(bad)} of {len(found)} demos)")
sys.exit(bool(bad))
