"""USB at full speed by program alone: 5 clocks a bit, and an answer may take 6.5 bits (USB 2.0, 7.1.18)"""

import glob
import random

import pytest

import computer
import full
import kernel
from computer import NOISE, Computer, descriptor, request, traffic, usb

GAPS = 2, 2.2, 2.5, 3, 4, 5, 7, 9, 11, 13, 16, 20, 30


def talk(seed, noise=NOISE, **wave):
    r = random.Random(seed)
    c = Computer(gap=r.choice(GAPS) if r.random() < 0.3 else r.uniform(2, 30), **wave)
    c.plug_in()
    traffic(c, r, noise=noise)
    return c


@pytest.mark.parametrize("gap", GAPS)
def test_a_computer_recognises_a_serial_port(gap):
    c = Computer(gap=gap)
    c.plug_in()
    assert 2.5 < min(c.turnaround) and max(c.turnaround) <= 6.5


@pytest.mark.parametrize("seed", range(24))
def test_text_both_ways(seed):
    talk(f"text {seed}", noise=())


@pytest.mark.parametrize("kind", NOISE)
@pytest.mark.parametrize("seed", range(4))
def test_trouble_on_the_cable(kind, seed):
    talk(f"{kind} {seed}", noise=(kind,) * 3)


@pytest.mark.parametrize("seed", range(24))
def test_all_kinds_of_trouble(seed):
    talk(f"all {seed}")


@pytest.mark.parametrize("wave", [dict(ppm=s * p, jitter_ns=j, skew_ns=k) for s in (-1, 1) for p, j, k in ((2000, 0, 0), (600, 12, 0), (600, 3, 8))], ids=str)
def test_another_crystal_and_shaky_edges(wave):
    """A host may be 500 ppm off, and we 2,500"""
    for seed in range(3):
        talk(f"wave {seed}", **wave)


def test_every_address():
    """The program works out the sum of its token itself"""
    for address in range(1, 128):
        c = Computer(gap=5)
        assert c.write(computer.partner.set_address(address))
        c.address = address
        c.wait(240)
        assert c.read(descriptor(1, 18)) == full.DEVICE, address


def tails():
    """Packets of every length behind whose last bit a stuffed one has to follow, one in 64"""
    r = random.Random("tails")
    for n in range(1, 9):
        found = 0
        while found < 4:
            text = r.randbytes(n)
            if usb.data("DATA0", text)[-1] >= 0xFC:
                found += 1
                yield text


def test_a_stuffed_bit_behind_the_last_one():
    """The engine then takes one bit more than there is"""
    for text in tails():
        for gap in (2, 9):
            c = Computer(gap=gap)
            c.plug_in()
            assert c.write_text(text)
            for _ in range(50):
                c.read_text()
            c.wait(12 * 9 * 12e6 / c.baud)
            assert c.heard() == text


