"""Proof: the bit-engine's Verilog and model/engine.py agree for every state, instruction and input.

One clock from an arbitrary state is enough: if both agree after one clock from any state, they
agree after any number of clocks. No bound on time, no assumption about reachable states."""

import copy

import z3

from lib import pins
from lib.prove import check_paths, run_jobs, valid
from lib.sym import Sym
from model import engine as M

# model field -> register in the Verilog
STATE = {"run": "run", "pc": "pc", "delay": "dly_cnt", "half": "phase", "held_bit": "m_bit",
         "held_stuff": "m_stuff", "first_half": "man_s0", "x": "x_reg", "y": "y_reg", "tsr": "tsr",
         "rsr": "rsr", "tx_cnt": "tx_cnt", "rx_cnt": "rx_cnt", "lanes": "lane_val", "tx_run": "tx_run",
         "rx_run": "rx_run", "tx_last": "tx_last", "rx_last": "rx_last", "rx_level": "rx_prev",
         "hit": "rflx_hit", "hit_value": "rflx_val", "collision": "coll", "error": "err", "irq": "irq_f", "bad_sum": "sum_bad",
         "doorbell": "doorbell", "div": "div_cnt", "frac": "frac_acc", "lin_d": "lane_d"}
# registers that a477263 does not have
ADDED = {f"{d}_{n}": f"{d}_{n}" for d in ("tx", "rx") for n in ("gap", "wait", "seen", "timed")}
ADDED.update(starved="starved", late="late")
CONFIG = {"start": "cfg_start", "wrap_top": "cfg_wrap_top", "wrap_bot": "cfg_wrap_bot",
          "div_int": "cfg_div_int", "div_frac": "cfg_div_frac", "shift": "cfg_shift", "code": "cfg_code",
          "lane": "cfg_lane", "in0": "cfg_in0", "in1": "cfg_in1", "in2": "cfg_in2", "in3": "cfg_in3",
          "ss": "cfg_ss"}
HALF = {"half_out": "cfg_half", "late_lanes": "cfg_late", "half_in": "cfg_hin"}        # chips with half-clock pins only
SLOTS = {"rf_mask": "rf_mask", "rf_match": "rf_match", "rf_ctl": "rf_ctl"}

_cache = {}


def load(src):
    if src not in _cache:
        _cache[src] = pins.engine(src, cut=["braavos_fifo"], half=True)
    return _cache[src]


def state_map(fixes):
    return {**STATE, **ADDED} if fixes else STATE


def config_map(regs):
    return {**CONFIG, **HALF} if "cfg_hin" in regs else CONFIG


def model_from(regs, fixes):
    """A model whose registers hold the terms in `regs` (Verilog name -> term)."""
    s = M.State(**{f: Sym(regs[r]) for f, r in state_map(fixes).items()})
    c = M.Config(**{f: Sym(regs[r]) for f, r in config_map(regs).items()},
                 **{f: [Sym(regs[f"{r}_{i}_"]) for i in range(4)] for f, r in SLOTS.items()})
    return M.Engine(fixes, c, s, "cfg_hin" in regs)


def state_pairs(m, regs):
    return ([(f, getattr(m.s, f), regs[r]) for f, r in state_map(m.fixes).items()]
            + [(f, getattr(m.cfg, f), regs[r]) for f, r in config_map(regs).items()]
            + [(f"{f}{i}", getattr(m.cfg, f)[i], regs[f"{r}_{i}_"]) for f, r in SLOTS.items() for i in range(4)])


def fifos(r):
    i = r.inputs
    return M.Fifos(Sym(i["u_txf.rdata"]), Sym(i["u_txf.empty"]), Sym(i["u_rxf.full"]), Sym(i["tx_sum"]), Sym(i["rx_sum"]))


QUIET = {"rst": 0, "csr_we": 0, "g_start": 0, "g_stop": 0}


