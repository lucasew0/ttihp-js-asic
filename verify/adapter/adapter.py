"""The chip as a USB adapter for any protocol, taught over the same cable.

An adapter from a shop speaks the protocols that were built into it. This one speaks none until the computer sends it one: a driver of about 25 words
(the lesson of idea 58) over USB, then messages both ways. For the computer it is a device with plain 8-byte reports ("vendor-defined HID"), so there is
no driver to install: a program opens /dev/hidraw0 on Linux, and Chrome can do the same from a web page (WebHID).

  out     8 bytes: address, value, address, value. The byte-engine writes both, anywhere in the chip, as the host port does. A driver is a list of such
          writes, and so is a message: words into engine 3's queue, then "start"
  driver  goes as "feature reports", which are the same but are always taken at once: a driver that hangs can always be replaced
  busy    a number in the byte-engine's program says which bits of engine 3's status have to be 0 before the next two writes are taken. Until then the chip answers "not yet", and the
          computer's USB hardware asks again by itself
  in      8 bytes: up to three words of a message and a fourth one: 11 bits message number, 4 bits which part of it, 1 bit that is ours
  peek    a feature report the other way: 8 bytes from a place in the SRAM that the computer has chosen (it writes the address into our table)
  engine  0 to 2 are the USB of the keyboard (idea 93), 3 belongs to the unknown device on uio0 to uio2"""

import json
import os

import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("../typist", "../partner", "../teach", "..")]

import typist  # noqa: E402  (first: it sets the paths)
from typist import EAR, R, partner, usb  # noqa: E402
from braavos.bitasm import assemble as bits  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from lib.board import CLOCK_NS  # noqa: E402

DEVICE_DESC = bytes.fromhex("120110010000000809120200000100000001")
REPORT_DESC = bytes.fromhex("0600ff0901a1011580257f750895080901810209019102" + "0901b102c0")
CONFIG_DESC = bytes.fromhex("090222000101008032" + "090400000103000000" + "092111010001221c00" + "0705810308000a")
OWN = 3                                                         # uo3, read back by engine 3 itself: a lane that a program can keep a level in

NAMES = "ONES OK16 NAK ADDR NEWADDR PTR LEFT PID CONFIG TOKEN PIDR WRITE LIMIT NEW READ OLD TAG".split()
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
        ldi  r1, 0xC3
        st   r1, [r0+PIDR]
        b    q9
alive:  in   r2, EAR_BITS           ; does the device's message stand still in the middle?
        ld   r1, [r0+TAG]
        andi r1, 15
        bne  part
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
        jal  r6, again              ; then forget it, or its first half would be the first half of the next one
        jal  r6, same
q9:     b    idle                    ; only here: nothing else is urgent now. It goes on at `idle`, without a look: the question for keys may come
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
        cmpi r2, 0x80               ; endpoint 1: four words from the queue, if there are any
        bne  other
        cmpi r1, 0x69
        bne  other
        ld   r5, [r0+NAK]
        ld   r4, [r0+READ]
        ld   r2, [r0+NEW]
        sub  r2, r4
        beq  short
        ldi  r1, 1
        st   r1, [r0+TOKEN]
        shli r4, 1
        ldi  r5, 8
        ld   r1, [r0+PIDR]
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
        bcs  send
        ldi  r5, 8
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
        in   r3, CRC16
        out  r1, FEED
        cmpi r5, 0
        bne  s5
        in   r2, CRC16              ; the last byte. If the checksum behind it ended in six ones, a stuffed bit would have to follow the last bit, and the sender
        shri r2, 10                 ; can't do that. So the highest bit of the fourth word is ours: turned over, the checksum ends in a 0
        bne  s5
        out  r3, CRC16
        ldi  r2, 0x80
        xor  r1, r2
        out  r1, FEED
s5:     call put
        b    s1
s3:     in   r1, CRC16
        ld   r2, [r0+ONES]
        xor  r1, r2
        call put
        shri r1, 8
        call put
s4:     jal  r6, drain              ; until the last byte is on its way, and once at least
        in   r2, TX_FIFO
        bne  s4
        b    skip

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
        ld   r4, [r0+PTR]
        addi r4, r4, 8
        st   r4, [r0+PTR]
        addi r5, r5, -8
        bpl  a1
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
        ld   r3, [r0+READ]
        jal  r2, slot
        st   r3, [r0+READ]
        b    p1

; ---- data packets
data:   ldi  r4, BUF+1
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
        cmpi r1, 0x2D
        beq  ack
        cmpi r1, 0xE1
        bne  p1                     ; no OUT or SETUP to us before it
        ld   r3, [r0+PTR]           ; negative: two writes. 0x8000: at once, whatever the unknown device does
        bpl  ack                    ; nobody waits for it: acknowledged and dropped (the last one once more, because our ACK got lost, or the end of a transfer)
        shli r3, 1
        beq  ack
        in   r3, EAR_STAT           ; is what the computer waits for over?
