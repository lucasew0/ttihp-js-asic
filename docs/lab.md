# The lab: waveform recorder, player and fault injector

An add-on to BRAAVOS (`v0.1-baseline`). It watches the wire, puts exact faults on it, and plays waveforms
back. After reset it does nothing: the pins and every old register behave as before.

| File | What |
|---|---|
| `src/braavos_lab.v` | registers, trace memory (1024x16 SRAM), event list, wiring |
| `src/braavos_lab_trace.v` | recorder and player |
| `src/braavos_lab_seq.v` | pin matcher, event sequencer |
| `src/braavos_lab_fault.v` | fault injector |
| `sw/braavos/lab.py` | register names, trace encoder and decoder |
| `test/test_lab.py`, `formal/` | tests, proofs |

## Recorder

Eight channels, each any pin (`uio`, `uo`, `ui[4:0]`) or an internal signal (fault active, player on, engine
running, engine error). One 16-bit word per change:

| Word | Meaning |
|---|---|
| `{d, levels}` | d = 1..255 clocks after the previous level word, the channels have these levels |
| `{0, n}` | n x 255 more clocks pass first; several add up |
| `{0, 0}` | end, for the player only |

- **No change is lost at any rate**, up to one per clock. A gap word is written while the gap still runs and
  is overwritten as it grows, so a change never needs two writes in one clock. No FIFO, no overflow flag.
- It runs as a ring until the trigger, then stores `POST` more words (one more if the last change ends a long
  gap). `TRIG` is the address of the trigger's word. A trigger and the start or end of a fault force a word.
- Inputs and the chip's own outputs are recorded with the same delay.
- One recording cannot contain more than 1024 words. A silent bus costs one word per 1.08 ms.

## Events and sequencers

"After event A, count N of event B, wait D clocks, fire." One sequencer triggers the recorder, one the injector.
Options: repeat, and restart the count at a new A.

| Event | |
|---|---|
| 0 | always |
| 1, 2 | matcher A, B: masked channel levels plus chosen edges (I2C START = SDA falls while SCL is high) |
| 3 | software |
| 4, 7 / 5 / 6 | fault started, ended / recorder triggered / timer wrap |
| 8+e, 12+e, 16+e | engine e sends a data bit, sends a stuff bit, receives a data bit |
| 20+e, 24+e, 28+e | engine e: error flag, collision flag, reflex hit |

## Faults

| Code | Fault | Width |
|---|---|---|
| 1 low, 2 high, 3 invert, 4 release, 5 hold | on any set of output pins, between crossbar and pads | clocks, 0 = until cleared |
| 6 | the next data bits are sent inverted, the CRC unit still sees the true ones: a bad CRC in a frame whose stuffing and line coding are right | bits |
| 7 | the next stuff bits get the wrong level: a pure stuffing error | bits |
| 0 | none, still an event | |

Adding 32 also starts the player. `hold` across an edge delays only that edge. `low` on an SCL pin that no engine
owns is a clock stretch of an exact length at a chosen bit.

**Timing:** a pin fault starts 5 clocks (83 ns) after the pin edge that triggers it, plus D, always.

**Electrical rule, proved:** an open-drain pin, or one no engine owns, is never driven high. `high` drives a
push-pull pin only while its engine does. `low` can pull any selected pin down, so on a push-pull line that
someone else drives it is a short circuit: use it on pulled-up lines or on the chip's own outputs.

## Player

Plays words from the trace memory onto chosen pins (channel k to `uio[k]` and `uo[k]`), push-pull or open-drain
per channel, down to one clock per change. A recording can be played as it is, or edited first. Four words are read ahead.
`GO`, or a fault event with code + 32, starts it. The pins keep the last levels until `PLAY_STOP`.
Recorder and player share one memory port, so only one of them runs at a time.

## Trace memory for the byte-engine

Addresses 0x0400-0x07FF with `LD` and `ST`, for data, not for code. The recorder and the player come first: the
byte-engine waits for a free clock, and a host access in a busy clock is dropped and sets `LOST`. So the host
should read a trace after the recording has ended. A host read burst also fetches one word past its end.

## Registers (CSR 0xC0 + offset)

| Offset | Write | Read |
|---|---|---|
| 0 | command: 0 record, 1 stop, 2 load player, 3 go, 4 stop player, 5 arm fault, 6 clear fault, 7 software event | status, see `lab.py` |
| 1 | clear flags: 0 recorder, 1 player, 2 fault and fault count, 3 lost | next word address |
| 2 | | trigger address |
| 3 | POST | channel levels now |
| 4-7 | channel sources, two per register | |
| 8, 9 / 10, 11 | matcher A / B: {mask, value}, {rising, falling} | |
| 12-14 | recorder sequencer: {restart, repeat, B, A}, N, D | |
| 16-18 | fault sequencer, same | 16: fault count |
| 19-21 | fault code + 8 x engine + 32 to start the player, pins, width | |
| 24-27 | player: address, words, pins, open-drain channels | |
| 28 | interrupt on: 0 recorder done, 1 player done, 2 fault (byte-engine event 6) | |

Settings cannot be read back.
