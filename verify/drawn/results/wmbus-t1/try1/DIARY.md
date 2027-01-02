# Diary

Started 2027-01-02 09:45 UTC.

## Design
- Engine 0 is one instruction, `out l0 tsr` with autopull, one tick = 600 clocks = 10 us. Words of 12 chips, so one telegram byte is one word. Without data it waits and the wire keeps the last chip, which is always 1.
- Byte-engine (`frame.byte`, 77 words: 61 of code, 16 of code table): preamble (25 pairs) + sync = 5 words, then 3-out-of-6 code and CRC of each block, 2 closing pairs, 45 chips of rest counted from the last edge
  (pause 450 us at least, 300 wanted). It is paced by TX_FULL; the queue holds up to 480 us of chips and a byte takes a few us to make.
- Host: puts the telegram's bytes (without CRCs) into one of four buffers, then the address into the mailbox. The mailbox is the queue of commands, so a command given during a telegram needs no waiting and no second visit.
- Considered and dropped: the host computes all chips and the feeder sends them. It works too, but then the chip knows nothing of the protocol.

## Tests (`mytest.py`, own CRC, every pair of edges checked)
- The judge against `reference.py`: passes at the limits of T, preamble, closing chips and pause, fails just beyond each of them and for 9 planted mistakes.
- The chip: all 10 scenarios right, 2 runs each (default seed). Seed "other": example, single, lengths, pauses 6 each, many and quiet 3 each. Seed "third": meanwhile, at the end, extremes, at once 12 each. No run on the chip failed for a reason of the chip.
- Two big runs (12 and 8 of everything) were cut off by my own limit of 590 s without a result: the computer was busy (load above 40 on 4 cores). I ran the scenarios one by one afterwards to rule out a hang.

## Mistakes that cost time
- The first run of everything failed through my judge: `w.edges()` has the level at 0 ns as its first entry, and I took it for an edge. BENCH.md doesn't say so. Nothing else had to be changed; the chip's program is as first written.

## Where the manual made me guess
- A TX word of fewer than 16 bits, highest bit first: does it begin at bit 15 or at bit TX_BITS-1? Guessed the latter; right.
- CRC unit fed by the byte-engine: that TAP stays 0, that the start value may be written to VALUE, and that a 16-bit VALUE stands in the low half. Guessed; right.
- What `out` to a full TX queue does (wait or lose the word) isn't said, and event 4 of `waitev` is space in *any* queue, so it is no use with idle engines. I poll TX_FULL.
- Is the offset of `ld rd, [rs+imm6]` signed? Not said. I use +1 only.

## Seen from outside
- Looking for leftover processes of my own with `ps`, I saw command lines of other sessions on this computer (folders psx-pad and ti-link, with a piece of the latter's test script). Nothing about this protocol or this chip's programs, and after
  my solution was finished. I opened no file there. Some project names and tool instructions were in my session's start text; I used none of the tools.
- To see what `edges()` returns I read its few lines in bench.py and a list of the function names there; not the part that runs the chip.

Finished 2027-01-02 10:35 UTC.
