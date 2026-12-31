"""python granted/world.py [src]: what our proofs assume about the chip's own registers, proved.

prove/, atonce/ and order/ begin at "any state", but leave out some that can't be: a queue with 5 to 7 words, a queue that is empty and has a level, a fetch from
somewhere else than the program counter, a load that nobody waits for. That these can't be was
said, not shown. Here it is shown by induction on the whole chip: true after a reset, and if true on one clock, then on the next, whatever comes in."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from prove.top import MEMORIES, load  # noqa: E402

FETCH, FETCH_WAIT, EXECUTE, BUS, BUS_WAIT = range(5)
WRONG = "a queue never holds more than 3 words"         # the control


def claims(s):
    """name -> what is said to hold in every state `s` (name of a register -> term)"""
    queues = sorted(n[:-4] for n in s if n.endswith(".cnt") and n[:-4] + ".rp" in s)
    assert len(queues) == 10, queues
    be = lambda n: s["u_be." + n]
    fetch, own = be("state") == FETCH, lambda k: z3.And(s[f"rd{k}"] == 1, s[f"rd_by_be{k}"] == 1)
    return {
        "a queue holds 0 to 4 words": z3.And(*(z3.ULE(s[q + ".cnt"], 4) for q in queues)),
        "it fetches from its program counter": z3.Implies(z3.And(fetch, be("bus_req") == 1), z3.And(be("bus_we") == 0, be("bus_addr") == z3.ZeroExt(7, be("pc")))),
        "it is in one of its six states": z3.ULE(be("state"), 5),
        "while it waits for a word there is one on the way, and only one": z3.Implies(z3.Or(be("state") == FETCH_WAIT, be("state") == BUS_WAIT), own(1) != own(2)),
        "a load of its own that nobody waits for is left over from a reset, and gone before the next word comes": z3.And(
            z3.Implies(own(1), z3.Or(be("state") == FETCH_WAIT, be("state") == BUS_WAIT, z3.And(fetch, be("bus_req") == 0))),
            z3.Implies(own(2), z3.Or(be("state") == FETCH_WAIT, be("state") == BUS_WAIT, fetch))),
        "it asks for nothing while it waits or works": z3.Implies(z3.Or(*(be("state") == k for k in (FETCH_WAIT, EXECUTE, BUS_WAIT, 5))), be("bus_req") == 0),
        "never two loads at a time": z3.Not(z3.And(own(1), own(2))),
        "no store while it waits for a word": z3.Implies(be("state") == BUS, be("bus_req") == 1),
    }


def always(src, name, wrong=False):
    r = load(src, MEMORIES)
    now, then = claims(r.state), claims(r.next)
    given = list(now.values())
    if wrong:
        three = lambda s: z3.And(*(z3.ULE(v, 3) for n, v in s.items() if n.endswith(".cnt") and n[:-4] + ".rp" in s))
        now[name], then[name] = three(r.state), three(r.next)
        given.append(now[name])
    valid(then[name], given)
    valid(z3.substitute(then[name], (r.state["rst"], z3.BitVecVal(1, 1))))
    return 0


def control(src):
    try:
        always(src, WRONG, wrong=True)
    except Counterexample:
        return 0
    raise Counterexample("three words would be enough: the proof is too weak")


def jobs(src):
    load(src, MEMORIES)
    return [(n, always, (src, n)) for n in claims(load(src, MEMORIES).state)] + [(f"control: '{WRONG}' is refused", control, (src,))]


if __name__ == "__main__":
    src = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "../../src"))
    sys.exit(0 if run_jobs(jobs(src)) else 1)