busy:   andi r3, 0                  ; <- the computer fills in which bits of the status
        beq  ack
        ld   r1, [r0+NAK]
        jal  r3, send
ack:    out  r0, RX_CTRL
        ldi  r2, 0x80
        out  r2, TX_FIFO
        ldi  r2, 0xD2
        out  r2, TX_FIFO
        jal  r6, drain              ; the device can't wait until all of this is done
        jal  r6, drain
        cmpi r1, 0x2D
        beq  ask
        ld   r2, [r0+PTR]
        bpl  s6                     ; the end of a transfer, or the same words once more
        st   r0, [r0+PTR]
        ldi  r4, BUF
write:  ld   r3, [r4+1]             ; address, value, address, value
        shli r3, 8
        ld   r2, [r4]
        or   r3, r2
        ld   r2, [r4+3]
        shli r2, 8
        ld   r1, [r4+2]
        or   r2, r1
        st   r2, [r3]
        addi r4, r4, 4
        cmpi r4, BUF+8
        bne  write
        b    s6
ask:    ldi  r1, 0x4B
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
s6:     jal  r1, s4

; ---- the unknown device: closes a part that is complete, in two steps, or takes the words that wait. One thing at a time, for USB can't wait so long
drain:  ld   r3, [r0+WRITE]
        ld   r2, [r0+LIMIT]
        beq  second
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
whole:  st   r0, [r0+LIMIT]
        ld   r3, [r0+NEW]           ; the fourth word says which message this is (11 bits) and which part of it (4 bits)
        ld   r2, [r0+TAG]
        st   r2, [r3+3]
        addi r2, r2, 1
        st   r2, [r0+TAG]
        andi r2, 15
parts:  cmpi r2, 1                  ; <- how many parts a message has
        bne  second                 ; not the last one: more words of this message are waiting already
listen: b    count                  ; <- "b again" if the listener must be started again after a message
again:  ldi  r2, 3
        out  r2, EAR_CTRL
        in   r2, EAR_FIFO
        in   r2, EAR_FIFO
        in   r2, EAR_FIFO
        in   r2, EAR_FIFO
count:  ld   r2, [r0+TAG]
        shri r2, 4
        addi r2, r2, 1
        shli r2, 4
        st   r2, [r0+TAG]
        jr   r6
second: cmpi r3, 0                  ; the computer wants to begin anew: what is unfinished here is nothing
        beq  same
        ld   r3, [r0+NEW]
        jal  r2, slot               ; is there a place for the part after this one?
        ld   r2, [r0+READ]
        sub  r2, r3
        beq  same                   ; no: that one takes the place of this one
        st   r3, [r0+NEW]
same:   ld   r3, [r0+NEW]
        st   r3, [r0+WRITE]
part1:  addi r3, r3, 3              ; <- how many words a part has
        st   r3, [r0+LIMIT]
        jr   r6

; r3 = the place behind a part that begins at r3
slot:   addi r3, r3, 4
        cmpi r3, RING_END
        bne  t1
        ldi  r3, RING
