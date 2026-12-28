"""Feels what hangs on an I2C bus that others use. The chip drives neither wire.

Every device leaves two marks that no message shows:
  pull     from the clock's fall until the device has pulled the data line for its acknowledge: how fast that chip is
  letgo    from the clock's next fall until the data line is high again: the same, and how long the wire takes to rise, which grows with
           everything that hangs on it

One engine reads along, one counts, and the byte-engine adds up 32 counts at a time for every address and compares the sum with what it
knows of this address. A count is two clocks, so the sum of 32 is the mean in units of 1.04 ns. The clock of the bus is not ours, so the
counts fall now on one side and now on the other, and the mean is finer than a count.

An address that acknowledges gets a record by itself, up to 62 of them. While a device is read the controller acknowledges, so it has a
record too, under address 0. A record is four words: the two sums that are growing (count of
readings in the low five bits), and the two known values. The first full sum becomes the known value; it then follows by one unit at a
time. News for the host: 0x80 + address, 0x100 more for `letgo`, 0x400 more if it is a new device. The mailbox holds four;
what comes while it is full is lost, but the table still has every device."""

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
EARS, WATCH = 0, 1                      # engines
MAP, RECORDS = 0x80, 0x103
UNIT = 2 * 1000 / 60 / 32               # ns
NEW, LETGO = 0x400, 0x100

# START: a word that is 0. Then three ones, address, R/W and acknowledge; then every byte with its acknowledge, turned round, and a one.
LISTEN = """
idle:   wait fall l1
        jmp !pin l0 idle
start:  clr rx
        push
        in l0
        in l0
        in l0
        ld x 8
        ld y 0
abit:   wait rise l0
        in l1
        jmp x-- abit
send:   push
        jmp watch                       ; some controllers send a STOP or a START in the acknowledge's own clock
.wrap_target
        ld x 7
        ld y 1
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
        jmp y-- ack
.wrap
ack:    wait rise l0
        in l2
        in l0                           ; a one, so that no byte looks like a START
        jmp send
"""

# Started again at every START. X and Y are left at what is not used of `most`, 0 if the line did not move.
COUNT = """
        wait fall l0
.wrap_target
        wait fall l0
        wait fall l0
        wait fall l0
        wait fall l0
        wait fall l0
        wait fall l0
        wait fall l0
        ld x {most}
        wait fall l0
pull:   jmp !pin l1 pulled
        jmp x-- pull
pulled: wait fall l0
        ld y {most}
rise:   jmp pin l1 risen
        jmp y-- rise
risen:  nop
.wrap
"""

# r1 word, r2 record (0: nobody we know), r3 not 0 while the device is being read, r4 r5 work, r6 next free record, r7 0x80 + address
FIRMWARE = """
        li   r6, {free}
idle:   waitev 1
        in   r1, RX
        bne  word
        out  r6, AGAIN                  ; its last bits are 11: start again
        ldi  r2, 0
        b    idle
word:   in   r5, Y                      ; how the acknowledge before this byte was let go; gone when the clock falls
        mov  r4, r1
        shri r4, 10
        beq  data
        mov  r7, r1                     ; an address
        shri r7, 2
        andi r7, 0x7F
        ldi  r4, 0x80
        or   r7, r4
        mov  r3, r1
        andi r3, 2
        ldi  r2, 0
        andi r1, 1
        bne  idle                       ; nobody has answered
        ld   r2, [r7]
        bne  known
        addi r4, r6, 1
        shri r4, 9
        bne  idle                       ; no room for one more
        mov  r2, r6
        st   r2, [r7]
        addi r6, r6, 4
        li   r4, {new}
        or   r4, r7
        out  r4, MAIL
known:  in   r5, X
        jal  r1, take
        b    idle

data:   mov  r4, r2
        beq  idle
        addi r2, r2, 1
        jal  r1, take
        addi r2, r2, -1
        mov  r4, r3
        beq  known
        ldi  r7, {map}                    ; from here on the controller acknowledges: its record is the first
        li   r2, {records}
        b    known

take:   shri r5, 8
        beq  back                       ; the line did not move
        ldi  r4, {most}
        sub  r4, r5
        beq  back                       ; or was there already
        shli r4, 5
        addi r4, r4, 1
        ld   r5, [r2]
        add  r4, r5
        st   r4, [r2]
        mov  r5, r4
        andi r5, 31
        bne  back
        st   r0, [r2]
        shri r4, 5
        ld   r5, [r2+2]
        beq  first
        sub  r4, r5                     ; new - known
        beq  back
        bmi  less
        addi r5, r5, 1
        st   r5, [r2+2]
        b    far
less:   addi r5, r5, -1
        st   r5, [r2+2]
        ldi  r5, 0
        sub  r5, r4
        mov  r4, r5
far:    cmpi r4, {limit}
        bcs  back
        addi r4, r2, 1                  ; a record begins at an odd address
        andi r4, 1
        shli r4, 8
        or   r4, r7
        out  r4, MAIL
        b    back
first:  st   r4, [r2+2]
back:   jr   r1
"""


def firmware(most, limit):
    head = f"""
RX    = {R.eng(EARS, R.E_RXFIFO) & 0xFF}
AGAIN = {R.eng(WATCH, R.E_CTRL) & 0xFF}
X     = {R.eng(WATCH, 0x0F) & 0xFF}
Y     = {R.eng(WATCH, 0x18) & 0xFF}
MAIL  = {R.MBOX & 0xFF}
"""
    code = basm(head + FIRMWARE.format(map=MAP, records=RECORDS, free=RECORDS + 4, new=NEW, most=most, limit=limit), origin=0)[0]
    assert len(code) <= MAP, len(code)
    return code


def touch(most=36, limit=40, slow=1):
    """`most`: counts until the counting engine gives up; 36 are 1.2 us, right for 400 kHz. At most 63, as 32 of them must fit in 11 bits.
    `limit`: in units of 1.04 ns. More than 33, because a bus whose clock runs almost in step with ours doesn't average the counts.
    `slow`: with 2 a count is four clocks and a unit 2.08 ns, for 100 kHz."""
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    code = firmware(most, limit)
    b.write(R.SRAM_BASE, code + [0] * (MAP - len(code)) + [RECORDS] + [0] * (511 - MAP))
    lines = R.lane_in(R.uio(SCL), R.uio(SDA))
    shift = R.shift_cfg(tx_bits=16, rx_bits=15, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False)
    for e, text in ((EARS, LISTEN), (WATCH, COUNT.format(most=most))):
        b.setup_engine(e, assemble(text), div=slow if e == WATCH else 1, shift=shift, lanecfg=R.lane_cfg({TURNED: {"inv_in"}}), lanein0=lines, lanein1=R.lane_in(R.uio(SDA)))
    b.write(R.glob(R.G_CTRL), 0x100 | 1 << EARS)
    b.clock(100)
    return b


def news(b):
    """What the chip has to say: [(address, "new" | "pull" | "letgo")]"""
    out = []
    while b.read(R.glob(R.MBOX_STAT)) & 0x80:
        w = b.read(R.glob(R.MBOX))
        out.append((w & 0x7F, "new" if w & NEW else "letgo" if w & LETGO else "pull"))
    return out


def known(b, slow=1):
    """address -> (pull, letgo) in ns, 0 for not known yet; address 0 is the controller"""
    ram = b.read(R.SRAM_BASE + MAP, 512 - MAP)
    return {a: tuple(ram[ram[a] - MAP + 2 + k] * UNIT * slow for k in (0, 1)) for a in range(128) if ram[a]}
