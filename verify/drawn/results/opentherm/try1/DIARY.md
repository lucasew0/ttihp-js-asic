# Diary

- Sat Jan  2 09:46:12 UTC 2027: started 09:43 UTC. Read PROMPT, TASK, BENCH, bench.py, docs/first-program, registers, architecture, sw/, examples README, first, unseen, uart, can-node.
  Nothing read outside this folder.
- Plan: engine 0 sends half bits (1 instruction, 500 us a tick), engine 1 samples SOUT every 20 us (1 instruction), and the byte-engine does all the rest,
  with the 16-sample words of engine 1 as its clock. The host writes two words and waits for the interrupt pin.
- Sat Jan  2 09:57:58 UTC 2027: programs, mytest.py and reference.py written. Mistakes so far: two branches of the byte-engine out of range (+-127 words), cured by another order and by `jal`.
  The judge passes the reference (240 of 240) and fails all 11 mutants of it. First request of the chip on the wire: right at once.
- The simulation needs about 150 s of processor time for one second on the wires, and the computer is shared. For more tests: fast.py, the same
  programs with both dividers divided by 4, judged with all times divided by 4 (SPEEDUP=4).
- ACCIDENT: looking for my own process with `ps` I saw the command lines of other sessions: names of a folder "epp" and a fragment of a shell command there
  (names of files and of placeholders like WRITE, STB), plus runs of bench.py. Nothing about OpenTherm, nothing that I used.
- Sat Jan  2 11:59:03 UTC 2027: done. No failed run of the chip against mytest.py. fast.py at 4 times the speed: 108 of 108 runs right (6 scenarios, 18 seeds);
  solution.py at the true speed: 12 of 12 (6 scenarios, 2 seeds). Two starts of the test gave no verdict, because the computer was too busy for their time limit (10 minutes each lost).
- Size: engine 0 1 instruction, engine 1 1 instruction, byte-engine 193 words of program and 12 of data. Engines 2 and 3 are free.

## Decisions
- A broken answer is reported as soon as the fault is certain, and the pause is still counted from the last fall of SOUT, which the chip goes on watching.
- "No answer" comes about 109 ms after the end of the request, the next request about 102.5 to 103.5 ms after the last fall of an answer.
- DATA-INVALID or UNKNOWN-DATAID for ID 0 (which TASK.md says doesn't happen) would be reported as such.

## Where the manual made me guess
1. The level of a push-pull lane before the program runs. MOUT has to be low from the start, and lanes are high after reset. Only the reset value of LANES and half a sentence
   at the register PC ("a write to bits 3:0 sets the four lane levels instead") say how. first-program.md should.
2. An OUT with autopull and an empty queue: that the lane keeps its level, and that the first bit after the wait is a whole tick long, is nowhere said plainly. I relied on both; they hold.
3. Manchester coder in a counted loop: "1 + dly ticks for each half", but the jmp of the loop lengthens only the second half, and a word has 16 bits at most, so that 34 bits don't fit.
   No example sends Manchester bits with a start and a stop bit. I let the byte-engine make half bits instead.
4. Which instructions of the byte-engine set the flags: "like a calculation" leaves mov, shli and shri open. I put a cmpi behind each.
5. The range of a branch (-128 to 127 words) is only in the assembler. That jal r7 reaches everything is the way out.
6. That the feeder's LEFT and ADDR are to be written before CTRL is only to be inferred from "write it only while the channel is stopped".
7. wait has no time limit, so a missing edge needs another engine or samples. No page says what to do about it.
Found wrong: nothing.
