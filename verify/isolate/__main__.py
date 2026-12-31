"""python -m isolate [--src DIR]: prove that nothing on the chip can disturb a bit-engine by accident.

The method comes from hardware security (information-flow proofs): take two chips that agree on what
engine E may see and differ in everything else (other engines, byte-engine, CRC units, mailbox, host
port, bus traffic, timer), step both by one clock, and show that they still agree on engine E and on
its pins. By induction they agree for ever, clock for clock. The channels that do exist are named as
assumptions; dropping any one of them must break the proof, which `controls` checks."""

import argparse
import os
import sys

import z3

from lib.prove import Counterexample, run_jobs, valid
from prove.top import MEMORIES, load

p = argparse.ArgumentParser()
p.add_argument("--src", default=os.path.join(os.path.dirname(__file__), "..", "..", "src"))
p.add_argument("--jobs", type=int)

CHANNELS = ("bus access", "start or stop", "chip-internal wires", "pads")
PADS = {"uio_in": 8, "uio_s1": 8, "uio_s2": 8, "ui_in": 8, "ui_s1": 8, "ui_s2": 8}


def twins(src, e):
    """Chip A, what engine `e` may see of it, and how to turn a term of chip A into chip B's."""
    r = load(src, MEMORIES)
    eng = f"g_eng_{e}_.u_eng."
    low = {n for n in r.state if n.startswith(eng)}
    low |= {"rst", "rst_a", "rst_n", f"g_store_{e}_.u_store.rdata"}
    pins = [n for n in r.state if n.startswith("pinsel_")]
    consts = {**r.inputs, **r.state}
    high = {n: z3.BitVec("B:" + n, c.size()) for n, c in consts.items() if n not in low and n not in pins}
    b = lambda t: r.subst(t, high)
    return r, eng, low, pins, b


def isolated(src, e, without=None):
    r, eng, low, pins, b = twins(src, e)
    both = lambda f: [f, b(f)]
    # What the other engines send leaves the chip and comes back in through the same pads, and so does what their devices answer. These pads may
    # differ between A and B, at any clock; the others carry the same.
    consts = {**r.inputs, **r.state}
    away = {k: z3.BitVec(f"AWAY:{k}", 8) for k in ("uio", "ui")}
    alike = lambda x, y, n: (x ^ y) & ~away[n.split("_")[0]] == 0
    assume = [alike(consts[n], b(consts[n]), n) for n in PADS]
    if without != "pads":
        for k in range(4):              # source 0..7 is uio[s], 16..23 is ui[s - 16]
            s = r.state[f"{eng}cfg_in{k}"]
            at = lambda m: z3.Extract(0, 0, z3.LShR(m, z3.ZeroExt(5, z3.Extract(2, 0, s))))
            assume += [z3.Implies(z3.ULT(s, 8), at(away["uio"]) == 0), z3.Implies(z3.And(z3.UGE(s, 16), z3.ULT(s, 24)), at(away["ui"]) == 0)]
    if without != "bus access":
        quiet = no_access(r, e)
        assume += both(quiet)
    if without != "start or stop":
        for n in ("g_start", "g_stop"):
            assume += both(z3.Extract(e, e, r.state[n]) == 0)
    if without != "chip-internal wires":
        for k in range(4):              # sources 8..13 listen to the output-only pins from inside
            s = r.state[f"{eng}cfg_in{k}"]
            assume.append(z3.Or(z3.ULT(s, 8), z3.UGT(s, 13)))
    for n in sorted(low):
        if n in r.next:
            valid(r.next[n] == b(r.next[n]), assume)
    for n in PADS:
        if n in r.next:
            valid(alike(r.next[n], b(r.next[n]), n), assume)
    # while it runs, it fetches from its own program counter
    fetch = r.outputs[f"g_store_{e}_.u_store.raddr"]
    valid(fetch == b(fetch), assume + [r.state[eng + "run"] == 1])
    # and nobody rewrites its program unnoticed: a write needs a bus access to that store
    req, we, addr = bus(r)
    store = z3.And(req == 1, we == 1, z3.Extract(15, 7, addr) == 0x4000 >> 7, z3.Extract(6, 5, addr) == e)
    valid((r.outputs[f"g_store_{e}_.u_store.we"] == 1) == store)
    # every pin routed to the engine
    for i, n in enumerate(sorted(pins, key=lambda n: int(n.split("_")[1]))):
        mine = assume + [z3.Extract(3, 2, r.state[n]) == e, z3.Extract(4, 4, r.state[n]) == 1]
        for o, at in ((("uio_out", i), ("uio_oe", i)) if i < 8 else (("uo_out", i - 8),)):
            t = z3.Extract(at, at, r.outputs[o])
            valid(t == b(t), mine)
        routed = [] if without == "bus access" else both(no_access(r, e, pin=i))
        valid(z3.And(r.next[n] == b(r.next[n]), r.next[n] == r.state[n]), mine + routed + [r.state["rst"] == 0])
    return 0


def bus(r):
    """(request, write, address) on the shared bus, where the host wins over the byte-engine."""
    host = r.state["u_host.bus_req"] == 1
    return (r.state["u_host.bus_req"] | r.state["u_be.bus_req"],
            *(z3.If(host, r.state[f"u_host.bus_{f}"], r.state[f"u_be.bus_{f}"]) for f in ("we", "addr")))


def no_access(r, e, pin=None):
    req, we, addr = bus(r)
    if pin is not None:
        return z3.Not(z3.And(req == 1, we == 1, z3.Extract(15, 14, addr) == 2, z3.Extract(7, 0, addr) == 0x82 + pin))
    regs = z3.And(z3.Extract(15, 14, addr) == 2, z3.Extract(7, 7, addr) == 0, z3.Extract(6, 5, addr) == e)
    return z3.Not(z3.And(req == 1, regs))


def controls(src, e, channel):
    """The proof must fail once a real channel is allowed: otherwise it would prove nothing."""
    try:
        isolated(src, e, without=channel)
    except Counterexample:
        return 0
    raise Counterexample(f"still 'isolated' with {channel} allowed: the proof is too weak")


if __name__ == "__main__":
    a = p.parse_args()
    src = os.path.abspath(a.src)
    load(src, MEMORIES)
    jobs = [(f"engine {e}: no other block changes its state, its fetch or its pins", isolated, (src, e)) for e in range(4)]
    jobs += [(f"control: '{c}' is a real channel", controls, (src, 0, c)) for c in CHANNELS]
    sys.exit(0 if run_jobs(jobs, a.jobs) else 1)
