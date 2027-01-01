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
from prove.top import MEMORIES, after, load

p = argparse.ArgumentParser()
p.add_argument("--src", default=os.path.join(os.path.dirname(__file__), "..", "..", "src"))
p.add_argument("--jobs", type=int)

CHANNELS = {"bus access": None, "start or stop": None, "chip-internal wires": None,          # and what a mix may have: the register that shows it
            "twins": "tw_on", "feeder": "u_feed.run", "learner": "l_speak", "checksum words": "g_eng_0_.u_eng.sum_bad",
            "checksum verdicts": "u_crc0.match"}
SHARED = ("grd_on", "grd_go")           # one bit for each engine


def two_chips(src, e):
    """Chip A, what engine `e` may see of it, and how to turn a term of chip A into chip B's."""
    r = load(src, MEMORIES)
    eng = f"g_eng_{e}_.u_eng."
    low = {n for n in r.state if n.startswith(eng)}
    low |= {"rst", "rst_a", "ui_s1", "ui_s2", "uio_s1", "uio_s2"}
    low |= {"ui_n", "ui_h1", "ui_h2", "uio_n", "uio_h1", "uio_h2"} & r.state.keys()     # the pins on the falling edge
    low |= {"ui_in", "uio_in", "rst_n", f"g_store_{e}_.u_store.rdata"}
    low |= {f"grd_{e}_", f"grd_l_{e}_"} & r.state.keys()        # the engine's own guard
    pins = [n for n in r.state if n.startswith("pinsel_")]
    consts = {**r.inputs, **r.state}
    high = {n: z3.BitVec("B:" + n, c.size()) for n, c in consts.items() if n not in low and n not in pins}
    b = lambda t: r.subst(t, high)
    return r, eng, low, pins, b


def isolated(src, e, without=None):
    r, eng, low, pins, b = two_chips(src, e)
    both = lambda f: [f, b(f)]
    assume = []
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
        if "grd_on" in r.state:
            s = z3.Extract(4, 0, r.state[f"grd_{e}_"])
            assume.append(z3.Or(z3.ULT(s, 8), z3.UGT(s, 13)))
    mine = {n: lambda t: z3.Extract(e, e, t) for n in SHARED if n in r.state}
    assume += [f(r.state[n]) == b(f(r.state[n])) for n, f in mine.items()]
    if eng + "halt_s" in r.state:       # a second flop that says the engine stands still
        copy = lambda d: z3.Extract(0, 0, d[eng + "halt_s"]) == ~z3.Extract(0, 0, d[eng + "run"])
        valid(copy(r.next), [copy(r.state)])
        assume.append(copy(r.state))
    has = lambda channel: CHANNELS[channel] in r.state and channel != without
    if has("feeder"):                   # idle; its lookups and words come with these
        for n in ("run", "state", "ask1", "ask2"):
            assume += both(r.state["u_feed." + n] == 0)
    if has("learner"):                  # it neither takes words from an engine nor gives it any
        for n in ("l_learn", "l_speak"):
            assume += both(r.state[n] == 0)
        assume += both(z3.Extract(e, e, r.state["l_tap"]) == 0)     # a tapped engine's words are taken even while it is off
    if has("checksum words"):           # `out sum` and `in sum` ask a checksum unit
        word = r.inputs[f"g_store_{e}_.u_store.rdata"]
        assume.append(z3.Not(z3.And(z3.Extract(15, 14, word) == 1, z3.Extract(0, 0, word) == 1)))
    if has("checksum verdicts"):        # sources 14 and 15 say whether a checksum is right
        for s in [r.state[f"{eng}cfg_in{k}"] for k in range(4)] + [z3.Extract(4, 0, r.state[f"grd_{e}_"]) for _ in "1" if "grd_on" in r.state]:
            assume.append(z3.And(s != 14, s != 15))
    apart = []                          # a copy obeys its original, and a pair that differs is stopped
    if has("twins"):
        for n in ("tw_on", "tw_new", "tw_bad"):
            apart += both(z3.Extract(e // 2, e // 2, r.state[n]) == 0)
    assume += apart
    for n in sorted(low):
        if n in r.next:
            valid(r.next[n] == b(r.next[n]), assume)
    for n, f in mine.items():
        valid(f(r.next[n]) == b(f(r.next[n])), assume)
    # while it runs, it fetches from its own program counter
    fetch = r.outputs[f"g_store_{e}_.u_store.raddr"]
    valid(fetch == b(fetch), assume + [r.state[eng + "run"] == 1])
    # and nobody rewrites its program unnoticed: a write needs a bus access to that store
    req, we, addr = bus(r)
    store = z3.And(req == 1, we == 1, z3.Extract(15, 7, addr) == 0x4000 >> 7, z3.Extract(6, 5, addr) == e)
    valid((r.outputs[f"g_store_{e}_.u_store.we"] == 1) == store, apart)
    # every pin routed to the engine
    for i, n in enumerate(sorted(pins, key=lambda n: int(n.split("_")[1]))):
        routed_here = assume + [z3.Extract(3, 2, r.state[n]) == e, z3.Extract(4, 4, r.state[n]) == 1]
        for o, at in ((("uio_out", i), ("uio_oe", i)) if i < 8 else (("uo_out", i - 8),)):
            t = z3.Extract(at, at, after(r, r.outputs[o]))      # what the flops at the pin take
            valid(t == b(t), routed_here)
        routed = [] if without == "bus access" else both(no_access(r, e, pin=i))
        valid(z3.And(r.next[n] == b(r.next[n]), r.next[n] == r.state[n]), routed_here + routed + [r.state["rst"] == 0])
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
    if "grd_on" in r.state:
        regs = z3.Or(regs, z3.And(z3.Extract(15, 14, addr) == 2, z3.Extract(7, 0, addr) == 0xB4 + e))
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
    state = load(src, MEMORIES).state
    jobs = [(f"engine {e}: no other block changes its state, its fetch or its pins", isolated, (src, e)) for e in range(4)]
    jobs += [(f"control: '{c}' is a real channel", controls, (src, 0, c)) for c, n in CHANNELS.items() if n is None or n in state]
    sys.exit(0 if run_jobs(jobs, a.jobs) else 1)
