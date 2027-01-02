"""Microphone in, optical cable out (sound.py), held against a strict receiver (receiver.py); and the receiver itself against lines that are wrong."""

import random

import chime
import pytest
import sound
from receiver import BLOCK, Bad, listen
from sound import Converter

LOUD = [0x7FFFFF, 0x800000, 0, 0xFFFFFF, 0x555555, 0xAAAAAA, 0x000100, 0xFFFF00]


def noise(seed):
    rng = random.Random(seed)
    values = [rng.choice(LOUD) if rng.random() < .2 else rng.getrandbits(24) for _ in range(5000)]
    return values.__getitem__


def signed16(v):
    return (v >> 8 << 8) - (v >> 23 << 24)


def heard(c):
    """what the receiver says, after holding every sample against what the microphone sent"""
    h = listen(c.wire, c.b.ns)
    got = [x for frame in h.frames for x in frame]
    sent = [0, 0] + [signed16(v) for _, v in c.mic.sent]
    assert [side for side, _ in c.mic.sent] == [n & 1 for n in range(len(c.mic.sent))]
    assert got == sent[:len(got)], "another sound"
    assert len(got) >= len(sent) - 6, "samples are missing at the end"
    status = [0x2_0010_0004 | sound.CODE[h.fs] << 24, 0x2_0020_0004 | sound.CODE[h.fs] << 24]      # consumer, PCM, may be copied, 16 bits
    assert h.blocks and all(list(b) == status for b in h.blocks), "another channel status"
    return h


@pytest.mark.parametrize("fs", sound.TICKS)
@pytest.mark.parametrize("late", [0, 100])
def test_what_the_microphone_hears_comes_out_of_the_cable(fs, late):
    h = heard(Converter(noise(f"{fs} {late}"), fs, late=late).run(600e6 / fs))
    assert h.fs == fs and h.starts == [0, 192, 384, 576] and h.valid == 1 and len(h.blocks) == 3


def test_every_value_of_a_sample():
    """all 65,536 in 0.7 s of sound: in steps, so that this test sees every 29th"""
    heard(Converter(lambda n: (n * 29 + 5 & 0xFFFF) << 8, 48_000).run(1200e6 / 48_000))


def test_the_sound_is_at_most_two_samples_old():
    c = Converter(noise(1)).run(4500)
    h = heard(c)
    begin = [ns for ns, before in zip(c.mic.rises[32:], range(10 ** 6)) if before % 64 == 0]    # the highest bit of each left sample, from the second on
    ages = [out - at for out, at in zip(h.at[2:], begin)]
    assert 0 < min(ages) and max(ages) < 2.1e9 / 48_000, (min(ages), max(ages))


class Line:
    """A sender of its own, straight from the standard: a list of half-cells, and the faults that one can plant"""

    def __init__(s, frames=420, seed=0, fs=48_000, mark=None, status=None, parity=None, bit=None, more=0):
        rng = random.Random(seed)
        s.fs, s.cells, level = fs, [], 0
        code = {48_000: 2, 44_100: 0, 32_000: 3}[fs]
        for n in range(frames):
            for side in (0, 1):
                kind = (mark and mark(n, side)) or ("W" if side else "M" if n % BLOCK else "B")
                for c in {"B": "11101000", "M": "11100010", "W": "11100100"}[kind]:
                    s.cells.append(int(c) ^ level)
                level = s.cells[-1]
                sample = rng.getrandbits(16)
                word = {2: 1, 20: side ^ 1, 21: side, 24: code & 1, 25: code >> 1, 33: 1}
                word.update(status or {})
                data = [0] * 4 + [more] * 4 + [sample >> i & 1 for i in range(16)] + [0, 0, word.get(n % BLOCK, 0)]
                data.append(sum(data) + (parity == (n, side)) & 1)
                for i, d in enumerate(data):
                    s.cells += [level ^ 1 if (n, side, i) != bit else level]
                    s.cells += [s.cells[-1] ^ d]
                    level = s.cells[-1]

    def wire(s, rate=1.0, shift=lambda k: 0.0, start=5000.0):
        unit, out = 1e9 / (s.fs * 128 * rate), [(0.0, 0)]
        for k, v in enumerate(s.cells):
            if v != out[-1][1]:
                out.append((start + (k + shift(k)) * unit, v))
        return out


@pytest.mark.parametrize("fs", sound.TICKS)
def test_the_receiver_takes_a_right_line(fs):
    for rate in (1, 1.0009, .9991):
        rng = random.Random(7)
        h = listen(Line(fs=fs).wire(rate, lambda k: rng.uniform(-.09, .09)))
        assert h.fs == fs and h.starts == [0, 192, 384] and len(h.frames) in (419, 420)


def test_the_receiver_takes_a_line_from_any_moment_on():
    wire = Line(frames=700).wire()
    for seed in range(40):
        begin = random.Random(seed).randrange(1, 25_000)
        h = listen(wire[begin:], cut=True)
        assert h.starts[0] < 192 and len(h.blocks) >= 1


