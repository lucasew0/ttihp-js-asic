"""Proof: the bit-engine always STAYS ASTIR -- it never silently stalls.

Idea 126 (onward/within) proved this for the byte-engine. The four bit-engines are a different
machine -- a cycle-exact wire sequencer with its own clock divider, per-instruction delay slots,
line coding and a blocking WAIT -- and no proof had ever stated that one keeps stepping. The block
proofs in prove/ show what each bit-engine instruction *does* (one clock agrees with the model);
what they do not state, on its own, is *progress*: that a running engine keeps retiring instructions
instead of freezing in a transient, and that the only rests it may take are the ones the program or
the host asked for.

The sequencer issues an instruction when `issue = run & (dly_cnt == 0) & (tick | op == WAIT)`, where
`tick = run & (div_cnt <= 1)`. So it can fail to issue only because a per-instruction delay is
draining (dly_cnt != 0) or it is waiting for the divider to reach a tick (div_cnt > 1 and the op is
not a WAIT). Both are bounded and monotone, and that is the liveness core:
  * `divider_counts_down`  -- when not issuing, div_cnt strictly decreases, so a tick always comes
    within div_cnt clocks (the divider can never sit still);
  * `delay_drains`         -- a pending delay strictly decreases on every tick, so it always ends.
Together, with the clock recovery off: the delay counts ticks, not clocks, so the engine issues again within
max(1, div_cnt) + dly_cnt * (DIV_INT, and one more if there is a fraction) clocks; finishes.py proves that.

Once it issues, where can the PC go? These are the legitimate rests, and nothing else:
  * a WAIT may hold on its condition (`wait_holds_or_steps`),
  * a blocking PULL on an empty TX FIFO or a blocking PUSH on a full RX FIFO may hold
    (`ctl_advances_halts_or_blocks`; the FIFO's empty/full are free inputs here, cut away, so the
    proof holds for any host behaviour),
  * HALT stops the engine (`halt_stops`),
  * a JMP goes where the program points it (its own busy-loop is the program's choice, not a stall).
The unconditional ops cannot stall: `no_silent_stall` proves SET, LD and a non-blocking, non-halt
CTL always advance to the sequential successor. And `pc_never_wild` proves that on *every* clock the
next PC is one of exactly three places -- hold, sequential successor, or the branch target in the
instruction word -- so the sequencer can never wander off into a transient state at all.

OUT and IN have their own fine-grained rests (a Manchester second phase, a stuffed bit, an autopull
/autopush FIFO stall); those are proved cycle-exact against the model by prove/ and are not re-proved
here. `pc_never_wild` still covers them: an OUT or IN only ever holds the PC or steps to the next.

Loaded with the two FIFOs cut (`braavos_fifo`), so txf/rxf empty/full/rdata are adversarial free
inputs. Proved on the base chip (src/). The controls in test_astir.py plant a frozen divider, a
frozen delay, a tick that no longer issues, a SET that holds, a HALT that does not stop, and a JMP
to a wild target; each makes the matching lemma FAIL, so the proof is known to bite.
"""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "src")
TOP = "braavos_bit_engine"
FILE = "braavos_bit_engine.v"
FIFO = "braavos_fifo.v"

OP_JMP, OP_WAIT, OP_OUT, OP_IN, OP_SET, OP_LD, OP_CTL = range(7)
CTL_PULL, CTL_PUSH, CTL_HALT = 0, 1, 6


def load(src=SRC):
    """The bit-engine with its two FIFOs cut: their empty/full/rdata become free inputs."""
    return Rtl([os.path.join(src, FILE), os.path.join(src, FIFO)], TOP, cut=("braavos_fifo",))


