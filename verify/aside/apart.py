"""python aside/apart.py [--src DIR]: the second byte-engine can't disturb the first one, not even by a clock.

Two chips A and B that agree on everything except what belongs to the second program: the second byte-engine itself, one bit-engine E with its store, the words
W0 to W1 of the SRAM, and the pins of E. Both take one step, whatever each second engine does inside its own part and whatever its device puts on their pads. Then they still agree on everything else: the
first byte-engine, the host's port, the other bit-engines, queues, checksums, timer, and all other pins. So by induction a program runs for ever as if the second
one were not there. What has to be true for that stands in `RULES`; without any one of them the proof must fail.

And `same`: as long as nobody starts it, the chip does what the chip without it does, clock for clock."""

import argparse
import os
import shutil
import sys
import tempfile

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from prove.top import MEMORIES, load  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("--src", default=os.environ.get("VERIFY_SRC", os.path.join(HERE, "../../src")))
p.add_argument("--old", default=os.path.join(HERE, "../../src"))
p.add_argument("--jobs", type=int)
RULES = {"second keeps to its part": "it writes only its words, and touches only the registers of its engine (it may read the timer and any SRAM word)",
         "others keep out": "the host and the first program don't read its words, its engine's registers or the overview of running engines (G_CTRL; BE_STAT also says whether the first one runs)",
         "first doesn't wait for it": "the first program's `waitev` doesn't ask for its engine, for space in any queue or for any engine's interrupt",
         "no inside wires": "no other engine listens to a pin that its engine drives (sources 8 to 13)",
         "nobody listens to its pads": "no other engine listens to a pad on which its engine or its device has any influence (sources 0 to 7 and 16 to 20)",
         "no checksum of its bits": "neither checksum unit is set to listen to its engine"}
FETCH, WAITEV = 0, 5


def hold(name, claim, assume):
    try:
        valid(claim, assume)
    except Counterexample as x:
        raise Counterexample(f"{name}: {str(x)[:1500]}")


def bit(t, i):
    return z3.Extract(i, i, t)


def bus(r, who):
    return [r.state[f"{who}.bus_{f}"] for f in ("req", "we", "addr", "wdata")]