def execute(src, fixes, case):
    """The program: one clock without register writes, start or stop. `case` narrows the instruction."""
    r = load(src)
    nxt = {n: r.subst(t, QUIET) for n, t in r.next.items()}
    out = {n: r.subst(t, QUIET) for n, t in r.outputs.items()}
    instr = r.inputs["instr"]
    assume = [z3.Extract(hi, lo, instr) == v for hi, lo, v in case]

    def run():
        m = model_from(r.state, fixes)
        a = m.step(Sym(instr), Sym(r.inputs["lane_in"]), fifos(r), earlier=Sym(r.inputs["lane_in_h"]) if "lane_in_h" in r.inputs else 0)
        return state_pairs(m, nxt) + [
            ("events", a.events, raised(r)),
            ("tx_pop", a.tx_pop, out["u_txf.pop"]), ("rx_push", a.rx_push, out["u_rxf.push"]),
            ("rx_data", Sym.of(a.rx_data) & Sym(z3.SignExt(15, out["u_rxf.push"])),
             out["u_rxf.wdata"] & z3.SignExt(15, out["u_rxf.push"])),
            ("tx_crc_v", a.tx_crc[0], out["tx_crc_v"]), ("rx_crc_v", a.rx_crc[0], out["rx_crc_v"]),
            ("tx_crc_bit", Sym.of(a.tx_crc[1]) & a.tx_crc[0], out["tx_crc_bit"] & out["tx_crc_v"]),
            ("rx_crc_bit", Sym.of(a.rx_crc[1]) & a.rx_crc[0], out["rx_crc_bit"] & out["rx_crc_v"]),
            ("crc_init_tx", a.crc_init_tx, out["crc_init_tx"]), ("crc_init_rx", a.crc_init_rx, out["crc_init_rx"]),
            ("tx_sum", a.tx_sum, out["tx_sum_v"]), ("rx_sum", a.rx_sum, out["rx_sum_v"]),
            ("keep", a.keep, z3.Concat(out["rx_keep"], out["tx_keep"])), ("undo", a.undo, z3.Concat(out["rx_undo"], out["tx_undo"]))]
    return check_paths(run, assume)


def raised(r):
    """The flags that the program raises in a clock: those set after it even when they were clear before."""
    flags = ("rflx_hit", "coll", "err", "irq_f", "late")
    return z3.ZeroExt(11, z3.Concat(*(r.subst(r.next[f], {**QUIET, f: 0}) for f in reversed(flags))))


def writes(src, fixes, lo, hi):
    """Register writes, start and stop: they act on top of whatever the program does in that clock."""
    r = load(src)
    nxt0 = {n: r.subst(t, QUIET) for n, t in r.next.items()}
    # name the program's result, so that the proof is about the write alone
    named = {n: z3.BitVec(f"after:{n}", t.size()) for n, t in nxt0.items()}
    i = r.inputs
    assume = [i["rst"] == 0, z3.UGE(i["csr_addr"], lo), z3.ULE(i["csr_addr"], hi)]
    assume += [named[n] == t for n, t in nxt0.items()]
    events = z3.BitVec("events", 16)
    assume.append(events == raised(r))

    def run():
        m = model_from(named, fixes)
        we, addr, v = Sym(i["csr_we"]), Sym(i["csr_addr"]), Sym(i["csr_wdata"])
        m.control(Sym(r.state["run"]), we, addr, v, Sym(i["g_start"]), Sym(i["g_stop"]))
        if we:
            m.write(addr, v, Sym(events))
        return state_pairs(m, r.next)
    return check_paths(run, assume)


