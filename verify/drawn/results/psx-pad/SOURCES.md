# Sources and decisions

## Used

- Martin Korth and others, PSX-SPX, "Controllers and Memory Cards", https://psx-spx.consoledev.net/controllersandmemorycards/ (the source named in `entry.json`; the main one). An older text of the same chapter:
  https://kraptor.github.io/psx-docs/controllersandmemorycards and
  https://forge.chapril.org/ABelliqueux/psx-spx.github.io/src/commit/a9cc30ff6e728171b1a6f07f52094f8f43af91cf/controllersandmemorycards.md
- "psxcont", https://nakardo.github.io/emu-docs/PlayStation/psxcont : open collector lines, edges, bytes of the digital pad.
- https://github.com/SukkoPera/PsxNewLib/pull/13 : an `/ACK` of 3 us measured on a PAL console, 4.5 us on another board.
- https://community.robotshop.com/forum/t/ps2-controller-timing-details/16157 : about 20 us from select to the first clock, 16 us or more between bytes.

The shell could not reach the first hosts (the network settings refuse them), so the pages were read through the web-fetch tool. That gives a small model's extracts with quotations, not the whole text. Its text of the PSX-SPX page
was cut at 120,000 characters.

Taken from these sources: wires and open drain; least significant bit first; out on the falling, in on the rising edge; clock high at rest, about 250 kHz; addresses 01h and 81h; `DAT` let go in the first byte; 42h, 41h, 5Ah, the order
of the button bits, 0 = pressed; `/ACK` at least 2 us low, within 100 us of the last clock pulse, not in the first 2 to 3 us (the kernel overlooks it there), none after the last byte.

Where they differ: psxcont gives about 60 us as the limit for `/ACK`, PSX-SPX 100 us. 100 us is taken, as in `entry.json`.

Reading a memory card takes 140 bytes in one exchange (PSX-SPX, "Reading Data from Memory Card"), and the pad on the same select line has to keep still through all of them.

From `entry.json`: silence after another first byte or an unknown second byte until `/ATT` has gone high.

## Decided here, because the sources are silent

- Clock phases of 1.8 to 2.2 us; `CMD` up to 0.5 us late; the last bit of a byte held 1 us.
- `DAT` at most 1 us after the falling edge: leaves the PlayStation at least 0.8 us, and the chip far more than its 40 ns of delay.
- `/ACK` not before 3 us (the upper end of "2 to 3 us"), and low for at most 20 us. The sources give no upper limit.
- The PlayStation waits for the end of `/ACK` and 2 us more before the next byte; 10 us from select to the first clock; 20 us between exchanges.
- 10 us to let go of `DAT` and `/ACK` after `/ATT` rises, and of `DAT` after an unknown second byte. In that byte the pad still sends 41h, since it can't know better.
- Bytes 3 to 5 from the PlayStation may have any value and are ignored.
- `/ATT` may rise at any time while `CLK` is high, also within a byte; the next exchange begins afresh.
- The host's command: one 16-bit value, sent as it is (also bits 1 and 2, which a real digital pad always sends as 1), FFFFh before the first command, never a mixture of two values.

- PSX-SPX says of invalid commands that a real pad stops right after the faulty byte or, now and then, one byte later (that byte is FFh). The test asks for the first.

## Left out by the test

- Voltages, slopes and pull-ups; the 7.6 V supply; the light-gun wire.
- Analog pads, configuration mode (43h and the like count as unknown commands), rumble, multitap, PS2 pads with their faster clock.
- The memory card itself: the test plays one only to see that the pad keeps still.
- Clocks far from 250 kHz, noise on `CLK`, a PlayStation that clocks more than five bytes in a read or doesn't wait for `/ACK`.
- An `/ACK` that begins in the first 10 us after `/ATT` has risen and ends within them is not objected to.
- In an exchange that is cut off, the bits of the buttons that were already clocked are checked for timing only, not for their value.
- How long the chip really takes for its delays: the test sees only whether they are within the limits.
