"""Hold a phone to the chip and it opens a page with what an unknown device has just said.

The chip plays an NFC tag (ISO 14443 type A, 106 kbit/s, NFC Forum type 2) by program alone: a coil, a capacitor, a diode and some resistors at two pins.
Phones read such tags by themselves, without an app. In the tag lies a web address, and behind its # the last message of the device.

  engine 0      looks at the reader's field (is it there or not) four times a bit; every edge restarts its clock
  engine 1      listens to the device, in whatever protocol it was taught (see teach/)
  engine 2      notices when the device is silent, so that a message that was broken off is forgotten
  engine 3      answers: 16 cells a bit, the first cell on the very moment that the standard asks for, counted from the end of the reader's last pause
  byte-engine   turns pauses into bits and bytes, does what a tag has to do, checks and makes the checksums

An ATtiny84 has done the tag part before in software (SimpleNFC, N. Kruse, 2013; Apache licence); the way it is wired is the same, no code is taken."""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../kin")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import Board, R  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from braavos.bitasm import assemble as bitasm  # noqa: E402
from braavos.byteasm import assemble as byteasm  # noqa: E402
from kin import taught  # noqa: E402
from silence import watch  # noqa: E402

FC = 13.56e6                                    # the reader's carrier. A bit is 128 of its periods
FIELD, LOAD = 4, 7                              # pins: uio4 is high while there is a field, uio7 loads the coil

LOOK = ".wrap_target\nin l0\n.wrap\n"
ANSWER = """
idle:   wait rise l0 resync [2]                 ; (half mode: the first tick is half as long, which puts the answer in the middle of what is allowed)
        ld   x 143
until:  jmp  !pin l0 idle                       ; another pause: it goes on talking
        jmp  x-- until
        jmp  txavail go
        nop                                     ; nothing to say yet. The next moment is a bit later
        ld   x 13
        jmp  until
go:     jmp  !doorbell send
        nop  [7]                                ; the last bit was a 1, its pause came half a bit later into the bit
        nop  [7]
send:   out  l1 tsr
last:   jmp  txavail send                       ; (it is started here, see `away`)
        set  l1=0
        jmp  idle
"""

