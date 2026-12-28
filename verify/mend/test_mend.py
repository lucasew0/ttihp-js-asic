"""Messages mended on the chip, with programs only (mend.py, usb_mend.py)."""

import random

import pytest

import usb_mend
from design import SEARCH
from mend import BAD, CLOCK, LOG, R, Format, Listener, judge, pulses, twins, wave
from protocols import usb_ls

BIT = 8 * 6 * CLOCK                     # 0.8 us
LONG = Format(64, 16, 0x1021, 0xFFFF)
CHANGES = Format(75, 15, 0x4599, nrzi=True)


searching = pytest.mark.skipif(not SEARCH, reason="this chip's checksum unit cannot search")
WIDE = [LONG, Format(83, 15, 0x4599, 3, 9, nrzi=True), Format(112, 24, 0x65B, 0x555555), Format(160, 21, 0x102899, 5, 6, nrzi=True),
        Format(128, 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF)]


def bits(rng, n):
    return [rng.getrandbits(1) for _ in range(n)]


@pytest.mark.parametrize("f", [LONG, CHANGES], ids=["levels", "changes"])
def test_every_place(f):
    """A pulse in each bit, of one bit and of two: put right, and the chip says where."""
    rng = random.Random(1)
    first = 2 if f.nrzi else 1
    frames, waves, want = [], [], []
    for at in range(1, f.bits):
        for k in (1,) if f.nrzi else (1, 2):
            frames.append(f.frame(bits(rng, f.n)))
            waves.append(wave(f, frames[-1], BIT, [(at, k)]))
            want.append(at + (0x100 if f.nrzi or k == 2 else 0))
    got = Listener(f, BIT).play(waves, 200)
    assert [b for _, b in got] == frames
    assert [s for s, _ in got] == want, first


@searching
@pytest.mark.parametrize("f", WIDE, ids=lambda f: f"{f.width}{' changes' * f.nrzi}")
def test_every_place_searched(f):
    """The same with the search in the checksum unit, and with checksums of up to 32 bits."""
    rng = random.Random(6)
    want = [(at, k) for at in range(1, f.bits) for k in ((1,) if f.nrzi else (1, 2))] + [(0, 0)]
    frames = [f.frame(bits(rng, f.n)) for _ in want]
    got = Listener(f, BIT, search=True).play([wave(f, x, BIT, [w] if w[1] else []) for x, w in zip(frames, want)], 30)
    assert [b for _, b in got] == frames
    assert [s for s, _ in got] == [at + (0x100 if k == 2 or k and f.nrzi else 0) for at, k in want]


@searching
def test_search_is_fast():
    """From the middle of the last bit to the finished message, worst case: a flip of the first two bits."""
    f, took = Format(184, 16, 0x1021, 3), []
    x = f.frame(bits(random.Random(7), f.n))
    for search in (False, True):
        chip = Listener(f, BIT, search=search)
        b, i = chip.b, (f.bits + 15) // 16 + 1
        b.write(R.SRAM_BASE, chip.b_image)
        b.write(R.SRAM_BASE + LOG, [0xDEAD])
        b.write(R.glob(R.G_CTRL), 0x101)
        s = b.ns + 2 * BIT
        for t, v in wave(f, x, BIT, [(1, 2)]):
            while b.ns < s + t:
                b.clock()
            b.ui = v
        while b.ns < s + (f.bits + .5) * BIT:
            b.clock()
        end = b.n
        while b.read(R.SRAM_BASE + LOG) == 0xDEAD:
            assert b.n - end < 30000
        took.append((b.n - end) * CLOCK / 1000)
        assert b.read(R.SRAM_BASE + LOG, i)[0] == 0x101
    assert took[0] > 200 and took[1] < 30, took         # both with the host's reads over SPI


def test_undamaged_and_hopeless():
    rng = random.Random(2)
    frames = [LONG.frame(bits(rng, 64)) for _ in range(20)]
    far = [[(rng.uniform(1, 20), 1), (rng.uniform(30, 40), 1), (rng.uniform(50, 78), 1)] if i % 2 else [] for i in range(20)]
    got = Listener(LONG, BIT).play([wave(LONG, x, BIT, p) for x, p in zip(frames, far)], 200)
    for i, ((status, b), x) in enumerate(zip(got, frames)):
        assert status == (BAD if i % 2 else 0) and (i % 2 or b == x)


def test_control():
    """With a wrong idea of the checksum the mender finds nothing."""
    rng = random.Random(3)
    frames = [LONG.frame(bits(rng, 64)) for _ in range(30)]
    waves = [wave(LONG, x, BIT, [(rng.randrange(1, 80), 1)]) for x in frames]
    chip = Listener(LONG, BIT)
    other = Listener(Format(64, 16, 0x8BB7, 0xFFFF), BIT)
    assert judge(LONG, frames, chip.play(waves, 200)) == (30, 0, 0)
    chip.b_image = other.b_image[:]
    assert judge(LONG, frames, chip.play(waves, 200))[0] == 0


def test_random_pulses():
    rng = random.Random(4)
    f = Format(100, 16, 0x1021, 0x1D0F)
    frames = [f.frame(bits(rng, f.n)) for _ in range(100)]
    waves = [wave(f, x, BIT, pulses(rng, f.bits, 1.2, 0.3)) for x in frames]
    before, now = (judge(f, frames, Listener(f, BIT, m).play(waves, 200)) for m in (False, True))
    assert before[0] < 80 and now[0] > 90 and now[1] == 0, (before, now)


def test_twins():
    """For USB a pulse of 1.5 bits looks like one of a bit somewhere else. The other checksums tell them apart."""
    usb = Format(64, 16, 0x8005, 0xFFFF, 0xFFFF, nrzi=True)
    assert twins(usb, 1, 2) > 0.8
    for f in (Format(83, 15, 0x4599), Format(64, 16, 0x8005), LONG, Format(168, 16, 0x1021, nrzi=True)):
        assert not any(twins(f, a, b) for a in (1, 2) for b in (1, 2, 3) if a <= b), vars(f)


@pytest.mark.parametrize("damage, before, now", [(None, 20, 20), ((1.0, (0, 1)), 0, 15), ((0.5, (0, 1)), None, 16)], ids=["none", "a bit", "half a bit"])
def test_usb(damage, before, now):
    rng = random.Random(5)
    sent = [usb_ls.data("DATA1", rng.randbytes(8)) for _ in range(20)]
    waves = [usb_ls.waveform(p, start_ns=0.0) for p in sent]
    if damage:
        n = damage[0] * usb_ls.BIT_NS
        waves = [usb_mend.pulse(w, rng.uniform(8 * usb_ls.BIT_NS, w[-1][0] - 3.2 * usb_ls.BIT_NS - n), n, damage[1]) for w in waves]
    plain = usb_mend.count(usb_mend.listen(waves, False, usb_mend.fw.USB_RX_JUMP), sent)
    mended = usb_mend.count(usb_mend.listen(waves, True, usb_mend.fw.USB_RX_JUMP), sent)
    assert before is None or plain == (before, 0)
    assert mended[0] >= max(now, plain[0] + (4 if damage else 0)), (plain, mended)