def wires_and_reads(src, fixes):
    r = load(src)
    i, o = r.inputs, r.outputs

    def run():
        m = model_from(r.state, fixes)
        out, oe = m.lane_out()
        v = m.read(Sym(i["csr_addr"]), Sym(i["u_txf.level"]), Sym(i["u_rxf.level"]), Sym(i["u_rxf.rdata"]))
        return [("csr_rdata", v, o["csr_rdata"]), ("lane_out", out, o["lane_out"]), ("lane_oe", oe, o["lane_oe"]),
                ("pc", m.s.pc, o["pc_o"]), ("running", m.s.run, o["running"]), ("irq", m.s.irq, o["irq"])]
    lv = lambda f: [(i[f"{f}.empty"] == 1) == (i[f"{f}.level"] == 0), (i[f"{f}.full"] == 1) == (i[f"{f}.level"] == 4),
                    z3.ULE(i[f"{f}.level"], 4)]
    n = check_paths(run, lv("u_txf") + lv("u_rxf"))
    # the program's outputs do not depend on register traffic, and the FIFO strobes are what the map says
    for name in ("tx_crc_v", "tx_crc_bit", "rx_crc_v", "rx_crc_bit", "crc_init_tx", "crc_init_rx",
                 "tx_sum_v", "rx_sum_v", "tx_keep", "rx_keep", "tx_undo", "rx_undo", "lane_next", "lane_stay",
                 "u_txf.pop", "u_rxf.push", "u_rxf.wdata"):
        valid(o[name] == r.subst(o[name], QUIET))
    # and what the engine tells the pins is what the program makes of the lanes
    valid(z3.And(o["lane_level"] == r.state["lane_val"],
                 z3.If(o["lane_stay"] == 1, o["lane_level"], o["lane_next"]) == r.subst(r.next["lane_val"], QUIET)))
    valid(z3.And(o["u_txf.push"] == z3.If(z3.Or(i["tx_put"] == 1, z3.And(i["csr_we"] == 1, i["csr_addr"] == 12)), z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)),
                 o["u_txf.wdata"] == z3.If(i["tx_put"] == 1, i["tx_answer"], i["csr_wdata"]),
                 o["u_txf.clear"] == i["tx_clear"] | o["tx_undo"], o["u_rxf.clear"] == o["rx_undo"],
                 o["tx_level"] == i["u_txf.level"], o["rx_level"] == i["u_rxf.level"], o["rx_head"] == z3.Extract(8, 0, i["u_rxf.rdata"]),
                 o["u_rxf.pop"] == z3.If(z3.Or(i["rx_take"] == 1, z3.And(i["csr_re"] == 1, i["csr_addr"] == 13)), z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)),
                 o["rx_avail"] == ~i["u_rxf.empty"], o["tx_space"] == ~i["u_txf.full"],
                 o["lane_in_sel"] == z3.Concat(*(r.state[f"cfg_in{k}"] for k in (3, 2, 1, 0)))))
    return n


def reset(src, fixes):
    r = load(src)
    m = M.Engine(fixes, half_pins="cfg_hin" in r.state)
    valid(z3.And([r.subst(t, {"rst": 1}) == v for _, v, t in state_pairs(m, r.next)]))
    return 0


def jobs(src, fixes):
    op = lambda n: (15, 13, n)
    cases = [(f"instruction {n}", [op(k)]) for n, k in
             [("JMP", 0), ("WAIT", 1), ("SET", 4), ("LD", 5), ("CTL", 6), ("7 (reserved)", 7)]]
    cases += [(f"instruction OUT, source {s}", [op(2), (5, 4, s)]) for s in range(1, 4)]
    cases += [(f"instruction OUT, coder, lane {l}", [op(2), (5, 4, 0), (7, 6, l)]) for l in range(4)]
    cases += [(f"instruction IN, {'decoder' if d else 'raw'}, lane {l}", [op(3), (5, 5, d), (7, 6, l)])
              for l in range(4) for d in (0, 1)]
    out = [("bit-engine: " + n, execute, (src, fixes, c)) for n, c in cases]
    out += [(f"bit-engine: register writes {lo}-{hi}, start, stop", writes, (src, fixes, lo, hi))
            for lo, hi in ((0, 5), (6, 11), (12, 15), (16, 23), (24, 31))]
    return out + [("bit-engine: pins and register reads", wires_and_reads, (src, fixes)),
                  ("bit-engine: reset", reset, (src, fixes))]
