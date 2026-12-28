"""At the edge of what each standard allows the other end. Ethernet's jitter is a known limit of a 60 MHz chip: 8 ns, not 13.5."""

import pytest

from kind.kind import LIMITS, eth_listen, usb_fw, usb_listen

KNOWN = {"eth jitter": 8}


@pytest.mark.parametrize("name", [n for n, k in LIMITS.items() if k.allowed is not None])
def test_at_the_edge(name):
    k = LIMITS[name]
    for seed in range(100, 105):
        assert k.trial(KNOWN.get(name, k.allowed), seed)


def test_ethernet_with_everything_at_once():
    for seed in range(4):
        assert eth_listen(seed, jitter=7, ppm=200 if seed % 2 else -200, gap_us=4.7)


def test_the_old_end_of_packet_program_is_noticed(monkeypatch):
    """It looked once, and took both wires low between J and K for the end of the packet"""
    text = usb_fw.USB_EOP
    look = "        jmp pin l1 low              ; D+ high: K\n"
    old = text.replace("wait low l0\n" + look, "wait low l0 [3]\n" + look)
    old = old[:old.index("        nop [3]")] + old[old.index("        push"):]
    assert old != text
    monkeypatch.setattr(usb_fw, "USB_EOP", old)
    assert usb_listen(0) and usb_listen(0, skew=30)
    assert not usb_listen(0, skew=100)
