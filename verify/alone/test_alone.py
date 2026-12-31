"""The chip that starts by itself from an ordinary flash (alone.patch)"""

import random

import pytest

from lib.board import R  # (first: it sets the paths)
import proofs
from braavos.byteasm import assemble
from finder import Bench, devices, driver, finder, visit
from flash import CSN, Alone, Flash, flash_of
from image import BLOCK, G_CTRL, STEP, build, crc8
from lib.prove import run_jobs
from prove import top

BOOT, MBOX = R.glob(R.BOOT), R.glob(R.MBOX)
START = ("w", G_CTRL, [0x500])


def hello(word):
    """A program that hands a word to whoever asks, and raises HOST_IRQ"""
    return [("w", 0, assemble(f"li r1, {word}\nout r1, 0xB0\nldi r1, 1\nout r1, 0xB2\nhalt")[0]), START]


def answer(b):
    b.clock(200)
    if not b.sim.uo_out >> 6 & 1:
        return None
    b.spi = CSN
    b.clock(8)
    return b.read(MBOX)


def test_proofs():
    top.load(proofs.OLD, top.MEMORIES), top.load(proofs.SRC, top.MEMORIES)
    assert run_jobs(proofs.jobs())


def test_the_switches_choose_one_of_32_programs():
    images = {n: build(hello(0x1000 + n)) for n in range(32)}
    for n in range(32):
        b = Alone(Flash(flash_of(images)), pick=n)
        assert b.boot() < 12_000 and b.flash.reads == [n * STEP] and not b.flash.wrong
        assert answer(b) == 0x1000 + n and b.read(BOOT) == 2


def test_the_whole_chip_arrives():
    """Random words for the whole memory and all four program stores: 3 ms"""
    r = random.Random(1)
    ram, bank = [r.getrandbits(16) for _ in range(512)], [r.getrandbits(16) for _ in range(128)]
    b = Alone(Flash(flash_of({0: build([("w", 0, ram), ("w", R.BANK_BASE, bank)])})))
    n = b.boot()
    b.spi = CSN
    b.clock(8)
    assert b.read(0, 512) == ram and [b.read(R.BANK_BASE + i) for i in range(128)] == bank and n < 180_000


@pytest.mark.parametrize("late", range(5))
def test_a_slow_flash_and_long_wires(late):
    """From SCK at the chip's pin to the answer at the chip's pin: 4 clocks (67 ns) are fine, one more is too late"""
    b = Alone(Flash(flash_of({0: build(hello(77))}), late=late))
    if late < 4:
        b.boot()
        assert answer(b) == 77
    else:
        b.clock(100_000)
        assert not b.sim.uo_out >> 6 & 1 and len(b.flash.reads) > 5            # it tries for ever


@pytest.mark.parametrize("what, data, level", [("nobody there, wire high", None, 1), ("nobody there, wire low", None, 0), ("empty flash", b"", 1), ("zeros", bytes(9999), 1), ("noise", 5, 1)])
def test_without_an_image_nothing_is_written(what, data, level):
    """The chip tries again and again, writes nothing, and a computer that comes later finds it as after a reset"""
    r = random.Random(5)
    f = Flash(bytes(r.getrandbits(8) & 0xFD for _ in range(9999)) if data == 5 else data or b"")
    if data is None:
        f.clock = lambda out, oe, f=f: (setattr(f, "cs", 1), f.reads.append(0) if oe == 0xEB and not out & 1 else 0) and level
    b = Alone(f)
    wrote = []
    b.every_clock.append(lambda s: wrote.append(s.uo_out & 0x7F) if s.uo_out & 0x7F else 0)
    b.clock(30_000)
    assert len(f.reads) > 4 and not wrote
    b.spi = CSN
    b.clock(700)                                            # the try that is going on comes to its end
    assert b.sim.uio_oe == 0 and b.read(R.glob(R.G_ID)) == 0xC401 and b.read(BOOT) == 0
    b.clock(20_000)
    assert b.sim.uio_oe == 0


def test_a_flash_that_wakes_up_late():
    b = Alone(Flash(flash_of({0: build(hello(5))}), asleep=60_000))
    b.boot()
    assert answer(b) == 5 and b.n > 60_000


