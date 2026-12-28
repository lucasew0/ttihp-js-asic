"""The chip with a plain wire for each half-clock output, as model/ has it: `half/` proves what the pin cell does. Inputs on
half clocks are in the model; `half=False` switches them off too. A chip without half-clock pins passes through unchanged."""

import os
import tempfile

from lib.rtl import Rtl

ENGINE = ["braavos_bit_engine.v", "braavos_fifo.v"]
PIN = "braavos_halfedge.v"
WIRE = ("module braavos_halfedge(input wire clk, rst, next, level, late, output wire pin); "
        "assign pin = level; endmodule\n")
SWITCHES = ("cfg_half", "cfg_late", "cfg_hin")


def _load(src, files, top, cut, prefix):
    files = [os.path.join(src, f) for f in files]
    if not os.path.exists(os.path.join(src, PIN)):
        return Rtl(files, top, cut=cut, prefix=prefix)
    with tempfile.TemporaryDirectory() as d:
        wire = os.path.join(d, PIN)
        with open(wire, "w") as f:
            f.write(WIRE)
        return Rtl(files + [wire], top, cut=cut, prefix=prefix)


def engine(src, cut=(), prefix="", half=False):
    r = _load(src, ENGINE, "braavos_bit_engine", cut, prefix)
    return r if half else r.fix({n: 0 for n in SWITCHES if n in r.state})


def chip(src, files, top, cut, prefix=""):
    """The top level around engines that are cut out: with the switches off, the pins as the chip hears them
    are the pins (`half/` proves this for the engine)."""
    r = _load(src, files, top, cut, prefix)
    return r.fix({n: r.inputs[n.replace(".loop_", ".lane_")] for n in r.inputs if ".loop_" in n})
