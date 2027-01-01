"""Is there a shorter way to do the same? (shorter.py)"""

import random

import pytest

import shorter
from braavos.byteasm import assemble
from model.byte_engine import ByteEngine
from needless.against_model import drawn
from needless.against_model import run as play
from needless.flow import Bits, Flow, of_text
from shorter import CALCULATES, NOP, Search, after, proved, shorten

search = Search()
ANY = ((frozenset([0]), *(Bits(),) * 7), (None,) * 3, None)


def short(text):
    words = assemble(text)[0]
    done, new = shorten(words, 0, lambda w: of_text(text, w), search)
    assert len(new) == len(words)
    return sum(len(a) - len(b) for _, a, b in done), new


@pytest.mark.parametrize("text, saves", [
    ("in r1, 0x0D\nin r2, 0x0D\nmov r3, r1\nxor r3, r2\nout r3, 0x0C\nhalt", 1),                      # xor r1, r2; out r1, 0x0C
    ("in r1, 0x0D\nin r2, 0x0D\nmov r3, r1\nxor r3, r2\nout r3, 0x0C\nout r1, 0x0C\nout r2, 0x0C\nhalt", 0),
    ("in r1, 0x0D\nshli r1, 8\nshri r1, 8\nout r1, 0x0C\nhalt", 1),                                    # andi r1, 0xFF
    ("in r1, 0x0D\nandi r1, 0x0F\nldi r2, 0x20\nadd r1, r2\nout r1, 0x0C\nhalt", 0),                    # 32 is too large for addi
    ("in r1, 0x0D\nandi r1, 0x0F\nldi r2, 0x1F\nadd r1, r2\nout r1, 0x0C\nhalt", 1),                    # addi r1, r1, 31
    ("ldi r1, 0xFF\nlui r1, 0xFF\nout r1, 0x0C\nhalt", 1),                                            # addi r1, r0, -1
    ("in r1, 0x0D\nandi r1, 3\nldi r2, 1\nshl r2, r1\nout r2, 0x0C\nhalt", 0)])
def test_small_ones(text, saves):
    assert short(text)[0] == saves
    assert (after([1 << 12 | 1 << 9 | 63], ([0] * 8, (0, 0, 0)))[0][1]) == 0xFFFF


def test_instructions_as_in_the_golden_model():
    r = random.Random(1)
    for _ in range(20000):
        m, w = ByteEngine(), r.choice(sorted(CALCULATES)) << 12 | r.getrandbits(12)
        m.r[1:] = [r.choice((0, 1, 0xFFFF, 0x8000, r.getrandbits(16))) for _ in range(7)]
        m.z, m.c, m.n = (r.randrange(2) for _ in range(3))
        regs, flags = after([w], (list(m.r), (m.z, m.c, m.n)))
        m.ir = w
        m.execute()
        assert (regs, flags) == (list(m.r), (m.z, m.c, m.n)), hex(w)


@pytest.mark.parametrize("part", range(4))
def test_random_programs_do_the_same(part):
    """In the golden model, with random numbers from outside: every access in the same order with the same numbers, and as many instructions"""
    saved = 0
    for k in range(25):
        words = drawn(random.Random(f"shorter {part} {k}"))
        if Flow(words).lost:
            continue
        done, new = shorten(words, 0, Flow, search)
        saved += sum(len(a) - len(b) for _, a, b in done)
        for seed in range(6):
            assert play(new, 0, seed) == play(words, 0, seed), (k, done)
    assert saved > 10


def test_examples_alone_would_not_do(monkeypatch):
    """The solver finds the one value of 65,536 for which it is wrong. And without what is known before, or with more that is needed behind, nothing gets shorter"""
    way, new = assemble("addi r1, r1, 0\nmov r2, r1")[0], assemble("mov r2, r1\nmov r2, r1")[0]
    assert proved(way, new, ANY, {1, 2, 8, 10}) and not proved(way, new, ANY, {1, 2, 9})
    rare = assemble("mov r2, r1\nldi r3, 0x34\nlui r3, 0x12\nsub r2, r3\nbeq x\nx: halt")[0][:4]
    never = assemble("ldi r2, 1\nandi r2, 1")[0]                                               # Z is always 0
    assert not proved(rare, never, ANY, {8})
    small = ((frozenset([0]), Bits(0, 15), *(Bits(),) * 6), (None,) * 3, None)
    assert proved(assemble("andi r1, 15")[0], [], small, {1}) and not proved(assemble("andi r1, 15")[0], [], ANY, {1})
    monkeypatch.setattr(shorter, "proved", lambda *a: False)
    fresh = Search()
    text = "in r1, 0x0D\nshli r1, 8\nshri r1, 8\nout r1, 0x0C\nhalt"
    assert shorten(assemble(text)[0], 0, lambda w: of_text(text, w), fresh)[0] == []


def test_a_nop_for_every_one():
    n, new = short("in r1, 0x0D\nshli r1, 8\nshri r1, 8\nout r1, 0x0C\nhalt")
    assert n == 1 and new.count(NOP) == 1


def test_an_answer_is_good_only_where_the_same_is_known():
    """ldi r3, 0x88; lui r3, 1 is addi r3, r6, 8 if r6 is 0x180. Where r6 is something else, or unknown, the answer must not be used again"""
    def known(r6):
        return [frozenset({0})] + [Bits()] * 5 + [r6, Bits()], (None, None, None)
    search, way = Search(), (0x2688, 0x3601)
    some = [(way, known(frozenset({0x180})), frozenset({3, 6}), 0), (way, known(frozenset({0xC0})), frozenset({3, 6}), 0), (way, known(Bits()), frozenset({3, 6}), 0)]
    for w in some:
        search.ask([w])
    assert search[some[0]][0] == [0x1788] and search[some[1]] is None and search[some[2]] is None


SELF = "ldi r1, 0xAB\n{}ld r2, [{}]\nout r2, 0x0C\nhalt\n{}"


@pytest.mark.parametrize("text, kept", [
    (SELF.format("", "r0+0", ""), True),
    (SELF.format("", "r0+4", ".word 0x22AB"), False),                                                    # the same number, but not in the program
    (SELF.format("ldi r3, 0\nlui r3, 2\n", "r3+0", ""), True),                                           # the memory repeats every 512 words
    (SELF.format("ldi r3, 1\nlui r3, 0x3E\n", "r3-1", ""), True),
    (SELF.format("ldi r3, 0\nlui r3, 0x42\n", "r3+0", ""), False),                                       # no memory there
    (SELF.format("in r3, 0x0D\n", "r3+0", ""), True),                                                    # anywhere
    (SELF.format("in r3, 0x0D\nandi r3, 0x0F\n", "r3+16", ""), False)])                                  # behind the program for sure
def test_a_word_that_the_program_reads_as_data_stays(text, kept):
    """codex/0068: the first instruction is of no use, but the program looks at it"""
    words = assemble(text)[0]
    assert (shorten(words, 0, lambda w: of_text(text, w), search)[1][0] == words[0]) == kept
