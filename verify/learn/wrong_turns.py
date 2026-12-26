"""How many wrong turns in the JTAG target's state table does each test see?

    python learn/wrong_turns.py [part] [parts]

Each of the 32 arrows of the state diagram is pointed at each of the 15 wrong states, one at a time."""

import copy
import random
import sys

if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("/learn/", 1)[0])
from learn import machine as M  # noqa: E402
from learn.tap import Chip, TDI, jtag, jtag_fw  # noqa: E402

STATES = jtag.STATES


def turn(state, tms, to):
    """Patch of the SRAM image: the table is its last 16 rows of {edge, next for 0, next for 1, arrival}."""
    def patch(image):
        table = len(image) - 4 * len(STATES)
        at = table + 4 * STATES.index(state) + 1 + tms
        assert image[at] == table + 4 * STATES.index(jtag.NEXT[state][tms])
        image[at] = table + 4 * STATES.index(to)
    return patch


ALL = [(s, x, to) for s in STATES for x in (0, 1) for to in STATES if to != jtag.NEXT[s][x]]


def random_walk(seed=5, clocks=300):
    """The steps of test_jtag_target_random_walk."""
    rng, steps, state = random.Random(seed), jtag.reset(), "IDLE"
    for _ in range(clocks):
        tms = int(rng.random() < (0.1 if state == "SELECT-IR" else 0.45))
        state = jtag.NEXT[state][tms]
        steps.append((tms, rng.getrandbits(1)))
    return steps + jtag.reset() + jtag.scan("DR", jtag.bits(0x0F0F0F0F, 32))


def ask(chip, steps):
    chip.reset()
    out = []
    for tms, tdi in steps:
        chip.tdi = TDI * tdi
        out.append((tms, tdi, chip.step(tms)))
    return out


def model(steps):
    tap = jtag.Tap(jtag_fw.IDCODE, user=0x5AA5)
    return [(tms, tdi, tap.step(tms, tdi)) for tms, tdi in steps]


def scans(steps):
    return [(s.kind, s.tdi, s.tdo) for s in jtag.decode(steps)]


# Inputs of the state machine: TMS 0, TMS 1, and a whole scan that selects the writable register, which
# TDI held at one level cannot do. TDI leaves its level only for the instruction itself: a reset in the middle
# of a data scan would otherwise shift in the other level, and the register would take any of 65,536 values
def letters(tdi):
    select = [(1, tdi)] * 5 + [(0, tdi)] * 2 + jtag.scan("IR", jtag.bits(0xA, 4))
    return [(0, tdi)], [(1, tdi)], select


def say(tap, steps):
    return tuple(tap.step(tms, tdi) for tms, tdi in steps)


def complete(tdi):
    """[(steps, answers)] for every test of the standard's machine with TDI held at `tdi`."""
    spell = letters(tdi)
    m = M.written(jtag.Tap(jtag_fw.IDCODE, user=0x5AA5), lambda t, x: say(t, spell[x]), copy.deepcopy, len(spell))
    return m, [([s for x in w for s in spell[x]], [o for part in M.answers(m, w) for o in part]) for w in M.complete_tests(m)]


def passes(chip, steps, want):
    """Stops at the first wrong TDO."""
    chip.reset()
    for (tms, tdi), o in zip(steps, want):
        chip.tdi = TDI * tdi
        if chip.step(tms) != o:
            return False
    return True


def plan(tests):
    """[(resume at this depth, steps, answers, depths to keep)]: tests in order, so that a shared start runs once."""
    tests = sorted(tests)
    shared = [0]
    for (a, _), (b, _) in zip(tests, tests[1:]):
        n = 0
        while n < min(len(a), len(b)) and a[n] == b[n]:
            n += 1
        shared.append(n)
    out = []
    for i, (steps, want) in enumerate(tests):
        keep, low = set(), len(steps) + 1
        for n in shared[i + 1:]:
            low = min(low, n)
            if low <= shared[i]:
                break
            keep.add(low)
        out.append((shared[i], steps, want, keep))
    return out


def passes_all(chip, planned):
    chip.reset()
    kept = [(0, chip.fresh)]
    for start, steps, want, keep in planned:
        while kept[-1][0] > start:
            kept.pop()
        assert kept[-1][0] == start
        chip.b.sim.restore(kept[-1][1])
        for i in range(start, len(steps)):
            chip.tdi = TDI * steps[i][1]
            if chip.step(steps[i][0]) != want[i]:
                return False
            if i + 1 in keep:
                kept.append((i + 1, chip.b.sim.snapshot()))
    return True


if __name__ == "__main__":
    part, parts = (int(a) for a in sys.argv[1:3]) if len(sys.argv) > 2 else (0, 1)
    walk, long = random_walk(), random_walk(seed=6, clocks=30000)
    want, want_long = model(walk), [o for *_, o in model(long)]
    suites = [plan(complete(t)[1]) for t in (0, 1)]
    checks = {
        "random walk, 300 clocks, scans compared": lambda c: scans(ask(c, walk)) == scans(want),
        "random walk, 300 clocks, every TDO compared": lambda c: passes(c, walk, [o for *_, o in want]),
        "random walk, 30,000 clocks, every TDO compared": lambda c: passes(c, long, want_long),
        "complete tests": lambda c: all(passes_all(c, s) for s in suites),
    }
    good = Chip()
    for name, ok in checks.items():
        assert ok(good), name
    for state, tms, to in ALL[part::parts]:
        chip = Chip(patch=turn(state, tms, to))
        print(state, tms, to, *(int(not ok(chip)) for ok in checks.values()), flush=True)
