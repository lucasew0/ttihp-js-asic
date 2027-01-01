"""Proof: the engine's queue keeps every word, in order -- it is a faithful FIFO.

The bit-engines and the byte-engine all hand words to each other and to the host through braavos_fifo,
a four-deep circular queue with first-word-fall-through. Idea 128 (astir) proved the bit-engine keeps
stepping while treating this queue as an adversary -- its empty/full/data were free inputs, so the
progress proof held whatever the queue did. This closes the other half: that the queue itself loses
nothing, invents nothing, and keeps the order, so the two together cover the whole path.

The queue is modelled the textbook way. Its contents are the `cnt` words at mem[rp], mem[rp+1], ...
(indices mod 4); entry(k) is the k-th from the reading end. The one-clock lemmas below show every
move is exactly a queue move and nothing else:
  * the count stays in 0..4 and reset empties it;
  * the flags and level tell the truth (empty, full, level == cnt), and the read data is the head;
  * a push when full and a pop when empty change nothing (no overflow, no underflow);
  * a push alone appends wdata at the tail and leaves the existing words where they were;
  * a pop alone drops the head and shifts the rest down by one;
  * a push and a pop together drop the head and append the tail in the same clock.
Append-at-tail and drop-from-head with the head always readable *is* a queue, so by induction order is
kept and no word is lost or duplicated. Proved on the base chip (src/); the controls in test_intact.py
plant an overflow, an underflow, a skipped read pointer, a misplaced write, a wrong head and a wrong
level, and each makes the matching lemma fail.
"""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "src")
TOP = "braavos_fifo"
FILE = "braavos_fifo.v"


def load(src=SRC):
    """A leaf module: no submodules to cut."""
    return Rtl([os.path.join(src, FILE)], TOP)


def _sel(mem, idx):
    return z3.If(idx == 0, mem[0], z3.If(idx == 1, mem[1], z3.If(idx == 2, mem[2], mem[3])))


def _entry(rp, mem, k):
    """The k-th word from the reading end: mem[(rp + k) mod 4]."""
    return _sel(mem, rp + z3.BitVecVal(k, 2))


def lemmas(r):
    S, N, I, O = r.state, r.next, r.inputs, r.outputs
    rp, cnt = S["rp"], S["cnt"]
    mem = [S[f"mem{i}"] for i in range(4)]
    nmem = [N[f"mem{i}"] for i in range(4)]
    nrp, ncnt = N["rp"], N["cnt"]

    def cur(k):
        return _entry(rp, mem, k)

    def nxt(k):
        return _entry(nrp, nmem, k)

    B = [I["rst"] == 0]
    push_only = [I["push"] == 1, I["pop"] == 0]
    pop_only = [I["pop"] == 1, I["push"] == 0]

    lem = {
        # The count never leaves 0..4, and reset empties the queue.
        "count_in_range": (z3.ULE(ncnt, 4), B + [z3.ULE(cnt, 4)]),
        "reset_empties": (z3.And(ncnt == 0, nrp == 0), [I["rst"] == 1]),
        # The flags and level are the truth about the count, and the read data is the head word.
        "flags_tell_the_truth": (z3.And((O["empty"] == 1) == (cnt == 0), (O["full"] == 1) == (cnt == 4), O["level"] == cnt), []),
        "read_data_is_the_head": (O["rdata"] == cur(0), []),
        # A push when full and a pop when empty change nothing at all.
        "no_overflow": (z3.And(ncnt == cnt, *[nmem[i] == mem[i] for i in range(4)], nrp == rp),
                        B + [I["push"] == 1, I["pop"] == 0, cnt == 4]),
        "no_underflow": (z3.And(ncnt == cnt, nrp == rp), B + [I["pop"] == 1, I["push"] == 0, cnt == 0]),
        # Counts move by exactly the push and the pop.
        "push_only_counts_up": (ncnt == cnt + 1, B + push_only + [z3.ULT(cnt, 4)]),
        "pop_only_counts_down": (z3.And(ncnt == cnt - 1, nrp == rp + 1), B + pop_only + [z3.UGT(cnt, 0)]),
        "push_and_pop_hold_count": (z3.And(ncnt == cnt, nrp == rp + 1),
                                    B + [I["push"] == 1, I["pop"] == 1, z3.UGT(cnt, 0), z3.ULT(cnt, 4)]),
    }

    # A push alone appends wdata at the tail and leaves the existing words in place.
    for k in range(4):
        lem[f"push_appends_at_{k}"] = (nxt(k) == I["wdata"], B + push_only + [cnt == k])
    for k in range(3):  # k < cnt < 4, so k reaches 2
        lem[f"push_keeps_entry_{k}"] = (nxt(k) == cur(k), B + push_only + [z3.ULT(cnt, 4), z3.ULT(z3.BitVecVal(k, 3), cnt)])
    # A pop alone drops the head and shifts the rest down by one.
    for k in range(3):
        lem[f"pop_shifts_entry_{k}"] = (nxt(k) == cur(k + 1), B + pop_only + [z3.ULT(z3.BitVecVal(k + 1, 3), cnt)])
    # A push and a pop together: drop the head, append the tail, same clock.
    for k in range(2):  # k + 1 < cnt < 4, so k reaches 1
        lem[f"both_shifts_entry_{k}"] = (nxt(k) == cur(k + 1),
                                         B + [I["push"] == 1, I["pop"] == 1, z3.ULT(cnt, 4), z3.ULT(z3.BitVecVal(k + 1, 3), cnt)])
    for k in range(1, 4):
        lem[f"both_appends_when_cnt_{k}"] = (nxt(k - 1) == I["wdata"], B + [I["push"] == 1, I["pop"] == 1, cnt == k])
    return lem


def prove_all(r):
    held = []
    for name, (claim, assume) in lemmas(r).items():
        valid(claim, assume=assume)
        held.append(name)
    return held


def check(name, r):
    claim, assume = lemmas(r)[name]
    try:
        valid(claim, assume=assume)
        return True
    except Counterexample:
        return False
