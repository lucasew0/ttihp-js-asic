"""A device that brings its own driver.

Normally somebody has to load a program into the chip before it can talk to a device. Here nobody does. The first message that a device puts
on the wire is a lesson: the program for one bit-engine and its settings, which the chip takes from the wire and runs. After that the
device speaks its own protocol, which nobody has written down anywhere else. Another lesson may follow at any time.

  wires     W0 to W3 are uio0 to uio3. The chip never drives W0: lessons come on it. The other three belong to whoever the lesson says
  lesson    a mark and then words of 16 bits, highest bit first, one bit in 36 clocks: high for 12 of them is a 0, for 24 a 1, a mark is high for 48.
            Between two lessons, and at the start, W0 has to be low for a moment before the mark
  words     header, seven settings, two words of wiring, 1 to 32 words of program, a CRC-32 over all of it
  safe      a lesson can reach engine 1, its own wires, and nothing else: which wire a lane may see or drive is looked up in a table, so there is
            no number that means another pin. A wrong checksum changes nothing at all
  host      gets the words of the device out of the mailbox, never more than it expects (a bad device may send without end), and puts its own in. uo6 is high as soon as a lesson has been understood

Engine 0 listens for lessons all the time, also while the device talks. Engine 1 plays what was learned. Engines 2 and 3 are free."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

UNIT = 12                               # clocks: a 0 is high for one of these, a 1 for two, a mark for four
MAGIC = 0xB7
HEAD = 10                               # words before the program
SCRATCH = 1                             # uo1, read back by the engine itself: a lane that a program can keep a level in
NAMES = "COUNT END TALK LEFT GOOD".split()

EAR = """
top:    wait rise l0 resync
        nop [1]
        in   l0 crc
        nop
        jmp  !pin l0 top                ; still high after two and a half units: no bit, a mark
        clr  rx
        crcinit rx
        irq
"""

# TALK: bits 2:0 words in a message that the host sends, 3 the program ends by itself, 6:4 words after which a listener begins anew
FIRMWARE = """
        b    begin
        .space
begin:  st   r0, [r0+LEFT]
        b    never
top:    in   r1, STATUS
        mov  r2, r1
        andi r2, 8
        beq  nomark
        out  r2, FLAGS                  ; a mark: what is waiting is from before it
stale:  in   r1, STATUS
        andi r1, 0x20
        beq  fresh
        in   r1, RX
        b    stale
fresh:  st   r0, [r0+COUNT]
        b    device
nomark: andi r1, 0x20
        beq  device
        in   r1, RX
        ld   r2, [r0+COUNT]
        bmi  device
        li   r3, BUF
        add  r3, r2
        st   r1, [r3]
        addi r2, r2, 1
        st   r2, [r0+COUNT]
        cmpi r2, 1
        bne  more
        mov  r2, r1
        shri r2, 8
        cmpi r2, {magic}
        bne  never
        andi r1, 0xFF
        beq  never
        cmpi r1, 33
        bcc  never
        addi r1, r1, {rest}
        st   r1, [r0+END]
        b    device
more:   ld   r1, [r0+END]
        sub  r1, r2
        bne  device
        li   r1, 0xFFFF
        st   r1, [r0+COUNT]
        in   r1, CRCLO
        in   r2, CRCHI
        or   r1, r2
        bne  device
        b    learn
never:  li   r1, 0xFFFF
        st   r1, [r0+COUNT]

device: in   r1, BOXES
        andi r1, 0x20                   ; the host has four words that it has not read
        bne  host
        in   r1, STATUS1
        andi r1, 0x20
        beq  host
        in   r1, RX1
        out  r1, BOX
        ld   r2, [r0+TALK]
        shri r2, 4
        beq  host
        ld   r1, [r0+LEFT]
        addi r1, r1, -1
        bne  part
        out  r0, CTRL1                  ; the message is over: from the beginning, without what came behind it
behind: in   r1, RX1
        in   r1, STATUS1
        andi r1, 0x20
        bne  behind
        ldi  r1, 1
        out  r1, CTRL1
        mov  r1, r2
part:   st   r1, [r0+LEFT]

host:   ld   r4, [r0+TALK]
        andi r4, 7
        beq  top
        in   r1, BOXES
        andi r1, 0x40
        beq  top
        in   r2, STATUS1
        ld   r3, [r0+LEFT]              ; words of this message that are still to come
        bne  going
        ld   r1, [r0+TALK]
        andi r1, 8
        beq  stop
        mov  r1, r2
        andi r1, 16
        bne  top                        ; the last message is still going out
stop:   out  r0, CTRL1
        mov  r3, r4
going:  andi r2, 0x40
        bne  go                         ; the queue is full and the next word is here too: now it can't run dry
        in   r1, BOX
        out  r1, TX1
        addi r3, r3, -1
        st   r3, [r0+LEFT]
        bne  top
go:     ldi  r1, 1
        out  r1, CTRL1
        b    top

; the lesson in BUF is right: engine 1 forgets what it did and gets the new program
learn:  out  r0, CTRL1
        out  r0, PIN1
        out  r0, PIN2
        out  r0, PIN3
        out  r0, PINS
        li   r3, 0x4020
        ldi  r1, 1                      ; words that the host sent for the old one: out with them
        out  r1, DIV1
        out  r0, START1
        out  r0, WRAP1
        li   r2, {pull}
        st   r2, [r3]
        out  r1, CTRL1
        li   r4, BUF
        ld   r2, [r4]
        andi r2, 0xFF
        out  r0, CTRL1
