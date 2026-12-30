"""The chip as a USB mouse on computers that behave like real ones (partner/usb.py)."""

import pytest

from usb import BIT, Host, R, descriptor, fw, request, run, set_address, usb  # noqa: F401

DEVICE, CONFIG = fw.DEVICE_DESC, fw.CONFIG_DESC


def enumerate_(h):
    assert h.read(descriptor(1, 8)) == DEVICE[:8]
    assert h.write(set_address(5))
    h.address = 5
    assert h.read(descriptor(1, 18)) == DEVICE


def as_linux(h):
    """Asks for 64 bytes, resets the bus after the first packet, and asks for 9 bytes of the configuration before the whole."""
    h.reset()
    assert h.read(descriptor(1, 64), stop=1) == DEVICE[:8]
    h.reset()
    assert h.write(set_address(7))
    h.address = 7
    assert h.read(descriptor(1, 18)) == DEVICE
    assert h.read(descriptor(2, 9)) == CONFIG[:9]
    assert h.read(descriptor(2, 34)) == CONFIG


def as_windows(h):
    """Asks for more than there is."""
    assert h.read(descriptor(1, 64)) == DEVICE
    assert h.write(set_address(5))
    h.address = 5
    assert h.read(descriptor(2, 255)) == CONFIG


def any_length(h):
    """The longest answer that the device has and the computer wants, or STALL. It never hangs."""
    for n in (1, 7, 8, 9, 17, 18, 19, 33, 34, 35, 64, 256, 65535):
        assert h.read(descriptor(1, n)) == (DEVICE if n >= 18 else DEVICE[:8] if n >= 8 else None), n
        assert h.read(descriptor(2, n)) == (CONFIG if n >= 34 else CONFIG[:9] if n >= 9 else None), n


def bus_reset(h):
    enumerate_(h)
    assert h.write(request(0, 9, 1))
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    h.in_()
    h.reset()
    assert h.in_().name == "NAK", "still busy with the transfer before the reset"
    assert h.read(descriptor(1, 8)) == DEVICE[:8]               # at address 0 again
    assert h.read(request(0x80, 8, 0, 0, 1)) == b"\0"           # and not configured


def keep_alive(h):
    """The short pulse of every millisecond is no reset."""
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
    """Data that is too long, too short or cut off, and then an ordinary request."""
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
    """One wrong bit: no answer, and nothing is done."""
    h.send(usb.token("SETUP", 0, 0))
    for i in range(8, 88, 9):
        bad = bytearray(usb.data("DATA0", set_address(3)))
        bad[i // 8] ^= 1 << i % 8
        h.send(usb.token("SETUP", 0, 0))
        assert h.answer(h.send(bytes(bad))) is None, f"answers data with bit {i} wrong"
    assert h.out("SETUP", "DATA0", descriptor(1, 18)) == "ACK"
    for i in range(8, 24):
        bad = bytearray(usb.token("IN", 0, 0))
        bad[i // 8] ^= 1 << i % 8
        assert h.answer(h.send(bytes(bad))) is None, f"answers a token with bit {i} wrong"
    assert h.in_().payload == DEVICE[:8]


def reports(h):
    """The mouse moves: endpoint 1."""
    def put(payload):
        return run(fw.send_report(h.b.host, payload))
    enumerate_(h)
    assert h.write(request(0, 9, 1))
    assert h.write(request(0x21, 10))                           # SET_IDLE
    assert h.read(request(0x81, 6, 0x2200, 0, 52 + 64)) == fw.REPORT_DESC
    assert h.in_(endpoint=1).name == "NAK"
    assert put(b"\1\2\3\0")
    assert not put(b"\1\2\3\0"), "the last report is still there"
    first = h.in_(endpoint=1, ack=False)
    h.wait(20)
    assert first.raw == h.in_(endpoint=1).raw == usb.data("DATA0", b"\1\2\3\0")
    assert h.in_(endpoint=1).name == "NAK"
    assert put(b"\xff" * 4)
    assert h.read(descriptor(1, 18)) == DEVICE
    assert h.in_(endpoint=1).raw == usb.data("DATA1", b"\xff" * 4)
    assert put(b"\0" * 4)
    h.address = 6
    assert h.in_(endpoint=1) is None
    h.address = 5
    assert h.in_(endpoint=1).raw == usb.data("DATA0", b"\0" * 4)
    assert h.in_(endpoint=2) is None


def reset_while_a_report_waits(h):
    """The computer sets the port up anew while a movement waits. It expects DATA0 then and throws a DATA1 away as one that it has already"""
    put = lambda payload: run(fw.send_report(h.b.host, payload))
    for again in (h.reset, lambda: None):                       # (a computer may also configure it anew without a reset)
        enumerate_(h)
        assert h.write(request(0, 9, 1))
        for k in range(2):
            assert put(bytes([k, 0, 0, 0]))
            r = h.in_(endpoint=1)
            assert r.raw == usb.data(f"DATA{k}", bytes([k, 0, 0, 0]))
        assert put(b"\1\0\0\0") and h.in_(endpoint=1).name == "DATA0"
        assert put(b"\0\0\0\0")
        again()
        if h.address == 0:
            enumerate_(h)
        assert h.write(request(0, 9, 1))
        assert h.in_(endpoint=1).name == "NAK"
        assert put(b"\1\2\3\0") and h.in_(endpoint=1).raw == usb.data("DATA0", b"\1\2\3\0")
        h.reset()


def configured_while_a_report_is_written(h):
    """The computer configures the mouse at any moment of our host's work on a movement: what it fetches afterwards begins with DATA0"""
    enumerate_(h)
    assert h.write(request(0, 9, 1))
    assert run(fw.send_report(h.b.host, b"\1\0\0\0")) and h.in_(endpoint=1).name == "DATA0"
    now, transfer = h.b.sim.snapshot(), h.b.host.xfer
    for k in range(12):
        h.b.sim.restore(now)
        calls = []

        async def xfer(data):
            calls.append(0)
            if len(calls) == k + 1:
                assert h.write(request(0, 9, 1))
            return await transfer(data)
        h.b.host.xfer = xfer
        run(fw.send_report(h.b.host, b"\0\0\0\0"))
        h.b.host.xfer = transfer
        if len(calls) <= k:
            return
        r = h.in_(endpoint=1)
        assert r.name in ("NAK", "DATA0"), (k, r)
    raise AssertionError("the host does more than that")


SITUATIONS = [enumerate_, as_linux, as_windows, any_length, bus_reset, keep_alive, lost_acknowledge, new_request_in_the_middle, refused,
              ends_early, status_and_configuration, broken_packets, damaged, reports, reset_while_a_report_waits,
              configured_while_a_report_is_written]


@pytest.mark.parametrize("clock", ["good", "bad"])
@pytest.mark.parametrize("situation", SITUATIONS, ids=lambda f: f.__name__.strip("_"))
def test_mouse(situation, clock):
    h = Host(**(dict(ppm=15000, jitter_ns=50) if clock == "bad" else {}))
    situation(h)
    assert not h.clash, "two transmitters on the bus"
