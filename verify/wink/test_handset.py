"""The remote of handset.py at the chip's real clock, before the two judges of television.py, which are tested themselves first."""

import multiprocessing
import random
from concurrent.futures import ProcessPoolExecutor

import pytest

import handset as H
import television as T

P = 1e9 / T.CARRIER


def light(message, flash=1 / 3, period=P, start=1e6):
    """a right message as a waveform, or one with a mistake. message: [(periods, light or not)]"""
    wire, t = [(0.0, 0)], start
    for n, on in message:
        for _ in range(n):
            if on:
                wire += [(t, 1), (t + flash * period, 0)]
            t += period
    return wire, t + 1e7


def nec(address, command, burst=21, zero=22, one=64, lead=342, wait=171, turned=255, bits=32, last=True):
    word = address | command << 16 | (command ^ turned) << 24
    out = [(lead, 1), (wait, 0)]
    for k in range(bits):
        out += [(burst, 1), (one if word >> k & 1 else zero, 0)]
    return out + [(burst, 1)] * last


def says(message, **k):
    wire, end = light(message, **k)
    return T.flaws(wire, end) == [], [p[1:3] for p in T.Television(wire).presses()]


RIGHT = [(0xFB04, 0x05)]


def test_both_judges_take_a_right_message():
    for k in (dict(), dict(flash=0.26), dict(period=P * 1.009), dict(period=P * 0.991)):
        assert says(nec(0xFB04, 5), **k) == (True, RIGHT)
    assert says(nec(0xFB04, 5, burst=22, zero=21, one=65)) == (True, RIGHT)


@pytest.mark.parametrize("name,message,how,understood", [
    ("carrier of 36 kHz", nec(0xFB04, 5), dict(period=1e9 / 36000), False),
    ("carrier of 4.3 MHz", nec(0xFB04, 5), dict(period=1e9 / 4.3e6), False),
    ("carrier 2 % off", nec(0xFB04, 5), dict(period=P * 1.02), True),
    ("light for half of a period", nec(0xFB04, 5), dict(flash=0.5), True),
    ("light for a tenth", nec(0xFB04, 5), dict(flash=0.1), True),
    ("light for nine tenths", nec(0xFB04, 5), dict(flash=0.9), False),
    ("bursts 10 % long", nec(0xFB04, 5, burst=24), {}, True),
    ("ones 10 % short", nec(0xFB04, 5, one=57), {}, True),
    ("a short leader", nec(0xFB04, 5, lead=250), {}, False),
])
def test_a_mistake_in_the_light_is_named(name, message, how, understood):
    clean, heard = says(message, **how)
    assert not clean and (heard == RIGHT) == understood


@pytest.mark.parametrize("message", [nec(0xFB04, 5, turned=254), nec(0xFB04, 5, bits=31), nec(0xFB04, 5, bits=33), nec(0xFB04, 5, last=False)])
def test_the_television_refuses_what_is_no_message(message):
    assert RIGHT[0] not in says(message)[1]


def test_a_repeat_counts_only_108_ms_after_something():
    again = [(342, 1), (86, 0), (21, 1)]
    used = sum(n for n, _ in nec(0xFB04, 5))
    for rest, repeats in ((4104 - used, [1]), (3000 - used, [0, 0])):
        wire, _ = light(nec(0xFB04, 5) + [(rest, 0)] + again)
        assert [p[3] for p in T.Television(wire).presses()] == repeats
    assert T.Television(light(again)[0]).presses()[0][1] is None


def test_every_flash_is_looked_at():
    wire, end = light(nec(0xFB04, 5))
    k = next(i for i, x in enumerate(wire) if i > 300 and x[1])
    for broken in (wire[:k] + wire[k + 2:], [*wire[:k + 1], (wire[k][0] + 2000, 0), *wire[k + 2:]], [*wire[:k + 1], (wire[k + 1][0], None), *wire[k + 2:]], wire[:-1]):
        assert T.flaws(broken, end)


# ---- the chip

KEYS = [(H.address(0x04), 0x05), (0x1234, 0xAD), (H.address(0x00), 0x00), (H.address(0xFF), 0xFF)]


def play(job):
    """(steps, how) -> what the judges say. steps: [(ms, buttons that are down)]"""
    steps, how = job
    how = dict(how)
    h = H.Handset(how.pop("keys", KEYS), **how)
    for ms, down in steps:
        h.run(ms, down)
    return T.flaws(h.wire, h.b.ns), [p[1:] for p in T.Television(h.wire).presses()], T.Television(h.wire).presses()


def each(keys):
    return [s for k in range(4) for s in ((40, [k]), (80, []))]


