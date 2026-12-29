- Tue Dec 29 07:22:37 UTC 2026: started. Reading docs/first-program.md first.
- Tue Dec 29 07:23:54 UTC 2026: read SPEC, first-program, architecture, registers, sw/braavos, can-node example. Plan: engine 0 receives (mark = still low at 90 clocks), engine 1 sends, CRC0 on rx, CRC1 on tx, byte-engine keeps registers.
- Tue Dec 29 07:24:36 UTC 2026: first check.py run: 200 of 200 (129 answers). No failed attempt before it; both programs assembled the first time.
- Tue Dec 29 07:24:49 UTC 2026: --count 1000 --seed 77: see the last line of attempts.log. Answer's mark begins about 9.75 us after the last fall (read off --wave 170).
- One file more than asked: mine.bit is the receiver (engine 0), mine_send.bit the sender (engine 1).
- Where the documentation made me guess:
  1. first-program.md, "a reflex slot ... A checksum | unit 0 or 1: width, polynomial, start value": no example writes a CRC unit. No helper like shift_cfg for CRC CFG, so I packed the bits by hand; that POLY omits x^7, that a good message leaves VALUE 0, and bit order of VALUE were guessed (can-node's comment "0 if all is well" helped).
  2. architecture.md 6, "Without HOLD, undo just empties the queues": I rely on it to void a message after 16 bits. Not said: that "undo rx" does only the RX queue, that RSR and its count need "clr rx" as well. "clr rx" itself is only "CLR flags (a: ... rx count)": whether the RSR bits go is not said.
  3. architecture.md 4.1, WAIT "an edge": not said whether an edge before the WAIT counts. Assumed not.
  4. "resync restarts the tick: the next one comes a whole tick later": so instruction n after the wait runs n ticks after the edge. Had to infer it. first-program.md says "1.5 us later" for a wait/nop [1]/in with 0.5 us ticks, which confirms it.
  5. Which word of an answer to a register that was never written? SPEC.md does not give the start value; took 0.
  6. waitev: whether the IRQ event stays until the FLAGS bit is cleared (level) or is an edge is not said. And first-program.md's "waitev 0x02" does not name the list of event bits, which is the last line of registers.md.
  7. "in r2, port" sets the Z flag: not in the docs, seen in can-node (in r1, CRC; bne bad). cmpi/andi zero-extend their imm8: not in the docs.
  8. Receiving a data bit 0 when the level is known only later (mark or 0) needs a trick (second lane on the same pin, inverted). No page shows it; no instruction shifts in a constant.
  9. first-program.md, "What needs thought": the finished sensor text "does this for a bus with addresses, registers and check bits" has lost its beginning (the link/subject is missing).
  10. architecture.md links writeup.md, which is not in this folder.
