# Sources, decisions, and what is left out

## Sources

The official one is the DS1302 data sheet of Maxim / Analog Devices. I read it through a web reading tool, which gives answers about a page and not its raw text or pictures; direct downloads were refused by the network settings here. Three copies:

- Analog Devices' own text version: https://www.analog.com/media/en/knowledge-bundles/ds1302.md (the authority for everything below)
- a copy of the PDF: https://forums.parallax.com/uploads/attachments/41604/83264.pdf
- an older edition (Dallas Semiconductor): https://www.mikrocontroller.net/attachment/426796/DS1302.pdf

They agree on all rules used here. I could not look at the timing drawings.

From the data sheet: command byte, register addresses, lowest bit first, bits taken at the rising edge, answer from the falling edge after the command's last bit, letting go of IO at each rising edge, bursts (clock: eight registers, which must all be
written for the data to be transferred, no trickle charger; RAM: any number), write protection with its effect on bursts and on the control register, pull-downs on the pins, the end of a transfer by CE, and the 5 V limits: clock
2 MHz, 250 ns low and high, setup 50, hold 70, data delay 200, CE to clock 1000, clock to CE 60, CE low 1000, letting go after CE or SCLK 70.

## Decided here

- **Letting go at each rising edge within 70 ns** is demanded, because the data sheet says so and gives the limit (tCCZ). No room was added for the chip's reaction: 40 ns of late sight leave it 30 ns. The same holds after CE falls (tCDZ).
- "Clock to CE" (60 ns) is counted from the last falling edge of SCLK, and SCLK is 0 whenever CE changes. The data sheet demands the latter only for the rise of CE.
- No earliest time for data or for letting go is given there; here: not before the edge.
- The chip must drive a 0 actively and not leave it to the pull-down (the data sheet gives an output level with current for 0).
- Fewer than eight bytes in a clock burst store nothing. This follows from the sentence that the eight registers must be written in order for the data to be transferred; some clones may behave differently.
- When a byte is stored: with its eighth bit. An unfinished byte is lost. The data sheet says only that CE ends the transfer.
- A command with bit 7 = 0: the whole transfer is ignored until CE falls, reads included. The data sheet speaks only of writes; the role asks for it in general.
- After the last bit asked for, one more pulse may come, and what the chip does in the low phase after it is free. The data sheet lets it send the byte again.
- The controller lets go of IO before the falling edge at which the answer begins, and drives it again 100 ns after CE fell at the earliest.
- The upper limit of 60 us for a phase of SCLK, which the data sheet doesn't have, so that a programmer knows what to expect.
- The host commands, their pauses of 20 us and 5 us, and that the host isn't bound by WP.
- The measurement forgives 0.5 ns for rounding.

## Left out

- Keeping time, the clock halt bit's effect, the copy of the time made at the start of a burst read: runs last milliseconds, and the role doesn't name them.
- Sending a byte again when the clock goes on after a read, extra pulses after a write, more than 31 or 8 bytes in a burst.
- Clock addresses 9 to 30; values that make no sense (wrong BCD, other bits than WP in the control register, which a real chip reads back as 0).
- The state after power-up; the trickle charger's work; CE falling while SCLK is high; 2 V timing; rise times and voltages.
