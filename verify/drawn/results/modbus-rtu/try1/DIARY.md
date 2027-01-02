# Diary

- 2027-01-02 09:43:35 UTC: started. Read PROMPT, TASK, BENCH, first-program, registers, architecture, bench.py (to know how it runs), sw/braavos, examples uart, unseen, swd-target, can-sniffer, ps2-keyboard.
- Plan: engine 0 receives 9 bits per character, engine 1 measures high time of the wire (frame end), engine 2 sends 11-bit words, open drain. Byte-engine does the rest, CRC by feeding unit 0. The chip hears its own answer: each own character heard is the sign to queue the next one, and is thrown away.
- 09:46: first assembly failed: a branch of the byte-engine reaches only 128 words (the assembler says so, the manual only has "off8"). `jal` instead. After that the worked example of TASK.md came out right at the first run (answer 2.56 ms after the request).
- 09:47: mytest.py and reference.py (a server in Python with switchable faults). The reference passes 180 of 180; every fault is found: silence limit too short or too long, parity not looked at, answer too early or too late, 1.2 % slow, wire held too long, order of the exceptions, answer to a broadcast.
  My first "too short" fault (1.0 ms) was not found, and rightly: 1.0 ms is a legal limit. Made it 0.84 ms.
- 10:08: the computer is loaded by many other simulations, so the chip runs take long (0.09 s of processor time per ms on the wire). One of my commands waited for itself (`pgrep -f` with its own text): 10 minutes lost.
- Seen from outside, by accident: to find my own processes I listed all processes with `ps`. That showed command lines of other people's runs (scenario and folder names such as "hang, computer sends", "sent/mytest.py", "pause_flag_ignored"). Nothing about Modbus or about how to program the chip; I opened none of their files and used nothing of it.
- 10:16: mytest.py against the chip: 18 of 18 runs right (2 of each scenario), the first time it ran.
- 10:23: margins (a probe outside the limits of the page): pauses of 1.12 ms inside a frame and of only 1.78 ms between frames are still told apart, and the answer begins 2.23 to 2.69 ms after the request in the worst cases that I could build (last byte FEh from a slow partner; last low in the parity bit from a fast one). 4 of 4.
- Decided: a frame with a right CRC but less than 4 bytes, or function 03/06 with another length than 8, is ignored in silence (TASK.md says it doesn't occur). A one is never driven, the pull-up makes it. If the chip doesn't hear its own character, it gives the answer up.

## Where the manual made me guess

1. CRC unit, fed by the byte-engine: REFLECT, FEED_LSB, and whether POLY is then written mirrored (A001h) or not (8005h) is nowhere said, and there is no helper or example for a unit without a tap. Took REFLECT + FEED_LSB + A001h; right at once. That VALUE can be written by OUT to start again was a guess as well.
2. Where a received word of less than 16 bits stands in the FIFO word with RX_LSB (at the right, zeros above): not said. Took it as right-aligned; correct.
3. An OUT with autopull that has waited: does the first bit begin on a tick and last a whole one? "LATE" tells only that the bit before lasted too long. The wire showed: yes. Also not said that a program of one instruction that wraps to itself is fine.
4. Event 4 of WAITEV, "space in any TX FIFO", is always true if an unused engine exists, so it can't pace a sender. Used the echo of the own characters instead.
5. Byte-engine branches reach -128 to +127 words; only to be read off the encoding, and the way out (`jal` as a far jump) isn't mentioned.
6. What PUSH hands over when no bit was received (an empty word, but a word: the event comes) is not said. It works.
7. CMPI compares all 16 bits with the number 0 to 255: implied, not said.
- 10:59: a second batch with other random numbers: 36 of 36 (4 of each scenario). Handed in. Size: engine 0 5 instructions, engine 1 5, engine 2 1, byte-engine 162 words of program and 66 of data and buffers.
