"""Bad lines: senders that are off frequency, with jitter on every edge, any data, any phase.

Hypothesis picks the worst that the protocol allows and, when something breaks, shrinks it to the
smallest packet and disturbance that still does."""

import pytest
from hypothesis import example, given, strategies as st
from test_cores import basic, bench_chip, borrowed, usb_fw

from braavos.bitasm import assemble
from design import FIXES, examples
from hypothesis import settings
from lib.board import R, run
from protocols import line, usb_ls as usb


def play(b, wave, pins):
    """Put a waveform [(ns, levels)] on input pins, starting now."""
    t0 = b.ns
    for t, levels in wave:
        while b.ns < t0 + t:
            b.clock()
        for pin, v in zip(pins, levels):
            b.host.set_input(pin, v)


@settings(max_examples=examples(150))
@given(data=st.lists(st.integers(0, 255), min_size=1, max_size=4), ppm=st.integers(-30_000, 30_000), jitter=st.integers(0, 100),
       start=st.integers(0, 63), gap=st.integers(0, 3), seed=st.integers(0, 9))
def test_uart(data, ppm, jitter, start, gap, seed):
    """937.5 kbaud, up to 3 % off, edges up to 100 ns (9 % of a bit) early or late."""
    b = bench_chip()
    b.host.set_input(0, 1)
    b.setup_engine(1, assemble(basic.UART_RX), div=32, shift=R.shift_cfg(rx_bits=8, autopull=False), lanein0=R.lane_in(R.ui(0)))
    b.write(R.glob(R.G_CTRL), 2)
    b.clock(100 + start)
    bits = [b_ for d in data for b_ in [0] + [d >> i & 1 for i in range(8)] + [1] * (1 + gap)]
    wave = line.edges(bits + [1], 64 * 1e3 / 60, start_ns=200, ppm=ppm, jitter_ns=jitter, seed=seed)
    play(b, [(t, (v,)) for t, v in wave], (0,))
    b.clock(700)
    assert [b.read(R.eng(1, R.E_RXFIFO)) for _ in data] == data
    assert b.read(R.eng(1, R.E_STATUS)) & 0x27 == 0


packets = st.lists(st.one_of(st.builds(usb.token, st.sampled_from(["IN", "OUT", "SETUP"]), st.integers(0, 127), st.integers(0, 15)),
                             st.builds(usb.data, st.sampled_from(["DATA0", "DATA1"]), st.binary(max_size=8)),
                             st.builds(usb.handshake, st.sampled_from(["ACK", "NAK", "STALL"]))), min_size=1, max_size=3)


@pytest.mark.skipif(not FIXES, reason="a477263 is known to slip here, which the fixes cure")
@settings(max_examples=examples(100))
@given(sent=packets, ppm=st.integers(-15_000, 15_000), jitter=st.integers(0, 50), start=st.integers(0, 39), seed=st.integers(0, 9))
@example(sent=[usb.data("DATA0", b"\xff" * 8)], ppm=15_000, jitter=50, start=0, seed=0)
def test_usb(sent, ppm, jitter, start, seed):
    """Low speed at the limits of the USB specification: 1.5 % off, 50 ns of jitter on each edge."""
    b = bench_chip()

    class Bus:
        def __init__(self, *_):
            pass
    with borrowed(usb_fw, b, UsbBus=Bus):
        run(usb_fw.setup_rx(b.host))
    b.host.set_input(0, 1)
    size = sum(len(p) + 2 for p in sent)
    code, _ = usb_fw.basm(usb_fw.SNIFFER, consts={"LOG": usb_fw.LOG})
    b.write(R.SRAM_BASE, code)
    b.write(R.glob(R.G_CTRL), 0x100 | 1 << usb_fw.RX | 1 << usb_fw.EOP)
    b.clock(200 + start)
    for i, p in enumerate(sent):
        play(b, [(t, (v[1], v[0])) for t, v in usb.waveform(p, start_ns=2000, ppm=ppm, jitter_ns=jitter, seed=seed + i)], (0, 1))
        b.clock(60)
    b.clock(400)
    log, got = b.read(R.SRAM_BASE + usb_fw.LOG, size), [[]]
    for w in log:
        got.append([]) if w == 0x8000 else got[-1].append(w & 255)
    assert [bytes(g[1:]) for g in got[:-1]] == [bytes(p) for p in sent]
