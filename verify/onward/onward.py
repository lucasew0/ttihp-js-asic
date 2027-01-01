"""Proof: the byte-engine always GOES ON -- it never silently stalls.

The block-level proofs in prove/ show what each instruction *does* (one clock from any state
agrees with model.byte_engine). Because the model tracks the phase, the full equivalence proof
(`python -m prove --only byte`) already refutes a wrong next-phase, including the stalls planted in
the controls here. What no proof states is *progress* as a property in its own right: that a running
engine keeps retiring instructions instead of sitting forever in a transient state, and within how
many clocks -- independent of trusting the model itself to go on. That is the gap this fills, and
progress is exactly what only fuzzing (undo, feeder) had ever reached, never a proof.

The byte-engine is the six-state machine S_FETCH(0) S_FWAIT(1) S_EXEC(2) S_MEM(3) S_MWAIT(4)
S_WAITEV(5). The only states that may legitimately persist are:
  * a HALTED fetch (op HALT set hlt; the engine is meant to be stopped),
  * a fetch/fwait/mem/mwait blocked on a bus that has not answered yet (bounded by the arbiter --
    its responsibility, not the engine's), and
  * S_WAITEV with its awaited event absent ((events & i8) == 0) -- an intended wait.
The one-step lemmas below prove each edge. `no_silent_stall` puts them together, but only under a
*responsive bus*: given a grant and a read answer every clock and no legitimate event-wait, a
running, non-halted engine advances (state changes, PC advances, or it raises a fresh bus request)
in one clock. That hypothesis is generous -- handed an answer every clock, a fault that waits for a
read it never asked for looks alive. So it is a sanity net, not the whole story. within.py closes
the engine with the *real* arbiter of project.v (the host wins the bus; a read answer comes two
clocks after a grant and only then) and proves the true statement: a running engine retires an
instruction at least every BOUND clocks, and that bound is tight. Start there for the real guarantee.

Proved on the base chip (src/). The controls in test_onward.py plant a frozen S_EXEC and a broken
S_WAITEV wake; each must make the matching lemma FAIL, so the proof is known to bite. On the clock
-gated variant (idea 107 `asleep`) the same lemmas (and within.py) hold, and each of the six lines
of the gate's `live` condition, left out, is caught -- the documented `slept` liveness concern.
"""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "src")
TOP = "braavos_byte_engine"
FILE = "braavos_byte_engine.v"

# state encoding (localparam in braavos_byte_engine.v)
S_FETCH, S_FWAIT, S_EXEC, S_MEM, S_MWAIT, S_WAITEV = range(6)


def load(src=SRC):
    """The byte-engine is a leaf module: no submodules to cut."""
    return Rtl([os.path.join(src, FILE)], TOP)


def lemmas(r):
    """name -> (claim, assumptions). Each is a one-clock property of the RTL block."""
    S, N, I = r.state, r.next, r.inputs
    st, nst = S["state"], N["state"]
    i8 = z3.Extract(7, 0, S["ir"])
    no_event = (I["events"] & i8) == 0          # S_WAITEV's awaited event is absent
    rst0 = [I["rst"] == 0]
    # the engine "moved" this clock: state changed, PC advanced, or a fresh bus request went up
    moved = z3.Or(nst != st, N["pc"] != S["pc"], z3.And(S["bus_req"] == 0, N["bus_req"] == 1))
    not_legit_wait = z3.Not(z3.And(st == S_WAITEV, no_event))
    legal = z3.ULE(st, S_WAITEV)                 # one of the six defined states
    return {
        # The state register never leaves its six legal codes: from a legal state the next is legal,
        # and reset starts at S_FETCH, so codes 6 and 7 are unreachable. (Needed so the progress
        # theorem may assume a legal state; the RTL's 3-bit reg would otherwise admit a phantom
        # "default" state that the machine can never actually be in.)
        "state_always_legal": (z3.ULE(nst, S_WAITEV), rst0 + [legal]),
        # S_EXEC is unconditional: it always leaves in exactly one clock, never loops on itself.
        "exec_advances": (nst != S_EXEC, rst0 + [st == S_EXEC]),
        # S_WAITEV wakes the clock after its event arrives -- the heart of the `slept` concern.
        "waitev_wakes": (nst == S_FETCH, rst0 + [z3.And(st == S_WAITEV, z3.Not(no_event))]),
        # ...and waits only while the event is genuinely absent (an intended rest, not a stall).
        "waitev_holds_only_without_event": (nst == S_WAITEV, rst0 + [z3.And(st == S_WAITEV, no_event)]),
        # A running, non-halted fetch that was not just granted always asks for its instruction:
        # it never sits idle with the bus free.
        "running_fetch_requests": (
            N["bus_req"] == 1,
            rst0 + [z3.And(st == S_FETCH, I["run"] == 1, S["hlt"] == 0,
                           z3.Not(z3.And(S["bus_req"] == 1, I["bus_gnt"] == 1)))],
        ),
        # A halted fetch raises no request -- the one idle the engine is allowed.
        "halted_fetch_is_idle": (N["bus_req"] == 0, rst0 + [z3.And(st == S_FETCH, S["hlt"] == 1)]),
        # Each bus-blocked state leaves the moment its bus condition is met.
        "fetch_granted_advances": (nst == S_FWAIT, rst0 + [z3.And(st == S_FETCH, S["bus_req"] == 1, I["bus_gnt"] == 1)]),
        "fwait_on_valid": (z3.And(nst == S_EXEC, N["pc"] == S["pc"] + 1),
                           rst0 + [z3.And(st == S_FWAIT, I["bus_rvalid"] == 1)]),
        "mem_on_grant": (nst != S_MEM, rst0 + [z3.And(st == S_MEM, I["bus_gnt"] == 1)]),
        "mwait_on_valid": (nst == S_FETCH, rst0 + [z3.And(st == S_MWAIT, I["bus_rvalid"] == 1)]),
        # The whole property in one claim: responsive bus + not a legitimate event-wait => it moves.
        "no_silent_stall": (
            moved,
            rst0 + [legal, I["run"] == 1, S["hlt"] == 0, I["bus_gnt"] == 1, I["bus_rvalid"] == 1, not_legit_wait],
        ),
    }


def prove_all(r):
    """Prove every lemma; return the names that held. Raises Counterexample on the first that fails."""
    held = []
    for name, (claim, assume) in lemmas(r).items():
        valid(claim, assume=assume)
        held.append(name)
    return held


def check(name, r):
    """True if the single lemma `name` holds on this RTL, False if a counterexample exists."""
    claim, assume = lemmas(r)[name]
    try:
        valid(claim, assume=assume)
        return True
    except Counterexample:
        return False