@pytest.mark.parametrize("part", range(4))
def test_no_damaged_bit_gets_through(part):
    """Any one bit of a packet, also of those with a stuffed bit at the end: no ACK, and nothing on the serial line. One exception, which harms nobody: the
    first bit of the checksum, in some of the packets that end with a stuffed bit. With the bit behind the end the sum is then right again. The data is"""
    texts = [t for k, t in enumerate(tails()) if k % 4 == 0] + [bytes([k * 37 + 5 & 255 for k in range(n)]) for n in (1, 2, 8)]
    r, passed = random.Random(f"damage {part}"), 0
    for text in texts[part::4]:
        c, heard = Computer(gap=r.uniform(2, 30)), b""
        c.plug_in()
        for again in range(3):
            for k in range(8, 8 * len(text) + 24):
                bad = bytearray(usb.data(f"DATA{c.out_toggle}", text))
                bad[k // 8] ^= 1 << k % 8
                c.wait(r.uniform(0, 60))
                c.send(usb.token("OUT", c.address, 1))
                a = c.answer(c.send(bytes(bad)))
                if a:
                    assert (k, a.name) == (8 * len(text) + 8, "ACK") and bad[-1] >= 0xFC, (text.hex(), k, a)
                    c.out_toggle, heard, passed = c.out_toggle ^ 1, heard + text, passed + 1
                    c.wait(12 * 9 * 12e6 / c.baud)
        assert c.write_text(text)
        c.wait(12 * 9 * 12e6 / c.baud)
        assert c.heard() == heard + text
    assert passed < 9


def test_five_characters_can_wait():
    """While no computer asks. Drivers ask all the time; at 115,200 baud once in 0.4 ms is enough"""
    c = Computer(gap=9)
    c.plug_in()
    c.say(b"12345")
    c.wait(9000)
    assert [c.read_text(), c.wait(300), c.read_text()] == [b"1", None, b"2345"]


def test_a_reset_at_any_moment():
    for seed in range(12):
        r = random.Random(f"reset {seed}")
        c = Computer(gap=r.choice(GAPS))
        c.plug_in()
        for _ in range(3):
            c.write_text(r.randbytes(r.randrange(1, 9)))
            c.read_text(ack=r.random() < 0.5)
            c.b.clock(r.randrange(400))
            c.mine = None
            c.reset()
            c.plug_in()
            assert c.read(request(0x80, 0, 0, 0, 2)) == b"\0\0"


def test_a_packet_that_is_too_long():
    """A computer never sends one. What the device then says is rubbish, but its program must stay whole"""
    for n in (9, 10, 12, 16, 33, 64, 200):
        c = Computer(gap=9)
        c.plug_in()
        text = bytes(k * 7 + n & 255 for k in range(n))
        c.send(usb.token("OUT", c.address, 1))
        a = c.answer(c.send(usb.data("DATA0", text)))
        assert a is None or n < 11 and a.name == "ACK", n       # there is room for ten
        for _ in range(3):
            c.sof()
        c.wait(12 * 40 * 12e6 / c.baud if a else 100)
        assert a and n > 8 or c.heard() == b""
        if n == 10:                                             # taken, but not counted: the next packet would be lost
            c.reset()
            c.plug_in()
            a = None
        c.out_toggle, c.serial = int(a is not None), [(c.b.ns, 1)]
        traffic(c, random.Random(n), noise=())


needs_linux = pytest.mark.skipif(not glob.glob(f"{kernel.bench.KERNEL}/boot/vmlinuz-*"), reason="get the kernel first: linux/fetch.sh")


@needs_linux
def test_a_real_linux():
    """Its driver makes a serial port of the chip, and every line that a program there writes comes back from the device, backwards"""
    lines = kernel.texts()
    got, text, log, port = kernel.linux(lines)
    assert "new full-speed USB device" in text and "ttyACM0: USB ACM device" in text and "error" not in text, text[-3000:]
    assert got == [x[::-1] for x in lines] and all(status == 0 for _, status, _ in log)


# ---- can these tests fail?
def test_an_answer_that_is_too_late_is_noticed():
    with pytest.raises(AssertionError, match="answer after"):
        Computer(late=40).plug_in()


@pytest.mark.parametrize("name, old, new, noise", [
    ("no sum", "        xor  r7, r2\n        bne  d7\n", "        xor  r7, r2\n        nop\n", ("data",)),
    ("no stuffed bit at the end", "        bpl  got\n", "        nop\n", ()),
    ("a late yield", "        out  r1, LEFTI\n        jal  r1, yield\n", "        out  r1, LEFTI\n        nop\n", ()),
    ("repeated packets taken", "        bne  o4\n", "        nop\n", ("again",))])
def test_mistakes_are_noticed(monkeypatch, name, old, new, noise):
    assert full.PORT.count(old) == 1
    monkeypatch.setattr(full, "PORT", full.PORT.replace(old, new))
    failed = 0
    for seed in range(16):
        try:
            talk(f"mistake {seed}", noise=noise)
        except AssertionError:
            failed += 1
    assert failed


@needs_linux
def test_a_real_linux_notices(monkeypatch):
    """Endpoint 3 instead of 1 in what the chip says of itself: Linux still makes a port, but nothing comes out of it"""
    old = bytes.fromhex("07 05 81 02")
    assert full.CONFIGS.count(old) == 1
    monkeypatch.setattr(full, "CONFIGS", full.CONFIGS.replace(old, bytes.fromhex("07 05 83 02")))
    got, text, _, _ = kernel.linux(kernel.texts()[:2], seconds=2)
    assert got == [b""] and "BENCH port ok" in text
