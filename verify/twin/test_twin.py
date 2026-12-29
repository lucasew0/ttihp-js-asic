"""Two engines that do the same and are compared on every clock (register TWIN)."""

import random

import pytest

import duty
import flips
import resend
from braavos import regs as R


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    return duty.Bench(flips.SRC, str(tmp_path_factory.mktemp("chip")))


def words(name, seed, n=8):
    rng = random.Random(f"{name}{seed}")
    return [rng.getrandbits(duty.JOBS[name]["word"]) for _ in range(n)]


def spot(bench, block, register, bit):
    return next((b, i, bit) for b, i, name, _ in bench.places if (duty.flipchip.NAMES[b], name) == (block, register))


@pytest.mark.parametrize("name", duty.JOBS)
def test_a_copy_changes_nothing_on_the_wires(bench, name):
    runs = []
    for twin in (0, 0x03, 0x33):
        bench.setup(name, twin)
        pins, got, sums = bench.play(words(name, 1))
        assert got == words(name, 1) and sums[0] == sums[2] != 0 and not bench.noticed
        runs.append([(n - bench.started, p) for n, p in pins])
    assert runs[0] == runs[1] == runs[2]


@pytest.mark.parametrize("name", duty.JOBS)
def test_no_harm_goes_unnoticed(bench, name):
    """25 bits turned over in each engine that works; without copies some of them do harm and nothing says so."""
    rng, silent = random.Random(name), {}
    for twin in (0, flips.HOLD):
        bench.setup(name, twin)
        calm = bench.play(words(name, 2))
        silent[twin] = 0
        for _ in range(50):
            where, _ = flips.place(rng, bench.places, "02")
            seen = bench.play(words(name, 2), (rng.randrange(bench.started + 1, bench.n - 400), *where))
            silent[twin] += (flips.wrong_pins(calm[0], seen[0]) > 0 or calm[1:] != seen[1:]) and not bench.noticed
    assert silent[flips.HOLD] == 0 < silent[0]


def test_pins_let_go(bench):
    """A pair whose lanes differ has let go of its pins two clocks later, and stays so."""
    bench.setup("uart", 0x11)
    calm, _, _ = bench.play(words("uart", 3))
    when = next(n for n, p in calm if n > bench.started + 1500 and p[0] & 1) + 3
    pins, _, _ = bench.play(words("uart", 3), (when, *spot(bench, "engine0", "lane_val", 0)))
    after = [(n - when, p[0] & 1) for n, p in pins if n > when - 1]
    assert after[0] == (2, 0) and after[1] == (3, 1) and len([x for x in after if x[0] > 3]) == 0, after[:4]
    assert bench.noticed == when + 2
    # what the first difference was, and that the other pair went on
    v = bench.read(R.glob(R.TWIN))
    assert v & 0x3FF == 0x111 and v >> 10 & 7 & 1


def test_the_flops_at_the_pins_heal(bench):
    """They stand behind the comparison: one that is turned over is right again a clock later."""
    bench.setup("uart", 0x11)
    calm, got, sums = bench.play(words("uart", 3))
    level = lambda pins, n: [p for m, p in pins if m <= n][-1]
    for register in ("up", "down"):
        for when in range(bench.started + 1500, bench.started + 1500 + 40):
            pins, got2, _ = bench.play(words("uart", 3), (when, *spot(bench, "uo0", register, 0)))
            assert got2 == got and all(level(calm, n) == level(pins, n) for n in range(when + 2, when + 60)) and not bench.noticed


def test_without_hold_it_goes_on_and_says_so(bench):
    bench.setup("spi", 0x03)
    calm, _, _ = bench.play(words("spi", 4))
    # a bit of the copy: the wires stay right
    pins, got, _ = bench.play(words("spi", 4), (bench.started + 2000, *spot(bench, "engine1", "lane_val", 0)))
    assert pins == calm and got == words("spi", 4) and bench.noticed
    v = bench.read(R.glob(R.TWIN))
    assert v & 0x333 == 0x103 and v >> 10 & 7


def test_a_register_that_reads_wrong(bench):
    """Settings that no wire shows are compared when they are read, a clock later."""
    bench.setup("uart", 0x03)
    bench.play([1])
    bench.flip = (bench.n + 1, *spot(bench, "engine0", "rf_match[2]", 3))
    bench.clock(200)
    assert not bench.noticed
    bench.read(R.eng(0, R.E_REFLEX + 4))
    assert bench.noticed and bench.read(R.glob(R.TWIN)) >> 10 & 7 == 4


def test_writing_twin_makes_a_new_start(bench):
    """Two engines with different pasts become twins without the reset pin; so does a pair that has differed."""
    bench.setup("manchester", 0)
    bench.play(words("manchester", 5))
    bench.write(R.BANK_BASE + 32, *[0x8010] * 32)                       # a program and words of its own in engine 1
    bench.write(R.eng(1, R.E_TXFIFO), 0x1234)
    bench.write(R.eng(1, R.E_DIV_INT), 77)
    for _ in range(2):
        s, n = bench.s, bench.n
        bench.load("manchester", flips.HOLD)
        bench.noticed = 0                                               # a difference from before counts until TWIN is written
        bench.ready, bench.started = s.snapshot(), bench.n
        bench.read(R.eng(0, R.E_RXFIFO))                                # empty: shows what each queue held before
        bench.read(R.eng(2, R.E_RXFIFO))
        assert not bench.noticed
        want = words("manchester", 6)
        _, got, _ = bench.play(want)
        assert got == want and not bench.noticed and bench.read(R.eng(1, R.E_DIV_INT)) == 4 and bench.n > n
        bench.flip = (bench.n + 1, *spot(bench, "engine1", "pc", 0))
        bench.clock(20)
        assert bench.noticed and not bench.read(R.eng(0, R.E_CTRL))


def test_only_the_copy_moves(bench):
    """Engine 1's own addresses write nothing while it is a copy, and engines 2 and 3 are left in peace."""
    bench.setup("uart", 0x01)
    bench.write(R.eng(1, R.E_DIV_INT), 99)
    bench.write(R.eng(3, R.E_DIV_INT), 55)
    assert [bench.read(R.eng(k, R.E_DIV_INT)) for k in range(4)] == [3, 3, 3, 55] and not bench.noticed


def test_the_chip_sends_again_by_itself(tmp_path):
    bench, rng = resend.Sender(flips.SRC, str(tmp_path)), random.Random(5)
    message = [rng.getrandbits(8) for _ in range(8)]
    results = {}
    for twins in (True, False):
        bench.start(message, twins)
        calm, heard, _ = bench.send()
        assert heard == [message]
        where = spot(bench, "engine0", "tsr", 5)
        first = next(n for n, p in bench.pins if n > bench.started + 1500 and not p[0] & 1)
        clocks, heard, seen = bench.send((first + 230 + 2 * resend.BIT, *where))
        results[twins] = message in heard, bool(seen), clocks > calm
    assert results == {True: (True, True, True), False: (False, False, False)}
