"""The chip as a USB keyboard that types what an unknown device says (typist.py)."""

import glob

import pytest

import linux
import moment
import typist
from computer import Computer, talker, trial
from usb import descriptor, request, set_address, usb

DEVICE, CONFIG, REPORT = typist.DEVICE_DESC, typist.CONFIG_DESC, typist.REPORT_DESC


def plain(**wave):
    return Computer(talker("typist", 1)[1], **wave)


def test_it_fits():
    for count in range(1, 9):
        words, slots = typist.image(count, True)
        assert len(words) <= 512 and slots >= 5


def test_no_packet_ends_in_six_ones():
    """The sender has no place for a stuffed bit behind the last bit, so nothing that the chip sends may need one"""
    assert not [p.hex() for p in typist.every_packet() if typist.unfinished(p)]
    assert any(typist.unfinished(usb.data("DATA0", bytes([k]))) for k in range(256)), "the check itself sees nothing"


# ------------------------------------------------------------------------- computers that behave like real ones, as in partner/test_usb_partner.py
def enumerate_(h):
    assert h.read(descriptor(1, 8)) == DEVICE[:8]
    assert h.write(set_address(5))
    h.address = 5
    assert h.read(descriptor(1, 18)) == DEVICE


def as_linux(h):
    h.plug_in()


def as_windows(h):
    assert h.read(descriptor(1, 64)) == DEVICE
    assert h.write(set_address(5))
    h.address = 5
    assert h.read(descriptor(2, 255)) == CONFIG


def any_length(h):
    """What the device has, but not more than the computer wants"""
    for n in (1, 7, 8, 9, 10, 17, 18, 19, 23, 24, 33, 34, 35, 64, 256, 65535):
        assert h.read(descriptor(1, n)) == DEVICE[:n], n
        assert h.read(descriptor(2, n)) == CONFIG[:n], n
        assert h.read(request(0x81, 6, 0x2200, 0, n)) == REPORT[:n], n


def bus_reset(h):
    enumerate_(h)
    assert h.write(request(0, 9, 1))
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    h.in_()
    h.reset()
    assert h.in_().name == "NAK", "still busy with the transfer before the reset"
    assert h.read(descriptor(1, 8)) == DEVICE[:8]
    assert h.read(request(0x80, 8, 0, 0, 1)) == b"\0"


def keep_alive(h):
    enumerate_(h)
    for _ in range(3):
        h.idle_pulse()
    assert h.read(descriptor(2, 34)) == CONFIG


def lost_acknowledge(h):
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    first = h.in_(ack=False)
    h.wait(20)
    assert h.in_().raw == first.raw
    assert h.in_().payload == DEVICE[8:16]
    assert h.out("SETUP", "DATA0", set_address(9)) == "ACK"
    first = h.in_(ack=False)
    h.wait(30)
    assert h.in_().raw == first.raw                             # still at the old address
    h.address = 9
    assert h.read(descriptor(1, 8)) == DEVICE[:8]


def new_request_in_the_middle(h):
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    h.in_()
    assert h.read(descriptor(1, 18)) == DEVICE


def refused(h):
    assert h.read(descriptor(3, 255)) is None
    assert h.in_().name == "STALL"
    assert h.read(descriptor(1, 18)) == DEVICE


def ends_early(h):
    assert h.read(descriptor(1, 18), stop=1) == DEVICE[:8]
    assert h.in_().name == "NAK", "data after the end of the transfer"
    assert h.read(descriptor(1, 18)) == DEVICE


def status_and_configuration(h):
    assert h.read(request(0x80, 0, 0, 0, 2)) == b"\0\0"
    for n in (0, 1, 0):
        assert h.write(request(0, 9, n))
        assert h.read(request(0x80, 8, 0, 0, 1)) == bytes([n])


def broken_packets(h):
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    h.send(usb.token("OUT", 0, 0))
    h.send(usb.data("DATA1", bytes(40)))
    h.wait(30)
    assert h.read(descriptor(1, 18)) == DEVICE
    h.send(usb.token("SETUP", 0, 0))
    h.send(usb.data("DATA0", b"\x80\x06"))
    h.wait(30)
    assert h.read(descriptor(1, 18)) == DEVICE
    for n in range(4, 60, 7):
        wave = usb.waveform(usb.data("DATA0", descriptor(1, 18)), start_ns=h.b.ns + 2000)[:n]
        wave[-1] = (wave[-1][0], usb.J)
        h.send(usb.token("SETUP", 0, 0))
        h._play(wave)
        h.wait(12)
        h.idle_pulse()
        assert h.read(descriptor(1, 18)) == DEVICE, n


