"""The chip with a plain wire for each half-clock output, as model/ has it: `half/` proves what the pin cell does. Inputs on
half clocks are in the model; `half=False` switches them off too. A chip without half-clock pins passes through unchanged."""

import os
import re
import tempfile

from lib.rtl import Rtl

ENGINE = ["braavos_bit_engine.v", "braavos_fifo.v"]
PIN = "braavos_halfedge.v"
WIRE = ("module braavos_halfedge(input wire clk, rst, next, level, late, inv, output wire pin); "
        "assign pin = level ^ inv; endmodule\n")
SWITCHES = ("cfg_half", "cfg_late", "cfg_hin")


def _load(src, files, top, cut, prefix):
    files = [os.path.join(src, f) for f in files]
    if not os.path.exists(os.path.join(src, PIN)):
        return Rtl(files, top, cut=cut, prefix=prefix)
    with tempfile.TemporaryDirectory() as d:
        wire = os.path.join(d, PIN)
        with open(wire, "w") as f:
            # the pin crossbar's cells live in the same file and stay as they are
            f.write(WIRE + "".join(re.findall(r"^module braavos_pick\b.*?^endmodule\n", open(os.path.join(src, PIN)).read(), re.S | re.M)))
        return Rtl(files + [wire], top, cut=cut, prefix=prefix)


def engine(src, cut=(), prefix="", half=False):
    r = _load(src, ENGINE, "braavos_bit_engine", cut, prefix)
    return r if half else r.fix({n: 0 for n in SWITCHES if n in r.state})


def parts(i, e):
    """What always holds between the parts of an engine's lanes (prove/top.py: low). `i`: name -> term, `e`: the engine's prefix"""
    if e + "lane_od" not in i:
        return []
    od, pp, out, oe = (i[e + n] for n in ("lane_od", "lane_pp", "lane_out", "lane_oe"))
    return [od & pp == 0, od & out == 0, oe & ~od == pp]


def chip(src, files, top, cut, prefix=""):
    """The top level around engines that are cut out: with the switches off, the pins as the chip hears them
    are the pins (`half/` proves this for the engine)."""
    r = _load(src, files, top, cut, prefix)
    twice = {n: r.inputs[n.replace(".loop_", ".lane_")] for n in r.inputs if ".loop_" in n}
    twice.update({n: r.inputs[n[:-3] + "oe"] & ~r.inputs[n[:-3] + "out"] for n in r.inputs if n.endswith(".lane_low")})     # prove/top.py: low
    for e in {n[:-len("half_out")] for n in r.inputs if n.endswith(".half_out")}:       # the lanes in parts: anything at all where a part doesn't count
        i = lambda n: r.inputs[e + n]
        either = lambda od, a, b: (od & a) | (~od & b)
        twice.update({e + "half_out": either(i("lane_od"), i("half_out"), i("lane_out")), e + "half_oe": either(i("lane_od"), i("lane_oe"), i("half_oe")),
                      e + "half_uo": either(i("lane_od"), ~i("lane_oe"), either(i("lane_pp"), i("lane_out"), i("half_uo")))})
    twice.update({n: r.inputs[n.replace("run_store", "running")] for n in r.inputs if n.endswith(".run_store")})
    return r.fix(twice)