WRONG = {
    "a percent too fast": (dict(), dict(rate=1.01), "no rate"),
    "0.12 % too slow": (dict(), dict(rate=.9988), "no rate"),
    "edges that swing": (dict(), dict(shift=lambda k: .15 * (k // 40 % 2 * 2 - 1)), "beside the grid"),
    "every high a little long": (dict(), dict(shift=lambda k: .3 * (k & 1)), "beside the grid"),
    "B in every fourth frame": (dict(mark=lambda n, side: None if side else "MMMB"[n % 4] if n % 4 == 3 else None), dict(), "block start too early"),
    "one B is missing": (dict(mark=lambda n, side: "M" if n == 192 and not side else None), dict(), "block start missing"),
    "never a B": (dict(mark=lambda n, side: None if side else "M"), dict(), "no block start"),
    "two first channels": (dict(mark=lambda n, side: "M" if (n, side) == (77, 1) else None), dict(), "M where W"),
    "wrong parity": (dict(parity=(300, 1)), dict(), "parity"),
    "a bit without its edge": (dict(bit=(250, 0, 9)), dict(), "without its edge|in a row"),
    "says 44.1 kHz": (dict(status={24: 0, 25: 0}), dict(), "another rate"),
    "says professional": (dict(status={0: 1}), dict(), "not consumer"),
    "says data": (dict(status={1: 1}), dict(), "not PCM"),
    "says left on both sides": (dict(status={20: 1, 21: 0}), dict(), "on side 2"),
    "says 16 bits and sends 20": (dict(more=1), dict(), "more bits"),
}


@pytest.mark.parametrize("name", WRONG)
def test_the_receiver_refuses_a_wrong_line(name):
    line, wire, why = WRONG[name]
    for seed in range(3):
        with pytest.raises(Bad, match=why):
            listen(Line(seed=seed, **line).wire(**wire))


def test_the_receiver_refuses_a_pin_that_nobody_drives():
    wire = Line().wire()
    wire[9000] = (wire[9000][0], None)
    with pytest.raises(Bad, match="nobody drives"):
        listen(wire)


def test_the_receiver_refuses_the_looping_buffer():
    """chime.py repeats four frames and so sends a block start in each fourth: a receiver can't read its channel status"""
    c = chime.Chime()
    c.run(8000)
    wire, last = [(0.0, 0)], 0
    for n, v in enumerate(c.levels()):
        if v != last:
            wire.append((n * 1e3 / 60, v))
            last = v
    with pytest.raises(Bad, match="block start too early"):
        listen(wire)


FAULTS = {
    "the parity is not forced": ("low2:   shri r1, 1 ", "low2:   nop "),
    "no turning over in the middle": ("        ld r3, [r0+ONES]\n        xor r1, r3\nlow1", "        nop\n        nop\nlow1"),
    "no turning over at the end": ("        ld r3, [r0+ONES]\n        xor r1, r3\nlow2", "        nop\n        nop\nlow2"),
    "a block of 191": ("cmpi r2, 192", "cmpi r2, 191"),
    "a block of 193": ("cmpi r2, 192", "cmpi r2, 193"),
    "never a block start": ("ld r6, [r0+B]", "ld r6, [r0+M]"),
    "both channels are left": ("ldi r1, 0x30 ", "ldi r1, 0 "),
    "the status stands still": ("shri r4, 1\n        st r4, [r0+RIGHT]", "nop\n        st r4, [r0+RIGHT]"),
    "a status word too few": ("cmpi r1, 3\n", "cmpi r1, 2\n"),
    "no head start": ("REST:   .word 2 ", "REST:   .word 0 "),
    "a head start of one": ("REST:   .word 2 ", "REST:   .word 1 "),
    "it does not wait for the queue": ("        andi r3, 64\n        bne put", "        andi r3, 64\n        nop"),
    "the four lowest bits are lost": ("shli r1, 12\n        shri r1, 8", "ldi r1, 0\n        shri r1, 8"),
}


@pytest.mark.parametrize("name", FAULTS)
def test_a_mistake_in_the_program_is_noticed(name):
    old, new = FAULTS[name]
    assert sound.PROGRAM.count(old) == 1
    c = Converter(noise(name), text=sound.PROGRAM.replace(old, new)).run(450e6 / 48_000)
    with pytest.raises((Bad, AssertionError)) as e:
        heard(c)
    print(name, "->", str(e.value).splitlines()[0])


def test_a_mistake_of_the_microphone_program_is_noticed():
    early = sound.MICROPHONE.replace("set l1=0", "set l1=2").replace("set l1=1", "set l1=0").replace("set l1=2", "set l1=1")
    for text in (early, sound.MICROPHONE.replace("ld x 15", "ld x 14"), sound.MICROPHONE.replace("ld y 13", "ld y 12")):
        with pytest.raises((Bad, AssertionError)):
            heard(Converter(noise(3), microphone=text).run(450e6 / 48_000))


def test_another_clock_is_noticed():
    with pytest.raises(Bad, match="no rate"):
        listen(Converter(noise(4), 48_000, tick=1253).run(4000).wire)
