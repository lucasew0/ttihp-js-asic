"""The chip as a USB keyboard that types what an unknown device says.

Any computer, no driver, no program: open an editor, plug the chip in, and every message of a device with a protocol that nobody has heard of appears as a
line of text. Engine 3 is the listener that the device's lesson makes (idea 58, loaded by a host), engines 0 to 2 are our USB receiver, the end-of-packet
detector and the sender, and the byte-engine is the device, the keyboard and the queue between them.

The USB program is new. The one of `test/test_usb_ls.py` keeps every packet ready to send, stuffed and with its checksum, and needs 439 words for a keyboard.
Here the descriptors are plain bytes: the sender stuffs by itself, and the checksum unit that checks what comes in makes the checksum of what goes out."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("../partner", "../kin", "../teach", "..")]

import usb as partner  # noqa: E402
from kin import taught  # noqa: E402
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble as bits  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from protocols import usb_ls as usb  # noqa: E402

fw = partner.fw
EAR = 3
DEVICE = [R.ui(2), R.ui(3), R.ui(4)]                            # the unknown device's wires

# 1209:0001 is for tests (pid.codes). One key at a time, one byte: which
DEVICE_DESC = bytes.fromhex("120110010000000809120100000100000001")
REPORT_DESC = bytes.fromhex("05010906a101050719002965150025657508950181 00c0")
CONFIG_DESC = bytes.fromhex("090222000101008032" + "090400000103010100" + "0921110100012217 00" + "0705810301000a")
ENTER = 0x28
KEYS = {ENTER: "\n", 0x27: "0", **{0x1D + n: str(n) for n in range(1, 10)}, **{4 + n: "abcdef"[n] for n in range(6)}}

NAMES = "ONES OK16 NAK ADDR NEWADDR PTR LEFT PID SIZE CONFIG TOKEN PIDR REPORT LAST LIMIT WRITE NEW TYPED STEP OLD".split()
VAR = {n: i + 1 for i, n in enumerate(NAMES)}
BUF = len(NAMES) + 1                                            # what the computer sends: eight bytes and the checksum
RING = BUF + 10
assert BUF + 7 <= 31                                          # as far as [r0+n] reaches

PROGRAM = """
; what the last token to us was: TOKEN = its PID, 1 for an IN at endpoint 1, 0 for none
packet: jal  r6, drain              ; there is time for two looks at the unknown device after a packet,
look:   jal  r6, drain              ; for one each time that nothing comes,
idle:   in   r2, RX_BITS            ; and for one between the two first bytes of a packet, if we saw the first one begin
        in   r3, EOP_STAT
        andi r3, 0x20
        beq  none
        in   r1, EOP_FIFO           ; an end without a byte before it: a bus reset, or the keep-alive that comes every millisecond. The receiver
                                    ; did not even start, and must not be started again:
        andi r2, 0x1F
        bne  idle                   ; perhaps the next packet has begun, and there is no time for anything else
        in   r1, EOP_FLAG
        andi r1, 8
        beq  alive
        out  r1, EOP_FLAG
        st   r0, [r0+ADDR]
        st   r0, [r0+NEWADDR]
        st   r0, [r0+CONFIG]
        st   r0, [r0+TOKEN]
        ldi  r1, 0xC3
        st   r1, [r0+PIDR]
        ld   r1, [r0+NAK]
        st   r1, [r0+LEFT]
        b    q9
alive:  in   r2, EAR_BITS           ; does the device's message stand still in the middle?
        ld   r1, [r0+WRITE]
        ld   r3, [r0+NEW]
        sub  r1, r3
        bne  part
        andi r2, 0x1F
        beq  q9
part:   addi r2, r2, 1
        ld   r1, [r0+OLD]
        st   r2, [r0+OLD]
        sub  r1, r2
        bne  q9
        jal  r6, forget
q9:     jal  r1, next               ; only here: nothing else is urgent now. It goes on at `idle`, without a look: the question for keys may come
                                    ; two bit times after the keep-alive

none:   in   r3, RX_STAT            ; (after RX_BITS: a byte that is complete just now is seen here)
        andi r3, 0x20
        bne  sync
        andi r2, 0x1F
        beq  look
soon:   waitev 0x01                 ; SYNC, just now
        jal  r6, drain
sync:   in   r1, RX_FIFO
pid:    ld   r6, [r0+ONES]
        ldi  r5, 0x1F
        waitev 0x01                 ; PID
        out  r6, CRC16              ; both checksums start after the PID, before the next bit
        out  r5, CRC5
        in   r1, RX_FIFO
        mov  r2, r1                 ; its halves are opposite
        shri r2, 4
        xor  r2, r1
        andi r2, 15
        cmpi r2, 15
        bne  skip
        mov  r2, r1
        andi r2, 3
        cmpi r2, 1
        beq  token
        cmpi r2, 3
        beq  data1
        cmpi r1, 0xD2
        bne  skip
        jal  r1, acked