def test_a_flash_that_another_project_left_in_quad_reading():
    """Nobody takes its power away when another project of the chip is chosen. The eight ones before the command wake it up: the first try is right,
    also for a computer or a program that asks only once, and never do chip and flash drive the same wire"""
    b = Alone(Flash(flash_of({0: build(hello(5))}), asleep_in_quad=True))
    b.boot()
    assert answer(b) == 5 and len(b.flash.reads) == 1 and not b.flash.wrong
    b = Alone(Flash(flash_of({9: build(hello(6))}), asleep_in_quad=True), strap=CSN)
    b.clock(100)
    b.write(BOOT, 9)
    b.clock(12_000)
    assert b.read(MBOX) == 6 and b.read(BOOT) == 2 and not b.flash.wrong


REGISTERS = [R.eng(e, a) for e in range(4) for a in range(32) if a != R.E_RXFIFO] + [G_CTRL] + [R.glob(R.G_PINSEL) + i for i in range(14)] + [R.glob(c) + i for c in (R.CRC0, R.CRC1) for i in range(6)]


def registers(b):
    b.clock(300)
    b.spi = CSN
    b.clock(8)
    return [b.read(a) for a in REGISTERS]


def test_a_damaged_try_leaves_nothing_in_the_registers():
    """The bits that send a block to another address, and some others: after the second try every register is as after a clean start"""
    image, clean = build(hello(0xABCD)), None
    for bit in [None, *(BLOCK * 8 * k + i for k in range(len(image) // BLOCK - 1) for i in range(8, 24)), *random.Random(4).sample(bits_of(image), 30)]:
        spoiled = bytearray(image)
        if bit is not None:
            spoiled[bit // 8] ^= 0x80 >> bit % 8
        f = Flash(None)
        f.data = lambda a, f=f, s=bytes(spoiled): (s if len(f.reads) == 1 else image)[a] if a < len(image) else 0xFF
        b = Alone(f)
        b.until(lambda s: s.uo_out >> 6 & 1, 60_000)
        clean = clean or registers(b)
        assert bit is None or registers(b) == clean, bit


def test_nobody_drives_against_the_device():
    """The unknown device hangs on uio4 and talks before the chip has started: the chip must not hold that pin while it reads the flash"""
    b = Bench(Flash(flash_of({0: finder(LIBRARY)})), LIBRARY[0], "alone")
    held = []
    b.every_clock.append(lambda s: held.append(b.n) if s.uio_oe >> 4 & 1 else 0)
    b.boot()
    assert not held


def bits_of(image):
    """All of them, but for the end mark: of its first byte only the lower half counts, and what comes behind it is never read"""
    return range(8 * (len(image) - BLOCK))


def test_every_turned_bit():
    """One bit of the image arrives wrong, once: never does a damaged program start, and at the second try the right one does.
    When it is wrong for good, nothing ever starts"""
    image = build(hello(0xABCD))
    odd = []
    for bit in bits_of(image):
        spoiled = bytearray(image)
        spoiled[bit // 8] ^= 0x80 >> bit % 8
        f = Flash(None)
        f.data = lambda a, f=f, s=bytes(spoiled): (s if len(f.reads) == 1 else image)[a] if a < len(image) else 0xFF
        b = Alone(f)
        seen = []
        b.every_clock.append(lambda s: seen.append(len(f.reads)) if s.uo_out >> 6 & 1 else 0)
        b.until(lambda s: s.uo_out >> 6 & 1, 60_000, f"bit {bit}")
        if answer(b) != 0xABCD or seen[0] != 2:
            odd.append(bit)
    assert not odd


def test_a_wrong_end_mark():
    """Its lower half is looked at: wrong once, then everything is read again. The upper half doesn't matter"""
    image = build(hello(0xABCD))
    for bit in range(8):
        f = Flash(None)
        f.data = lambda a, f=f: (image[a] if a < len(image) else 0xFF) ^ (0x80 >> bit if a == len(image) - BLOCK and len(f.reads) == 1 else 0)
        b = Alone(f)
        b.until(lambda s: s.uo_out >> 6 & 1, 60_000)
        assert answer(b) == 0xABCD and len(f.reads) == 1 + (bit > 3)


def test_wrong_for_good():
    image = build(hello(0xABCD))
    r = random.Random(9)
    for bit in r.sample(bits_of(image), 60):
        spoiled = bytearray(image)
        spoiled[bit // 8] ^= 0x80 >> bit % 8
        b = Alone(Flash(bytes(spoiled)))
        b.clock(40_000)
        assert not b.sim.uo_out >> 6 & 1 and len(b.flash.reads) > 2


def test_control_without_the_checksum():
    """Blocks whose checksum was made for the damaged words: now damaged programs do start"""
    image, r, started = build(hello(0xABCD)), random.Random(3), 0
    for _ in range(40):
        spoiled = bytearray(image)
        spoiled[BLOCK + 3 + r.randrange(10)] ^= 1 << r.randrange(8)
        spoiled[2 * BLOCK - 1] = crc8(spoiled[BLOCK:2 * BLOCK - 1])
        b = Alone(Flash(bytes(spoiled)))
        b.boot()
        started += answer(b) != 0xABCD
    assert started > 30


@pytest.mark.parametrize("seed", range(6))
def test_a_computer_that_talks_in_between(seed):
    """The host asks for an image and goes on talking at any moment, also in the middle of a word: what it sends while the flash is read, and until its CS_n
    was high, is not heard, and the next transaction is as always"""
    r = random.Random(seed)
    b = Alone(Flash(flash_of({200: build(hello(9))})), strap=CSN)
    b.clock(100)
    assert not b.flash.reads and b.sim.uio_oe == 0           # no computer in mode 0 begins with SCK high and CS_n low
    b.write(BOOT, 200)
    b.clock(r.randrange(60))
    while not b.flash.reads or not b.flash.cs:
        b.transfer([2, 0, 0] + [r.getrandbits(8) for _ in range(r.randrange(2, 40))])
        b.clock(r.randrange(1, 30))
    b.clock(20)
    assert b.flash.reads == [200 * STEP] and not b.flash.wrong
    assert b.read(MBOX) == 9 and b.read(0, 6) == hello(9)[0][2]


def test_a_missing_image_does_no_harm():
    """A program asks for an image that isn't there: it goes on, and can see that it failed"""
    text = f"""        ldi  r1, 7
        out  r1, {R.BOOT}
wait:   in   r2, {R.BOOT}
        mov  r3, r2
        andi r3, 1
        bne  wait
        addi r2, r2, 0x15
        out  r2, 0xB0
        ldi  r1, 1
        out  r1, 0xB2
        halt"""
    b = Alone(Flash(flash_of({0: build([("w", 0, assemble(text)[0]), START])})))
    b.boot()
    b.clock(3000)
    assert b.flash.reads == [0, 7 * STEP] and answer(b) == 0x15


def test_a_stop_takes_back_a_start():
    """An image means what the same transfers from a computer mean, also when it starts something and stops it again"""
    for more, runs in (([], 0x103), ([("w", G_CTRL, [0x220])], 1), ([("w", R.eng(0, 0), [0])], 0x102), ([("w", G_CTRL, [0x230]), ("w", R.eng(1, 0), [1])], 2)):
        loop = [("w", 0, assemble("x: b x")[0]), ("w", R.BANK_BASE, [0] * 64)]
        b = Alone(Flash(flash_of({0: build([*loop, ("w", G_CTRL, [0x503]), *more])})))
        b.boot()
        b.spi = CSN
        b.clock(8)
        assert b.read(G_CTRL) == runs


def test_one_program_calls_the_next():
    """32 programs, each one reads its number out of the flash's next image: a chip that goes through a flash by itself"""
    def step(n):
        return build([("w", 0, assemble(f"li r1, {n + 1}\nout r1, {R.BOOT}\nx: b x")[0]), START])
    b = Alone(Flash(flash_of({**{n: step(n) for n in range(32)}, 32: build(hello(0xE4D))})))
    b.until(lambda s: s.uo_out >> 6 & 1, 500_000)
    assert [a // STEP for a in b.flash.reads] == list(range(33)) and answer(b) == 0xE4D and not b.flash.wrong


LIBRARY = devices("find", 16)


@pytest.mark.parametrize("i", range(0, 16, 3))
def test_who_is_there(i):
    number, got, right = visit(LIBRARY, LIBRARY[i], f"test/{i}")
    assert number == i + 1 and right


def test_a_stranger_is_not_guessed():
    known, stranger = LIBRARY[:8], LIBRARY[9]
    assert visit(known, stranger, "stranger", limit=1_500_000) == (None, [], False)


def test_control_the_wrong_driver():
    """The driver of another device understands nothing"""
    i, p = 5, LIBRARY[5]
    flash = Flash(flash_of({0: driver(LIBRARY[1], wash=False)}))
    b = Bench(flash, p, "wrong")
    b.boot()
    b.up = b.ns
    b.clock(400_000)
    assert finder(LIBRARY) and i
    said = {"".join(map(str, bits)) for _, bits in b.said}
    assert not said & set(b.text().split("."))

