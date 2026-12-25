# Tests

cocotb on Icarus Verilog drives the chip at its pins. `tb.v` is the wrapper, `braavos_host.py` the
host SPI port.

| File | What it covers |
|---|---|
| `test.py` | host port, stores, CRC unit, UART, SPI mode 0, I2C target |
| `test_usb_ls.py` | low-speed USB: listen, send, act as a device (a mouse that a host enumerates) |
| `test_eth10.py` | 10BASE-T Ethernet: listen, send, act as a station (answers ARP) |
| `test_can.py` | CAN 2.0 A/B at 500 kbit/s and 1 Mbit/s: listen, send, arbitrate, act as a node (acknowledges, answers an OBD-II request) |
| `test_jtag.py` | JTAG: listen at 1 and 5 MHz, act as a target (TAP with IDCODE, BYPASS and a user register), act as the probe |
| `test_swd.py` | Serial Wire Debug: listen at 1 and 5 MHz, act as a target (a debug port that a probe identifies and powers up), act as the probe |
| `test_ps2.py` | PS/2: listen both ways, act as a keyboard, act as the host |
| `test_models.py` | the line models below, with pytest and no simulator |

## Run

```sh
pip install -r requirements.txt
make                                              # everything, about eight minutes
make COCOTB_TEST_MODULES=test_can                 # one protocol
make COCOTB_TEST_MODULES=test_can COCOTB_TEST_FILTER=arbitration
python -m pytest test_models.py                   # the models
make GATES=yes                                    # gate level: test.py only by default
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

## Known chip limits

These tests are marked `expect_fail`. They turn into failures when the chip gets better, as a
reminder to remove the mark.

| Test | Limit |
|---|---|
| `test_usb_hardware_stuffing_with_a_jump` | A stuffed bit repeats the OUT or IN but not the rest of the loop, so it is short in any loop with a jump. Only one-instruction loops stuff correctly. |
| `test_usb_listen_at_the_limits` | Clock recovery slips when an edge comes before the bit's second tick. Low-speed USB allows 1.5 % clock error; with that and 50 ns of jitter, packets are misread. |
| `test_eth_listen_long_frame_off_frequency` | The Ethernet receiver cannot follow the sender's clock. Frame length times clock difference must stay under one clock, 17 ns. |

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