data1:  jal  r1, data
skip:   call get                    ; ignore the rest, up to EOP
        cmpi r2, 0
        beq  packet
        cmpi r1, 0xFF               ; nothing but ones: the computer wakes us up, and does that for 20 ms
        bne  skip
        jal  r6, drain
        b    skip

; ---- a token: checksum, address, endpoint
token:  st   r1, [r0+TOKEN]
        call getb
        cmpi r2, 0
        beq  other
        mov  r5, r1
        jal  r6, drain
        waitev 0x03                 ; second byte: take the checksum before a bit of the EOP spoils it
        in   r4, CRC5
        in   r2, RX_STAT
        andi r2, 0x20
        beq  other
        in   r1, RX_FIFO
        andi r1, 7
        shli r1, 8
        or   r5, r1
        call get                    ; must be EOP
        cmpi r2, 0
        bne  long
        cmpi r4, CRC5_OK
        bne  other
        ld   r1, [r0+TOKEN]
        ld   r2, [r0+ADDR]
        xor  r2, r5
        beq  zero
        cmpi r2, 0x80               ; endpoint 1: a key
        bne  other
        cmpi r1, 0x69
        bne  other
        ldi  r1, 1
        st   r1, [r0+TOKEN]
        ldi  r4, REPORT+REPORT
        ld   r1, [r0+PIDR]
        ld   r5, [r0+REPORT]
        bmi  short
        ldi  r5, 1
        b    send
long:   st   r0, [r0+TOKEN]
        b    skip
other:  st   r0, [r0+TOKEN]         ; damaged or for another device
        b    packet
zero:   cmpi r1, 0x69
        bne  packet                 ; OUT and SETUP: data follows
        ld   r4, [r0+PTR]
        ld   r1, [r0+PID]
        ld   r5, [r0+LEFT]          ; bytes, or negative and a handshake
        bmi  short
        cmpi r5, 8
        bcs  z1
        ldi  r5, 8
z1:     st   r5, [r0+SIZE]
        b    send
short:  mov  r1, r5

; ---- send r1 = PID and r5 bytes from the byte address r4 on
send:   out  r0, RX_CTRL            ; the receiver rests: it would only hear us, and the checksum unit is free for what we send
        ldi  r2, 0x80
        out  r2, TX_FIFO
        out  r1, TX_FIFO
        andi r1, 1
        beq  s4                     ; a handshake
        ld   r2, [r0+ONES]
        out  r2, CRC16
s1:     addi r5, r5, -1
        bmi  s3
        mov  r2, r4
        shri r2, 1
        ld   r1, [r2]
        mov  r2, r4
        andi r2, 1
        beq  s2
        shri r1, 8
s2:     addi r4, r4, 1
        out  r1, FEED
        call put
        b    s1
s3:     in   r1, CRC16
        ld   r2, [r0+ONES]
        xor  r1, r2
        call put
        shri r1, 8
        call put
s4:     in   r2, TX_FIFO            ; until the last byte is on its way
        beq  skip
        jal  r6, drain
        b    s4

put:    jal  r6, drain
        in   r2, TX_FIFO            ; how many bytes wait?
        cmpi r2, 2
        bcc  put
        out  r1, TX_FIFO
        ret

; ---- next byte in r1, CRC16 up to it in r6 and r2 != 0; or r2 = 0 at the end of the packet
; `get` where the packet may be over: the receiver must be ready again within two bit times, and an answer must not be late. A word of the unknown
; device takes up to three microseconds
getb:   jal  r6, drain
get:    waitev 0x03
        in   r6, CRC16
        in   r2, RX_STAT
        andi r2, 0x20
        beq  g1
        in   r1, RX_FIFO
        ret
g1:     in   r1, EOP_FIFO
        ldi  r1, 3
        out  r1, RX_CTRL            ; receiver ready for the next packet
        ret

; ---- the computer has our data: move on
acked:  call get
        ld   r1, [r0+TOKEN]
        st   r0, [r0+TOKEN]
        cmpi r1, 1
        beq  taken
        cmpi r1, 0x69
        bne  p1
        ld   r5, [r0+LEFT]
        bmi  p1
        ld   r2, [r0+SIZE]
        ld   r4, [r0+PTR]
        add  r4, r2
        st   r4, [r0+PTR]
        sub  r5, r2
        cmpi r2, 8
        beq  a1
        ld   r5, [r0+NAK]           ; a short packet was the last
