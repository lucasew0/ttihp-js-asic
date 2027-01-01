"""The full-speed USB device of `full/` on a chip whose engines see the checksum: the sender doesn't even begin when a packet is damaged, and the byte-engine only looks what
the sender did. Loaded as a plugin (`-p sum.usbsum`) it puts this program into every test of `full/`.   python sum/usbsum.py: how many words it needs"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../full"), os.path.join(HERE, "../../sw")]
import conftest  # noqa: E402,F401
import full  # noqa: E402
from braavos import regs as R  # noqa: E402

SUM0 = 14


def change(text, *pairs):
    for old, new in pairs:
        assert text.count(old) == 1, (text.count(old), old)
        text = text.replace(old, new)
    return text


TX = change(full.USB_TX, ("        jmp pin l1 arm\n        ld x {late}\nlater:", "        jmp !pin l3 tell            ; the sum is wrong: silence. Three clocks after both are low: when a stuffed bit was the last one, the receiver still takes one more\n        nop                         ; from here on the address is 8 or more\n        ld x {late}\nlater:"),
            ("        jmp now\ngo:     pull\n        ld x {soon}\nsoon:   jmp x-- soon\n", ""),
            ("        wait !doorbell\n.wrap\n", "        wait !doorbell\n.wrap\ngo:     pull\n        ld x {soon}\n        jmp later\n"))
a, b = full.PORT.index("d2:     mov  r1, r7"), full.PORT.index("got:    in   r2, YCNT")
PORT = full.PORT[:a] + """        andi r1, 16
        bne  d7
        out  r7, TXF
""" + full.PORT[b:]
a, b = PORT.index("d6:     in   r1, YCNT"), PORT.index("skip:   waitev 0x41")
PORT = PORT[:a] + """d7:     ldi  r3, 0
        b    got
""" + PORT[b:]
PORT = change(PORT, ("CRCPOLY = 0x91", "TXPC    = 0x2F\nCRCPOLY = 0x91"),
              ("        out  r7, TXF\n        b    d1\n", "        b    d1\n"),
              ("        in   r7, OUTTOG\n        xor  r7, r1  ", "        mov  r7, r4                 ; ROOM: a place in memory whose low byte is an ACK, or a NAK\n        in   r6, OUTTOG\n        xor  r6, r1  "),
              ("        out  r4, TXF                ; ROOM: a place in memory whose low byte is an ACK, or a NAK\n", ""),
              ("d1:     in   r6, ODD\n        waitev 0x01\n", "d1:     waitev 0x01\n"),
              ("        in   r1, RXSTAT\n        andi r1, 8\n        beq  d5\n",
               "        nop                         ; when a stuffed bit was the last one, the last word comes a bit earlier\n        in   r1, TXPC                ; the sender: below 8 it waits for the end, from 16 on it has seen a wrong sum\n        andi r1, 0x18\n        beq  d5\n"),
              ("        in   r7, CRC                ; the sum stands still after the last word. And when a stuffed bit follows it, the end takes this long to show\n", ""))
full.SOON, full.LATE = full.SOON - 2, full.LATE - 4
FREE = 21                                                              # words that nobody needs any more, before the one whose address has to stay
PORT = change(PORT, ("ctl:    jal ", "        nop\n" * FREE + "ctl:    jal "))
full.PLACES["CPTR"] = full.PLACES["ODD"]                                  # it was the register that now holds the right sum
full.USB_TX, full.PORT = TX, PORT
setup = full.setup


async def with_sum(h, *a, **k):
    write, last = h.write, R.glob(R.G_CTRL)

    async def also(addr, value):
        if addr == last and value == 1 << full.TX:                  # just before the start
            await write(R.eng(full.TX, R.E_LANEIN1), R.lane_in(0, SUM0))
            await write(R.glob(R.CRC0 + 4), full.image()[1][full.PLACES["GOOD"]])
        await write(addr, value)
    h.write = also
    await setup(h, *a, **k)
    h.write = write
full.setup = with_sum

if __name__ == "__main__":
    _, _, labels, end = full.image()
    print(f"{end - full.CODE - FREE} words of program, {512 - end + FREE} left; the sender's:", len(full.assemble(TX.format(late=full.LATE, soon=full.SOON)).words))