def apart(src, e, without=None):
    r = load(src, MEMORIES)
    s, eng = r.state, f"g_eng_{e}_.u_eng."
    w0, w1 = z3.BitVecs("W0 W1", 9)
    own = lambda a: z3.And(z3.ULE(w0, a), z3.ULE(a, w1))
    consts = {**r.inputs, **s}
    second = {n for n in s if n.startswith(("u_se.", "se_"))}
    theirs = {n for n in consts if n in second or n.startswith((eng, f"g_store_{e}_."))}
    # on their way through the memory: equal only if they don't belong to the second one
    stage1 = ["rd1", "rd_sram1", "rd_bank1", "bank_raddr", "rd_q1", "sram_men", "sram_wen", "sram_addr", "sram_din"]
    stage2 = ["rd2", "rd_sram2", "rd_q2", "sram.A_DOUT"]
    tags = ["rd_by_be1", "rd_by_be2", "rd_by_sec1", "rd_by_sec2"]
    taps = [f"u_crc{k}.{n}" for k in (0, 1) for n in ("tap_bit",)]      # what a checksum unit hears; counts only with tap_v
    pads = ["uio_in", "uio_s1", "uio_s2", "ui_in", "ui_s1", "ui_s2"]                                # the wires come back in through the pads
    away, away_ui = z3.BitVec("PADS", 8), z3.BitVec("INPUTS", 8)            # (ui[5] to ui[7] are the host's)
    loose = set(pads + stage1 + stage2 + tags + taps)
    high = {n: z3.BitVec("B:" + n, c.size()) for n, c in consts.items() if n in theirs or n in loose}
    b = lambda t: r.subst(t, high)
    both = lambda f: [f, b(f)]
    same = lambda n: consts[n] == high[n]

    def related(val):
        """What holds between the two before the step and must hold after it. `val`: name -> term of chip A or of its next state (and the same for B)"""
        a, bb = val
        eq = lambda n: a(n) == bb(n)
        out = [z3.And(*[z3.Not(z3.And(x("rd_by_be1") == 1, x("rd_by_sec1") == 1)) for x in val]),
               z3.And(*[z3.Not(z3.And(x("rd_by_be2") == 1, x("rd_by_sec2") == 1)) for x in val])]
        mine1 = [z3.And(x("rd1") == 1, x("rd_by_sec1") == 0) for x in val]
        mine2 = [z3.And(x("rd2") == 1, x("rd_by_sec2") == 0) for x in val]
        out += [mine1[0] == mine1[1], mine2[0] == mine2[1]]
        out += [z3.Implies(mine1[0], z3.And(eq("rd_by_be1"), eq("rd_sram1"), eq("rd_bank1"), z3.Implies(a("rd_sram1") | a("rd_bank1") == 0, eq("rd_q1")),
                                            z3.Implies(a("rd_bank1") == 1, z3.And(eq("bank_raddr"), z3.Extract(6, 5, a("bank_raddr")) != e))))]
        for x in val:       # a read under way really is one, at a place that isn't the second one's
            out += [z3.Implies(z3.And(x("rd1") == 1, x("rd_by_sec1") == 0, x("rd_sram1") == 1), z3.And(x("sram_men") == 1, x("sram_wen") == 0, z3.Not(own(x("sram_addr"))))),
                    # a write with the second one's tag goes to its words
                    z3.Implies(z3.And(x("sram_men") == 1, x("sram_wen") == 1, x("rd_by_sec1") == 1), own(x("sram_addr")))]
        write = [z3.And(x("sram_men") == 1, x("sram_wen") == 1, x("rd_by_sec1") == 0) for x in val]
        out += [write[0] == write[1], z3.Implies(write[0], z3.And(eq("sram_addr"), eq("sram_din")))]
        out += [z3.Implies(z3.And(mine1[0], a("rd_sram1") == 1), eq("sram_addr"))]
        out += [z3.Implies(a(n[:7] + "tap_v") == 1, eq(n)) for n in taps]
        out += [(a(n) ^ bb(n)) & ~away == 0 for n in ("uio_s1", "uio_s2")] + [(a(n) ^ bb(n)) & ~away_ui == 0 for n in ("ui_s1", "ui_s2")]
        out += [z3.Implies(mine2[0], z3.And(eq("rd_by_be2"), eq("rd_sram2"), z3.Implies(a("rd_sram2") == 0, eq("rd_q2"))))]
        return out

    now = lambda n: consts[n]
    then = lambda n: r.next[n]
    assume = [z3.ULE(w0, w1), *related((now, lambda n: b(consts[n])))]
    # the memory itself: equal outside W, so a word read there by anybody but the second one is the same in both. (That these words stay equal is the rule on writes above.)
    assume += [z3.Implies(z3.And(s["rd2"] == 1, s["rd_by_sec2"] == 0, s["rd_sram2"] == 1), same("sram.A_DOUT"))]
    # The stores of the other engines belong to both: `rdata` is one and the same input. Shown below that their addresses and writes agree.
    csr = lambda a: bit(a, 15) == 1        # (reads at 0xC000 and up show the same registers)
    window = lambda a, n: z3.And(csr(a), bit(a, 7) == 0, z3.Extract(6, 5, a) == n)
    reg = lambda a, n: z3.And(csr(a), z3.Extract(7, 0, a) == n)
    if without != "second keeps to its part":
        req, we, addr, _ = bus(r, "u_se")
        sram = z3.Extract(15, 14, addr) == 0
        ok = z3.Or(z3.And(sram, z3.Or(we == 0, own(z3.Extract(8, 0, addr)))), window(addr, e), z3.And(we == 0, reg(addr, 0xB8)))
        assume += both(z3.Implies(req == 1, ok))
    # that a value is only on the bus while it is asked for: the second one asks for nothing with the tags of others (rd1 belongs to a read that was granted)
    if without != "others keep out":
        for who in ("u_host", "u_be"):
            req, we, addr, _ = bus(r, who)
            shows = z3.Or(window(addr, e), z3.And(we == 0, z3.Or(reg(addr, 0x80), reg(addr, 0xB4))), z3.And(z3.Extract(15, 14, addr) == 1, z3.Extract(6, 5, addr) == e),
                          z3.And(z3.Extract(15, 14, addr) == 0, we == 0, own(z3.Extract(8, 0, addr))))
            assume.append(z3.Implies(req == 1, z3.Not(shows)))
    if without != "first doesn't wait for it":
        ir = s["u_be.ir"]
        assume.append(z3.Implies(z3.UGE(s["u_be.state"], WAITEV), z3.And(bit(ir, e) == 0, bit(ir, 4) == 0, bit(ir, 6) == 0)))
    assume += [z3.ULT(away_ui, 32), (consts["ui_in"] ^ high["ui_in"]) & ~away_ui == 0]
    assume.append((consts["uio_in"] ^ high["uio_in"]) & ~away == 0)
    if without != "nobody listens to its pads":
        for k in range(4):
            if k != e:
                for i in range(4):
                    x = s[f"g_eng_{k}_.u_eng.cfg_in{i}"]
                    assume.append(z3.Or(z3.UGE(x, 8), z3.Extract(0, 0, z3.LShR(away, z3.ZeroExt(3, x))) == 0))
                    assume.append(z3.Or(z3.ULT(x, 16), z3.UGT(x, 20), z3.Extract(0, 0, z3.LShR(away_ui, z3.ZeroExt(5, z3.Extract(2, 0, x)))) == 0))
    pins = [n for n in s if n.startswith("pinsel_")]
    if without != "no inside wires":
        for k in range(4):
            if k != e:
                for i in range(4):
                    x = s[f"g_eng_{k}_.u_eng.cfg_in{i}"]
                    assume.append(z3.Or(z3.ULT(x, 8), z3.UGT(x, 13)))
    if without != "no checksum of its bits":
        assume += [z3.Not(z3.And(bit(s[f"u_crc{k}.cfg"], 6) == 1, z3.Extract(8, 7, s[f"u_crc{k}.cfg"]) == e)) for k in (0, 1)]
    solve = z3.SolverFor("QF_BV")
    solve.add(*assume, s["u_se.bus_req"] == 1, s["rd1"] == 1, high["u_se.bus_req"] == 0)
    assert solve.check() == z3.sat, "the assumptions exclude everything"
    for n in sorted(r.next):
        if n not in theirs and n not in loose:
            hold(n, r.next[n] == b(r.next[n]), assume)
    for i, t in enumerate(related((then, lambda n: b(r.next[n])))):
        hold(f"relation {i}", t, assume)
    # the word that a read will find: the address was the same, and nobody wrote it in the meantime but both
    for k in range(4):
        if k != e:
            st = f"g_store_{k}_.u_store."
            on = [x(r.outputs[st + "we"]) == 1 for x in (lambda t: t, b)]
            hold(st, on[0] == on[1], assume)
            for f in ("waddr", "wdata"):
                hold(st + f, z3.Implies(on[0], r.outputs[st + f] == b(r.outputs[st + f])), assume)
            busy = z3.And(s["rd1"] == 1, s["rd_by_sec1"] == 0, s["rd_bank1"] == 1, z3.Extract(6, 5, s["bank_raddr"]) == k)
            hold(st + 'raddr', z3.Implies(z3.Or(s[f"g_eng_{k}_.u_eng.run"] == 1, busy), r.outputs[st + "raddr"] == b(r.outputs[st + "raddr"])), assume)
    for i, n in enumerate(sorted(pins, key=lambda n: int(n.split("_")[1]))):
        other = z3.Not(z3.And(z3.Extract(3, 2, s[n]) == e, bit(s[n], 4) == 1))
        for o, at in ((("uio_out", i), ("uio_oe", i)) if i < 8 else (("uo_out", i - 8),)):
            t = bit(r.outputs[o], at)
            hold(o + str(at), z3.Implies(other, t == b(t)), assume)
    for at in (6, 7):
        t = bit(r.outputs["uo_out"], at)
        hold("uo_out", t == b(t), assume)
    return 0


