"""python verify/steal/partners.py [--every N ...]: the difficult USB computers of partner/ against a chip that loses bus clocks.

A copy of the Verilog refuses the byte-engine's request once after every N clocks, as if a host had taken that clock. A real host
needs 64 clocks or more for a word. Unlike slack.py this covers the mouse reports, which only partner/ asks for."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
from lib.needs import CORES, IP, needs  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
GRANT = "  wire        be_gnt = be_req & ~h_req;"
THIEF = """  reg  [9:0]  since;
  wire        taken = be_req & ~h_req & (since >= 10'd{n});
  always @(posedge clk) since <= !rst_n || taken ? 10'd0 : since + 10'd1;
  wire        be_gnt = be_req & ~h_req & ~taken;"""


def holds(every):
    with tempfile.TemporaryDirectory() as d:
        for part in ("src", "sw", "test"):
            shutil.copytree(os.path.join(ROOT, part), os.path.join(d, part), ignore=shutil.ignore_patterns("sim_build", "*.fst"))
        path = os.path.join(d, "src", "project.v")
        text = open(path).read()
        assert text.count(GRANT) == 1
        open(path, "w").write(text.replace(GRANT, THIEF.format(n=every)))
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "partner/test_usb_partner.py"],
                           cwd=os.path.join(ROOT, "verify"), env=dict(os.environ, VERIFY_SRC=os.path.join(d, "src")), capture_output=True, text=True)
        return r.stdout.strip().splitlines()[-1]


if __name__ == "__main__":
    needs(f"{IP}/swd", CORES)                                   # without them every test of partner/ is skipped, and that looks like success
    a = argparse.ArgumentParser()
    a.add_argument("--every", type=int, nargs="*", default=[64, 16, 8, 5, 3])
    for n in a.parse_args().every:
        print(f"a clock taken after every {n}: {holds(n)}", flush=True)