a1:     st   r5, [r0+LEFT]
        ld   r1, [r0+PID]
        ldi  r2, 0x88
        xor  r1, r2
        st   r1, [r0+PID]
        ld   r2, [r0+NEWADDR]       ; SET_ADDRESS takes effect after its status stage
        beq  p1
        st   r2, [r0+ADDR]
        st   r0, [r0+NEWADDR]
p1:     jal  r1, packet
taken:  ld   r1, [r0+PIDR]          ; the next report goes with the other toggle
        ldi  r2, 0x88
        xor  r1, r2
        st   r1, [r0+PIDR]
        ld   r1, [r0+REPORT]
        st   r1, [r0+LAST]
        ld   r1, [r0+NAK]
        st   r1, [r0+REPORT]
        b    p1

; ---- data packets
data:   ldi  r4, BUF+1
        jal  r6, drain              ; the first byte's checksum doesn't matter: time for two looks
        call getb
        cmpi r2, 0
        beq  p1
        st   r1, [r0+BUF]           ; (as `keep`, but quicker)
        call getb                   ; perhaps the last byte: its checksum has to be read before the next bit, and one look just leaves time for that
        jal  r3, keep
        call get                    ; the end, or the third byte
        jal  r3, keep
d3:     call getb
        jal  r3, keep
        cmpi r4, BUF+9
        bne  d3
d4:     call get                    ; the tenth byte, and the end
        jal  r3, keep
        b    d4
keep:   cmpi r2, 0
        beq  d2
        mov  r5, r6                 ; checksum up to this byte
        st   r1, [r4]
        cmpi r4, BUF+9
        beq  k1                     ; full: keep overwriting the last word
        addi r4, r4, 1
k1:     jr   r3
d2:     ld   r1, [r0+TOKEN]
        st   r0, [r0+TOKEN]
        ld   r2, [r0+OK16]
        sub  r5, r2
        bne  p1                     ; damaged: no answer
        ld   r5, [r0+NAK]
        cmpi r1, 0x2D
        beq  ack
        cmpi r1, 0xE1
        bne  p1                     ; no OUT or SETUP to us before it
ack:    out  r0, RX_CTRL
        ldi  r2, 0x80
        out  r2, TX_FIFO
        ldi  r2, 0xD2
        out  r2, TX_FIFO
        cmpi r1, 0x2D
        bne  over                   ; OUT data is acknowledged and dropped, and the transfer is over
        jal  r6, drain
        jal  r6, drain
        ldi  r1, 0x4B
        st   r1, [r0+PID]
        ld   r1, [r0+BUF]           ; look the request up: direction and type with bRequest, wValue high
        andi r1, 0xE0
        ld   r2, [r0+BUF+1]
        xor  r1, r2
        ld   r2, [r0+BUF+3]
        shli r2, 8
        or   r1, r2
        ldi  r4, TABLE
find:   ld   r5, [r4]
        beq  found                  ; end of the table: STALL
        sub  r5, r1
        beq  found
        addi r4, r4, 3
        b    find
found:  ld   r5, [r4+1]
        st   r5, [r0+PTR]
        ld   r2, [r0+BUF+2]
        cmpi r1, 5                  ; SET_ADDRESS
        bne  f1
        st   r2, [r0+NEWADDR]
f1:     cmpi r1, 9                  ; SET_CONFIGURATION
        bne  f2
        st   r2, [r0+CONFIG]
        ldi  r2, 0xC3
        st   r2, [r0+PIDR]
f2:     ld   r5, [r4+2]             ; so many bytes, but not more than the computer wants
        bmi  over
        ld   r2, [r0+BUF+7]
        bne  over
        ld   r1, [r0+BUF+6]
        mov  r2, r1
        sub  r2, r5
        bcc  over
        mov  r5, r1
over:   st   r5, [r0+LEFT]
        jal  r1, s4

; ---- the unknown device: closes a message that is complete, or takes the words that wait. Never both, for USB can't wait so long
drain:  ld   r3, [r0+WRITE]
        ld   r2, [r0+LIMIT]
        sub  r2, r3
        beq  whole
        in   r2, EAR_STAT
        andi r2, 0x20
        beq  back
more:   in   r2, EAR_FIFO
        st   r2, [r3]
        addi r3, r3, 1
        ld   r2, [r0+LIMIT]
        sub  r2, r3
        beq  taken1
        in   r2, EAR_STAT
        andi r2, 0x20
        bne  more
