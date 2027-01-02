"""Live colours from a serial line to a strip, judged by a strip that knows three data sheets and nothing of the sender."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ambient
import glow
import strip

BAUDS = (115200, 230400, 460800, 500000, 1000000)


def colours(rng, n):
    return [tuple(rng.choice((0, 255, rng.randrange(256))) for _ in range(3)) for _ in range(n)]


def shown(data, baud, n, error=0.0, pause=lambda: 0, **how):
    a = ambient.Ambient(baud, **how)
    line, end = ambient.serial(data, baud * (1 + error), 2000, pause)
    a.run(line, end + n * 60_000 + 900_000)
    return [p for _, p in strip.show(a.wire, a.b.ns, n)]


@pytest.mark.parametrize("seed", range(20))
def test_one_picture(seed):
    rng = random.Random(f"one{seed}")
    n = rng.choice((1, 2, rng.randint(3, 60), rng.randint(3, 60)))
    px = colours(rng, n)
    assert shown(ambient.picture(px), BAUDS[seed % 5], n, rng.uniform(-.02, .02), lambda: rng.choice((0, 0, rng.uniform(0, 40_000)))) == [px]


def test_the_longest_strip():
    n = ambient.image()[1]
    assert n >= 200
    px = colours(random.Random("long"), n + 5)
    assert shown(ambient.picture(px), 1000000, n + 5) == [px[:n] + [(0, 0, 0)] * 5]


@pytest.mark.parametrize("seed", range(20))
def test_one_picture_after_the_other(seed):
    """As fast as the line goes: what is shown is always a whole picture that was sent, in order, and the last one comes."""
    rng = random.Random(f"film{seed}")
    baud, n = BAUDS[seed % 5], rng.choice((1, 3, rng.randint(4, 50), 200 if seed < 5 else 20))
    film = [colours(rng, n) for _ in range(6)]
    got = shown(b"".join(map(ambient.picture, film)), baud, n, rng.uniform(-.01, .01))
    at = -1
    for p in got:
        at = next(k for k in range(at + 1, 6) if film[k] == p)
    assert at == 5 and len(got) >= (6 if baud <= 500000 and n >= 10 else 1)


def test_a_rested_strip_shows_every_picture():
    rng = random.Random("rest")
    film = [colours(rng, 12) for _ in range(5)]
    line, t = [], 2000
    for p in film:
        more, t = ambient.serial(ambient.picture(p), 1000000, t)
        line, t = line + more, t + 12 * 30_000 + 460_000
    a = ambient.Ambient().run(line, t)
    assert [p for _, p in strip.show(a.wire, a.b.ns, 12)] == film


@pytest.mark.parametrize("seed", range(10))
def test_noise_and_wrong_headers(seed):
    rng = random.Random(f"noise{seed}")
    px, wrong = colours(rng, 7), bytearray(ambient.picture(colours(rng, 7))[:6])
    wrong[rng.randrange(3, 6)] ^= 1 << rng.randrange(8)
    before = [b"A", b"Ad", b"AdA", b"AAA", b"AdAd", bytes(wrong), bytes(wrong) + b"Ad", b"\0\xff", b"da", bytes(rng.choice(b"Ad") for _ in range(20))][seed]
    assert shown(before + ambient.picture(px), 500000, 7) == [px]


def test_a_shorter_picture_leaves_the_rest_alone():
    rng = random.Random("short")
    a, b = colours(rng, 20), colours(rng, 8)
    assert shown(ambient.picture(a) + bytes(60) + ambient.picture(b), 500000, 20) == [a, b + a[8:]]


PLANTED = {
    "never rests": lambda: {"text": ambient.PROGRAM.replace("beq still\n", "beq ready\n")},
    "red and green swapped": lambda: {"text": ambient.PROGRAM.replace("red:    mov r2, r1\n        ldi r5, green", "red:    mov r2, r1\n        ldi r5, blue")},
    "a bit for the last LED missing": lambda: {"leds": ambient.LEDS.replace("[6]", "[5]")},
    "goes high before it has a bit": lambda: {"leds": "\n.wrap_target\n set l0=1\n wait txavail [2]\n out l0 tsr [3]\n set l0=0 [6]\n.wrap\n"},
    "any check will do": lambda: {"text": ambient.PROGRAM.replace("check:  cmpi r1, 0\n        xor r2, r1\n        bne again", "check:  cmpi r1, 0\n        xor r2, r1")},
    "one LED too few": lambda: {"text": ambient.PROGRAM.replace("addi r7, r7, 1\n", "")},
    "starts while the picture comes": lambda: {"text": ambient.PROGRAM.replace("        st r0, [r0+WAITS]\n        ldi r3, BUF", "        st r1, [r0+WAITS]\n        ldi r3, BUF")},
    "a tick too long": lambda: {"div": 7},
}


@pytest.mark.parametrize("what", PLANTED)
def test_planted_mistakes_are_seen(what):
    rng = random.Random("planted")
    film = [colours(rng, 12) for _ in range(3)]
    film[1] = [(1, 2, 3)] * 12
    wrong = bytes([*b"Ada", 0, 11, 0x55]) + bytes(36)
    how = PLANTED[what]()
    assert how.get("text", "") != ambient.PROGRAM and how.get("leds", "") != ambient.LEDS
    scenes = [(ambient.picture(film[0]) + wrong + ambient.picture(film[1]) + ambient.picture(film[2]), 500000, 12, film),
              (bytes(50) + ambient.picture(film[0][:5]) + ambient.picture(film[2][:5]), 1000000, 5, [film[0][:5], film[2][:5]])]
    seen = False
    for data, baud, n, right in scenes:
        assert shown(data, baud, n) == right
        try:
            seen |= shown(data, baud, n, **how) != right
        except strip.Bad:
            seen = True
    assert seen


# ---- the strip itself ----
def drawn(words, h0=333, l0=917, h1=667, l1=583, t=1000, rest=300_000):
    """Frames of LEDs as a wire, each followed by a rest -> wire, end"""
    wire = [(0, 0)]
    for f in words:
        for w in f:
            for k in range(23, -1, -1):
                h, lo = (h1, l1) if w >> k & 1 else (h0, l0)
                wire += [(t, 1), (t + h, 0)]
                t += h + lo
        t += rest
    return wire, t


def test_the_strip_groups_anew_after_every_rest():
    wire, end = drawn([[0x112233, 0x445566], [0x778899]])
    assert [p for _, p in strip.show(wire, end, 2)] == [[(0x22, 0x11, 0x33), (0x55, 0x44, 0x66)], [(0x88, 0x77, 0x99), (0x55, 0x44, 0x66)]]


@pytest.mark.parametrize("seed", range(200))
def test_a_line_cut_at_any_moment_is_refused(seed):
    rng = random.Random(f"cut{seed}")
    wire, end = drawn([[rng.randrange(1 << 24) for _ in range(3)] for _ in range(2)])
    strip.show(wire, end, 3)
    last = wire[-1][0]
    cut = rng.uniform(1001, last + 250_000)
    half = [e for e in wire if e[0] <= cut]
    full = wire[2 * 72][0]                                       # where the first frame ends
    if full + 280_000 <= cut < full + 300_000:
        cut = full + 200_000
        half = [e for e in wire if e[0] <= cut]
    with pytest.raises(strip.Bad):
        strip.show(half, cut, 3)


WRONG = {"0 too long": {"h0": 460}, "0 too short": {"h0": 140}, "1 too short": {"h1": 560}, "1 too long": {"h1": 1010}, "low after a 0 too short": {"l0": 690},
         "low after a 0 too long": {"l0": 1100}, "low after a 1 too short": {"l1": 290}, "low after a 1 too long": {"l1": 1010}, "rest too short": {"rest": 200_000}}


@pytest.mark.parametrize("what", WRONG)
def test_wrong_times_are_refused(what):
    wire, end = drawn([[0xA5A5A5], [0x5A5A5A]], **WRONG[what])
    with pytest.raises(strip.Bad):
        strip.show(wire, end, 1)


@pytest.mark.parametrize("gap", (3_000, 9_000, 20_000, 49_000))
def test_a_pause_inside_a_picture_is_refused(gap):
    wire, end = drawn([[0x123456, 0x789ABC]])
    with pytest.raises(strip.Bad):
        strip.show([(t + gap * (k > 48), v) for k, (t, v) in enumerate(wire)], end + gap, 2)


def test_a_part_of_an_led_and_a_loose_wire_are_refused():
    wire, end = drawn([[0x123456]])
    with pytest.raises(strip.Bad):
        strip.show(wire[:-2], end, 1)
    with pytest.raises(strip.Bad):
        strip.show([(0, None)] + [(t, v or None) for t, v in wire[1:]], end, 1)


def test_the_four_fixed_leds_of_glow():
    """Right for the older WS2812B; the newer one and the SK6812 want other times."""
    g = glow.Glow()
    wire, t0 = g.run(1000), g.b.ns
    wire = wire[next(k for k, (_, v) in enumerate(wire) if v == 0):]                # from where the pin is driven
    assert [p for _, p in strip.show(wire, t0, 4, ("WS2812B",))] == [[(r, g, b) for g, r, b in glow.PIXELS]]
    for part in ("WS2812B-V5", "SK6812"):
        with pytest.raises(strip.Bad):
            strip.show(wire, t0, 4, (part,))