VARS = "STATE BACK IN MID N LOWS CALM WAITING LEFT LINK SAVE HOLD".split()
FIRMWARE = """
        jal  r7, main
        .data
main:   ldi  r1, {count}
        st   r1, [r0+LEFT]
        li   r1, 0x8408                         ; CRC_A
        out  r1, POLY
        li   r1, 0x42F
        out  r1, CRC
fresh:  ldi  r6, 0                              ; r6: for how many looks has the field been there without a pause
        st   r0, [r0+IN]
word:   jal  r7, poll
        ld   r1, [r0+WAITING]
        cmpi r1, 0
        bne  renew
heard:  in   r1, STATUS0
        andi r1, 0x20
        beq  word
        in   r5, RX0
        ldi  r4, 8
        ld   r1, [r0+CALM]
        addi r1, r1, 1
        st   r1, [r0+CALM]
look:   mov  r1, r5
        andi r1, 1
        beq  pause
        addi r6, r6, 1
        cmpi r6, 9
        beq  over
next:   shri r5, 1
        addi r4, r4, -1
        bne  look
        b    word

; a new message of the device goes into the tag, but not while somebody reads there: no command for 10 ms, and none on its way
renew:  ld   r1, [r0+LEFT]
        cmpi r1, {count}
        bne  heard
        ld   r1, [r0+IN]
        cmpi r1, 0
        bne  heard
        ld   r1, [r0+CALM]
        shri r1, 9
        beq  heard
        st   r0, [r0+WAITING]
        ldi  r2, NEW
        ldi  r3, TEXT
        ldi  r4, {count}
figure: ld   r5, [r2]
        ldi  r6, 12
digit:  mov  r1, r5
        shr  r1, r6
        andi r1, 15
        addi r1, r1, HEX
        ld   r1, [r1]
        st   r1, [r3]
        addi r3, r3, 1
        addi r6, r6, -4
        bpl  digit
        addi r2, r2, 1
        addi r4, r4, -1
        bne  figure
        ldi  r6, 10
        b    heard

pause:  mov  r1, r6
        ldi  r6, 0
        cmpi r1, 0
        beq  still
        st   r0, [r0+LOWS]
        cmpi r1, 9
        bcs  within
        ldi  r1, 1                              ; the first pause after a silence: a message begins
        st   r1, [r0+IN]
        st   r0, [r0+MID]
        st   r0, [r0+N]
        ldi  r2, 0                              ; r2: bits of the byte so far, r3: the byte with its parity
        ldi  r3, 0
        li   r1, 0x6363
        out  r1, VALUE
        b    next
still:  ld   r1, [r0+LOWS]
        addi r1, r1, 1
        st   r1, [r0+LOWS]
        cmpi r1, 40
        bne  next
        st   r0, [r0+STATE]                     ; no field at all: the tag has no power, and forgets
        st   r0, [r0+BACK]
        st   r0, [r0+IN]
        b    next
within: st   r1, [r0+SAVE]
        ld   r1, [r0+IN]
        cmpi r1, 0
        beq  next
        ld   r1, [r0+SAVE]
        cmpi r1, 4                              ; 3 looks: the pauses are one bit apart, 5: one and a half, 7: two
        bcs  one
        cmpi r1, 6
        bcs  half
        ld   r1, [r0+MID]
        cmpi r1, 0
        bne  two
        st   r0, [r0+IN]                        ; does not happen in a good message
        b    next
two:    ldi  r1, 0
        jal  r7, bit
        ldi  r1, 1
        b    add
one:    ld   r1, [r0+MID]
        b    add
half:   ld   r1, [r0+MID]
        cmpi r1, 0
        bne  zeros
        ldi  r1, 1
        st   r1, [r0+MID]
        b    add
zeros:  st   r0, [r0+MID]
        ldi  r1, 0
        jal  r7, bit
        ldi  r1, 0
add:    jal  r7, bit
        b    next

bit:    shl  r1, r2
        or   r3, r1
        addi r2, r2, 1
        cmpi r2, 9
        bne  back
        out  r3, FEED
        ld   r2, [r0+N]
        cmpi r2, 9                              ; longer than anything it knows
        beq  full
        ldi  r1, FRAME
        add  r1, r2
        st   r3, [r1]
        addi r2, r2, 1
        st   r2, [r0+N]
full:   ldi  r2, 0
        ldi  r3, 0
back:   jr   r7

; ------------------------------------------------------------------------------------------ the reader has finished
quit:   b    next
over:   ld   r1, [r0+IN]
        cmpi r1, 0
        beq  quit
        st   r0, [r0+IN]
        st   r0, [r0+CALM]
        li   r1, 0x200
        ld   r6, [r0+MID]
        cmpi r6, 0
        beq  tell
        ldi  r1, 0                              ; it ended without a pause for the last 0
        jal  r7, bit
        li   r1, 0x100
tell:   out  r1, FLAGS3
        ld   r4, [r0+STATE]
        ld   r6, [r0+N]
        cmpi r2, 8
        beq  short
        cmpi r2, 1
        bne  wrong
        ld   r2, [r0+FRAME]
        ld   r3, [r0+FRAME+1]
        in   r1, VALUE                          ; the checksum over everything is 0
        st   r1, [r0+SAVE]
        cmpi r6, 4
        beq  four
        ldi  r5, LEVEL1
        cmpi r4, 1
        beq  level
        ldi  r5, LEVEL2
        cmpi r4, 2
        bne  wrong
level:  ld   r1, [r5]
        sub  r1, r2
        bne  wrong
        addi r5, r5, 1
        cmpi r6, 2
        beq  tellid
        cmpi r6, 9
        bne  wrong
        cmpi r3, 0x70
        bne  wrong
        ld   r1, [r0+SAVE]
        cmpi r1, 0
        bne  wrong
        ldi  r6, FRAME+2
same:   ld   r1, [r5]
        ld   r2, [r6]
        sub  r1, r2
        bne  wrong
        addi r5, r5, 1
        addi r6, r6, 1
        cmpi r6, FRAME+7
        bne  same
        addi r4, r4, 1                          ; chosen
        st   r4, [r0+STATE]
        ldi  r4, 3
        b    say
tellid: cmpi r3, 0x20
        bne  wrong
        ldi  r4, 5
        b    say
short:  cmpi r6, 0
        bne  wrong
        cmpi r4, 0                              ; a tag that is already being spoken to does not answer this, it lies down
        beq  awake
        cmpi r4, 4
        bne  wrong
        cmpi r3, 0x52                           ; and one that was put to sleep hears only the second kind
        beq  hello
        b    wrong
awake:  cmpi r3, 0x52
        beq  hello
        cmpi r3, 0x26
        bne  wrong
hello:  ldi  r1, 1
        st   r1, [r0+STATE]
        ldi  r5, ATQA
        ldi  r4, 2
        b    say
wrong:  ld   r1, [r0+BACK]
        st   r1, [r0+STATE]
silent: ldi  r4, 1                              ; (the rest of this word is not worth much)
        ldi  r6, 10
        jal  r1, next
four:   cmpi r1, 0
        bne  wrong
        cmpi r4, 3
        bne  wrong
        li   r1, 0x150
        sub  r1, r2
        beq  halt_
        li   r1, 0x130
        sub  r1, r2
        bne  wrong
        andi r3, 0xFF
        cmpi r3, PAGES
        bcc  wrong
        li   r1, 0x6363                         ; READ: 16 bytes from page r3 on
        out  r1, VALUE
        shli r3, 2
        ldi  r5, MEMORY
        add  r5, r3
        mov  r3, r5
        ldi  r4, 16
sum:    ld   r1, [r3]
        out  r1, FEED
        addi r3, r3, 1
        addi r4, r4, -1
        bne  sum
        nop
        in   r2, VALUE
        jal  r7, parity
        st   r1, [r0+FRAME]
        shri r2, 8
        jal  r7, parity
        st   r1, [r0+FRAME+1]
        ldi  r4, 16
        jal  r7, begin
        ldi  r5, FRAME
        ldi  r4, 2
        jal  r7, more
        b    end
halt_:  ldi  r1, 4
        st   r1, [r0+BACK]
        b    wrong

say:    jal  r7, begin
end:    ldi  r3, 0
        jal  r6, put
gone:   jal  r7, poll
        in   r1, STATUS3                        ; until the last cell is out the engine hears itself
        shri r1, 8
        andi r1, 7
        beq  out_
        in   r1, RX0
        bne  gone
        ldi  r1, 2                              ; as at `away`
        out  r1, CTRL3
        b    gone
out_:   in   r1, RX0
        jal  r1, fresh

; r4 characters from r5 on, with the 1 that begins every answer
begin:  st   r7, [r0+LINK]
        li   r3, 0xAA00
        jal  r6, put
        b    chars
more:   st   r7, [r0+LINK]
chars:  ld   r3, [r5]
        ldi  r2, 9
cells:  st   r3, [r0+SAVE]                      ; a 1 loads the field in the first half of a bit, a 0 in the second
        andi r3, 1
        li   r3, 0xAA00
        bne  is1
        ldi  r3, 0xAA
is1:    jal  r6, put
        ld   r3, [r0+SAVE]
        shri r3, 1
        addi r2, r2, -1
        bne  cells
        addi r5, r5, 1
        addi r4, r4, -1
        bne  chars
        ld   r7, [r0+LINK]
        jr   r7
put:    jal  r7, poll                           ; (it may wait for 90 us, and a device that speaks again meanwhile must be heard, see soon/)
        in   r1, STATUS3
        andi r1, 0x40
        beq  room
        in   r1, RX0
        bne  put
away:   ldi  r1, 2                              ; eight looks without a field: the reader is gone, and the engine would wait for the end of its
        out  r1, CTRL3                          ; pause until the next one comes. Started anew it throws the answer away
        b    put
room:   out  r3, TX3
        jr   r6

; r1: the byte in r2 with its parity (an odd number of ones)
parity: mov  r1, r2
        andi r1, 0xFF
        mov  r3, r1
        shri r3, 4
        xor  r3, r1
        mov  r6, r3
        shri r6, 2
        xor  r3, r6
        mov  r6, r3
        shri r6, 1
        xor  r3, r6
        andi r3, 1
        bne  odd
        ldi  r3, 1
        shli r3, 8
        or   r1, r3
odd:    jr   r7
; has the device said anything?
poll:   in   r1, STATUS1
        andi r1, 0x20
        beq  hush
        st   r5, [r0+HOLD]
        ldi  r5, NEW+{count}
        ld   r1, [r0+LEFT]
        sub  r5, r1
        addi r1, r1, -1
        st   r1, [r0+LEFT]
        in   r1, RX1
        st   r1, [r5]
        ld   r5, [r0+HOLD]
        ld   r1, [r0+LEFT]
        bne  poll                               ; (all that waits is taken at once)
        ldi  r1, {count}
        st   r1, [r0+LEFT]
        st   r1, [r0+WAITING]
{again}none:   jr   r7
hush:   in   r1, BITS1                          ; a message that is not finished?
        andi r1, 31
        bne  part
        ld   r1, [r0+LEFT]
        cmpi r1, {count}
        beq  none
part:   in   r1, LANES2                         ; and silence (teach/silence.py; asked second, or the first bit of a new one would be taken for old)
        beq  none
        ldi  r1, {count}
        st   r1, [r0+LEFT]
        ldi  r1, 2
        out  r1, CTRL1
        jr   r7
"""
AGAIN = """        ldi  r1, 2                              ; the listener begins anew
        out  r1, CTRL1
        in   r1, RX1                            ; (and forgets what it took for a message in the silence)
        in   r1, RX1
        in   r1, RX1
        in   r1, RX1
"""