t1:     jr   r2
"""

# For comparison: programs from which one idea is missing. As long as the right one, for the computer writes into some places of it
NOP = "        nop\n"
WITHOUT = {
    "salt": ("        out  r3, CRC16\n        ldi  r2, 0x80\n        xor  r1, r2\n", "        out  r3, CRC16\n" + 2 * NOP),    # one packet in 64 lacks its last stuffed bit
    "once": ("        st   r0, [r0+PTR]\n        ldi  r4, BUF", NOP + "        ldi  r4, BUF"),       # if our acknowledgement gets lost, the same words are written twice
    "busy": ("the computer fills in which bits of the status\n        beq  ack\n", "\n        b    ack\n"),         # writes into a message that is still going out
    "looks": ("        jal  r6, drain              ; the device can't wait until all of this is done\n        jal  r6, drain\n", 2 * NOP),
}


def program_without(idea):
    old, new = WITHOUT[idea]
    assert PROGRAM.count(old) == 1 and len(image(PROGRAM.replace(old, new))[0]) == len(image()[0])
    return PROGRAM.replace(old, new)


def image(program=PROGRAM):
    """(SRAM words, places of the names that the computer needs, how many parts of messages may wait)"""
    names = {**VAR, **typist.PORTS, "BUF": BUF, "RING": RING}

    def build(where, end, table):
        # (the assembler takes no sums)
        return assemble(program.replace("BUF+", "BUF_"), origin=where, consts=names | {"RING_END": end, "TABLE": table} | {f"BUF_{n}": BUF + n for n in range(10)})
    size = len(build(RING, 40, 200)[0])
    texts = [DEVICE_DESC, CONFIG_DESC, REPORT_DESC]
    raw = [w for t in texts for w in [a | b << 8 for a, b in zip(t[::2], (t + b"\0")[1::2])]]
    entries = 10 * 3 + 3
    free = 512 - RING - size - len(raw) - entries
    slots = min(free, 255 - RING - entries) // 4
    assert slots >= 2, (size, free)
    end = RING + 4 * slots
    table = end                                                 # table, texts, program
    first = table + entries
    at, where = first, []
    for t in texts:
        where.append(2 * at)
        at += (len(t) + 1) // 2
    nak, stall = 0xFF00 | usb.pid_byte("NAK"), 0xFF00 | usb.pid_byte("STALL")
    key = typist.request_key
    rows = [(key(0xA0, 1, 3), 2 * RING, 8), (key(0x21, 9, 2), 0xFFFF, 0), (key(0x21, 9, 3), 0x8000, 0), (key(0x80, 6, 1), where[0], len(texts[0])), (key(0x80, 6, 2), where[1], len(texts[1])),
            (key(0x80, 6, 0x22), where[2], len(texts[2])), (key(0, 5), 0, 0), (key(0, 9), 0, 0), (key(0x80, 0), 2 * (first - 3), 2),
            (key(0x80, 8), 2 * VAR["CONFIG"], 1), (0, 0, stall)]
    start = dict(ONES=0xFFFF, OK16=typist.RESIDUE, NAK=nak, LEFT=nak, PID=0x4B, PIDR=0xC3, LIMIT=RING + 3, WRITE=RING, NEW=RING, READ=RING)
    head = [0x9000 | 7 << 9 | at] + [start.get(n, 0) for n in NAMES] + [0] * (end - BUF)
    code, labels = build(at, end, table)
    return head + [w for row in rows for w in row] + raw + code, {**VAR, **labels, "RING": RING, "PEEK": table + 1}, slots


async def setup(h, program=PROGRAM):
    """What the chip's own host does, once and for all protocols"""
    fw = partner.fw
    await fw.setup_rx(h)
    words = bits(typist.RECEIVER).words
    assert len(words) == len(bits(fw.USB_RX).words)
    await h.write(R.BANK_BASE + 32 * fw.RX, words)
    await fw.setup_tx(h)
    await h.write(R.eng(fw.TX, R.E_SHIFT), R.shift_cfg(tx_bits=8, autopull=True, autopush=False))
    await h.write(R.eng(fw.TX, R.E_CODE), R.code_cfg(**fw.STUFF_CODE))
    await h.write(R.glob(R.CRC0), [typist.TAP, 0xA001, 0, 0, 0])
    await h.write(R.glob(R.CRC1), [4 | typist.TAP & ~(1 << 10) & ~15, 0x14, 0, 0, 0])
    await h.write(R.SRAM_BASE, image(program)[0])
    await h.write(R.glob(R.G_CTRL), 0x107)                      # not engine 3: its store is empty until a driver comes, and that means random bits in a real chip


