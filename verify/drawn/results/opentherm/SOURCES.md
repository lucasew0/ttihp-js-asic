# Sources

- **OpenTherm Association, "The OpenTherm Communications Protocol, Protocol Specification V2.2", 2003** (the address in `entry.json`). This is what TASK.md follows. The shell of this computer could not load the file (the network
  settings refuse the host), so it was read through the web-reading tool, which answers questions about a page with short quotations and summaries. Sections used: 3.2 (levels), 3.4 (bit code, 900 to 1150 us between mid-bit
  transitions, checks), 4.2 (frame, parity, types, spare bits), 4.3.1 (20 to 800 ms, 100 ms, 1 s + 15 %), 4.4 (DATA-INVALID, UNKNOWN-DATAID), 4.5 (errors), 5 (IDs 0, 1 and 25, f8.8). The full text has not been seen page by page.
- Wikipedia, "OpenTherm". It gives start and stop bit as 0, against the specification (both 1). The specification was taken.
- https://github.com/ihormelnyk/opentherm_library: looked at, nothing used.
- `entry.json` for the wires, the role, and the answer after 20 to 100 ms instead of 800 ms.

# Decided here

| Question | Decision | Why |
|---|---|---|
| Limits of half a bit | 450 to 575 us | The specification limits only the distance of two mid-bit edges (-10 %, +15 %). The same percentages for the halves |
| Order of the bits | highest first | The specification's frame diagram shows it; the reader found no sentence that says so |
| End of a frame | 500 us after the last fall of the wire | "End of the transmission" has no edge of its own, and a broken answer has no stop bit |
| How long to wait for an answer | NO-ANSWER 100 to 130 ms after the request | From the 100 ms of `entry.json`, with room for the chip and the host |
| Pause after a missing answer | none beyond the 100 ms of silence | The specification counts from the end of a conversation, and the line has been silent for that long |
| Latest request and result | 10 ms after the command, or 150 ms after the start of the answer; result within 50 ms of that start | The specification has only the 1 s rule. The longest frame is 39.1 ms, so that a chip may always reckon with the longest |
| The 1 s rule, repetitions | the host's business | The chip sends only when told to |
| Spare bits of an answer | ignored by the chip, and sometimes not 0 | The specification says that receivers ignore them |
| Value of an acknowledgement | given to the host as it came | The boiler may take another setpoint than asked for |
| Data value of READ-DATA for ID 25 | 0x0000 | The usual content, as it has no meaning |
| DATA-INVALID or UNKNOWN-DATAID for ID 0 | the boiler never sends it | The specification forbids it |
| UNKNOWN-DATAID for ID 25, both refusals for ID 1 | the boiler sends them, and TASK.md says that the standard is stricter | 4.4 allows them for IDs in general, but the table of mandatory IDs wants WRITE-ACK for ID 1 and READ-ACK or DATA-INVALID for ID 25. `entry.json` wants the chip to report both types |
| All faults | one result, BAD-ANSWER | The master does the same in each case, and several faults may come together |

Tolerances of the judge beyond TASK.md: 50 ns on every edge of MOUT, 1 us on the pause, 0.1 ms on the earliest NO-ANSWER. The boiler stays 0.1 us inside the limits of the halves and answers at the latest after 99.9 ms.

# Left out

- Voltages, currents, rise and fall times, smart power, OpenTherm/Lite: outside the logic wires.
- Other IDs and INVALID-DATA from the master.
- Answers earlier than 20 ms or later than 100 ms, a boiler that talks while the chip sends, a wrong start bit, frames that are too long, short glitches on SOUT.
- Bits only a little outside the limits in an answer: TASK.md says that they don't occur.
- The host's duty to ask at least once a second.

# The wrong and the right devices

`wrong/` has 49 copies of `reference.py` with one mistake each (its first line says which). `right/` has five more devices that keep TASK.md, but at its limits: slowest, fastest, uneven halves, every half of another length,
and one that reports a fault while the broken answer is still coming. `check.py` runs them all.

With a master that sends 500 us halves and begins as soon as it may, a run with the second command at once stays under 300 ms; where that command comes only after the pause, it takes up to about 335 ms. The slowest master that TASK.md allows needs up to about 370 ms. Two exchanges with the pause between them take at least 250 to 300 ms in this protocol, and the pause and the recovery after a fault can only be tested with two.