def controls(src, e, rule):
    try:
        apart(src, e, without=rule)
    except Counterexample:
        return 0
    raise Counterexample(f"still apart without '{rule}': the proof is too weak")


def same(src, old):
    """Nobody has started the second one: its registers rest, and every other register and pin does what the old chip's does, also if somebody reads its register"""
    a, b = load(old, MEMORIES), load(src, MEMORIES)
    s = b.state
    rests = lambda x: [x(n) == 0 for n in ("se_run", "se_rst_req", "u_se.bus_req", "u_se.state", "u_se.halted", "u_se.pc", "se_entry")] + [
        z3.Not(z3.And(x("rd1") == 1, x("rd_by_sec1") == 1)), z3.Not(z3.And(x("rd2") == 1, x("rd_by_sec2") == 1))]
    host = s["u_host.bus_req"] == 1
    f = lambda n: z3.If(host, s["u_host.bus_" + n], s["u_be.bus_" + n])
    start = z3.And(s["u_host.bus_req"] | s["u_be.bus_req"] == 1, f("we") == 1, z3.Extract(15, 14, f("addr")) == 2, z3.Extract(7, 0, f("addr")) == 0xB4, bit(f("wdata"), 15) == 1)
    assume = [*rests(lambda n: s[n]), z3.Not(start)]
    assert set(a.next) <= set(b.next), "the old chip has a register that the new one lacks"
    for n in sorted(a.next):
        hold(n, a.next[n] == b.next[n], assume)
    for n in a.outputs:
        hold(n, a.outputs[n] == b.outputs[n], assume)
    for k, t in enumerate(rests(lambda n: b.next[n])):
        hold(f"rests {k}", t, assume)
    return 0


