"""The chip SENDS 8b/10b by program alone (idea 77). A byte-engine encodes a byte stream to 8b/10b
symbols with running disparity, from compact sub-block tables; a bit-engine streams them, comma-framed,
onto uio5. codec.py, a Python codec written from the published tables, judges it. The chip's tables come
from the same file, so the judge is not independent of them. No receiver yet."""

import random

import pytest

import codec as ref
import serdes


def test_golden_codec_is_valid():
    """The judge first: round-trip every byte both ways, running disparity bounded, run length <= 5."""
    rd = -1
    bits = ""
    for _ in range(3):
        for b in range(256):
            sym, rd = ref.enc_byte(b, rd)
            assert ref.disp(sym) in (-2, 0, 2) and rd in (-1, 1)
            kind, val = ref.dec_sym(sym)
            assert kind == "D" and val == b
            bits += sym
    cum = 0
    window = []
    for c in bits:
        cum += 1 if c == "1" else -1
        window.append(cum)
    assert max(window) - min(window) <= 6                  # DC-balanced
    assert max(len(r) for r in bits.replace("01", "0 1").replace("10", "1 0").split()) <= 5


@pytest.mark.parametrize("start", [0, 120, 240])
def test_chip_encoder_matches_the_golden_codec(start):
    """The byte-engine's symbols equal the golden codec's, over every byte value (blocks of 120)."""
    block = [(start + i) % 256 for i in range(120)]
    got = serdes.encode_to_sram(block)
    rd = 1                                                  # the leading comma left rd positive
    for b, sym in zip(block, got):
        want, rd = ref.enc_byte(b, rd)
        assert sym == int(want, 2), (b, f"{sym:010b}", want)


@pytest.mark.parametrize("seed", [11, 12])
def test_chip_streams_8b10b_on_the_wire(seed):
    """Streamed out of uio5, the wire is exactly what the golden codec would send, comma first, and it is
    DC-balanced with no run longer than five - a real self-clocking SerDes line, by program alone."""
    rng = random.Random(seed)
    data = [rng.randrange(256) for _ in range(40)]
    bits = serdes.stream_wire(data)
    assert bits == serdes.golden_stream(data)
    assert bits.startswith("0011111010")                   # the K28.5 comma
    cum = 0
    window = []
    for c in bits:
        cum += 1 if c == "1" else -1
        window.append(cum)
    assert max(window) - min(window) <= 6
    assert max(len(r) for r in bits.replace("01", "0 1").replace("10", "1 0").split()) <= 5


def every_case():
    """A byte stream in which each of the 256 bytes is sent from both running disparities, in blocks, each starting after a comma (positive)."""
    flip = next(b for b in range(256) if ref.enc_byte(b, 1)[1] == -1 and ref.enc_byte(b, -1)[1] == 1)
    blocks, block, rd, seen = [], [], 1, set()
    for want in (1, -1):
        for b in range(256):
            for x in ([flip] if rd != want else []) + [b]:
                block.append(x)
                seen.add((x, rd))
                rd = ref.enc_byte(x, rd)[1]
            if len(block) > 90:
                blocks, block, rd = blocks + [block], [], 1
    assert len(seen) == 512
    return blocks + [block]


def test_every_byte_from_both_disparities():
    for block in every_case():
        got, rd = serdes.encode_to_sram(block), 1
        for b, sym in zip(block, got, strict=True):
            want, rd = ref.enc_byte(b, rd)
            assert sym == int(want, 2), (b, rd)


def test_somebody_elses_codec_agrees():
    """Ola Groettvik's encdec8b10b 1.0 from PyPI (MIT, not part of this repository; skipped when it is not installed). Its words have bit a last."""
    other = pytest.importorskip("encdec8b10b").EncDec8B10B
    for rd in (-1, 1):
        for b in range(256):
            sym, new = ref.enc_byte(b, rd)
            assert other.enc_8b10b(b, int(rd > 0)) == (int(new > 0), int(sym[::-1], 2)), (b, rd)
        assert other.enc_8b10b(0xBC, int(rd > 0), 1)[1] == int(ref.enc_comma(rd)[0][::-1], 2)
    # and it reads the chip's own line, comma first
    for block in every_case():
        bits = serdes.stream_wire(block)
        read = [other.dec_8b10b(int(bits[i:i + 10][::-1], 2)) for i in range(0, len(bits), 10)]
        assert read == [(1, 0xBC)] + [(0, b) for b in block]


def test_control_a_chip_that_does_not_track_disparity_is_caught():
    """The control, on the chip: with the flip bits left out of its tables the same program sends a wrong,
    unbalanced line. So the tests above can fail, and the disparity logic is what passes them."""
    rng = random.Random(11)
    data = [rng.randrange(256) for _ in range(40)]
    bits = serdes.stream_wire(data, track=False)
    assert bits != serdes.golden_stream(data)
    cum = 0
    window = []
    for c in bits:
        cum += 1 if c == "1" else -1
        window.append(cum)
    assert max(window) - min(window) > 20                  # badly unbalanced
