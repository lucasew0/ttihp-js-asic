"""The chip with a simple stand-in for each half-clock output, as model/ has it: `half/` proves what the pin cell does. Inputs on
half clocks are in the model; `half=False` switches them off too. A chip without half-clock pins passes through unchanged."""

import os
import re
import tempfile

from lib.rtl import Rtl

ENGINE = ["braavos_bit_engine.v", "braavos_fifo.v"]
PIN = "braavos_halfedge.v"
PORTS = "module braavos_halfedge(input wire clk, rise, fall, low, high, output wire pin); "
SHOWS = {"second": PORTS + "reg shown; always @(posedge clk) shown <= fall ? high : low; assign pin = shown; endmodule\n",
         "first": PORTS + "assign pin = rise ? high : low; endmodule\n"}
SWITCHES = ("cfg_half", "cfg_late", "cfg_hin")


def load(src, files, top, cut=(), prefix="", shows="second"):
    """`shows`: what the pins stand for. `second`: the second half of this clock, a flop. `first`: the first half of the next
    clock, before the flop."""
    files = [os.path.join(src, f) for f in files]
    if not os.path.exists(os.path.join(src, PIN)):
        return Rtl(files, top, cut=cut, prefix=prefix)
    with tempfile.TemporaryDirectory() as d:
        wire = os.path.join(d, PIN)
        with open(wire, "w") as f:
            f.write(SHOWS[shows])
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
