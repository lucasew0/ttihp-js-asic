# Tests

cocotb on Icarus Verilog drives the chip at its pins. `tb.v` is the wrapper, `braavos_host.py` the
host SPI port.

| File | What it covers |
|---|---|
| `test.py` | host port, stores, CRC unit, UART, SPI mode 0, I2C target |
| `test_stuffing.py` | bit stuffing sent and received in loops of 2 to 32 ticks, and what a longer loop does |
| `test_usb_ls.py` | low-speed USB: listen, send, act as a device (a mouse that a host enumerates) |
| `test_eth10.py` | 10BASE-T Ethernet: listen, send, act as a station (answers ARP). Receiving is right with edges up to 8 ns early or late; the standard allows the line 13.5 ns, which is too much for a 60 MHz clock |
| `test_can.py` | CAN 2.0 A/B at 500 kbit/s and 1 Mbit/s: listen, send, arbitrate, act as a node (acknowledges, answers an OBD-II request) |
| `test_jtag.py` | JTAG: listen at 1 and 5 MHz, act as a target (TAP with IDCODE, BYPASS and a user register), act as the probe |
| `test_swd.py` | Serial Wire Debug: listen at 1 and 5 MHz, act as a target (a debug port that a probe identifies and powers up), act as the probe |
| `test_half.py`, `test_half_in.py` | Pin edges and samples on half clocks |
| `test_parts.py` | One short test for each later part, also on the gates: lookup, KEEP and UNDO, checksums, twins, search, guards, fetch ahead, LATE |
| `test_ps2.py` | PS/2: listen both ways, act as a keyboard, act as the host |
| `test_models.py` | the line models below, with pytest and no simulator |

## Run

```sh
pip install -r requirements.txt
make                                              # everything: 110 tests, 8 to 20 minutes
make COCOTB_TEST_MODULES=test_can                 # one protocol
make COCOTB_TEST_MODULES=test_can COCOTB_TEST_FILTER=arbitration
python -m pytest test_models.py                   # the models
make GATES=yes                                    # gate level: the basic tests and test_parts.py by default
python delays.py RUN/final OUT                    # the gates of a layout with their real delays, loading them takes 6 minutes:
make DELAYS=OUT/slow.sdf CLOCK_HIGH=55            # slow corner, clock high for 55 % of its period (Icarus 13)
```

`sudo apt install sigrok-cli` adds a second opinion on the USB, CAN, JTAG, SWD and PS/2 waveforms; without it those
comparisons are skipped. The waveform is in `tb.fst` (`gtkwave tb.fst tb.gtkw` or `surfer tb.fst`).

## Line models

`protocols/` turns frames into timed line levels and recorded levels back into frames. It is written
from the standards and imports neither cocotb nor anything about the chip, so another design can use
it. A sender can be off frequency (`ppm`) and jitter (`jitter_ns`). `wire.py` plays and records
waveforms in simulation time, not on the chip's clock.

The models are checked against sources outside this project: published packets and CRC check values,
zlib, and the sigrok decoders. sigrok has no 10BASE-T decoder, so Ethernet has only zlib for its FCS.

## Speed of the slow roles

As a JTAG or SWD target the chip answers from byte-engine firmware, which sets the clock it can
follow. The tests run at 200 kHz (JTAG) and 400 kHz (SWD). The random JTAG walk also passed at
500 kHz and failed at 600; the random SWD transfers passed at 700 kHz and failed at 850. Probes let
you set the clock, so choose a slow one. Listening and acting as the probe have no such limit.

An SWD target changes SWDIO right after the rising edge of SWCLK. `wait rise` followed by `in` reads
the line one clock after the edge, which is too late, so the listener in `test_swd.py` follows the
line while the clock is low.

The protocol tests are RTL simulation with ideal line drivers: no cable, no analog
receiver, no pad delays.