taken1: st   r3, [r0+WRITE]
        st   r0, [r0+OLD]
back:   jr   r6
whole:  jal  r2, slot               ; is there a place for the message after this one?
        ld   r2, [r0+TYPED]
        sub  r2, r3
        beq  again                  ; no: that one takes the place of this one
        st   r3, [r0+NEW]
again:  {again}
        ld   r3, [r0+NEW]
        st   r3, [r0+WRITE]
        addi r3, r3, {count}
        st   r3, [r0+LIMIT]
        jr   r6
forget: ldi  r2, 3
        out  r2, EAR_CTRL
        b    again

; r3 = the place behind a message that ends at r3
slot:   cmpi r3, RING_END
        bne  t1
        ldi  r3, RING
t1:     jr   r2

; ---- the next key, as soon as the computer has taken the last one
next:   ld   r1, [r0+REPORT]
        bpl  n9
        ld   r3, [r0+TYPED]
        ld   r2, [r0+NEW]
        sub  r2, r3
        beq  empty
        ld   r2, [r0+STEP]
        cmpi r2, {digits}
        beq  line
        mov  r5, r2
        shri r5, 2
        add  r3, r5
        ld   r1, [r3]
        andi r2, 3
        shli r2, 2
        shl  r1, r2
        shri r1, 12
        beq  nought
        cmpi r1, 10
        bcs  digit
        addi r1, r1, -6
        b    known
nought: addi r1, r1, 10             ; 0 is the key behind 9
digit:  addi r1, r1, 0x1D
known:  ld   r2, [r0+LAST]          ; the same key again: let go of it first
        sub  r2, r1
        beq  up
        ld   r2, [r0+STEP]
        addi r2, r2, 1
        st   r2, [r0+STEP]
        b    have
line:   st   r0, [r0+STEP]
        addi r3, r3, {count}
        jal  r2, slot
        st   r3, [r0+TYPED]
        ldi  r1, 0x28
        b    have
empty:  ld   r2, [r0+LAST]
        beq  n9
up:     ldi  r1, 0
have:   st   r1, [r0+REPORT]
n9:     jal  r1, idle
"""

# For a listener that must be started again after each message. Until that happens it goes on listening to a wire at rest: throw away what it heard
AGAIN = """ldi  r2, 3
        out  r2, EAR_CTRL
""" + "        in   r2, EAR_FIFO\n" * 4

PORTS = dict(RX_FIFO=0x0D, RX_CTRL=0x00, RX_STAT=0x0B, RX_BITS=0x18, EOP_FIFO=0x2D, EOP_STAT=0x2B, EOP_FLAG=0x2E, TX_FIFO=0x4C, CRC16=0x95, FEED=0x97, CRC5=0xA5,
             EAR_CTRL=0x60, EAR_STAT=0x6B, EAR_FIFO=0x6D, EAR_BITS=0x78, CRC5_OK=int(f"{0b01100:05b}"[::-1], 2))
TAP = 15 | 1 << 5 | 1 << 6 | fw.RX << 7 | 1 << 9 | 1 << 10
RESIDUE = int(f"{0x800D:016b}"[::-1], 2)


# For comparison: programs from which one idea is missing
WITHOUT = {
    "silence": ("        jal  r6, forget\n", ""),                       # a message that was broken off is waited for for ever
    "letting go": ("        sub  r2, r1\n        beq  up\n", "        sub  r2, r1\n"),  # the same key twice is one key for the computer
    "restart": ("        in   r1, EOP_FIFO           ; an end", "        ldi  r1, 3\n        out  r1, RX_CTRL\n        in   r1, EOP_FIFO           ; an end"),  # perhaps in the middle of a packet
    "waking": ("        cmpi r1, 0xFF ", "        cmpi r1, 0xFE "),       # deaf for the 20 ms in which a computer wakes the bus
    "haste": ("        call get                    ; must be EOP", "        call getb"),  # looks at the device when an answer is due
}


def program_without(idea):
    old, new = WITHOUT[idea]
    assert PROGRAM.count(old) == 1
    return PROGRAM.replace(old, new)


def request_key(kind, number, value=0):
    return (kind & 0xE0) ^ number | value << 8


def image(count, listen, program=PROGRAM):
    """(SRAM words, how many messages may wait). `count`: words in a message, `listen`: must the listener be started again after each?"""
    text = program.replace("{count}", str(count)).replace("{digits}", str(4 * count)).replace("{again}", AGAIN if listen else "")
    names = {**VAR, **PORTS, "BUF": BUF, "RING": RING}

    def build(where, end, table):
        # (the assembler takes no sums)
        t = text.replace("BUF+", "BUF_").replace("REPORT+REPORT", str(2 * VAR["REPORT"]))
        return assemble(t, origin=where, consts=names | {"RING_END": end, "TABLE": table} | {f"BUF_{n}": BUF + n for n in range(10)})[0]
    size = len(build(RING, 40, 200))
    texts = [DEVICE_DESC, CONFIG_DESC, REPORT_DESC]
    raw = [w for t in texts for w in [a | b << 8 for a, b in zip(t[::2], (t + b"\0")[1::2])]]
    entries = 8 * 3 + 3
    free = 512 - RING - size - len(raw) - entries
    slots = min(free, 255 - RING - entries) // count
    assert slots >= 2, (size, free)
    end = RING + slots * count
    table = end                                                 # table, texts, program
    first = table + entries
    at, where = first, []
    for t in texts:
        where.append(2 * at)
        at += (len(t) + 1) // 2
    nak, stall = 0xFF00 | usb.pid_byte("NAK"), 0xFF00 | usb.pid_byte("STALL")
    rows = [(request_key(0x80, 6, 1), where[0], len(texts[0])), (request_key(0x80, 6, 2), where[1], len(texts[1])),
            (request_key(0x80, 6, 0x22), where[2], len(texts[2])), (request_key(0, 5), 0, 0), (request_key(0, 9), 0, 0),
            (request_key(0x80, 0), 2 * (first - 3), 2), (request_key(0x80, 8), 2 * VAR["CONFIG"], 1), (request_key(0x21, 10), 0, 0), (0, 0, stall)]
    start = dict(ONES=0xFFFF, OK16=RESIDUE, NAK=nak, LEFT=nak, PID=0x4B, PIDR=0xC3, REPORT=nak, LIMIT=RING + count, WRITE=RING, NEW=RING,
                 TYPED=RING)
    head = [0x9000 | 7 << 9 | at] + [start.get(n, 0) for n in NAMES] + [0] * (end - BUF)
    return head + [w for row in rows for w in row] + raw + build(at, end, table), slots


def unfinished(packet):
    """The sender can't put a stuffed bit behind the last bit of a packet. Does this one need it?"""
    ones = 0
    for b in usb.lsb_first(b"\x80" + packet):
        ones = ones + 1 if b and ones < 6 else int(b)
    return ones == 6


