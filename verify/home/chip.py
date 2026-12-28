"""The chip with a door into its bit-engines: one of them can be put into any inner state between two clocks. A changed copy of the Verilog,
nothing in src/ is touched."""

import hashlib
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../../test")]

import design  # noqa: E402
from lib.board import Board, R  # noqa: E402,F401

TOP = "home_top"
STATE = dict(pc=6, x_reg=8, y_reg=8, rx_cnt=5, rsr=16, dly_cnt=5, tx_cnt=5, tsr=16, lane_val=4, rx_run=4, rx_last=1, rx_prev=1, rflx_hit=1, rflx_val=1, div_cnt=16)


def files():
    """The Verilog with the door, written once for each content"""
    key, texts = hashlib.sha256(open(__file__, "rb").read()), {}
    for f in design.CHIP:
        texts[f] = open(f).read()
        key.update(texts[f].encode())
    folder = os.path.join(tempfile.gettempdir(), "verify-home", key.hexdigest()[:20])
    out = [os.path.join(folder, os.path.basename(f)) for f in design.CHIP] + [os.path.join(folder, TOP + ".v")]
    if os.path.exists(out[-1]):
        return out
    os.makedirs(folder, exist_ok=True)
    ports = re.search(rf"module {design.TOP} \((.*?)\);", next(t for f, t in texts.items() if f.endswith("project.v")), re.S)[1]
    names = re.findall(r"(\w+)\s*(?:,|//.*|\s)*(?=\n|$)", ports)
    for f, path in zip(design.CHIP, out):
        t = texts[f]
        if f.endswith("braavos_bit_engine.v"):
            t = t.replace("module braavos_bit_engine (", "module braavos_bit_engine #(parameter F = 0) (", 1)
            i = t.rindex("endmodule")
            t = (t[:i] + "  always @(negedge clk) if (home_top.put && home_top.which == F) begin\n"
                 + "".join(f"    {n} <= home_top.s_{n};\n" for n in STATE) + "  end\n" + t[i:])
        if f.endswith("project.v"):
            assert t.count("braavos_bit_engine u_eng") == 1
            t = t.replace("braavos_bit_engine u_eng", "braavos_bit_engine #(.F(ge)) u_eng")
        with open(path, "w") as g:
            g.write(t)
    names = [n for n in names if re.search(rf"\b(?:input|output)\b[^,;]*\b{n}\b", ports)]
    more = ",\n    input wire put, input wire [1:0] which" + "".join(f", input wire [{b - 1}:0] s_{n}" for n, b in STATE.items())
    with open(out[-1], "w") as g:
        g.write(f"module {TOP} ({ports.rstrip()}{more});\n  {design.TOP} chip ({', '.join(f'.{n}({n})' for n in names)});\nendmodule\n")
    return out


class Chip(Board):
    def __init__(self, **inputs):
        super().__init__(files(), TOP, uio_in=0xFF, ena=1, put=0, which=0, **inputs)

    def put(self, engine, **state):
        """At the end of the next clock the engine is in this state; what is not named becomes 0"""
        for n in STATE:
            setattr(self.sim, "s_" + n, state.get(n, 0))
        self.sim.which, self.sim.put = engine, 1
        self.sim.clock()
        self.sim.put = 0
