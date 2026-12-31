"""python alone/proofs.py. From every state of the chip:

  resets    a reset leaves the new registers so that nothing happens until the pins or a program ask for it
  old       as long as nobody asks, the chip does what the chip that we have does, on every clock and every pin
  asks      only the two pins at the end of a reset, or a write to BOOT, begin it
  starts    nothing waits for the end of an image and is started, unless the image ended right
  deaf      while the flash is read, and until CS_n was high afterwards, the pins of the host's port do nothing

Controls: each promise fails when its condition is left out."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from prove.top import MEMORIES, load  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.path.join(HERE, "../../src")
A = "u_alone."
QUIET = {"busy": 0, "again": 0, "hold": 0, "ok": 0, "start": 0, "f_on": 0, "f_csn": 1}      # nobody has asked since the reset
FREE = {"ask", "lead", "cnt", "image", "crc", "words", "what", "f_sck", "f_out"}  # may hold anything


def pins(s):
    return s["ui_s2"]


def strapped(s):
    return z3.And(s[A + "ask"] == 1, z3.Extract(7, 6, pins(s)) == 2)


def writes(r, reg):
    s = r.state
    we = z3.If(s["u_host.bus_req"] == 1, s["u_host.bus_we"], s["u_be.bus_we"]) == 1
    addr = z3.If(s["u_host.bus_req"] == 1, s["u_host.bus_addr"], s["u_be.bus_addr"])
    return z3.And(z3.Or(s["u_host.bus_req"] == 1, s["u_be.bus_req"] == 1), we, z3.Extract(15, 14, addr) == 2, z3.Extract(7, 0, addr) == reg)


def quiet(s):
    return [s[A + n] == v for n, v in QUIET.items()]


def resets():
    r = load(SRC, MEMORIES)
    new = {n for n in r.next if n.startswith(A)}
    assert new == {A + n for n in set(QUIET) | FREE}, new
    valid(z3.And([r.subst(r.next[A + n], {"rst_in": 1}) == v for n, v in QUIET.items()]))
    return 0


def old(asked=False):
    """New and old chip in any state that they share"""
    a, b = load(OLD, MEMORIES), load(SRC, MEMORIES)
    s = b.state
    known = quiet(s) + [z3.Not(strapped(s)), z3.Not(writes(b, 0xBC))] * (not asked)
    assert set(a.outputs) == set(b.outputs) and not set(a.next) - set(b.next)
    for n in sorted(a.next):
        valid(a.next[n] == b.next[n], known)
    for n in sorted(a.outputs):
        valid(a.outputs[n] == b.outputs[n], known)
    valid(z3.And([z3.Or(b.next[A + n] == v, s["rst_in"] == 1) for n, v in QUIET.items()]), known)     # and it stays like that
    return 0


def asks(pin=True, write=True):
    r = load(SRC, MEMORIES)
    s, n = r.state, r.next
    why = [z3.And(strapped(s), s[A + "busy"] == 0)] * pin + [writes(r, 0xBC)] * write
    valid(z3.Implies(z3.And(s[A + "busy"] == 0, n[A + "busy"] == 1), z3.Or(why)))
    valid(z3.Implies(z3.And(s[A + "ask"] == 0, n[A + "ask"] == 1), s["rst_in"] == 1))         # the pins count only after a reset
    return 0


def starts(right=True):
    r = load(SRC, MEMORIES)
    s, n = r.state, r.next
    good = z3.And(s[A + "ok"] == 1, s[A + "busy"] == 1, s["u_host.cmd"] == (0x0F if right else 0x0E))
    valid(z3.Implies(n[A + "start"] != 0, good))
    # unless bits 15 and 14 are set, a write of G_CTRL while the flash is read starts nothing by itself
    late = [writes(r, 0x80), s[A + "busy"] == 1, s[A + "start"] == 0, s["be_run"] == 0]
    data = z3.If(s["u_host.bus_req"] == 1, s["u_host.bus_wdata"], s["u_be.bus_wdata"])
    valid(z3.And(n["g_start"] == 0, n["be_run"] == 0), late + [z3.Extract(15, 14, data) != 3] * right)
    # ok is lost for good with the first wrong block: only the end of a right block sets it
    valid(z3.Implies(z3.And(s[A + "ok"] == 0, n[A + "ok"] == 1), z3.And(s[A + "crc"] == 0, s[A + "cnt"] == 2047, s[A + "lead"] == 0, s[A + "busy"] == 1)))
    valid(z3.Implies(z3.And(s[A + "cnt"] == 2047, s[A + "lead"] == 0, s[A + "busy"] == 1, s[A + "crc"] != 0), n[A + "busy"] == 0))
    return 0


def deaf(hold=True):
    """Two chips that differ only in what the host's three pins say"""
    r = load(SRC, MEMORIES)
    s, n = r.state, r.next
    other = z3.BitVec("other", 8)
    known = [z3.Extract(4, 0, other) == z3.Extract(4, 0, pins(s)), s["rst_in"] == 0, s[A + "ask"] == 0,
             z3.If(s[A + "busy"] == 1, True, z3.And(z3.Or(s[A + "hold"] == 1, not hold), z3.Extract(6, 6, other) == 0, z3.Extract(6, 6, pins(s)) == 0))]
    for x in sorted(n):
        if x.startswith("u_host.") and x != "u_host.sck_d":
            valid(n[x] == r.subst(n[x], {"ui_s2": other}), known)
    return 0


def fails(job, kw):
    try:
        job(**kw)
    except Counterexample:
        return 0
    raise AssertionError(f"{job.__name__}: no counterexample without its condition")


def jobs():
    return [(j.__name__, j, ()) for j in (resets, old, asks, starts, deaf)] + [
        (f"control {j.__name__} {kw}", fails, (j, kw))
        for j, kw in ((old, {"asked": True}), (asks, {"pin": False}), (asks, {"write": False}), (starts, {"right": False}), (deaf, {"hold": False}))]


if __name__ == "__main__":
    load(OLD, MEMORIES), load(SRC, MEMORIES)
    sys.exit(not run_jobs(jobs()))
