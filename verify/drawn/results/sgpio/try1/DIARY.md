# Diary

- 2027-01-02 09:43 UTC: started. Read TASK, BENCH, first-program, registers, architecture, bench.py, the assemblers and a few examples (spi-controller, jtag-probe, ethernet-sender, swd-target, unseen, first).
- Plan: one bit-engine makes all three wires and takes SDATAIN, so they can't drift apart. A frame is two words of 12 bits (SDATAOUT and SLOAD interleaved). The byte-engine puts a whole frame
  into the queue each time the frame before it has begun, and stores each received frame as one word of memory. The clocks before the first frame are a made-up frame (SLOAD 0 eleven times, then 1).
- Wrote mytest.py and reference.py first. My first run failed everywhere: my reference drove the open-drain wires high (`drive(.., 1)` lets go for the partner, but is a failure for the device). After that the
  reference passed, and 14 deliberate bugs (BUG=... reference.py: clock too short, long or paused, data too late, a glitch, 4 or 25 clocks before, contents mixed or 3 frames late, unfinished frames, ...) each fail somewhere.
  "lag2" (the oldest contents that the page allows) passes, as it should.
- Solution written once; it passed the first time and wire.bit, frames.byte and solution.py were not changed after that.
- Results on the chip: 20 runs of each of 11 scenarios right; with a second seed 30 runs each of mix, burst, hammer, soonest right; 12 more of "opposite" with a third seed (30 with the second seed did not finish within
  my time limit: the computer was busy, no failure was seen).
- Measured: every clock 10,267 ns, low 5,133, high 5,133, SDATAOUT changes with the rising edge, SLOAD 1,283 later; SDATAIN is taken about 1,250 ns after the falling edge (allowed: -933 to 4,400 with this clock);
  after a set_outputs exactly one frame still began with older contents in 160 commands (allowed: two).
- Time lost: only waiting for the simulation, about 20 minutes, because the computer was busy.

Decisions: 12 clocks before the first frame (5 to 24 zeros allowed, here 11). SDATAOUT is 0 in them.

## Seen from outside
To find out why the bench was slow I listed the running processes (`ps` with arguments). That showed command lines of other sessions on this computer, with parts of their programs and tests for other protocols
(among them EPP, PSX pad, N64 joybus, TI link, SHT1x, OpenTherm). I saw nothing about SGPIO but my own. My solution was finished before and was not changed after. I opened no files of theirs. The environment also put
tool and project instructions in front of me; I read no memory, notes or connectors.

## Where the manual made me guess
1. Words shorter than 16 bits: nowhere does it say where the 12 bits stand in the FIFO word, sending or receiving. I assumed the low 12 with the least significant bit first. It was so.
2. An OUT that waits for data with autopull: it "repeats its side-set", but not said whether its lane stays as it was. I need that, because the wires must rest at 1 until `start`. It stays.
3. Autopull: "fetches the next word when an OUT needs it, not ahead". Whether that costs a tick between two words isn't said. It costs none (every clock is 10,267).
4. Starting the byte-engine: the tutorial says "add 0x100"; that BYTE_RESET can go into the same write, and then begins at address 0, had to be put together from two places.
5. The mailbox has no example in the files I read; that `in` of it takes the word out and that bit 6 of MAILBOX_STATUS is the one to poll comes from the register table alone.
6. Nothing found that was wrong.