def every_packet():
    """All packets with fixed contents, for every length that a computer may ask for"""
    out = [usb.data("DATA1", bytes(n)) for n in (0, 1, 2)] + [usb.data("DATA1", b"\1")]
    for t in (DEVICE_DESC, CONFIG_DESC, REPORT_DESC):
        for n in range(1, len(t) + 1):
            cut = t[:n]
            out += [usb.data("DATA0" if i // 8 % 2 else "DATA1", cut[i:i + 8]) for i in range(0, n + 1, 8)]
    return out


# ---------------------------------------------------------------------------------------------------- the computer's side: lists of writes
E = R.eng(EAR, 0)
RUN = 1 << 4                                                    # of the engine's status
NOTHING = E + R.E_FLAGS, 0                                      # a write that changes nothing


class Talk:
    """What a program on the computer has to know: how a lesson becomes writes, and a message, and what came back"""

    def __init__(self, lesson):
        w = self.w = lesson.words if hasattr(lesson, "words") else lesson
        words, self.names, _ = image()
        self.blank = {n: words[self.names[n]] & (0xFFC0 if n == "part1" else 0xFF00) for n in ("busy", "parts", "part1", "listen")}
        settings = w[7]
        self.first, self.ends, self.listen = settings >> 8 & 7, settings >> 11 & 1, settings >> 12
        self.count = 0                                          # words in a message from the device; see `heard`

    def fill(self, name, value):
        """An instruction of the chip's program with another number in it"""
        return self.names[name], self.blank[name] | value & 0xFF

    def load(self, count, first=0):
        """[(address, value)]: forget what engine 3 did, and be this. `first`: number of the first message. Best far ahead of the chip's TAG,
        for reports from before may still wait, here or in the computer: see `ahead`"""
        self.number = first
        w, v, self.count = self.w, self.names, count
        self.part = max(n for n in (1, 2, 3) if count % n == 0) if count else 1
        parts, n = max(1, count // self.part), w[0] & 0xFF
        own = [R.uio(0), R.uio(1), R.uio(2), 31, *[R.uo(OWN)] * 4]
        see = [own[w[8] >> 4 * i & 7] for i in range(4)]
        pins = [R.glob(R.G_PINSEL) + p for p in (0, 1, 2, R.uo(OWN))]
        jump = v["again"] if self.listen else v["count"]
        # Everything old goes first. The chip starts engine 3 again when a message was broken off, and that must not happen in the middle of this. WRITE and
        # LIMIT in one report: then no message has begun, and the chip finds a new place for the next one by itself. TAG after that, for it still counts what it forgets.
        out = [self.fill("busy", 0), (E, 0), *[(p, 0) for p in pins], (R.BANK_BASE + 32 * EAR, bits("pull").words[0]), (E + R.E_START, 0), (E + 2, 0), (E + 3, 1),
               (E, 3), (E, 0), self.fill("part1", self.part), self.fill("parts", parts), self.fill("listen", jump - v["listen"] - 1), (E, 0),
               (v["WRITE"], 0), (v["LIMIT"], 0), (v["TAG"], first << 4), (E, 0)]
        out += [(R.BANK_BASE + 32 * EAR + i, x) for i, x in enumerate(w[10:10 + n])]
        out += [(E + 2 + i, x) for i, x in enumerate(w[1:7])]
        out += [(E + 8, R.lane_in(*see[:2])), (E + 9, R.lane_in(*see[2:])), (E + 10, w[7] >> 4 & 15), (E + R.E_PC, w[7] & 15)]
        out += [(p, 0x10 | EAR << 2 | d & 3 if (d := w[9] >> 4 * i & 7) & 4 else 0) for i, p in enumerate(pins)]
        out += [self.fill("busy", RUN if self.ends else 0)]
        return out if self.first else out + [(E, 1)]

    @staticmethod
    def ahead(tag):
        """The number to begin with, if the chip's TAG is this: a quarter of the way round ahead, so that every report of the last
        two drivers counts as older, also if this one is on its way for a long time and the old device goes on talking"""
        return ((tag >> 4) + 512) % 2048

    def say(self, words):
        """[(address, value)] for one message. The queue is filled first and then started, so that it can't run dry in the middle"""
        if len(words) > 4:
            raise ValueError("a message longer than the queue")
        return ([] if self.ends else [(E, 0)]) + [(E + R.E_TXFIFO, w) for w in words] + [(E, 1)]

    def as_json(self, count):
        """For page.html"""
        say = self.say([0])
        return json.dumps(dict(load=self.load(count), before=say[:-2], word=E + R.E_TXFIFO if self.first else 0, after=say[-1:], nothing=NOTHING, tag=self.names["TAG"], peek=self.names["PEEK"], count=count, part=self.part))

    def lasts(self, words):
        """ns until a message is out, at most. For the programs that never halt, so that nobody can ask the chip"""
        w = self.w
        return (len(words) * ((w[4] & 15) or 16) + 20) * max(1, w[2] + w[3] / 256) * 2 * CLOCK_NS


def reports(writes):
    """Eight bytes each. An odd one is filled up with a write that changes nothing"""
    writes = writes + [NOTHING] * (len(writes) % 2)
    return [b"".join(x.to_bytes(2, "little") for pair in writes[i:i + 2] for x in pair) for i in range(0, len(writes), 2)]


class Mail:
    """Parts of messages become messages again. `lost`: numbers of messages of which not everything came"""

    def __init__(self, talk):
        self.talk, self.next, self.parts, self.lost = talk, (talk.number, 0), [], 0

    def take(self, report):
        """The words of a message if this part completes one, else None"""
        *words, tag = (report[i] | report[i + 1] << 8 for i in range(0, 8, 2))
        number, part, parts = tag >> 4 & 0x7FF, tag & 15, max(1, self.talk.count // self.talk.part)
        if (number - self.next[0]) % 2048 >= 1024:
            return None                                         # from before
        if (number, part) != self.next:
            self.parts = []
            self.lost += (number - self.next[0]) % 2048
        self.next = (number, part + 1) if part + 1 < parts else ((number + 1) % 2048, 0)
        if part != len(self.parts):
            self.parts = []
            return None
        self.parts.append(words[:self.talk.part])
        if part + 1 < parts:
            return None
        done, self.parts = [w for p in self.parts for w in p], []
        return done


if __name__ == "__main__":
    print("packets that would need a stuffed bit at their end:", [p.hex() for p in every_packet() if typist.unfinished(p)])
    words, names, slots = image()
    print(len(words), "words,", slots, "parts of messages may wait", names)
