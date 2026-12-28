"""Many I2C devices played by one program: each has its address, its registers, a pointer that moves on, and bits that can't be written.

One engine listens, one answers. The byte-engine gets the address as soon as its seven bits are there and loads the device while the bit
for reading or writing is still on its way, so that the answer only has to be let go. `early=False` is the same without that: it starts
with the eighth bit.

A device is one word of the SRAM, at 0x80 + address: where its current register is, and its size - 1 from bit 9 on. A register is one word:
the value, and above it the bits that the bus may write."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

SCL, SDA = 0, 1                         # lanes and uio pins
TURNED = 2                              # a lane that sees SDA turned round
ONE = 3                                 # a lane that is always high: an input that does not exist, turned round
NOTHING = 31
EARS, VOICE = 0, 1                      # engines
CODE, DEVICES, REGISTERS = 3, 0x80, 0x100
LANES = R.lane_cfg({SDA: {"od"}, TURNED: {"inv_in"}, ONE: {"inv_in"}})
SEEN = R.lane_in(R.uio(SCL), R.uio(SDA)), R.lane_in(R.uio(SDA), NOTHING)
SHIFT = R.shift_cfg(tx_bits=9, rx_bits=15, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False)

# START: a word that is 0, then one with three ones and the address, then the R/W bit. Every byte after that: a word of nine bits, all of
# them turned round (lane 2 is SDA turned round), the last is the acknowledge. It is 0 only if nobody wants more. START and STOP are noticed at every bit of it. Without `early` the address and the R/W bit come in one word.
LISTEN = """
idle:   wait fall l1
        jmp !pin l0 idle
start:  clr rx
        push
        in l3                           ; not the clock, although it is high now: a spike on it would make another number
        in l3
        in l3
        ld x {last}
abit:   wait rise l0
        in l1
        jmp x-- abit
        push
{direction}
        ld x 9
        wait rise l0                    ; the acknowledge. A START can come in its own clock
        jmp watch
.wrap_target
        ld x 8
dbit:   wait rise l0
        in l2
watch:  jmp pin l1 high
low:    jmp !pin l0 next
        jmp !pin l1 low
        jmp pin l0 idle                 ; STOP, unless the clock fell in the same moment
        jmp next
high:   jmp !pin l0 next
        jmp pin l1 high
        jmp pin l0 start
next:   jmp x-- dbit
        push
.wrap
"""
DIRECTION = """
        wait rise l0
        in l1
        push
"""

# Reading: a word is an acknowledge bit and eight data bits. If the line is high in the first place nobody wants the rest. If it is low
# where we let it go and the clock is high, the controller has given up and begins anew.
# Writing (from `take` on): acknowledge, count eight bits, acknowledge, until the byte-engine sees a START and starts this program again.
ANSWER = """
        clr coll
        set l1=1
        pull                            ; at most two words were too many
        pull
.wrap_target
        pull block
        wait low l0
        out l1 tsr
        wait rise l0
        ld x 7
ack:    jmp pin l1 off                  ; no acknowledge, or a STOP in the acknowledge's own clock
        jmp pin l0 ack
bit:    out l1 tsr
        wait rise l0
high:   in l1
        jmp coll gone
        jmp pin l0 high
fall:   jmp x-- bit
        set l1=1
.wrap
gone:   jmp pin l0 off
        clr coll                        ; the clock fell in the same moment: this is the controller's acknowledge
        jmp fall
off:    halt
take:   wait low l0
        set l1=0
        wait rise l0
        wait low l0
        set l1=1
        ld x 7
count:  wait rise l0
        wait low l0
        jmp x-- count
        jmp take
"""

EARLY = """
        waitev 1
        in   r1, RX
        add  r1, r6                     ; an address? then it is 0x80 + address now
        bcc  idle
        out  r5, START
        ld   r3, [r1]                   ; the device
        beq  idle
        out  r7, ENTRY
        ld   r4, [r3]                   ; and its register, before we know whether it is wanted
        andi r4, 0xFF
        waitev 1
        in   r2, RX
        beq  write
