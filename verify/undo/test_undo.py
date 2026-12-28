"""python -m pytest undo: made-up links with checksums, answers and repeats, both directions at once beside a busy byte-engine."""

import pytest

import link
from link import ENDLESS, FEED, TO_MEMORY, Board, CHIP, HOLD, R, RUN, TOP, assemble


@pytest.mark.parametrize("width,bits", (((5, 16), (4, 24)), ((17, 32), (6, 30)), ((5, 32), (40, 200))))
def test_links(width, bits):
    """No message is lost, doubled or damaged, every answer comes in its bit, and the memory holds the good messages only."""
    wrong = [(s, why) for s, why, *_ in link.many([f"test {k}" for k in range(8)], "undo", width=width, bits=bits) if why]
    assert not wrong


def test_control_without_hold():
    """A feeder that does not listen: refused messages are not sent again, damaged ones stay in memory."""
    for roles in ("in",), ("out",):
        assert all(why for _, why, *_ in link.many([f"test {k}" for k in range(4)], "undo", roles, hold=False))


def test_by_program():
    """The two ways of the byte-engine are right when they have the time, so the comparison with them is a fair one."""
    for by in "after", "during":
        assert sum(why is None for _, why, *_ in link.many([f"test {k}" for k in range(12)], by, ("in",), bits=(100, 200))) >= 11


def one(program, **k):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.setup_engine(0, assemble(program), div=1, shift=R.shift_cfg(tx_bits=0, rx_bits=0, autopull=False, autopush=False),
                   lanecfg=R.lane_cfg({0: {"oe"}}), lanein0=R.lane_in(R.uio(0)))
    return b


def test_undo_empties_the_queues_without_the_feeder():
    b = one("undo tx rx\nhalt")
    b.write(R.eng(0, R.E_TXFIFO), 7)
    b.write(R.eng(0, R.E_TXFIFO), 8)
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(20)
    assert b.read(R.eng(0, R.E_TXFIFO)) == 0


@pytest.mark.parametrize("ring", (0, 3))
def test_registers(ring):
    """KEPT follows ADDR, KEEP moves it past the words that were pulled, UNDO goes back, also after the last word and round a ring."""
    b = one("wait doorbell\npull block\npull block\nkeep tx\nirq\nwait !doorbell\npull block\nundo tx\nirq\nhalt")
    start = 64 + 14 if ring else 100
    b.write(R.SRAM_BASE + 64, list(range(64)))
    b.write(R.glob(FEED + 1), [start, 5])
    b.write(R.glob(FEED), HOLD | RUN | ring << 4)
    b.clock(100)
    assert b.read(R.glob(FEED), 4) == [HOLD | RUN | ring << 4, start + 4 if not ring else 64 + 2, 1, start]     # four words wait in the queue
    b.write(R.glob(R.G_CTRL), 1)
    b.write(R.eng(0, R.E_FLAGS), 0x100)
    b.clock(100)
    after = start + 2 if not ring else 64
    ctrl, addr, left, kept = b.read(R.glob(FEED), 4)
    assert (ctrl & 0x280, left, kept) == (0x200, 0, after)                                                   # all five have left memory
    b.write(R.eng(0, R.E_FLAGS), 0x208)
    b.clock(100)
    ctrl, addr, left, kept = b.read(R.glob(FEED), 4)
    assert (ctrl & 0x280, addr, left, kept) == (0x200, after + 3, 0, after)                                   # the last three came again
    assert b.read(R.eng(0, R.E_TXFIFO)) == 3


@pytest.mark.parametrize("code", ({}, dict(tx="nrzi", rx="nrzi"), dict(tx="manchester", rx="manchester"),
                                  dict(stuff_n=5, tx_stuff=True, rx_destuff=True), dict(tx="nrzi", rx="nrzi", stuff_n=6, ones_only=True, tx_stuff=True, rx_destuff=True)))