def every_packet():
    """All that the chip can have to send, for every length that a computer may ask for"""
    out = [usb.data(d, bytes([k])) for d in ("DATA0", "DATA1") for k in (0, *KEYS)] + [usb.data("DATA1", bytes(n)) for n in (0, 1, 2)] + [usb.data("DATA1", b"\1")]
    for t in (DEVICE_DESC, CONFIG_DESC, REPORT_DESC):
        for n in range(1, len(t) + 1):
            cut = t[:n]
            out += [usb.data("DATA0" if i // 8 % 2 else "DATA1", cut[i:i + 8]) for i in range(0, n + 1, 8)]
    return out


# As the mouse's receiver, but it starts when D+ rises. The keep-alive only lets D- fall, so nobody has to start the receiver again after it
RECEIVER = """
        wait rise l1 resync
.wrap_target
        in l0 dec crc
.wrap
"""


async def setup(h, lesson, program=PROGRAM):
    await fw.setup_rx(h)
    words = bits(RECEIVER).words
    assert len(words) == len(bits(fw.USB_RX).words)
    await h.write(R.BANK_BASE + 32 * fw.RX, words)
    await fw.setup_tx(h)
    # The sender stuffs, and takes bytes
    await h.write(R.eng(fw.TX, R.E_SHIFT), R.shift_cfg(tx_bits=8, autopull=True, autopush=False))
    await h.write(R.eng(fw.TX, R.E_CODE), R.code_cfg(**fw.STUFF_CODE))
    await h.write(R.glob(R.CRC0), [TAP, 0xA001, 0, 0, 0])
    await h.write(R.glob(R.CRC1), [4 | TAP & ~(1 << 10) & ~15, 0x14, 0, 0, 0])
    ear, level = taught(EAR, lesson.words, DEVICE + [31] * 5)
    for a, ws in [*ear, (R.eng(EAR, R.E_PC), [level])]:
        await h.write(a, ws)
    await h.write(R.SRAM_BASE, image(lesson.p.count, lesson.listen, program)[0])
    await h.write(R.glob(R.G_CTRL), 0x10F)


if __name__ == "__main__":
    print("packets that would need a stuffed bit at their end:", [p.hex() for p in every_packet() if unfinished(p)])
    for c in range(1, 9):
        words, slots = image(c, True)
        print(c, len(words), slots)