def odd(b):
    """A byte with its parity bit, as it goes over the air"""
    return b | (bin(b).count("1") + 1) % 2 << 8


def crc_a(data):
    c = 0x6363
    for b in data:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ (0x8408 if c & 1 else 0)
    return [c & 255, c >> 8]


def ndef(url):
    """A web address (https://...) as an NFC Forum type 2 tag holds it"""
    head = "https://"
    assert url.startswith(head)
    body = bytes([0x04]) + url[len(head):].encode()
    record = bytes([0xD1, 1, len(body)]) + b"U" + body
    return bytes([3, len(record)]) + record + b"\xFE"


def memory(uid, data, pages):
    b1, b2 = 0x88 ^ uid[0] ^ uid[1] ^ uid[2], uid[3] ^ uid[4] ^ uid[5] ^ uid[6]
    m = [*uid[:3], b1, *uid[3:], b2, 0x48, 0xFF, 0xFF, 0xE1, 0x10, (pages - 4) // 2, 0x0F, *data]
    assert len(m) <= 4 * pages
    return m + [0] * (4 * pages + 12 - len(m))


def image(site, uid, count=1, listen=False, change=()):
    """(SRAM, names). The address is `site`#, then `count` words of 16 bits as four digits each"""
    data = ndef(site + "#" + "0" * 4 * count)
    pages = (len(data) + 16 + 7) // 8 * 2
    m = memory(uid, data, pages)
    level = lambda sel, four, sak: [odd(x) for x in [sel, *four, four[0] ^ four[1] ^ four[2] ^ four[3], sak, *crc_a([sak])]]
    names, at, ws_all = {}, 1, []
    for name, ws in [(v, [0]) for v in VARS] + [("HEX", [odd(c) for c in b"0123456789ABCDEF"]), ("FRAME", [0] * 10), ("NEW", [0] * count),
                                                ("ATQA", [odd(0x44), odd(0)]), ("LEVEL1", level(0x93, [0x88, *uid[:3]], 4)),
                                                ("LEVEL2", level(0x95, uid[3:], 0)), ("MEMORY", [odd(x) for x in m])]:
        names[name], at, ws_all = at, at + len(ws), ws_all + ws
    names["TEXT"] = names["MEMORY"] + 16 + len(data) - 1 - 4 * count
    assert names["MEMORY"] < 256 and names["TEXT"] < 256 and names["HEX"] < 32
    ports = dict(STATUS0=R.E_STATUS, RX0=R.E_RXFIFO, CTRL1=R.eng(1, 0) & 0xFF, STATUS1=R.eng(1, R.E_STATUS) & 0xFF, RX1=R.eng(1, R.E_RXFIFO) & 0xFF,
                 BITS1=R.eng(1, 0x18) & 0xFF, LANES2=R.eng(2, 0x19) & 0xFF, CTRL3=R.eng(3, 0) & 0xFF, FLAGS3=R.eng(3, R.E_FLAGS) & 0xFF, STATUS3=R.eng(3, R.E_STATUS) & 0xFF, TX3=R.eng(3, R.E_TXFIFO) & 0xFF,
                 CRC=R.CRC0, POLY=R.CRC0 + 1, VALUE=R.CRC0 + 5, FEED=R.CRC0 + 7, PAGES=pages)
    text = FIRMWARE.format(count=count, again=AGAIN if listen else "").replace("        .data\n", "".join(f"        .word {w}\n" for w in ws_all))
    for old, new in change:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    text = re.sub(r"\b(FRAME|NEW)\+(\d+)", lambda x: str(names[x[1]] + int(x[2])), text)                # sums, which the assembler does not do
    code, labels = byteasm(text, origin=0, consts={**names, **ports})
    assert len(code) <= 512, len(code)
    return code, {**labels, **names}


SITE, UID = "https://example.com/", (4, 1, 2, 3, 4, 5, 6)


class Tag(Board):
    """The chip as a tag. `lesson`: how the device on uio0 to uio2 speaks (teach/lesson.py), or None"""

    def __init__(self, lesson=None, site=SITE, uid=UID, change=(), answer=ANSWER, chip=CHIP):
        super().__init__(chip, TOP, uio_in=0, ena=1)
        self.lesson = lesson
        self.code, self.names = image(site, list(uid), lesson.p.count if lesson else 1, bool(lesson and lesson.listen), change)
        self.write(R.glob(R.G_CTRL), 0x210)
        self.write(0, self.code)
        field = dict(lanein0=R.lane_in(R.uio(FIELD), 31), lanein1=R.lane_in(31, 31))
        self.setup_engine(0, bitasm(LOOK), div=141, frac=151, shift=R.shift_cfg(rx_bits=8, rx_lsb=True), code=R.code_cfg(dpll=True),
                          sscfg=R.SS_DPLL_HALF, **field)
        self.setup_engine(3, bitasm(answer), div=17, frac=179, shift=R.shift_cfg(tx_bits=0, tx_lsb=False), lanecfg=R.lane_cfg({1: {"oe"}}),
                          sscfg=R.SS_DPLL_HALF, **field)
        self.write(R.eng(3, R.E_PC), [0])
        self.write(R.eng(3, R.E_START), [bitasm(answer).labels["last"]])
        self.write(R.glob(R.G_PINSEL + LOAD), [R.pinsel(3, 1)])
        if lesson:
            self.wire(lesson.p.rest)
            ear, level = taught(1, lesson.words, [R.uio(0), R.uio(1), R.uio(2), 31, 31, 31, 31, 31])
            for a, ws in [*ear, (R.eng(1, R.E_PC), [level])]:
                self.write(a, ws)
            self.write(R.eng(1, 0), [1])
            watch(self, 2, lesson.p, [R.uio(i) for i in range(3)])
            self.write(R.eng(2, 0), [1])
        self.write(R.glob(R.G_CTRL), 0x109)
        self.clock(200)

    def wire(self, v):
        self.sim.uio_in = self.sim.uio_in & ~7 | v[0] | v[1] << 1 | v[2] << 2

    def device(self, messages, r, pause=20e-6):
        """What the device puts on its wires for these messages: [(ns from now, levels)]"""
        p, out, t = self.lesson.p, [], 2000
        for bits in messages:
            wave = [(t + max(0, x), v) for x, v in p.wave(bits, r)]
            t = wave[-1][0] + 3 * p.period + pause * 1e9
            out += wave
        return out, t