def some(seed):
    r = random.Random(seed)
    return [(r.choice((H.address(r.randrange(256)), r.randrange(65536))), r.randrange(256)) for _ in range(4)]


CHATTER = [(0.3, [2]), (0.4, []), (0.2, [2]), (0.9, []), (0.1, [2]), (0.5, [])]
TOUCH = [(3, []), (3, [0]), (20, [])]                            # the first look at 4.4 ms sees it, the second doesn't
CONTACT = [(97, [0]), (3, []), (56, [0]), (114, [])]            # open at the first of the two looks
TAP = [(30, [0]), (90, [])]
HELD = [(150, [0]), (80, [])]
JOBS = {
    "keys": (each(KEYS), {}), "other keys": (each(KEYS), dict(keys=some(1))),
    "held": ([(345, [1]), (115, [])], {}),
    "chatter": ([*CHATTER, (60, [2]), *CHATTER[::-1], (110, [])], {}),
    "a touch": (TOUCH, {}),
    "a bad contact": (CONTACT, {}), "a bad contact later": ([(102, [0]), (3, []), (51, [0]), (114, [])], {}),
    "another": ([(60, [2]), (110, [0, 2]), (115, [2]), (100, [])], {}),
    "another pin": (TAP, dict(pin=5)),
}
# name: (steps, what is changed). Each has to be seen by one of the judges
FAULTS = {
    "36 kHz": (TAP, dict(tick=round(H.CLOCK * 256 / 36000 / 24))),
    "the clock taken for 532 kHz": (TAP, dict(tick=75)),
    "half light": (TAP, dict(flashes=H.FLASHES.replace("        set l0=0 [7]", "        nop [3]\n        set l0=0 [3]"))),
    "the command isn't turned over": (TAP, dict(change=("        xor r2, r1\n        shli r2, 8", "        mov r2, r1\n        shli r2, 8"))),
    "ones as short as zeros": (TAP, dict(change=(f"        ldi r2, {H.ONE}\n", f"        ldi r2, {H.ZERO}\n"))),
    "fifteen bits": (TAP, dict(change=("        ldi r2, 16\ns1:", "        ldi r2, 15\ns1:"))),
    "the way back lost in a call": (TAP, dict(change=("        ld r7, [r0+LINK]\n", ""))),
    "no closing burst": (TAP, dict(change=(f"end:    ldi r2, {H.BURST}\n        call light\n", "end:    nop\n"))),
    "doesn't wait for the queue": (TAP, dict(change=("        bne full\n", ""))),
    "a full message again instead of the repeat": (HELD, dict(change=("        beq again\n        sub r1, r3\n        beq again", "        beq send\n        sub r1, r3\n        beq send"))),
    "a turn of 95 ms": (HELD, dict(change=(f"send:   li r6, {H.TURN}", "send:   li r6, 3600"))),
    "one look instead of two": (CONTACT, dict(change=("        sub r2, r1\n        beq again\n        sub r1, r3", "        sub r1, r2"))),
    "the button isn't asked twice": (TOUCH, dict(change=("        sub r1, r2\n        bne idle\n", ""))),
}
WANT = {
    "keys": [(a, c, 0) for a, c in KEYS], "other keys": [(a, c, 0) for a, c in some(1)],
    "held": [(*KEYS[1], 3)], "chatter": [(*KEYS[2], 0)], "a touch": [], "a bad contact": [(*KEYS[0], 1)], "a bad contact later": [(*KEYS[0], 1)],
    "another": [(*KEYS[2], 0), (*KEYS[0], 0), (*KEYS[2], 0)], "another pin": [(*KEYS[0], 0)],
}


@pytest.fixture(scope="session")
def played():
    """all runs at once, on up to four processors: a turn is six and a half million clocks"""
    H.Board(H.CHIP, H.TOP, ena=1)                               # builds the model once
    with ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn")) as pool:
        runs = {("right", n): pool.submit(play, j) for n, j in JOBS.items()}
        runs |= {("fault", n): pool.submit(play, j) for n, j in FAULTS.items()}
        yield {k: v.result() for k, v in runs.items()}


@pytest.mark.parametrize("name", JOBS)
def test_what_the_television_hears(played, name):
    flaws, heard, _ = played["right", name]
    assert flaws == [] and heard == WANT[name]


@pytest.mark.parametrize("name", FAULTS)
def test_a_planted_mistake_is_noticed(played, name):
    flaws, heard, _ = played["fault", name]
    steps = FAULTS[name][0]
    right = [] if steps is TOUCH else [(*KEYS[0], int(steps is not TAP))]
    assert flaws or heard != right
