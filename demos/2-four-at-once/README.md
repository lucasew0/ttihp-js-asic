# Four protocols at once

One chip, four engines, four different protocols for 500 us: a sensor that hears questions and answers them, a UART, a string of LEDs, and an SPI
controller that sends and receives. Then each runs alone, with the same data. **On every wire every edge comes at the same time in both runs.**

![12 us of the six wires](wave.svg)

    python demos/2-four-at-once/run.py             # 50 s

| Engine | Protocol | Fed by | Judge | Right beside the others | Edges that moved against the run alone |
|---|---|---|---|---|---|
| 0 | the Loft bus of [demo 1](../1-spec-to-wire/README.md), with its registers and answers | the chip's byte-engine | the peer of demo 1 | 40 of 40 rounds, 139 answers | 0 of 15,644 |
| 1 | UART, 3 Mbit/s, 8N1, no pause between bytes | the chip's memory | sigrok | 40 of 40, 5,840 bytes | 0 of 32,550 |
| 2 | WS2812 LEDs, 800 kbit/s | the chip's memory | sigrok | 40 of 40, 640 colors | 0 of 31,505 |
| 3 | SPI controller, 7.5 MHz, mode 0, both directions | memory to wire and wire to memory | sigrok, and the words found in the chip's memory | 40 of 40, 17,040 bytes each way | 0 of 418,174 |

Every round has new data, and every round that was started is counted. The host starts the engines with one write and does nothing until the end.

**Control.** One pulse, chosen by chance, is taken out of the record of the UART, the LEDs and the SPI data. The judge refuses all 120 of 120.

The programs are short: 3 instructions for the UART, 5 for the LEDs, 9 for SPI. They stand at the top of [`run.py`](run.py).

**What this does not show.** It is simulation of the chip's Verilog, not hardware. The Loft bus and the peer are ours; sigrok is not. The four were chosen by
us, for a mix of an answering device and three steady streams.
