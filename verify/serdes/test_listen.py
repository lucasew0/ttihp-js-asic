"""The chip receives 8b/10b by program alone (idea 79): see listen.py."""

import random

import pytest

import codec
import listen
import serdes


def test_the_tables_know_every_symbol_there_is():
    """All 1,024 words of ten bits from both disparities: the two look-ups say the same as the strict listener, which only knows the encoder"""
    six, four = listen.tables()
    for rd in (-1, 1):
        ear = codec.Listener()
        for v in range(1024):
            s = f"{v:010b}"
            ear.rd = rd
            want = ear.hear(s)
            a = six[(rd > 0) * 64 + (v >> 4)]
            b = four[(a >> 7) + (v & 15) - listen.T4]
            assert (b >> 10 << 6) == listen.T6 + 64 * (ear.rd > 0), s
            assert b >> 9 & 1 == want[2], (s, rd)
            if not want[2]:
                assert (a & 31 | b & 255, b >> 8 & 1) == want[:2], (s, rd)


def test_somebody_elses_codec_agrees_on_the_control_symbols():
    """encdec8b10b 1.0 from PyPI, skipped when it is not installed; the data symbols are in test_serdes.py"""
    other = pytest.importorskip("encdec8b10b").EncDec8B10B
    for rd in (-1, 1):
        for k in codec.CONTROL:
            sym, new = codec.enc_k(k, rd)
            assert other.enc_8b10b(k, int(rd > 0), 1) == (int(new > 0), int(sym[::-1], 2)), (hex(k), rd)


@pytest.mark.parametrize("seed", range(4))
def test_a_clean_line_from_any_phase(seed):
    r = random.Random(f"clean{seed}")
    assert listen.right(listen.stream(r, 100), r)


def test_however_long_the_line_was_at_rest():
    """One symbol has 120 clocks: the first message comes at every fifth of them"""
    for wait in range(480, 600, 5):
        r = random.Random("rest")
        bits, e = listen.stream(r, 30), listen.Ear()
        e.b.clock(wait)
        e.play(listen.line(bits))
        e.b.clock(230)
        got = e.heard()
        assert listen.agrees(bits, got), wait
        assert [x for x in got if not x[2]][-28:] == listen.model(bits)[-28:], wait             # all of it but the comma and the symbol after it


@pytest.mark.parametrize("fast", (-.03, .03))
def test_a_sender_with_another_clock(fast):
    r = random.Random(f"fast{fast}")
    assert listen.right(listen.stream(r, 100), r, fast=fast)


@pytest.mark.parametrize("how", ("lost", "added", "flipped"))
@pytest.mark.parametrize("seed", range(4))
def test_damaged_bits(how, seed):
    """Word for word what the model says: what is flagged, what is not, and all right again after the next comma"""
    r = random.Random(f"{how}{seed}")
    assert listen.right(listen.damage(listen.stream(r, 60), how, r), r)


def test_two_commas_five_bits_apart():
    """Only damage can make these. The first program overlooked the second one"""
    r = random.Random("near")
    bits = listen.stream(r, 33)
    assert listen.right(bits + "1100000" + "11111" + "010" + listen.stream(r, 20), r)


def test_a_chip_that_never_looks_for_the_comma_again():
    """The control: it finds the first comma, so a clean line is fine, but it does not come back after a lost bit"""
    once = listen.FIND.replace("        in   l0\n        jmp  loop\n", "stay:   in   l0\n        jmp  stay\n")
    assert once != listen.FIND
    r = random.Random("once")
    clean = listen.stream(r, 60)
    assert listen.right(clean, r, find=once)
    assert not listen.right(clean[:200] + clean[201:], r, find=once)
    assert listen.right(clean[:200] + clean[201:], r)


def test_one_chip_sends_and_another_receives():
    """The very levels that the sender of idea 77 puts on its pin"""
    r = random.Random("two chips")
    data = [r.randrange(256) for _ in range(60)]
    e = listen.Ear()
    e.play(serdes.stream_wire(data, div=listen.UNIT, raw=True))
    e.b.clock(230)
    heard, want = e.heard(), [(b, 0, 0) for b in data]
    assert any(heard[i:i + 60] == want for i in range(len(heard)))
