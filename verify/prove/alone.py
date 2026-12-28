"""The feeder against the chip without it: python -m prove.alone OLD_SRC

The two top levels, side by side, their blocks answering with anything at all. The host and the byte-engine see the same
grants, the same values on the same clock, whatever the feeder does; and with the feeder silent everything is the same on
every clock. So the feeder can't slow a program down, and a chip that doesn't use it is the old chip."""

import os
import sys

import z3

from lib.prove import run_jobs, valid
from lib.rtl import Rtl
from prove.top import BLOCKS, FILES, MEMORIES, REGS, TOP

HERE = os.path.dirname(os.path.abspath(__file__))
STAGES = (("rd1", "rd_sram1", "rd_by_be1", "rd_by_f1"), ("rd2", "rd_sram2", "rd_by_be2", "rd_by_f2"))
VALUES = {"rd_q1", "rd_q2", "rd_bank1", "bank_raddr"}


def pair(old, new):
    o = Rtl([os.path.join(old, f) for f in FILES if f != "braavos_feeder.v"], TOP, cut=BLOCKS[:-1] + MEMORIES)
    n = Rtl([os.path.join(new, f) for f in FILES], TOP, cut=BLOCKS + MEMORIES)
    return o, n


def beside(old, new, silent):
    o, n = pair(old, new)
    # the same names are the same signals in z3; the old chip's registers get names of their own
    mine = {k: z3.BitVec("old " + k, v.size()) for k, v in o.state.items()}
    sub = lambda t: z3.substitute(t, *[(o.state[k], mine[k]) for k in o.state])
    onext, oout = {k: sub(v) for k, v in o.next.items()}, {k: sub(v) for k, v in o.outputs.items()}

    def alike(a, b):
        """a: registers of the old chip, b: of the new one"""
        same = lambda k: a[k] == b[k]
        out = [same(k) for k in a if k not in VALUES | {x for t in STAGES for x in t} and not k.startswith("sram_")]
        # a value on its way counts where it will be used: not under a word from memory or from a program store
        value = [z3.And(same("rd_bank1"), z3.If(b["rd_bank1"] == 1, same("bank_raddr"), same("rd_q1"))), same("rd_q2")]
        for (rd, ram, byte, fed), v in zip(STAGES, value):
            normal = z3.And(same(rd), z3.Implies(b[rd] == 1, z3.And(same(ram), same(byte), z3.Or(b[ram] == 1, v))))
            out.append(z3.If(b[fed] == 1, z3.And(a[rd] == 0, b[byte] == 0), normal))
        fed = b["rd_by_f1"] == 1
        out.append(z3.If(fed, a["sram_men"] == 0, z3.And(same("sram_men"), z3.Implies(b["sram_men"] == 1, z3.And(
            [same(k) for k in ("sram_wen", "sram_addr", "sram_din")])))))
        if silent:
            out += [b["rd_by_f1"] == 0, b["rd_by_f2"] == 0]
        return z3.And(out)
    now, i = alike(mine, n.state), n.inputs
    fed = i["u_feed.bus_addr"]
    looks = i["u_feed.look_req"] == 1
    assume = [now, z3.Implies(looks, z3.And(n.outputs["u_feed.bus_free"] == 1, i["u_feed.bus_req"] == 0)), z3.Implies(i["u_feed.bus_req"] == 1, n.outputs["u_feed.bus_free"] == 1), z3.Or(z3.ULE(fed, 511), fed & 0xFF9E == 0x800C),
              i["u_feed.done"] == 0]                    # what it does to the queues and to memory is what it is for; a DONE wakes WAITEV 0x40
    # registers 0xC0 to 0xCF read 0 in the old chip (address bit 14 counts for nothing there)
    for who in ("u_host", "u_be"):
        assume.append(z3.Not(z3.And(i[who + ".bus_req"] == 1, i[who + ".bus_we"] == 0, i[who + ".bus_addr"] & 0x80F0 == 0x80C0)))
    if silent:
        assume += [i["u_feed.bus_req"] == 0, i["u_feed.look_req"] == 0]
    valid(alike(onext, n.next), assume)
    valid(z3.substitute(alike(onext, n.next), (i["rst"], z3.BitVecVal(1, 1))) if "rst" in i else alike(
        {k: z3.substitute(v, (mine["rst"], z3.BitVecVal(1, 1))) for k, v in onext.items()},
        {k: z3.substitute(v, (n.state["rst"], z3.BitVecVal(1, 1))) for k, v in n.next.items()}),
        [mine["rst_a"] == n.state["rst_a"]] + [mine[k] == n.state[k] for k in mine if k.startswith(("ui", "bank_raddr", "rd_bank1"))])
    seen = ["uo_out", "uio_out", "uio_oe"] + [k for k in oout if k.startswith(("u_host.", "u_be.")) and not k.endswith("bus_rdata")]
    if silent:                                          # every line of every block; an address or a value only when it is used
        idle = lambda k: k.endswith(("bus_rdata", "csr_addr", "csr_wdata", "waddr", "wdata", "raddr")) or k.startswith("sram.A_")
        seen = [k for k in oout if not idle(k)]
    valid(z3.And([oout[k] == n.outputs[k] for k in seen]), assume)
    for who in ("u_host", "u_be"):                      # the value too, on the clock when it counts
        k = who + ".bus_rdata"
        valid(oout[k] == n.outputs[k], assume + [oout[who + ".bus_rvalid"] == 1])
    return len(seen)


if __name__ == "__main__":
    new = os.path.join(HERE, "..", "..", "src") if len(sys.argv) < 3 else sys.argv[2]
    sys.exit(0 if run_jobs([("the host and the byte-engine never wait for the feeder", beside, (sys.argv[1], new, False)),
                            ("a silent feeder changes nothing", beside, (sys.argv[1], new, True))], 2) else 1)