@pytest.mark.parametrize("damage", (False, True))
def test_every_line_code(code, damage):
    """Engine 0 sends three words and their checksum to engine 1, also with stuffed bits in the checksum. Damage: another start value there."""
    b, verdicts = Board(CHIP, TOP, uio_in=0xFF, ena=1), []
    for poly, reflect, words in ((0x4599, 0, (0xFFFF, 0, 0x7C1F)), (0x2001, 1, (0x1234, 0xFFFF, 0xFC00)), (0x4599, 0, (0, 0, 0)), (0x2001, 1, (0xFFFF,) * 3)):
        length = 15 - 1 if not reflect else 14 - 1
        set_up = dict(div=6, shift=R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=reflect, rx_lsb=reflect), code=R.code_cfg(**code))
        b.setup_engine(0, assemble(f"crcinit tx\nset l0=1 [7]\nmode {'txstuff' * ('tx_stuff' in code)}\nset l0=0 [3]\nld x 47\nld y {length}\nset l1=0\n"
                                   "a: out l0 tsr crc [2]\njmp x-- a\nb: out l0 sum [2]\njmp y-- b\nhalt"), lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}), **set_up)
        half = 0 if code.get("tx") == "manchester" else 1
        b.setup_engine(1, assemble(f"crcinit rx\nmode {'rxdestuff' * ('rx_destuff' in code)}\nld x 47\nld y {length}\nwait low l0\nwait low l1 resync\n" + "nop\n" * half +
                                   "a: in l0 dec crc [2]\njmp x-- a\nb: in l0 dec sum [2]\njmp y-- b\njmp badsum bad\nirq\nbad: halt"),
                       lanein0=R.lane_in(R.uo(0), R.uo(1)), **set_up)
        for pin in (0, 1):
            b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(0, pin))
        b.write(R.eng(0, R.E_PC), 0b1111)
        for unit, start in ((0, 0x3FFF), (1, 0x3FFE if damage else 0x3FFF)):
            b.write(R.glob((R.CRC0, R.CRC1)[unit]), [length | reflect << 5 | 0x40 | unit << 7 | unit << 9, poly, 0, start, 0])
        b.write(R.eng(0, R.E_TXFIFO), words[0])
        for w in words[1:]:
            b.write(R.eng(0, R.E_TXFIFO), w)
        b.write(R.eng(1, R.E_FLAGS), 15)
        b.write(R.glob(R.G_CTRL), 3)
        b.clock(6 * 4 * 2 * 100)
        assert b.read(R.eng(1, R.E_CTRL)) == 0
        assert [b.read(R.eng(1, R.E_RXFIFO)) for _ in range(3)] == list(words)
        verdicts.append(b.read(R.eng(1, R.E_FLAGS)) >> 3 & 1)
    assert verdicts == [not damage] * 4


@pytest.mark.parametrize("delay", range(12))
def test_a_word_on_its_way(delay):
    """Wherever the feeder is with a word when UNDO or KEEP comes, that word belongs to the message that is over."""
    nops = "nop\n" * delay
    b = one(f"wait doorbell\npull block\n{nops}undo tx\nirq\nhalt")
    b.write(R.SRAM_BASE + 64, list(range(64)))
    b.write(R.glob(FEED + 1), [100, 9])
    b.write(R.glob(FEED), HOLD | RUN)
    b.clock(100)
    b.write(R.glob(R.G_CTRL), 1)
    b.write(R.eng(0, R.E_FLAGS), 0x100)
    b.clock(100)
    assert b.read(R.glob(FEED + 1), 3) == [104, 5, 100]                      # the first four again, and nothing before them
    assert b.read(R.eng(0, R.E_TXFIFO)) == 4

    for word, after in ("undo", (128, 128)), ("keep", (129, 129)):
        b = one(f"wait doorbell\nset l0=1\nin l0\npush block\n{nops}{word} rx\nirq\nhalt")
        b.write(R.glob(FEED + 5), [128, 0])
        b.write(R.glob(FEED + 4), HOLD | RUN | ENDLESS | TO_MEMORY)
        b.write(R.glob(R.G_CTRL), 1)
        b.write(R.eng(0, R.E_FLAGS), 0x100)
        b.clock(100)
        assert (b.read(R.glob(FEED + 5)), b.read(R.glob(FEED + 7))) == after


def test_undo_of_half_a_word():
    """The bits of a broken-off word are forgotten, and only in the direction that is undone."""
    for way in "tx", "rx", "tx rx":
        b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        b.setup_engine(0, assemble("out l0 tsr\n" * 5 + "in l0\n" * 3 + f"undo {way}\n" + "in l0\n" * (13 if way == "tx" else 16) + "out l0 tsr\nhalt"), div=1,
                       shift=R.shift_cfg(tx_bits=0, rx_bits=0), lanecfg=R.lane_cfg({0: {"oe"}}), lanein0=R.lane_in(R.uio(0)))
        b.write(R.eng(0, R.E_TXFIFO), 0xF800)
        b.write(R.glob(R.G_CTRL), 1)
        b.clock(200)
        running = b.read(R.eng(0, R.E_CTRL)) & 1
        assert b.read(R.eng(0, R.E_RXFIFO)) == 0xFFFF
        assert running == ("tx" in way)                                     # a new word is needed, or the old one goes on


def test_reset_of_the_feeder():
    """A reset in the middle of everything leaves no setting behind: one that stayed could switch HOLD off (LOOK) in the next program."""
    b = one("halt")
    fresh = b.read(R.glob(FEED), 16)
    for ch in range(4):
        b.write(R.glob(FEED + 4 * ch + 1), [77 + ch, 3])
        b.write(R.glob(FEED + 4 * ch), 0xFFFF)
    b.clock(50)
    assert all(b.read(R.glob(FEED + 4 * ch)) != fresh[4 * ch] for ch in range(4))
    b.sim.rst_n = 0
    b.clock(10)
    b.sim.rst_n = 1
    b.clock(10)
    assert b.read(R.glob(FEED), 16) == fresh == [0] * 16
