# Sources, decisions, omissions

## Used
The shell of this session could not reach these sites; the pages were read through a web-reading tool that gives a summary, with a few sentences word for word. I did not see the raw pages.

- TI Link Protocol Guide (Singer, Lievin), hardware: https://merthsoft.com/linkguide/hardware.html . Open collector with pull-ups; 0 = tip first, 1 = ring first; sender pulls, receiver pulls the other, sender lets go, receiver lets go; least significant bit first;
  no mark between bytes; time-out of 2 s per bit; both lines low for about 250 us is an abort.
- The same, packets of the TI-83+: https://merthsoft.com/linkguide/ti83+/packet.html . Header, machine IDs, commands, length and integers low byte first, sum = low 16 bits of the sum of the data, only with data; ERR: "The previous packet must be sent again";
  the length "may not be equal to zero if the packet contains no data", and the command tells.
- The same, version: https://www.merthsoft.com/linkguide/ti83+/os_version.html . The whole exchange with its bytes. The worked example in TASK.md is its DATA packet; the sum was computed again here.
- The same, ready check: https://www.merthsoft.com/linkguide/ti83+/misc.html . ready? is answered by ACK with a status in the length field; 0 is ready.
- https://www.cemetech.net/forum/viewtopic.php?p=124818 : the same handshake from a second source.
- https://groups.google.com/g/ticalcorg-general/c/YW9dBQAmYdc : a packet with data gets ACK, or ERR if its sum is wrong.
- https://siraben.github.io/ti84p-re/sub-link-transfer.html (analysis of the TI-84+ system): sum low byte first, ERR on a wrong sum, machine IDs that it accepts.
- `entry.json` for the scope, the 100 ms and the speed of about 110 us per bit.

No official TI paper on the wires was found; the Guide is the reference that everybody uses.

## Decided, where the sources are silent
- Limits of the chip: 50 us per step, 5 us of rest before a bit, 200 us between bits, 5 ms before an answer. A bit of about 110 us has two steps of each side, so 50 us is generous. Time-out 100 ms +-10 %, counted from the last change of a wire.
- The judge adds 100 ns to the 50 and 200 us, 1 us to the 5 ms, and takes 10 ns off the 5 us.
- The time-out also holds between two bits of a packet (both wires high). Otherwise a broken-off packet would never be forgotten. The Guide's "maximum bit time" covers it.
- After a time-out a new bit needs both wires high first.
- A computer that hangs stays away for 112 ms from the last change before the hang, also if the chip lets go of its wire in between (limits/late.py needs that).
- Only 23h is answered. A real TI-83 Plus accepts several more IDs (02h, 03h, 73h, 82h, 83h among them). The link joins two devices only, so "messages for others" exist only in this sense.
- A DATA packet out of the blue is answered with ACK or ERR. In a real calculator it would be part of a transfer of a variable; the role only asks for the answer to a wrong sum, and the right sum needs some answer.
- The 11 bytes come from the host and are random; their meaning (versions, battery, model, language) is not in the task. The Guide's table of offsets doesn't fit its own example.

## Left out
- The abort (both wires low for 250 us), variables, keys, screen, flash, EOT, and the not-ready status. They are not in the role.
- What a CTS without a request, an ERR at another time, an unknown command or DATA inside a version exchange does. The computer never sends them, and TASK.md says so.
- Sums that overflow 16 bits (that needs more than 257 bytes of data), and DATA without data.
- Rise times of the wires, voltages, and how long a chip may see a wire wrongly while it rises.
- Whether the chip's own timer gives up when the computer holds both wires low is seen only by its letting go by 110 ms, and by its taking the next packet rightly.
