# Twelve protocols that nobody here chose, programmed by somebody who did not know the chip

**Result: all twelve worked at the first try.** Every one of the 2,640 judged runs was right, and no program needed a correction. Everything ran in simulation.

| Protocol | | The chip is the | First program | Bit-engines (instructions) | Byte-engine (words) | What the host does while the wires are busy |
|---|---|---|---|---|---|---|
| Nintendo 64 controller (Joybus) | two-way | controller | **200 of 200** | 1 (30) | 28 | nothing |
| OpenTherm/Plus, thermostat and boiler | two-way | thermostat | **240 of 240** | 2 (1 + 1) | 205 | nothing; waits for the interrupt pin |
| Sensirion SHT1x humidity sensor | two-way | controller | **200 of 200** | 1 (32) | 0 | nothing; afterwards it checks the checksum |
| SGPIO, backplane of disk drives | two-way | controller | **200 of 200** | 1 (4) | 40 | nothing |
| Shugart SA800 floppy disk drive | two-way | drive | **240 of 240** | 2 (3 + 3) | 166 | brings 195 words when the head has moved to another track (0.6 ms of 16 ms) |
| Modbus RTU | two-way | server | **240 of 240** | 3 (5 + 5 + 1) | 228 | nothing |
| EPP parallel port (IEEE 1284) | two-way | computer | **240 of 240** | 4 (15 + 15 + 15 + 27) | 0 | nothing; asks whether it is over |
| TI-83 Plus calculator link | two-way | calculator | **240 of 240** | 0 | 255 | nothing |
| PlayStation pad | two-way | pad | **240 of 240** | 2 (27 + 3) | 0 | nothing |
| ADAT, eight channels of audio | one-way | sender | **160 of 160** | 1 (1) | 0 | nothing; it prepared the levels of the wire |
| SENT, sensors in cars | one-way | receiver | **240 of 240** | 2 (2 + 7) | 142 | nothing |
| Wireless M-Bus T1, meters | one-way | sender | **200 of 200** | 1 (1) | 77 | nothing |

"200 of 200" means 200 runs with random contents, speeds and pauses, 40 in each situation that the judge knows, and all of them right. A bit-engine holds 32 instructions, the chip's memory 512 words.

## How it was done

[`RULES.md`](RULES.md) was public 37 minutes before the random value that drew the protocols; nobody could know which twelve of the [64](pool.json) it would be, or which end the chip would have to play. Then, for each protocol, three sessions of an AI that share nothing:

1. one writes the page for the programmer and the judge, without knowing the chip,
2. one checks both against a second device of its own and against the standard,
3. one gets the chip's manual and the page, and programs the chip. It sees neither the judge nor the Verilog, and nobody helps it. It hands in once.

The fingerprints of the judges were [published](judges.sha256) before the programmers started, and the programs (commit `56b20f1`) before they were judged. [`LOG.md`](LOG.md) has the order of events and everything that was not as clean as it should be.

## Look for yourself

Each folder in [`results/`](results) has the page (`TASK.md`), the judge, devices in Python that it accepts and refuses, the program as handed in (`try1/`) and the programmer's diary with every place where our manual made them guess. Needs Python 3.11 and Verilator 5:

    python draw.py --verify                                     # the draw (pip install py_ecc)
    python judge_all.py epp                                     # judge a program again, with the same random numbers
    python bench.py results/epp/judge.py results/epp/try1/solution.py --seed whatever --vcd run.vcd      # with others
    python faults.py epp                                        # plant a fault in the program: the judge has to refuse it

GitHub does the same in public for all of them: workflow "drawn protocols".

## What it doesn't show

- **Everything is simulation.** No chip exists yet, and no real console, boiler or drive was connected. The bench has clean logic levels, without line drivers.
- **Programmers, authors and checkers are the same AI model that helped to build the chip**, in sessions that knew nothing of it. They took between 10 minutes and two and a quarter hours, much of it waiting for a busy computer. A person would need longer.
- A wrong idea of a protocol that author and checker share stays unseen. In one case (ADAT) the checker found that the author had the order of four bits wrong.
- **The judges have gaps too.** Afterwards we planted one small fault in each program, and eleven of twelve judges refused it. The floppy judge let a drive pass whose head stops one track before the last, because in its 40 runs the head never went there. We left that judge as it
  was and wrote [an extra test](results/floppy-sa800/added/last_track.py): the program is right there in 40 of 40 runs, which don't count in the table, and the faulty one is refused.
- The sessions ran on one computer, and eight of the twelve programmers saw command lines of others in the list of processes, for other protocols than their own ([`LOG.md`](LOG.md)).
- The pool leaves out what the chip can't do by its size: more than 8 shared wires, or edges closer than 50 ns. And each page asks for a defined part of the protocol, for example one sort of pad, or reading but not writing a disk.
- What the manual left open cost the programmers guesses, and they name them: how many words a branch of the byte-engine reaches, which of its instructions set the flags, which bits of a short word go out, that the event "space in a queue" is always true when an engine is
  unused, how the byte-engine moves a pin. We have left the manual as it was during the test.
