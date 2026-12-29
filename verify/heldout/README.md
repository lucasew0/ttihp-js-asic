# Protocols the chip was not designed for

The contest asks whether the chip can be reprogrammed for protocols it was not designed for. This is a test of that with
real protocols, where neither the choice nor the verdict is ours.

- **Who chooses.** sigrok has decoders for about a hundred protocols. 45 of them read pins and are new to this chip.
  `draw.py` puts them in the order of a hash of the frozen commit (`baf694d`, v0.1-merged) and each name; a round takes the next twelve.
- **What is frozen.** The Verilog, the instruction set and the assembler. Only firmware is written.
- **What the host gives.** The words of the message, including the parity or check bits it needs, split between engines where a bus
  is wider than one engine. Never a picture of the wire. TDM audio comes from the chip's own memory.
- **Who judges.** sigrok's decoder must read exactly what was sent: nothing missing, nothing extra. Where an engine plays the
  other end of the wire (CEC, DALI, Commodore serial, SWIM, SDA 2506, AM2302), what arrived there is compared too.
- **Control.** `--spoil` removes one randomly chosen pulse from the recording before sigrok sees it.

Using sigrok's list as a held-out set is conboy's idea ([Vernier](https://github.com/conboy/vernier), 45 of 45, also on an FPGA);
the programs and this harness are our own. New here: the random draw, and the control.

All 45 are done (rounds 1 to 4). Every one works with firmware only, in RTL simulation. Notes on the last nine:

- **LPC runs at 3 MHz, the standard has 33.** An engine sets four data wires one after another, so 33 MHz is out of reach at 60 MHz.
  Only reads are tried, because sigrok's decoder reads a write in the order of a read. It also wants START one clock longer than LFRAME#.
- **AC'97** has its real 12.288 MHz, with 1.2 chip clocks per tick, so edges move by up to one clock. The chip makes the clock, which
  is the codec's part, and only the controller's data line is there.
- **FlexRay, I2S, PWM and AC'97** are fed from the chip's memory: a frame of these cannot wait for a host.
- **The control finds what sigrok does not look at.** FlexRay's marks before each byte were not judged at first, and are now compared
  separately. Lost pulses that rightly pass: a cycle of the T55xx's carrier, clocks of an idle LPC bus, unused bits of the SDA 2506.

    python run.py                          # one set of random data each
    python run.py z80 swim --seeds 10
    python run.py --slow 400               # a host that pauses up to 400 us before every word
    python run.py --spoil                  # the control: these should fail
    python listen.py                       # the other direction: a second chip hears 17 of the 29 that run.py only sends
    python listen.py --spoil               # its control

**The other direction.** `listen.py` plays the recording that sigrok has read to a second chip, at its own speed, slower and faster (from 0.15 % for FlexRay
to 20 % for Wiegand), with a random start. What that chip puts into its memory must say, line for line, what sigrok said.

What this does not show: a listener beside noise or bad edges, electrical levels, conformance beyond what a decoder checks, or that a stranger could write the firmware
(the AI that wrote it also worked on the chip). Two engines cannot drive the same output pin, so the second party on a shared wire
gets a pin of its own that the board ties to the first. The SWIM target and the MCS-48 memory follow a script: they do not decode
the commands themselves. The Z80 bus has no address lines (13 of 14 pins are in use) and one machine-cycle length.
