"""The full-speed USB device of `full/`, whose sender sees by itself whether the packet before it was right"""

import glob
import random

import pytest

import usbsum  # noqa: F401  (first: it changes the program)
import full
import kernel
from computer import Computer, usb
from test_full import tails, talk
from test_full import test_a_computer_recognises_a_serial_port, test_another_crystal_and_shaky_edges, test_a_stuffed_bit_behind_the_last_one, test_every_address  # noqa: F401


kernel_there = glob.glob(f"{kernel.bench.KERNEL}/boot/vmlinuz-*")


@pytest.mark.parametrize("seed", range(24))
def test_all_kinds_of_trouble(seed):
    """And every answer leaves room for the 20 ns that the pads of a real board may add, a quarter of a bit"""
    c = talk(f"sum {seed}")
    assert max(c.turnaround) < 6.5 - 20 / 83.3


@pytest.mark.parametrize("part", range(4))
def test_a_damaged_packet_meets_silence(part):
    """Any one bit wrong, without the exception of `full/`: not even a SYNC comes. Then the same packet once more, undamaged"""
    texts = [t for k, t in enumerate(tails()) if k % 4 == 0] + [bytes([k * 37 + 5 & 255 for k in range(n)]) for n in (1, 2, 8)]
    r = random.Random(f"damage {part}")
    for text in texts[part::4]:
        c = Computer(gap=r.uniform(2, 30))
        c.plug_in()
        for again in range(3):
            for k in range(8, 8 * len(text) + 24):
                bad = bytearray(usb.data(f"DATA{c.out_toggle}", text))
                bad[k // 8] ^= 1 << k % 8
                c.wait(r.uniform(0, 60))
                c.send(usb.token("OUT", c.address, 1))
                assert c.answer(c.send(bytes(bad))) is None and c.broken == 0, (text.hex(), k)
        assert c.write_text(text)
        c.wait(12 * 9 * 12e6 / c.baud)
        assert c.heard() == text


@pytest.mark.parametrize("where, old, new, noise", [
    ("USB_TX", "        jmp !pin l3 tell ", "        nop ;", ("data",)), ("PORT", "        andi r1, 16\n        bne  d7\n", "        andi r1, 16\n        nop\n", ("data",))])
def test_mistakes_are_noticed(monkeypatch, where, old, new, noise):
    """The sender doesn't look, or the byte-engine doesn't look at the sender"""
    text = getattr(full, where)
    assert text.count(old) == 1
    monkeypatch.setattr(full, where, text.replace(old, new))
    failed = 0
    for seed in range(8):
        try:
            assert talk(f"mistake {seed}", noise=noise * 3).broken == 0
        except AssertionError:
            failed += 1
    assert failed > 4


def test_shorter():
    assert full.image()[3] - full.CODE - usbsum.FREE == 415


@pytest.mark.skipif(not kernel_there, reason="get the kernel first: linux/fetch.sh")
def test_a_real_linux():
    lines = kernel.texts()
    got, _, log, _ = kernel.linux(lines)
    assert got == [x[::-1] for x in lines] and all(status == 0 for _, status, _ in log)