def second_wins(src):
    """A chip in which the second one gets the bus first must fail"""
    d = tempfile.mkdtemp()
    try:
        for f in os.listdir(src):
            if f.endswith(".v"):
                shutil.copy(os.path.join(src, f), d)
        t = open(os.path.join(d, "project.v")).read()
        new = t.replace("se_gnt = se_req & ~h_req & ~be_req", "se_gnt = se_req & ~h_req").replace("be_gnt = be_req & ~h_req;", "be_gnt = be_req & ~h_req & ~se_req;")
        assert new.count("~se_req;") == 1 and "~h_req & ~be_req" not in new.split("se_gnt")[1][:40]
        open(os.path.join(d, "project.v"), "w").write(new)
        try:
            apart(d, 3)
        except Counterexample:
            return 0
    finally:
        shutil.rmtree(d)
    raise Counterexample("a chip in which the second one goes first passes")


if __name__ == "__main__":
    a = p.parse_args()
    src = os.path.abspath(a.src)
    load(src, MEMORIES)
    jobs = [(f"with engine {e}: no trace of the second program anywhere else", apart, (src, e)) for e in range(4)]
    jobs += [(f"control: without '{c}' there is one", controls, (src, 3, c)) for c in RULES]
    jobs += [("control: a chip in which the second one goes first", second_wins, (src,))]
    jobs += [("nobody starts it: the chip without it, clock for clock", same, (src, os.path.abspath(a.old)))]
    sys.exit(0 if run_jobs(jobs, a.jobs) else 1)
