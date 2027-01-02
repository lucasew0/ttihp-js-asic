# Sources, decisions, and what is left out

## Sources

1. SNIA SFF Committee, **SFF-8485, Specification for Serial GPIO (SGPIO) Bus, rev. 0.7**, https://members.snia.org/document/dl/25923. The host is closed to this computer's shell; the PDF was read through the web-fetch tool, which answers
   questions about a page (partly with quotes) and does not hand over the page itself. So the clauses below are as that tool gave them, not checked by eye against the PDF. It said that the text of the figures was garbled.
   - 6, 6.2: transmitters "shall be open-drain"; all signals tristated after power on; 2 kOhm pull-ups.
   - Table 5: period 10,000 ns to 31.25 ms, high 4,400 min, low 4,700 min, setup 200 min and hold 4,400 min at the falling edge; rise time 300 max, fall time 20 max. Transmitters may change on the rising edge.
   - 7.1 to 7.5: streams restart in the clock after SLOAD = 1; L0 to L3 in the next four positions of SLOAD; at least four drives; change on rising, latch on falling; at least 5 zeros before the first SLOAD = 1; L0 should not be 1 in
     the first stream; unused bus at 1; lamps off after 64 ms of ones; OD*n*.0 is activity, the other two are the maker's own, used for locate and error.
2. Wikipedia, "SGPIO", https://en.wikipedia.org/wiki/SGPIO: open collector, 100 kHz at most, SLOAD after at least five low clocks, four bits of the maker, order activity, locate, fail. Agrees with 1.
3. T10 07-449r0, https://www.t10.org/ftp/t10/document.07/07-449r0.pdf: 12 bits for four links, three each. Agrees. T10 04-165r0 was opened too, and has nothing about the wires.
4. `entry.json` (the scope), `BENCH.md` and `bench.py`.

An Intel 413808 manual that the search found could not be fetched (the tool's hourly budget was used up). Nothing rests on it.

## Decisions

- **Position of L0.** L0 is in the same clock as the first bit of drive 0, the clock after SLOAD = 1. This rests on the wording of 7.1 and 7.3, not on the figure.
- **Open drain** for the chip's wires, because the standard demands it. The entry says only who drives them.
- **Period 10,000 to 10,500 ns.** The entry wants 100 kHz, which is the standard's fastest; the standard allows down to 32 Hz. 5 % is this test's choice.
- **10 ns are forgiven** in each measurement, for the chip's step of 8.33 ns.
- **The backplane's 4,200 ns** after the rising edge: the shortest high time less the setup time. It leaves 160 ns to a chip that sees the wire 40 ns late and samples at its own falling edge.
- **5 to 24 zeros**: the 5 are from the entry and the standard; the upper limit is ours, so that the first frame comes soon. SLOAD must be low already at the first falling edge (the standard would also allow a pulse at once after power on;
  the entry does not).
- **L0 = 0 in `start`**: the standard's advice became a rule for the host, and `set_outputs` waits 600 us, which is longer than 200 us + 25 clocks + one frame (589 us).
- **Host commands** and their limits (two frames with old contents, 20 us for a result, 200 us to the first edge, `None`) are ours; the standard has only registers for this, elsewhere.
- **A bit that nobody sends reads 1**, by the pull-up.

## Left out

- Other numbers of drives, frames of changing length, slower clocks, stopping the bus or a second `start`: outside the entry's role.
- Rise and fall times, voltages, pull-up values, wire delay and skew: the bench has logic levels only.
- The 64 ms rule is the backplane's; the chip can't break it while its clock runs.
- SDATAOUT before the first frame is not judged. Nor is the last, incomplete frame of a run, apart from its timing.
- Whether the device samples SDATAIN at the falling edge itself can't be seen, only that its results are right although SDATAIN is wrong outside the promised time (in 60 % of the runs).
- Runs last up to about 23 ms on the wires, so a fault that shows only after longer is not found.
