"""Proof: what one engine's coder sends, another engine's decoder gives back, for bit streams of any length.

By induction, directly on the Verilog of two engines. `matched` says that sender and receiver agree
on the coder's history. It holds after a start. If it holds before a bit slot, then after the slot
  - it holds again,
  - the receiver has taken a data bit exactly when the sender has sent one, not on stuffed bits,
  - the bit is the same, and no error flag comes up as long as the receive FIFO has room,
so every stream arrives whole, whatever the settings: raw, NRZI or Manchester (both polarities),
stuffing after 1 to 8 bits (USB or CAN style) or none."""

import z3

from lib.prove import valid
from lib.rtl import Rtl
from prove import engine

NOT_USED = {"rst": 0, "csr_we": 0, "g_start": 0, "g_stop": 0}
OUT, IN = 0b010 << 13, (0b011 << 13) | (1 << 5)        # out l0 tsr / in l0 dec


def clock(r, state, inputs):
    """One clock of engine `r` from `state` (Verilog name -> term): (outputs, next state)."""
    v = {**NOT_USED, **state, **inputs}
    return {n: r.subst(t, v) for n, t in r.outputs.items()}, {n: r.subst(t, v) for n, t in r.next.items()}


def setting(r, fixes):
    """A ticking engine on instruction boundaries with plain lanes: what a coder program looks like."""
    s = dict(r.state)
    s.update(run=z3.BitVecVal(1, 1), dly_cnt=z3.BitVecVal(0, r.state["dly_cnt"].size()), phase=z3.BitVecVal(0, 1), div_cnt=z3.BitVecVal(1, 16),
             cfg_lane=z3.BitVecVal(8, 16))
    return s


def slot(src, fixes, manchester):
    base = engine.load(src)
    s, code = setting(base, fixes), z3.BitVec("code", 16)
    width = base.state["cfg_code"].size()
    fit = lambda c: z3.Extract(width - 1, 0, c)
    tx_code, rx_code = z3.Extract(1, 0, code), z3.Extract(3, 2, code)
    # both engines get the same settings, in the sender's and the receiver's fields
    assume = [tx_code == rx_code, z3.Extract(9, 9, code) == z3.Extract(8, 8, code),
              z3.Extract(15, 11, code) == 0, (tx_code == 2) == manchester]
    ren = lambda p: {n: (z3.BitVec(f"{p}:{n}", v.size()) if z3.is_const(v) and v.decl().kind() == z3.Z3_OP_UNINTERPRETED else v)
                     for n, v in s.items()}
    t, u = ren("tx"), ren("rx")
    t["cfg_code"] = u["cfg_code"] = fit(code)
    t["cfg_ss"] = u["cfg_ss"] = z3.BitVecVal(0, s["cfg_ss"].size())
    lane = lambda st: z3.Extract(0, 0, st["lane_val"])

    def matched(a, b):
        return z3.And(a["tx_run"] == b["rx_run"], z3.Or(a["tx_run"] == 0, a["tx_last"] == b["rx_last"]),
                      z3.Implies(tx_code == 1, b["rx_prev"] == lane(a)), b["err"] == 0, a["phase"] == 0, b["phase"] == 0)
    # the sender has data and the receiver has room
    assume += [t["tx_cnt"] != 0, base.inputs["u_rxf.full"] == 0, matched(t, u)]
    # with stuffing off the run length may be anything; with it on it cannot pass the limit
    n = z3.ZeroExt(1, z3.Extract(6, 4, code)) + 1
    limit = z3.Implies(z3.Extract(8, 8, code) == 1, z3.ULE(t["tx_run"], n))
    assume.append(limit)
    top_bit = z3.If(z3.Extract(8, 8, t["cfg_shift"]) == 1, z3.Extract(0, 0, t["tsr"]), z3.Extract(15, 15, t["tsr"]))
    a, b = t, u
    for half in range(2 if manchester else 1):
        o_t, a = clock(base, dict(a, dly_cnt=s["dly_cnt"], div_cnt=s["div_cnt"]), {"instr": OUT | 8, "lane_in": 0})
        # on half clocks IN reads the line as it was up to a clock ago: it has had its level since then
        line = z3.ZeroExt(3, lane(a))
        ago = {"lane_in_h": line} if "lane_in_h" in base.inputs else {}
        o_r, b = clock(base, dict(b, dly_cnt=s["dly_cnt"], div_cnt=s["div_cnt"], lane_d=line), {"instr": IN | 16, "lane_in": line, **ago})
    sent, got = o_t["tx_crc_v"] == 1, o_r["rx_crc_v"] == 1      # a data bit left / arrived in this slot
    bit = o_r["rx_crc_bit"]
    valid(sent == got, assume)
    valid(z3.Implies(got, z3.And(bit == top_bit, o_t["tx_crc_bit"] == top_bit)), assume)
    # the bit really leaves the shift register and enters the other one
    valid(z3.Implies(sent, a["tx_cnt"] == t["tx_cnt"] - 1), assume)
    valid(z3.Implies(z3.Not(sent), z3.And(a["tsr"] == t["tsr"], a["tx_cnt"] == t["tx_cnt"])), assume)
    valid(z3.Implies(got, b["rsr"] == z3.If(z3.Extract(9, 9, u["cfg_shift"]) == 1, z3.Concat(top_bit, z3.Extract(15, 1, u["rsr"])),
                                            z3.Concat(z3.Extract(14, 0, u["rsr"]), top_bit))), assume)
    valid(matched(a, b), assume)
    valid(z3.Implies(z3.Extract(8, 8, code) == 1, z3.ULE(a["tx_run"], n)), assume)
    # progress: a stuffed bit is always followed by a data bit
    valid(z3.Implies(z3.And(z3.Not(sent), z3.Extract(8, 8, code) == 1), a["tx_run"] != n),
          assume + [z3.Not(z3.And(n == 1, z3.Extract(7, 7, code) == 0))])
    return 0


def start(src):
    """A start clears both run lengths, so `matched` holds once the receiver has seen the idle level."""
    r = engine.load(src)
    n = {k: r.subst(v, {"rst": 0, "csr_we": 0, "g_start": 1, "g_stop": 0}) for k, v in r.next.items()}
    valid(z3.And(n["tx_run"] == 0, n["rx_run"] == 0, n["phase"] == 0, n["run"] == 1))
    return 0


def stuck_setting(src, fixes):
    """The one setting that hangs: stuffing after N = 1 equal bits of either polarity. The stuffed bit
    is itself a run of 1, so it is stuffed again, forever. Shown here so that the documentation can say so."""
    r = engine.load(src)
    s = setting(r, fixes)
    one = [z3.Extract(6, 4, s["cfg_code"]) == 0, z3.Extract(8, 8, s["cfg_code"]) == 1, z3.Extract(7, 7, s["cfg_code"]) == 0,
           z3.Extract(1, 0, s["cfg_code"]) != 2, r.state["tx_run"] == 1, r.state["tx_cnt"] != 0]
    o, n = clock(r, s, {"instr": OUT | 8, "lane_in": 0})
    valid(z3.And(o["tx_crc_v"] == 0, n["tx_run"] == 1, n["tx_cnt"] == r.state["tx_cnt"]), one)
    return 0


def jobs(src, fixes):
    return [("round trip: raw and NRZI, with and without stuffing", slot, (src, fixes, False)),
            ("round trip: Manchester, with and without stuffing", slot, (src, fixes, True)),
            ("round trip: start", start, (src,)),
            ("known limit: stuffing after N = 1 of either polarity never ends", stuck_setting, (src, fixes))]
