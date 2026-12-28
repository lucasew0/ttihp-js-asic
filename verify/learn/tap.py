"""JTAG targets as black boxes: `step(tms)` is one clock of TCK, and TDO is all that comes back."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, d) for d in ("..", "../fuzz", "../cores")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R, run  # noqa: E402
from lib.sim import Sim  # noqa: E402
from test_cores import jtag_fw  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from protocols import jtag  # noqa: E402

TCK, TMS, TDI = 1, 2, 4
IDLE = 1 << 6                   # the host port's chip select, off
HALF = 80                       # clocks per half period of TCK: 375 kHz


class Chip:
    """The chip with the JTAG target program from test/test_jtag.py. `patch` changes its SRAM image."""

    def __init__(self, tdi=1, patch=None):
        self.tdi, self.patch, self.steps, self.resets = tdi * TDI, patch, 0, 0
        self.image = jtag_fw.tap_image(jtag_fw.IDCODE, 0x5AA5)
        if patch:
            patch(self.image)
        self.b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        self.cold_start()
        self.fresh = self.b.sim.snapshot()

    def reset(self):
        self.resets += 1
        self.b.sim.restore(self.fresh)

    def cold_start(self):
        b = self.b
        b.sim.rst_n, b.ui = 0, self.tdi
        b.clock(6)
        b.sim.rst_n = 1
        b.clock(6)
        b.setup_engine(0, assemble(jtag_fw.TAP_IN), div=1, shift=R.shift_cfg(rx_bits=2, autopull=False),
                       lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2)))
        b.setup_engine(1, assemble(jtag_fw.TAP_OUT), div=1, shift=R.shift_cfg(tx_bits=1, autopush=False),
                       lanecfg=R.lane_cfg({1: {"oe"}}), lanein0=R.lane_in(R.ui(0)))
        b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(1, 1))
        b.write(R.SRAM_BASE, self.image)
        b.write(R.glob(R.G_CTRL), 0x103)
        b.clock(400)

    def step(self, tms):
        """TDO as a probe reads it: at the rising edge of TCK."""
        self.steps += 1
        s = self.b.sim
        s.ui_in = low = IDLE | self.tdi | TMS * tms
        s.clocks(HALF)
        out = s.uo_out & 1
        s.ui_in = low | TCK
        s.clocks(HALF)
        return out


class Standard:
    """IEEE 1149.1 as written down in test/protocols/jtag.py."""

    def __init__(self, tdi=1):
        self.tdi, self.steps, self.resets = tdi, 0, 0

    def reset(self):
        self.resets += 1
        self.tap = jtag.Tap(jtag_fw.IDCODE, user=0x5AA5)

    def step(self, tms):
        self.steps += 1
        return self.tap.step(tms, self.tdi)


class OpenCores:
    """The OpenCores TAP alone, with no part of this project. An undriven TDO reads 1."""

    WRAP = """module tap_bench (input wire clk, input wire tck, input wire tms, input wire tdi, input wire trst, output wire tdo);
  wire o, on; assign tdo = o | ~on;
  tap_top core (.tms_pad_i(tms), .tck_pad_i(tck), .trst_pad_i(trst), .tdi_pad_i(tdi), .tdo_pad_o(o), .tdo_padoe_o(on),
      .shift_dr_o(), .pause_dr_o(), .update_dr_o(), .capture_dr_o(), .extest_select_o(), .sample_preload_select_o(),
      .mbist_select_o(), .debug_select_o(), .tdo_o(), .debug_tdi_i(1'b0), .bs_chain_tdi_i(1'b0), .mbist_tdi_i(1'b0));
endmodule
"""

    def __init__(self, tdi=1):
        import tempfile
        d = os.path.join(tempfile.gettempdir(), "verify-bench")
        os.makedirs(d, exist_ok=True)
        for name, text in (("tap_bench.v", self.WRAP), ("timescale.v", "`timescale 1ns/1ps\n")):
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        self.s = Sim([os.path.join(d, "tap_bench.v"), os.path.join(HERE, "../cores/ip/jtag/tap/rtl/verilog/tap_top.v")], "tap_bench")
        self.s.tdi, self.steps, self.resets = tdi, 0, 0

    def edge(self, level):
        self.s.tck = level
        self.s.clock()
        self.s.clock()

    def reset(self):
        self.resets += 1
        self.s.tms = 1
        self.edge(0)
        self.s.trst = 1
        self.edge(1)
        self.edge(0)                    # TDO's own flops follow TCK, not the reset
        self.s.trst = 0
        self.edge(0)

    def step(self, tms):
        self.steps += 1
        self.s.tms = tms
        self.edge(0)
        out = self.s.tdo
        self.edge(1)
        return out
