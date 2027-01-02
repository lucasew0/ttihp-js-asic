# Diary: ADAT Lightpipe sender

Started 2027-01-02 09:43 UTC (clock of this computer), last test finished 09:52.

## What I tried

1. 60 MHz / 12.288 MHz = 4.8828125 clocks = 4 + 226/256 exactly, so the divider has no error in the long run. Edges on whole clocks would
   be up to 16.7 ns behind the first one, too much if somebody ties the grid to the first edge; HALF_OUT brings that to 8.3 ns.
2. The stream has no thought in it, so no byte-engine: a feeder channel with an endless ring, and an engine with one instruction.
   Rings are powers of two and a table of three rows is 48 words. 3 x 256 bits in words of 12 bits are 64 words: that fits.
3. The levels are worked out by the host, and the table stands in the ring twice, because an odd number of 1 bits turns the second pass
   upside down. The chip's own NRZI changes on a 0, and would have needed inverted data; the ring has room, so I did not use it.
4. Lane inverted, as its level after reset is 1: the pin is low from the PINSEL on, without a program running.
5. `set_user` and `set_table` only remember the values; `start` writes everything and starts the engine last.

The programs for the chip were right at the first run and were not changed after it.

## The test

`mytest.py`: expected edges one by one, one even grid within 12 ns. Stricter than the page on purpose: the grid is also tied to the first edge
with exactly T. So its fault "drift" (50 ppm) is something that the page allows and my test refuses.
`reference.py` is the device in Python; `FAULT=...` makes it wrong in one of ten ways, and each was found in at least one scenario.

## Mistakes that cost time

- One run of everything: `w.edges` lists the level at time 0 as its first entry, which BENCH.md doesn't say. My judge took it for an edge
  and failed the reference and the chip. A small judge that printed the lists showed it.

## Where the manual made me guess

- **A loop of one OUT with autopull at under 5 clocks a tick.** "Autopull fetches the next word when an `out` needs it, not ahead" leaves open
  whether the bit at the seam lasts longer. It doesn't.
- **Half-clock outputs.** HALF_OUT stands in the register table and architecture.md 4.5, but regs.py has a constant for HALF_IN only, and
  first-program.md names only that one. It also isn't said how `setup_engine` takes a fraction, so I wrote the registers myself.
- **Feeder.** How to make an endless ring to a sending engine is only in the register table; first-program.md shows the lookup alone. That the
  ring has to begin at a multiple of its size is to be read out of "goes round inside 2^(n+1) words". Nothing is said about what to do with a
  length that is no power of two.
- **TX_BITS below 16.** Which bits of the word are sent is not said. I chose least significant first, where bits 0 to 11 are the likely ones; it was so.
- **Level of a lane before the program runs.** Only the reset value 0xf of LANES says that it is 1. That `inv_out` then gives a low pin had to be tried.
- **NRZI.** The register table doesn't say which bit makes the change; architecture.md 4.2 does (a 0, as USB). Nothing says from which level the coder starts.

Nothing in the manual turned out to be wrong.

## Blindness

I read only this folder, and wrote only here and in /tmp/adat-programmer. I did not open bench.py (only its `-h`) or chip.so, and used no memory, connectors or web.
The session itself came with general instructions and lists of names of tools, connectors and skills; nothing in them was about this chip or protocol.
