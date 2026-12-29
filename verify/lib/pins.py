"""The chip with a plain wire for each half-clock output, as model/ has it: `half/` proves what the pin cell does. Inputs on
half clocks are in the model; `half=False` switches them off too. A chip without half-clock pins passes through unchanged."""

import os
import re
import tempfile

from lib.rtl import Rtl

ENGINE = ["braavos_bit_engine.v", "braavos_fifo.v"]
PIN = "braavos_halfedge.v"
WIRE = "module braavos_halfedge(input wire clk, level, low, high, second, output wire pin); wire first = level ? high : low; assign pin = %s; endmodule\n"
SWITCHES = ("cfg_half", "cfg_late", "cfg_hin")


def load(src, files, top, cut=(), prefix="", shows="second"):
    """`shows`: which half of the clock the pins stand for"""
    files = [os.path.join(src, f) for f in files]
    if not os.path.exists(os.path.join(src, PIN)):
        return Rtl(files, top, cut=cut, prefix=prefix)
    with tempfile.TemporaryDirectory() as d:
        wire = os.path.join(d, PIN)
        with open(wire, "w") as f:
            f.write(WIRE % shows)
        return Rtl(files + [wire], top, cut=cut, prefix=prefix)


def engine(src, cut=(), prefix="", half=False):
    r = load(src, ENGINE, "braavos_bit_engine", cut, prefix)
    return r if half else r.fix({n: 0 for n in SWITCHES if n in r.state})


def parts(i, e):
    """What always holds between the parts of an engine's lanes (prove/top.py: low). `i`: name -> term, `e`: the engine's prefix"""
    od, pp, inv, level, out, oe = (i[e + "lane_" + n] for n in ("od", "pp", "inv", "level", "out", "oe"))
    return [od & pp == 0, out == ~od & (level ^ inv), oe == (od & ~level | pp)]


def chip(src, files, top, cut, prefix=""):
    """The top level around engines that are cut out, with the pins as they are after the falling edge."""
    r = load(src, files, top, cut, prefix)
    return r.fix({n: r.inputs[n.replace("run_store", "running")] for n in r.inputs if n.endswith(".run_store")})