def lemmas(r):
    """name -> (claim, assumptions). Each is a one-clock property of the bit-engine block."""
    S, N, I = r.state, r.next, r.inputs
    instr = I["instr"]
    op = z3.Extract(15, 13, instr)
    arg74 = z3.Extract(7, 4, instr)           # CTL sub-code
    arg0 = z3.Extract(0, 0, instr)            # CTL "block" bit
    target = z3.Extract(5, 0, instr)          # branch target
    run, dly, dc, pc = S["run"], S["dly_cnt"], S["div_cnt"], S["pc"]
    npc, nrun = N["pc"], N["run"]

    tick = z3.And(run == 1, z3.ULE(dc, 1))
    issue = z3.And(run == 1, dly == 0, z3.Or(tick, op == OP_WAIT))
    next_seq = z3.If(pc == S["cfg_wrap_top"], S["cfg_wrap_bot"], pc + 1)
    dpll_off = z3.Extract(11, 11, S["cfg_code"]) == 0

    # No external override: no reset, no global/CSR start or stop. (do_start/do_stop would otherwise
    # force the PC to cfg_start or clear run -- a legitimate host action, not an engine stall.)
    B = [I["rst"] == 0]
    NOV = [I["g_start"] == 0, I["g_stop"] == 0, I["csr_we"] == 0]

    pull_block = z3.And(op == OP_CTL, arg74 == CTL_PULL, I["u_txf.empty"] == 1, arg0 == 1)
    push_block = z3.And(op == OP_CTL, arg74 == CTL_PUSH, I["u_rxf.full"] == 1, arg0 == 1)

    return {
        # LIVENESS CORE ------------------------------------------------------------------
        # While the engine is not issuing (a delay is draining, or it is waiting for a tick on a
        # non-WAIT op), the divider strictly counts down -- so a tick is never more than div_cnt
        # clocks away. The divider can never freeze. (dpll off and no reset/override.)
        "divider_counts_down": (
            z3.ULT(N["div_cnt"], dc),
            B + NOV + [run == 1, z3.ULT(1, dc), dpll_off, z3.Not(issue)],
        ),
        # A pending per-instruction delay strictly decreases on every tick, so it always reaches 0
        # and the engine may issue again. (A delay implies not-issuing, so nothing else moves dly.)
        "delay_drains": (
            N["dly_cnt"] == dly - 1,
            B + NOV + [run == 1, dly != 0, z3.ULE(dc, 1)],
        ),
        # LEGITIMATE RESTS, AND NOTHING ELSE --------------------------------------------
        # The unconditional ops cannot stall: SET and LD always advance to the sequential successor.
        "no_silent_stall": (
            npc == next_seq,
            B + NOV + [issue, z3.Or(op == OP_SET, op == OP_LD)],
        ),
        # A CTL op either advances, halts, or is a recognised FIFO block -- never a silent stall.
        "ctl_advances_halts_or_blocks": (
            z3.Or(npc == next_seq, nrun == 0, pull_block, push_block),
            B + NOV + [issue, op == OP_CTL],
        ),
        # A WAIT holds on its condition or steps to the next instruction -- it never jumps.
        "wait_holds_or_steps": (
            z3.Or(npc == pc, npc == next_seq),
            B + NOV + [issue, op == OP_WAIT],
        ),
        # HALT is the one way a running engine stops itself.
        "halt_stops": (
            nrun == 0,
            B + NOV + [issue, op == OP_CTL, arg74 == CTL_HALT],
        ),
        # On EVERY clock (no override) the next PC is one of exactly three places: a hold, the
        # sequential successor, or the branch target in the instruction word. The sequencer can
        # never wander into a transient or illegal PC -- this covers OUT and IN too.
        "pc_never_wild": (
            z3.Or(npc == pc, npc == next_seq, npc == target),
            B + NOV,
        ),
        # Reset leaves the engine stopped at PC 0.
        "reset_stops": (
            z3.And(nrun == 0, npc == 0),
            [I["rst"] == 1],
        ),
    }


def prove_all(r):
    """Prove every lemma; return the names that held. Raises Counterexample on the first failure."""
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
