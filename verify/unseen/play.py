"""Plays the solver's runs on the Verilog engine and the golden model, clock by clock, and compares all that can be seen.

A run is {"settings": [[register, value]], "program": [32 words], "wires": level of the inputs before it starts,
"clocks": [[wires, start, stop, register or None, value, read or None, sums]]}; bit 0 of sums is the checksum's next bit to send,
bit 1 the next one expected. After its clocks it goes on for AFTER more, with wires that move and every register read."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "sw")]

from braavos import regs as R  # noqa: E402
from lib.sim import Sim  # noqa: E402
from model.engine import Engine, Fifos  # noqa: E402
from model.parts import Fifo  # noqa: E402
from unseen.situations import PORTS  # noqa: E402

AFTER = 64                                              # clocks that a run goes on, so that what went wrong inside gets out
PUSH = 6 << 13 | 1 << 4                                 # the first instructions after it, whatever the program says: show the register
OFTEN = (R.E_STATUS, R.E_FLAGS, R.E_PC, R.E_YCNT, R.E_LANES, R.E_CODE)
REGISTERS = {R.E_START: ["cfg_start"], R.E_WRAP: ["cfg_wrap_top", "cfg_wrap_bot"], R.E_DIV_INT: ["cfg_div_int"], R.E_DIV_FRAC: ["cfg_div_frac"],
             R.E_SHIFT: ["cfg_shift"], R.E_CODE: ["cfg_code"], R.E_LANECFG: ["cfg_lane"], R.E_LANEIN0: ["cfg_in0", "cfg_in1"],
             R.E_LANEIN1: ["cfg_in2", "cfg_in3"], R.E_SSCFG: ["cfg_ss"]}

RESET = {"cfg_wrap_top": 63, "cfg_div_int": 1}


def as_run(clock, values, seed=0):
    """From the solver's constants (NAME@CLOCK) to a run. Program words that it never reads are filled at random: they matter
    only afterwards, when the run goes on."""
    v = lambda n, k=0: values.get(f"{n}@{k}", 0)  # noqa: E731
    c = lambda n: values.get(n + "@0", RESET.get(n, 0))  # noqa: E731     (what the solver left open stays as after a reset)
    word = lambda names, get: sum(get(n) << 8 * k for k, n in enumerate(names))  # noqa: E731
    settings = [[reg, word(names, c)] for reg, names in REGISTERS.items() if word(names, c) != word(names, lambda n: RESET.get(n, 0))]
    for s in range(4):
        match, mask = c(f"rf_match_{s}_"), c(f"rf_mask_{s}_")
        settings += [[reg, x] for reg, x in ((R.E_REFLEX + 2 * s, mask << 8 | match), (R.E_REFLEX + 2 * s + 1, c(f"rf_ctl_{s}_"))) if x]
    invert = sum((c("cfg_lane") >> 4 * i + 2 & 1) << i for i in range(4))
    draw = random.Random(seed)
    program = [draw.getrandbits(16) for _ in range(32)]
    for k in range(clock + 1):
        if f"instr@{k}" in values:
            program[v("pc", k) & 31] = v("instr", k)
    clocks = [[v("lane_in", k), v("g_start", k), v("g_stop", k), v("csr_addr", k) if v("csr_we", k) else None, v("csr_wdata", k),
               v("csr_addr", k) if v("csr_re", k) else None, v("tx_sum", k) | v("rx_sum", k) << 1] for k in range(clock + 1)]
    return dict(settings=settings, program=program, wires=c("lane_d") ^ invert, clocks=clocks)


class Player:
    def __init__(self, files, look=False, **wires):
        self.files, self.look, self.wires = files, look, wires

    def play(self, run, after=AFTER):
        """Raises AssertionError where the two part; returns the situations seen (with `look`, on a watched copy)."""
        s, m, tx, rx, rows = Sim(self.files, "braavos_bit_engine"), Engine(True), Fifo(), Fifo(), []
        for n in ("csr_we", "csr_re", "csr_addr", "csr_wdata", "g_start", "g_stop", "instr", "lane_in", "lane_in_h", "tx_sum", "rx_sum",
                  "rx_take", "tx_clear", "tx_put", "tx_answer"):
            setattr(s, n, 0)
        for n, v in self.wires.items():
            setattr(s, n, v)
        before = random.Random(len(run["clocks"]))          # something else ran before the reset
        for reg, value in [(k, before.getrandbits(16)) for k in range(1, 24)] + [(None, 0)] * 60:
            s.csr_we, s.csr_addr, s.csr_wdata = int(reg is not None or before.random() < 0.3), reg or R.E_TXFIFO, value or before.getrandbits(16)
            s.instr, s.lane_in, s.g_start = before.getrandbits(16), before.getrandbits(4), int(before.random() < 0.1)
            s.clock()
        s.rst = 1
        s.clock()
        s.rst = 0

        def clock(wires, start=0, stop=0, write=None, value=0, read=None, sums=0, look=11, instr=None):
            instr = run["program"][m.s.pc & 31] if instr is None else instr
            s.instr, s.lane_in, s.lane_in_h, s.g_start, s.g_stop, s.tx_sum, s.rx_sum = instr, wires, wires, start, stop, sums & 1, sums >> 1
            s.csr_we, s.csr_re = int(write is not None), int(read is not None)
            addr = write if write is not None else read if read is not None else look
            s.csr_addr, s.csr_wdata = addr, value
            s.settle()
            assert (s.pc_o, s.running) == (m.s.pc, m.s.run), "program counter"
            assert (s.lane_out, s.lane_oe) == m.lane_out(), "pins"
            assert (s.rx_avail, s.tx_space, s.irq) == (int(rx.level > 0), int(tx.level < 4), m.s.irq), "flags to the outside"
            if write is None and (addr != R.E_RXFIFO or rx.level):          # an empty queue shows old words
                assert s.csr_rdata == m.read(addr, tx.level, rx.level, rx.head), f"register {addr}"
            if self.look:
                rows.append(sum(getattr(s, f"a{k}") << 32 * k for k in range(PORTS)))
            act = m.step(instr, wires, Fifos(tx.head, int(tx.level == 0), int(rx.level == 4), sums & 1, sums >> 1), int(write is not None), addr, value, start, stop)
            for name in ("tx_crc", "rx_crc"):
                v, b = getattr(act, name)
                assert getattr(s, name + "_v") == v and (not v or getattr(s, name + "_bit") == b), name
            assert (s.crc_init_tx, s.crc_init_rx) == (act.crc_init_tx, act.crc_init_rx), "crc start"
            assert (s.tx_sum_v, s.rx_sum_v) == (act.tx_sum, act.rx_sum), "checksum bit used"
            assert (s.tx_keep | s.rx_keep << 1, s.tx_undo | s.rx_undo << 1) == (act.keep, act.undo), "keep, undo"
            tx.step(write == R.E_TXFIFO, value, act.tx_pop, act.undo & 1)
            rx.step(act.rx_push, act.rx_data, read == R.E_RXFIFO, act.undo >> 1)
            s.clock()

        for reg, value in run["settings"]:
            clock(run["wires"], write=reg, value=value)
        clock(run["wires"])
        for c in run["clocks"]:
            clock(*c)
        for k in range(after):
            clock(run["clocks"][-1][0] ^ (15 if k % 14 > 6 else 0), look=k // 2 if k % 2 else OFTEN[k // 2 % 6], read=R.E_RXFIFO if k % 8 == 6 else None, sums=k * 7 >> 2 & 3,
                  instr=PUSH if k < 16 else None)
        return rows