"""
LATE = """
        waitev 1
        in   r1, RX
        add  r1, r6                     ; 0x100 + twice the address + R/W
        bcc  idle
        out  r5, START
        out  r7, ENTRY
        mov  r2, r1
        shri r1, 1
        ld   r3, [r1]
        beq  nobody
        andi r2, 1
        beq  write
        ld   r4, [r3]
        andi r4, 0xFF
"""
PLAY = """
        out  r4, TX                     ; acknowledge and first byte
        out  r0, ENTRY
read:   addi r4, r3, 1                  ; the next register of this device
        xor  r4, r3
        mov  r2, r3
        shri r2, 9
        and  r4, r2
        xor  r3, r4
        ld   r4, [r3]
        li   r2, 0x100
        or   r4, r2
        out  r4, TX                     ; one byte ahead
        waitev 1
        in   r2, RX
        andi r2, 1
        bne  read
        st   r3, [r1]                   ; the last byte, or a START
        b    idle

write:  out  r5, START                  ; at ENTRY: it acknowledges from now on
        out  r0, ENTRY
        waitev 1
        in   r2, RX
        beq  begin
        shri r2, 1
        ldi  r4, 0xFF
        xor  r2, r4
        xor  r2, r3                     ; the first byte is the register's number
        mov  r4, r3
        shri r4, 9
        and  r2, r4
        xor  r3, r2
more:   st   r3, [r1]
        waitev 1
        in   r2, RX
        beq  begin
        shri r2, 1
        ldi  r4, 0xFF
        xor  r2, r4
        ld   r4, [r3]
        xor  r2, r4
        mov  r5, r4
        shri r5, 8
        and  r2, r5
        xor  r4, r2
        st   r4, [r3]
        ldi  r5, 3
        addi r4, r3, 1
        xor  r4, r3
        mov  r2, r3
        shri r2, 9
        and  r4, r2
        xor  r3, r4
        b    more
begin:  out  r5, START                  ; no more acknowledges
nobody: out  r0, ENTRY
        b    idle
"""


def firmware(early=True):
    head = f"""
RX    = {R.eng(EARS, R.E_RXFIFO) & 0xFF}
TX    = {R.eng(VOICE, R.E_TXFIFO) & 0xFF}
START = {R.eng(VOICE, R.E_CTRL) & 0xFF}
ENTRY = {R.eng(VOICE, R.E_START) & 0xFF}
idle:   ldi  r5, 3                      ; every time: whatever happens to these registers, the next message is right again
        ldi  r7, {assemble(ANSWER).labels["take"]}
        li   r6, {0xFD00 if early else 0xFA00}
"""
    text = head + (EARLY if early else LATE) + PLAY
    return basm(text, origin=CODE)


def program(early=True):
    """(words from address 0 on, places of the names)"""
    code, labels = firmware(early)
    return basm(f"li r7, {CODE}\njr r7")[0] + code, labels


def image(devices, early=True):
    """The SRAM. `devices`: address -> list of (value, bits that can be written); the length is a power of two up to 32."""
    ram, _ = program(early)
    assert len(ram) <= DEVICES, len(ram)
    ram += [0] * (512 - len(ram))
    at = REGISTERS
    for address, registers in sorted(devices.items(), key=lambda d: -len(d[1])):       # the biggest first: then each begins at a multiple of its size
        n = len(registers)
        assert n in (1, 2, 4, 8, 16, 32) and at + n <= 512 and 8 <= address < 0x78
        ram[DEVICES + address] = n - 1 << 9 | at
        ram[at:at + n] = [free << 8 | v for v, free in registers]
        at += n
    return ram


def start(b):
    b.write(R.glob(R.G_CTRL), 0x900 | 1 << EARS)       # bit 11: with fetch ahead


def crowd(devices, early=True, running=True, listen=None):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.write(R.SRAM_BASE, image(devices, early))
    listen = listen or LISTEN.format(last=6, direction=DIRECTION) if early else LISTEN.format(last=7, direction="")
    for e, text in ((EARS, listen), (VOICE, ANSWER)):
        b.setup_engine(e, assemble(text), div=1, shift=SHIFT, lanecfg=LANES, lanein0=SEEN[0], lanein1=SEEN[1])
    b.write(R.glob(R.G_PINSEL) + R.uio(SDA), R.pinsel(VOICE, SDA))
    if running:
        start(b)
        b.clock(100)
    return b