rest:   in   r1, RX1                    ; and those that it has received
        in   r1, STATUS1
        andi r1, 0x20
        bne  rest
copy:   ld   r1, [r4+{head}]
        st   r1, [r3]
        addi r4, r4, 1
        addi r3, r3, 1
        addi r2, r2, -1
        bne  copy
        li   r4, BUF
        ld   r1, [r4+1]
        out  r1, WRAP1
        ld   r1, [r4+2]
        out  r1, DIV1
        ld   r1, [r4+3]
        out  r1, FRAC1
        ld   r1, [r4+4]
        out  r1, SHIFT1
        ld   r1, [r4+5]
        out  r1, CODE1
        ld   r1, [r4+6]
        out  r1, LANES1
        ld   r1, [r4+7]
        out  r1, LEVELS1
        mov  r5, r1
        shri r5, 4
        out  r5, SIDE1
        shri r5, 4
        st   r5, [r0+TALK]
        mov  r1, r5
        shri r1, 4
        st   r1, [r0+LEFT]
        ld   r2, [r4+8]                 ; what the lanes see
        call two
        out  r1, IN1
        call two
        out  r1, IN1B
        ld   r2, [r4+9]                 ; which lane drives a wire, if any
        call lane
        out  r1, PIN1
        call lane
        out  r1, PIN2
        call lane
        out  r1, PIN3
        call lane
        out  r1, PINS
        ldi  r1, 1
        out  r1, KNOWN
        ld   r2, [r0+GOOD]
        addi r2, r2, 1
        st   r2, [r0+GOOD]
        andi r5, 7
        bne  back                       ; the host has the first word
        ldi  r2, 255                    ; W0 is still low behind the lesson. Its way to where it rests must not be the first edge
quiet:  addi r2, r2, -1
        bne  quiet
        out  r1, CTRL1
back:   jal  r7, top

; the next two digits of r2 as inputs: 0 to 3 a wire, 4 to 7 the lane kept on uo1
two:    mov  r1, r2
        andi r1, 3
        mov  r3, r2
        andi r3, 4
        beq  wire
        ldi  r1, {own}
wire:   mov  r6, r1
        shri r2, 4
        mov  r1, r2
        andi r1, 3
        mov  r3, r2
        andi r3, 4
        beq  wire2
        ldi  r1, {own}
wire2:  shli r1, 8
        or   r1, r6
        shri r2, 4
        ret
; the next digit of r2 as the choice for a pin: a lane of engine 1, with 4 on top if it drives at all
lane:   mov  r1, r2
        andi r1, 7
        mov  r3, r2
        shri r2, 4
        andi r3, 4
        beq  nobody
        addi r1, r1, 0x10
nobody: ret
"""


def image(weak=False):
    """(the SRAM, the places of all names, words used). `weak`: the length of a lesson is not looked at, for comparison"""
    e0, e1 = R.eng(0, 0) & 0xFF, R.eng(1, 0) & 0xFF
    names = {n: 1 + i for i, n in enumerate(NAMES)}
    ports = dict(STATUS=e0 + R.E_STATUS, FLAGS=e0 + R.E_FLAGS, RX=e0 + R.E_RXFIFO, CTRL1=e1, START1=e1 + R.E_START, WRAP1=e1 + 2, DIV1=e1 + R.E_DIV_INT, FRAC1=e1 + 4,
                 SHIFT1=e1 + 5, CODE1=e1 + 6, LANES1=e1 + 7, IN1=e1 + 8, IN1B=e1 + 9, SIDE1=e1 + 10, STATUS1=e1 + R.E_STATUS, TX1=e1 + R.E_TXFIFO, RX1=e1 + R.E_RXFIFO,
                 LEVELS1=e1 + R.E_PC, PIN1=R.G_PINSEL + 1, PIN2=R.G_PINSEL + 2, PIN3=R.G_PINSEL + 3, PINS=R.G_PINSEL + R.uo(SCRATCH), KNOWN=0xB2,
                 BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, CRCLO=0x95, CRCHI=0x96, BUF=512 - HEAD - 32 - 2)
    text = FIRMWARE.format(magic=MAGIC, rest=HEAD + 2, head=HEAD, own=R.uo(SCRATCH), pull=assemble("pull").words[0])
    if weak:
        look = "        cmpi r1, 33\n        bcc  never\n"
        assert text.count(look) == 1
        text = text.replace(look, "")
    code, labels = basm(text.replace(".space", "\n".join([".word 0"] * len(NAMES))), origin=0, consts={**names, **ports})
    assert len(code) <= ports["BUF"]
    return code, {**labels, **ports, **names}, len(code)


def start(board, weak=False):
    """Everything that a host ever does, whatever is plugged in later"""
    code, names, _ = image(weak)
    board.write(R.SRAM_BASE, code)
    ear = assemble(EAR)
    board.setup_engine(0, ear, div=UNIT // 2, shift=R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False), lanein0=R.lane_in(R.uio(0)))
    board.write(0x8090, [31 | 1 << 6 | 1 << 9, 0x1DB7, 0x04C1, 0xFFFF, 0xFFFF])
    board.write(R.glob(R.G_CTRL), 0xD01)              # bit 11: with fetch ahead
    return names


if __name__ == "__main__":
    print(image()[2], "of 512 words, and", HEAD + 32 + 2, "for the lesson")
