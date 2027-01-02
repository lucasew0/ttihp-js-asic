# Sources, decisions, gaps

## Used

- *MODBUS over Serial Line, Specification and Implementation Guide V1.02* (Modbus Organization), at the address in `entry.json`, which redirects to https://millenia.cars.aps.anl.gov/software/epics/Modbus_over_serial_line_V1_02.pdf : 8E1 and bit order, 3.5 and 1.5 characters, 1 % when sending and 2 % when receiving, CRC and its byte order, addresses, broadcast, no answer to damaged frames, 256 bytes at most.
- *MODBUS Application Protocol Specification V1.1b*, https://millenia.cars.aps.anl.gov/software/epics/Modbus_Application_Protocol_V1_1b.pdf : functions 03 and 06, exceptions, high byte first. `entry.json` names V1.1b3; I found only V1.1b at a place I could read.
- `entry.json` for the scope of the role, `BENCH.md` and `bench.py` for the bench.

Both PDFs were read through a web tool that returns extracts and summaries, not by eye: the shell had no access to that host. The figures (state diagrams) were not seen. The CRC examples were computed with `judge.py` and agree with a second routine; 4B37h for `123456789` is the customary check value, from memory.

## Decided

- **Count before register number**: the extracts disagreed on the order in the diagram of function 03: one reading gave 01, 03, 02, the other could not tell. TASK.md fixes 01, 03, 02, which also fits my memory of the figure.
- **Count 17 to 125** gives 02 and not 03: the standard's limit for 03 is 125, whatever the size of the device.
- **Answer after 2.005 ms to 10 ms.** The standard gives no upper limit; the controller's role in `entry.json` waits 100 ms. 10 ms keep the runs short. 1.97 ms are accepted: 1 % for the chip's clock, and about 11 us because a receiver that counts nominal bits can't know the end of a stop bit better with a sender 2 % off.
- **The other end's bits are up to 2 % off**: the standard asks a sender for 1 %, and a receiver to accept 2 %. The judge uses the latter.
- **0.5 us for each edge besides the 1 %**: for jitter; the standard has none.
- **Silence between frames at least 2.05 ms** (the judge uses 2.06 ms and more), a little over 3.5 characters, so that a chip that counts exactly 3.5 characters is ready. Pauses inside a frame: promised up to 0.86 ms, used up to 0.84 ms.
- **10 ms after a broadcast**: the standard recommends a turnaround delay of 100 to 200 ms, too long for the bench.
- **Let go after 0.5 ms**: the standard says nothing on the release of the driver.
- **Ones may be left to the pull-up**: the wire's level is the same. On a real RS-485 pair it would need bias resistors.
- **Other functions always give 01**, whatever follows. Function codes 0 and 128 to 255 are not sent.
- **Registers are 0 after the start**, the host commands, and frames of at most 64 bytes.

## The test leaves out

- Silences between 1.5 and 3.5 characters inside a frame. The standard wants such a frame discarded; the role speaks only of the 3.5 characters. TASK.md says they don't occur.
- Low stop bits, breaks and noise; frames with a right CRC but a wrong length for function 03 or 06; frames over 63 bytes (TASK.md promises up to 64, the standard 256).
- Other speeds and parities, ASCII mode, a change of address at run time, exception 04, all other functions.
- Host commands during an exchange.
- Whether the chip drives its ones or leaves them to the pull-up, and the driver of the RS-485 pair itself.

## Lengths

On the wires one run takes about 45 to 130 ms with the reference, 169 ms at most seen with the slowest device that TASK.md allows. Under 50 ms is not possible with more than two or three exchanges: a read of one register alone takes 10.6 ms plus the silences.
