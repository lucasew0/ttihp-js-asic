"""python -m half: half-clock edges do what they say, and with them off the engine is the one it was.

usage: python -m half [--src DIR] [--old DIR]    (old DIR: the Verilog before the change; without it only the pin cell)"""

import argparse
import os
import re
import subprocess
import sys
import tempfile

import z3

from lib.prove import Counterexample, Undecided, run_jobs, valid
from lib.rtl import Rtl

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "src")
CELLS = os.path.join(HERE, "..", "gates", "cells.v")


def pin(src, broken, cells=False):
    """`cells`: as the layout gets it, with the factory's own multiplexers and XOR"""
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "check")
        subprocess.run(["iverilog", "-g2012", "-o", exe] + ["-DBROKEN"] * broken + ["-DSCL_sg13cmos5l_stdcell", CELLS] * cells
                       + [os.path.join(src, "braavos_halfedge.v"), os.path.join(HERE, "pin.v")], check=True)
        out = subprocess.run(["vvp", "-n", exe], capture_output=True, text=True, check=True).stdout
    errors, late = map(int, re.search(r"errors (\d+), late changes (\d+)", out).groups())
    if errors and not broken:
        raise Counterexample(out)
    if not late or bool(errors) != broken:
        raise Undecided("this check would not see a wrong pin: " + out)
    return 0


def same_when_off(old, loose=False):
    """One clock of the new and the old engine from the same state, half-clock settings zero and kept zero.
    The pin cell counts as a wire here, which `pin` shows for lanes that are never late."""
    with tempfile.TemporaryDirectory() as d:
        wire = os.path.join(d, "wire.v")
        with open(wire, "w") as f:
            f.write("module braavos_halfedge(input clk, rise, fall, low, high, output pin); assign pin = fall ? high : low; endmodule\n")
        files = lambda s: [os.path.join(s, f) for f in ("braavos_bit_engine.v", "braavos_fifo.v")]
        new = Rtl(files(SRC) + [wire], "braavos_bit_engine", prefix="x")
        ref = Rtl(files(old), "braavos_bit_engine", prefix="x")
    extra = set(new.state) - set(ref.state)
    if extra != {"cfg_half", "cfg_late", "cfg_hin"}:
        raise Undecided(f"unexpected registers {extra}")
    i = new.inputs
    off = [] if loose else [new.state[n] == 0 for n in extra]
    quiet = z3.Or(i["csr_we"] == 0, i["csr_addr"] != 4, z3.Extract(13, 8, i["csr_wdata"]) == 0)
    for n, t in ref.next.items():
        valid(t == new.next[n], off)
    for n, t in ref.outputs.items():
        valid(t == new.outputs[n], off)
    for w, o in (("loop_out", "lane_out"), ("loop_oe", "lane_oe")):       # what the chip hears of itself
        valid(new.outputs[w] == ref.outputs[o])
    for n in extra:
        valid(new.next[n] == 0, off + [quiet])
    return 0


def loose(old):
    try:
        same_when_off(old, True)
    except Counterexample:
        return 0
    raise Undecided("equal with the settings on: the comparison sees nothing")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=SRC)
    p.add_argument("--old")
    a = p.parse_args()
    jobs = [("a pin follows its lane, late ones by half a clock", pin, (a.src, False)), ("control: a late change is seen", pin, (a.src, True)),
            ("the same, built from the factory's cells", pin, (a.src, False, True))]
    if a.old:
        jobs += [("switched off, the engine is the one it was", same_when_off, (a.old,)), ("control: switched on, it differs", loose, (a.old,))]
    sys.exit(0 if run_jobs(jobs) else 1)
