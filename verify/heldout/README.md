# Protocols the chip was not designed for

The contest asks whether the chip can be reprogrammed for protocols it was not designed for. This is a test of that with
real protocols, where neither the choice nor the verdict is ours.

- **Who chooses.** sigrok has decoders for about a hundred protocols. 45 of them read pins and are new to this chip.
  `draw.py` puts them in the order of a hash of the frozen commit (`baf694d`, v0.1-merged) and each name; a round takes the next twelve.
- **What is frozen.** The Verilog, the instruction set and the assembler. Only firmware is written.
- **What the host gives.** The words of the message, including the parity or check bits it needs, split between engines where a bus
  is wider than one engine. Never a picture of the wire. TDM audio comes from the chip's own memory.
- **Who judges.** sigrok's decoder must read exactly what was sent: nothing missing, nothing extra. Where an engine plays the
  other end of the wire (CEC, DALI, Commodore serial, SWIM), what arrived there is compared too.
- **Control.** `--spoil` removes one randomly chosen pulse from the recording before sigrok sees it.

Using sigrok's list as a held-out set is conboy's idea ([Vernier](https://github.com/conboy/vernier), 45 of 45, also on an FPGA);
the programs and this harness are our own. New here: the random draw, and the control.

    python run.py                          # one set of random data each
    python run.py z80 swim --seeds 10
    python run.py --slow 400               # a host that pauses up to 400 us before every word
    python run.py --spoil                  # the control: these should fail

What this does not show: electrical levels, conformance beyond what a decoder checks, or that a stranger could write the firmware
(the AI that wrote it also worked on the chip). Two engines cannot drive the same output pin, so the second party on a shared wire
gets a pin of its own that the board ties to the first. The SWIM target and the MCS-48 memory follow a script: they do not decode
the commands themselves. The Z80 bus has no address lines (13 of 14 pins are in use) and one machine-cycle length.
