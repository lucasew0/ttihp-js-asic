# Diary

- Started 2027-01-02 09:43 UTC. Read PROMPT, TASK, BENCH, first-program, registers, architecture, the assemblers.
- Plan: engine 0 sends half cells (2 us) from 16-bit words, engine 1 hears steps, the byte-engine makes the track and the CRC; guards on /SELECT let
  the pins go. Four tracks are 768 words, the memory has 512: the chip holds one track, the host brings the next one after a step (chip raises its IRQ).
- First run of a 70 ms scenario (three sectors, index, mark place): right at the first try. Mark 1469.8 us after the index, pulse 1.664 ms.
- The computer is busy (load 44 on 4 cores): 70 ms of simulation took 3 minutes at first. Polling the IRQ pin only every 50 us halved the cost.
- `ps`, which I used to look for my own slow run, also showed command lines of other people's runs of bench.py (names and options only, no contents).
- My judge took the first entry of `w.edges(name, 0)` (the level at time 0) for a change: 4 false failures. Everything else of "watch" was right.
- Tested the judge with a drive in Python: 28 of 28 right; eight built-in faults (steps for others counted, late /DIR, track -1, old data too long, place of the
  index mark, wide pulses, deleted mark forgotten, old contents after a rewrite) were each caught by at least one scenario.
  (A ninth fault, outputs released 6 us after /SELECT, was caught by all.)
- The first full round on the chip had only that false alarm. Corrected judge: 28 of 28 right (seed "second"), then 14 of 14 (seed "third"). The session
  was restarted by the computer at 12:00, after the second round had ended. The programs of the chip were never changed after the first run; solution.py got the
  slower polling before the full rounds.
- Decided: the disk starts to turn 50 ms before the first index, and the chip's engines start only with `insert`, so steps before it can't count.
  A turn is exactly 5208 bytes (166.656 ms), so nothing drifts. A step inwards on track 76 would be ignored.

Where the manual made me guess:
1. Setting output lanes from the byte-engine: only half a sentence in the PC register's row ("a write to bits 3:0 sets the four lane levels instead"). Not said:
   whether it works while a program runs that doesn't touch the lanes, and together with a guard. It does.
2. `waitev` bit 4 is "space in any TX FIFO". Unused engines always have space, so it is of no use for one engine; I poll STATUS bit 6. No page warns of it.
3. How long a word waits between the queue and the wire: 4 words in the queue plus the one being shifted, and autopull fetches at the `out` that needs it. I had
   to work out when to move /INDEX from that (after the 5th byte); no page gives the delay in words.
4. Where a received word shorter than 16 bits stands: at the bottom with RX_LSB; I took it from examples/jtag-target.
5. A checksum fed only by the byte-engine, highest bit first: no example. CFG = width - 1 and VALUE written by hand was right.
Nothing that I used turned out to be wrong in the manual.
