# Independent symbol memories

Four independent symbol players each read their own single-port IHP SRAM. A host or the byte CPU fills the banks in advance. Playback leaves the VLIW issue slots available for receivers or other control tasks. All logic uses the system clock. The existing program store holds 128 instructions per thread.

| Chip ID | Words per transmit bank | Maximum bits per stream | Total on-chip SRAM |
| --- | ---: | ---: | ---: |
| `0xC412` | 512 × 16 | 8192 | 8 KiB |
| `0xC413` | 256 × 16 | 4096 | 6 KiB |

The compact C413 build uses four smaller transmit macros and preserves the four original control, instruction and capture macros. The pin timing and simultaneous launch interface are the same.

Each input bit selects one of two programmable symbols. A symbol has one or two phases. Each phase specifies two output levels and a duration. The fractional timing accumulator advances at 60 MHz and carries the remainder forward, including across SRAM word boundaries. The output timing resolution is one system clock. Examples include NRZ with one level per bit, Manchester with two opposite levels and PWM with a data-dependent mark and space. The payload stays in its ordinary packed bit form for all three.

## Data paths

```mermaid
flowchart LR
    host["Host SPI"] --> bus["16-bit configuration and load bus"]
    cpu["Byte CPU"] --> bus
    bus --> code["Instruction SRAM ×2"]
    code --> core["Four VLIW threads<br/>one shared issue wheel"]
    bus --> bank["Symbol SRAM ×4<br/>256 or 512 × 16 bits per bank"]
    bank --> tx["Four independent players<br/>level and duration per phase"]
    core --> mux["Per-lane output selection"]
    tx --> mux
    mux --> pins["Pin crossbar and digital pads"]
    pins --> rx["Input synchronizers and DPLLs"]
    rx --> core
    core --> pair["Paired receive checker"]
    pair --> bus
```

The common launch register starts any subset of the four players and four threads in one host write. Each player can claim two output lanes of its corresponding thread. Other threads and unclaimed lanes continue executing their programs. The byte-engine data SRAM and logic-analyzer capture SRAM bring the macro count to eight.

## Programming

Stop the bank before configuring it. Bank *b* claims either or both of thread *b*’s first two output lanes. Use the ordinary pin crossbar to route them. A claimed lane drives push-pull even when the player is idle. Configure pins for this mode only when a push-pull transmitter is appropriate. Reset releases all claims. Writes to a busy bank’s configuration or SRAM are ignored.

| Host address | Access | Meaning |
| --- | --- | --- |
| `0x5000 + 512*b` | Write | Packed payload, least-significant bit first. C412 accepts offsets 0–511. C413 accepts 0–255 and ignores the upper half. The bank owns this port during playback. |
| `B = 0x8180 + 8*b` | Write | Bits 1:0 claim output lanes, 3:2 set their idle levels and bit 4 enables a second phase. |
| `B+1` | Write | Last payload bit index, inclusive. C413 ignores indices above 4095. C412 uses the low 13 bits. |
| `B+2` | Write | Four two-bit pin-level fields indexed by twice the payload bit plus the phase number. |
| `B+4` through `B+7` | Write | Duration in the same order. Encode a duration *d* as `round(256*d) - 256`. The range is 1 through 256.996 clocks. |
| `0x817F` | Write | Bits 3:0 start idle banks, bits 7:4 stop banks, bits 11:8 start VLIW threads. Stop takes precedence for a bank. |
| `0x817F` | Read | Low four bits indicate busy banks. Idle returns the configured pin levels. |

`v02/sw/symbol_bank.py` creates the payload and register writes. The following example programs bank 0 to transmit Manchester data at 10 Mbit/s with a 60 MHz clock. Provide `host` with the asynchronous register-write interface from the tests.

```python
from symbol_bank import load_symbols, launch_symbols
import v02_defs as D

bits = [1, 0, 1, 1, 0]
for addr, words in load_symbols(0, bits, [[(1, 3), (0, 3)], [(0, 3), (1, 3)]]):
    await host.write(addr, words)
await host.write(D.csr_addr(D.PINSEL_BASE), D.pinsel_val(1, 0, 0))
await host.write(*launch_symbols(1))
```

The routed test suite includes an independent clock-by-clock scoreboard for all eight claimed pin levels. It runs four different streams together, checks integer and fractional phase durations, crosses multiple SRAM words and observes idle after the last bit. Programmed transmit bandwidth and storage capacity are separate from receive bandwidth. Receive sampling still uses the VLIW core.

## HBM comparison

Micron’s HBM3E uses a 1,024-bit data interface and stacked DRAM packaging. The shuttle exposes 24 digital I/O pins; it does not provide an HBM stack or PHY. Independent on-die SRAM banks are the applicable memory technique here. At one payload bit per bank per clock, the peak aggregate payload consumption is four bits per clock, or 240 Mbit/s internally at 60 MHz. A host must reload between streams. Actual wire rate depends on the phase table and pad timing. [HBM3E specifications](https://www.micron.com/products/memory/hbm/hbm3e) · [Shuttle constraints](https://blog.janestreet.com/protocol-emulator-asic-competition/)