def damaged(h):
    """One wrong bit: no answer, and nothing is done"""
    h.send(usb.token("SETUP", 0, 0))
    for i in range(8, 88, 9):
        bad = bytearray(usb.data("DATA0", set_address(3)))
        bad[i // 8] ^= 1 << i % 8
        h.send(usb.token("SETUP", 0, 0))
        assert h.answer(h.send(bytes(bad))) is None, f"answers data with bit {i} wrong"
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    for i in range(24):
        bad = bytearray(usb.token("IN", 0, 0))
        bad[i // 8] ^= 1 << i % 8
        assert h.answer(h.send(bytes(bad))) is None, f"answers a token with bit {i} wrong"
    assert h.in_().payload == DEVICE[:8]


def others(h):
    """Packets for other devices on the same hub go by"""
    enumerate_(h)
    h.address = 6
    assert h.in_() is None and h.in_(endpoint=1) is None
    assert h.out("SETUP", "DATA0", set_address(9)) is None
    h.address = 5
    assert h.in_(endpoint=2) is None
    assert h.out("OUT", "DATA0", b"\1", ) in ("ACK", None)
    assert h.read(descriptor(1, 18)) == DEVICE


SITUATIONS = [enumerate_, as_linux, as_windows, any_length, bus_reset, keep_alive, lost_acknowledge, new_request_in_the_middle, refused, ends_early,
              status_and_configuration, broken_packets, damaged, others]


@pytest.mark.parametrize("clock", ["good", "bad"])
@pytest.mark.parametrize("situation", SITUATIONS, ids=lambda f: f.__name__.strip("_"))
def test_difficult_computer(situation, clock):
    h = plain(**(dict(ppm=15000, jitter_ns=50) if clock == "bad" else {}))
    situation(h)
    assert not h.clash, "two transmitters on the bus"


# -------------------------------------------------------------------------------------------------------------- and it types
@pytest.mark.parametrize("kind", ["calm", "torrent", "pulled", "rubbish", "asleep"])
def test_devices(kind):
    for i in {"calm": (3, 5), "torrent": (0,), "pulled": (2, 4), "rubbish": (6,), "asleep": (1, 7)}[kind]:
        p, wrong, n = trial(kind, "typist", i, n=5 if kind != "torrent" else None)
        assert not wrong, f"{p.name}: {wrong}"


def test_as_fast_as_the_computer_asks():
    """A real port asks every 8 ms: one key each time, a release only between two equal ones"""
    p, wrong, n = trial("calm", "typist", 1, n=2, every=8)
    assert not wrong and n == 2


@pytest.mark.parametrize("kind, i, idea", [("pulled", 5, "silence"), ("calm", 2, "letting go"), ("asleep", 7, "waking")])
def test_without_an_idea(kind, i, idea):
    assert trial(kind, "typist", i, without=idea)[1]


def test_every_moment():
    p, out = moment.sweep("typist", 6, step=11_000)
    assert not [x for x in out if x[3]] and max(x[2] for x in out) < 6


def test_every_moment_of_a_frame():
    """The question for keys may follow the keep-alive after two bit times, just when a fast device has brought four words"""
    assert not [x for x in moment.sweep("n93", 6, step=1_300, only=("frame",))[1] if x[3]]
    assert [x for x in moment.sweep("n93", 6, step=1_300, only=("frame",), program=typist.program_without("restart"))[1] if x[3]]


def test_an_answer_that_waits_for_the_device_is_late():
    p, out = moment.sweep("typist", 6, step=2_500, program=typist.program_without("haste"))
    assert [x for x in out if x[3]]


@pytest.mark.skipif(not glob.glob(f"{linux.bench.KERNEL}/boot/vmlinuz-*"), reason="get the kernel first: linux/fetch.sh")
def test_a_real_linux_types_it():
    p, got, said, text = linux.trial("typist", 3, 4)
    assert got == said and len(got) == 4 and "USB HID v1.11 Keyboard" in text, text[-3000:]
