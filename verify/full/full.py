"""A USB device at full speed, 12 Mbit/s, by program alone: the chip is a USB-to-serial adapter that needs no driver.

At 60 MHz a bit lasts five clocks. Two bit-engines are the USB port, the other two the serial line, the byte-engine does everything else: tokens, answers,
checksums, enumeration, and the two streams. It must decide in time what no program could decide after the end of a packet, so
  - the receiver finds the end of a packet by itself, and its checksum stands still from then on,
  - the sender, once it is armed, starts the SYNC of an answer by itself, and the byte-engine decides meanwhile whether an ACK follows,
  - whatever takes longer (requests, packets for the computer) is a task that lets go every few instructions (`yield`), so that no token is ever missed.

    python full/full.py            the program with its addresses, and how long its slices are"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../../sw")]

from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from fullspeed import usb  # noqa: E402

RX, TX, SER_TX, SER_RX = range(4)
DM_IN, DP_IN, SER_IN = 0, 1, 2                                  # ui
DM_OUT, DP_OUT, OE, SER_OUT = 0, 1, 2, 3                        # uo

# Five ticks of one clock are a bit. Both lines low: the packet is over. Every packet gives its words of 16 bits (SYNC and PID first), then a byte that
# is left, then an interrupt; Y is 7 if there was such a byte and 0 if not. 8 us of both low are a reset: a word that is 0.
USB_RX = """
start:  wait fall l0 resync         ; D+ falls: the first K
        ld x 5
sync:   in l0 dec [3]
        jmp x-- sync
        ld x 8
head:   in l0 dec [2]
        crcinit rx                  ; not before the last packet's sum has been read, and early enough in our own SYNC for what follows it
        jmp x-- head
        in l0 dec                   ; the 16th bit
        clr reflex                  ; from here on it says: the first seven bits behind the PID are our address
        ld y 95                     ; no packet for us has more bits
bits:   jmp pin l0 one
        jmp pin l1 two
.wrap_target
        jmp pin l0 long             ; both low for sure, not only one after the other. When the last bit was a stuffed one, half of it is over already
        irq
        ld x rxcnt
        jmp !x-- over
        jmp !x-- over               ; a stuffed bit behind the last one: the engine has waited for one more, which is none
        push                        ; the byte-engine needs longer than this to come and look
over:   clr rx [5]                  ; a bit that was none may be left. And an ACK is so short that PC must show it a little longer, or a slice may miss it
        ld x 240
low:    jmp pin l0 again
        jmp x-- low
        push
again:  ld x 0                      ; PC shows X as well: 0 means that no packet has begun
        jmp start
one:    nop
two:    in l0 dec crc [1]
        jmp y-- bits
long:   wait low l0
        jmp pin l1 long
.wrap
"""
# Lanes 0 and 1 are D+ and D-, 2 turns the driver on; the inputs are the same wires. A word in the queue starts an answer (this word is lost). The doorbell
# arms the sender: it waits for the end of the packet under way, then for four bit times, sends SYNC, and only then looks whether there is anything to say.
USB_TX = """
.wrap_target
idle:   jmp txavail go
        jmp !doorbell idle
arm:    jmp pin l0 arm
        jmp pin l1 arm
        jmp pin l0 arm
        jmp pin l1 arm
        ld x {late}
later:  jmp x-- later
        jmp !pin l0 tell            ; still low: that is a reset
        jmp now
go:     pull
        ld x {soon}
soon:   jmp x-- soon
now:    mode txstuff
        ld x 2
sync:   set l0=0 l1=1 l2=1 [4]
        set l0=1 l1=0 [3]
        jmp x-- sync
        set l0=0 l1=1 [7]
last:   jmp !txavail close
        pull
bit:    out l0 tsr [1]              ; five ticks along every way
        jmp txempty last
        nop
        jmp bit
close:  out l0 tsr                  ; a 1, so nothing happens, unless six ones came last: then this is the stuffed bit
stop:   set l0=0 l1=0
tell:   irq
        nop [7]
        set l0=1 l1=0 [4]
        set l2=0
        wait !doorbell
.wrap
"""
SOON, LATE = 6, 26                                                      # ticks from both low to SYNC, about

# 8 ticks per bit, 8 data bits
LINE_TX = """
.wrap_target
        pull block
        out l0 0 [6]
        ld x 7
bit:    out l0 tsr [6]
        jmp x-- bit
        out l0 1 [7]
.wrap
"""
LINE_RX = """
.wrap_target
        wait fall l0 resync [7]
        nop [2]
        ld x 7
bit:    in l0 [6]
        jmp x-- bit
        wait high l0
.wrap
"""

# r5 = first byte of the answer to IN at endpoint 0, r6 = the 16 bits of a token to our endpoint 0, r7 = where endpoint 1 differs
# r3 = what the packet before was about: 1 SETUP, 3 OUT at endpoint 1, 0 data that we take and throw away, 4 nothing, 5 / 6 we sent data at endpoint 0 / 1
# r1, r2, r4 are free for everybody and lost at every `yield`. The first byte of a handshake has FF above it: negative.
# Most variables live in the four engines' reflex tables, which nobody uses here: `in` and `out` take as long as `ld` and `st`
PORT = """
RXCTRL  = 0x00
RXSTAT  = 0x0B
RXF     = 0x0D
RXFLAGS = 0x0E
RXPC    = 0x0F
YCNT    = 0x18
TXCTRL  = 0x20
TXSTAT  = 0x2B
TXF     = 0x2C
TXFLAGS = 0x2E
CRCPOLY = 0x91
CRC     = 0x95
FEED    = 0x97
STXSTAT = 0x4B
STXF    = 0x4C
SRXSTAT = 0x6B
SRXF    = 0x6D

; ---- IN
h_in:   in   r2, NOTICE
        ldi  r3, 4
        ldi  r4, IBUF
        waitev 0x01                 ; here every token has caught up with us, whatever we did before: so the answer always comes at the same time
        in   r1, RXFLAGS
        andi r1, 1
        beq  h_out
        out  r1, TXF                ; to us: SYNC can start, and there are 40 clocks to find out what follows
        in   r1, RXF
        xor  r1, r6
        beq  i_ctl
        xor  r1, r7
        beq  i_bulk
        xor  r1, r2
        bne  sent
        ldi  r2, 0x5A               ; endpoint 2 never has anything to say
        out  r2, TXF
        b    sent
i_ctl:  out  r5, TXF
        addi r5, r5, 0
        bmi  sent
        ldi  r3, 5
        in   r4, CPTR
        in   r1, NOW
        bne  send
        b    s5
i_bulk: in   r2, BULK
        out  r2, TXF
        bmi  sent
        ldi  r3, 6
        in   r1, LEFTI
send:   out  r0, RXCTRL             ; the receiver need not hear us. It has just set the sum to FFFF
s1:     ld   r2, [r4]               ; r1 bytes, two in a word: 34 clocks each, the wire takes 40 to 47
        out  r2, TXF
        out  r2, FEED
        addi r4, r4, 1
        addi r1, r1, -1
        beq  s2
        shri r2, 8
        nop
        out  r2, TXF
        out  r2, FEED
        addi r1, r1, -1
        bne  s1
s2:     in   r2, CRC                ; r1 is 0
        sub  r1, r2
        addi r1, r1, -1
s5:     out  r1, TXF
        shri r1, 8
        lui  r1, 0xFF
        out  r1, TXF
sent:   out  r0, RXCTRL
        ldi  r1, 11                 ; clears flags, and starts an engine
        out  r1, RXFLAGS
        waitev 0x40                 ; our answer ends: listen again, the computer may go on two bits later
        out  r1, RXCTRL
        out  r1, TXFLAGS
        cmpi r3, 4
        beq  slice                  ; after NAK a slice in any case, so that a computer that never stops asking gets its answer
        jal  r1, sure               ; after data from us: an ACK is next

; ---- OUT and SETUP
h_out:  waitev 0x01
        in   r1, RXF
        xor  r1, r6
        beq  o1
        xor  r1, r7
        bne  o2
        cmpi r4, 0
        bne  o2
        ldi  r3, 3
        ld   r4, [r0+ROOM]
        b    o3
o2:     ldi  r3, 4
        b    over
o1:     mov  r3, r4
        ldi  r4, SETUP
        cmpi r3, 1
        beq  o3
        lui  r4, 0xC0               ; the only data for endpoint 0, a line coding: we do not follow it. No memory there
o3:     in   r2, MASK
over:   waitev 0x40                 ; the end of a packet whose words we have
d9:     ldi  r1, 11
        out  r1, RXFLAGS
        cmpi r3, 4
        bcc  d10
        jal  r1, packet             ; a token for us: data comes at once, no time for a slice

yield:  out  r1, TASK
main:   in   r1, RXPC               ; the receiver waits at 0: no packet has begun, there is time for a slice
        bne  packet
slice:  in   r2, TASK
        jr   r2
packet: waitev 0x01
        in   r1, RXF
        shri r1, 8
pid:    cmpi r1, 0x69
        beq  h_in
        cmpi r1, 0xC3
        beq  data
        cmpi r1, 0x4B
        beq  data
        cmpi r1, 0xD2               ; an ACK for another device: the next token may be close behind
        beq  o2
        ldi  r4, 0
        cmpi r1, 0xE1
        beq  h_out
        ldi  r4, 1
        cmpi r1, 0x2D
        beq  h_out
        ldi  r4, 2                  ; the start of a millisecond: a token to nobody
        cmpi r1, 0xA5
        beq  h_out
        ldi  r3, 4
        cmpi r1, 0
        bne  skip
        jal  r2, reset              ; r1 = 0

; ---- data for us, or for somebody else
data:   cmpi r3, 3
        bcc  o3a
        lui  r1, 1                  ; arm the sender. It waits for the end of the packet, so it can have its word now
        out  r1, TXFLAGS
        in   r7, YES
        out  r7, TXF
        b    d1
o3a:    bne  skip                   ; no token to us before it
        in   r7, OUTTOG
        xor  r7, r1                 ; 0: the one that we wait for
        lui  r1, 1
        out  r1, TXFLAGS
        out  r4, TXF                ; ROOM: a place in memory whose low byte is an ACK, or a NAK
        bne  o4
        addi r4, r4, 0
        bpl  d1
o4:     ldi  r3, 0                  ; no room, or one that we have already: the computer did not hear our ACK
d1:     in   r6, ODD
        waitev 0x01
d5:     in   r1, RXF
        st   r1, [r4]
        waitev 0x41                 ; the last word and the end come nearly together: 80 clocks from there to the ACK
        addi r4, r4, 1
        in   r7, CRC                ; the sum stands still after the last word. And when a stuffed bit follows it, the end takes this long to show
        in   r1, RXSTAT
        andi r1, 8
        beq  d5
d2:     mov  r1, r7                 ; first the rare case, for which there is least time: F801 or 5800, the sum with one more bit. The two differ
        xor  r1, r6                 ; only in bits that the mask leaves out
        and  r1, r2
        beq  d6
        in   r2, GOOD
        xor  r7, r2
        bne  d7
got:    in   r2, YCNT               ; the receiver goes on and hears our answer: so it is ready for what comes next without us
        ldi  r1, 11
        out  r1, RXFLAGS
        in   r1, RXF                ; there may be a last word
        st   r1, [r4]
        in   r7, APART
        in   r6, TOKEN
        waitev 0x40                 ; our answer ends: the computer may go on two bits later
        in   r1, RXF
        ldi  r1, 0x5A               ; the low byte of a NAK, and the bit of the irq
        lui  r1, 2
        out  r1, TXFLAGS
        out  r1, RXFLAGS
        cmpi r3, 1
        bcs  d8
        beq  news
        out  r2, LEFTO              ; the background does the rest
        lui  r1, 0xFF
        st   r1, [r0+ROOM]
        b    d8
        nop
        nop
d6:     in   r1, YCNT               ; and is there one more?
        shli r1, 7
        bpl  got
        ldi  r2, 11
        out  r2, TXCTRL
        b    d8k
d7:     nop                         ; not before the sender has taken the PID, 60 clocks after the end
        ldi  r2, 11
        out  r2, TXCTRL             ; damaged: then our answer breaks off in the middle of its PID, which is as good as none
d8k:    lui  r2, 2
        out  r2, TXFLAGS
        out  r2, RXCTRL             ; after the fall of D+ with which our answer broke off
        in   r1, RXF                ; the receiver may have taken that for a word, and the last one of the packet may still be there
        in   r1, RXF
        in   r7, APART
        in   r6, TOKEN
        jal  r1, o2

skip:   waitev 0x41                 ; whatever is left of a packet
        in   r1, RXSTAT
        andi r1, 0x20
        beq  over
        in   r1, RXF
        b    skip
news:   in   r5, NAK                ; the background looks after it
        out  r3, REQUEST
d8:     ldi  r3, 4
d10:    jal  r1, main

; ---- the computer has what we sent
sure:   waitev 0x01
        in   r1, RXF
        shri r1, 8
        cmpi r1, 0xD2
        bne  pid
        waitev 0x40
        ldi  r1, 11
        out  r1, RXFLAGS
        cmpi r3, 5
        beq  news
        bcs  d8
        in   r1, NAK
        out  r1, BULK
        out  r0, LEFTI
        b    d8

reset:  lui  r1, 0x10               ; the token for address 0, where the first eight bits are 0
        out  r1, TOKEN
        in   r6, TOKEN
        in   r5, NAK
        out  r5, BULK
        out  r0, LEFTO
        out  r0, LEFTI
        out  r0, REQUEST
        st   r0, [r0+CONFIG]
        lui  r1, 0x7F
        out  r1, ADDRESS
        ldi  r1, 0xC3
        out  r1, OUTTOG
        out  r1, INTOG
        jal  r1, app

; ---- a request
ctl:    jal  r1, yield
        ld   r2, [r0+S0]
        mov  r1, r2
        shri r1, 8
        andi r2, 0x60
        xor  r1, r2
        andi r2, 0x20
        beq  c1
        addi r1, r1, 13             ; those of a serial port
c1:     cmpi r1, 16
        bcc  stall
        ld   r1, [r1+TABLE]
        jal  r2, yield
stall:  jal  r1, yield
        ldi  r1, 0x1E
        lui  r1, 0xFF
        b    done
q_desc: ld   r4, [r0+S1]
        shri r4, 8
        cmpi r4, 1
        beq  q_dev
        cmpi r4, 2
        bne  stall
        ldi  r1, CONFIGS
        ldi  r2, N_CONFIGS
        b    give
q_dev:  ldi  r1, DEVICE
        ldi  r2, 18
        b    give
q_conf: ldi  r1, CONFIG
        ldi  r2, 1
        b    give
q_stat: ldi  r1, ZERO
        ldi  r2, 2
        b    give
s_conf: ld   r1, [r0+S1]
        st   r1, [r0+CONFIG]
        ldi  r1, 0xC3
        out  r1, OUTTOG
        b    h1
s_halt: ld   r2, [r0+S2]
        ldi  r1, 0xC3
        cmpi r2, 1
        bne  h1
        out  r1, OUTTOG
        b    nothing
h1:     in   r2, BULK
        bmi  h2
        out  r1, BULK
        ldi  r1, 0x4B
h2:     out  r1, INTOG
        jal  r1, yield
        b    nothing
s_addr: ld   r1, [r0+S1]
        st   r1, [r0+NEW]
nothing: ldi r2, 0                  ; an empty packet says: done
give:   out  r1, CPTR               ; r2 bytes from word r1 on, two in a word
        out  r2, LEFTC
        jal  r1, yield
        ldi  r1, 0xC3
        out  r1, CTOG
        ld   r4, [r0+S3]            ; as many as the computer wants
        in   r2, LEFTC
        sub  r2, r4
        ldi  r1, 0                  ; fewer than it wants: then a packet that is not full has to say that this was all
        bcs  g1
        out  r4, LEFTC
        ldi  r1, 1
g1:     out  r1, END
g2:     jal  r1, yield              ; ---- the next packet
        in   r1, LEFTC
        cmpi r1, 8
        bcs  n1
        ldi  r1, 8
n1:     out  r1, NOW
        jal  r1, yield
        in   r1, CTOG
        ldi  r2, 0x88
        xor  r1, r2
        out  r1, CTOG
done:   in   r2, REQUEST            ; another one meanwhile: then this is not its answer
        bne  d11
        mov  r5, r1
d11:    jal  r1, app

; ---- the two streams
chr:    addi r1, r4, 1              ; a character: two slices, because the line does not wait
        out  r1, LEFTI
        jal  r1, yield
        in   r4, LEFTI
        addi r2, r4, -1
        shri r2, 1
        in   r1, SRXF
        andi r4, 1
        bne  p3
        ld   r4, [r2+IBUF]
        shli r1, 8
        or   r1, r4
p3:     st   r1, [r2+IBUF]
app:    jal  r1, yield
        in   r1, BULK
        bpl  tx                     ; the last packet still waits for the computer
        jal  r1, yield
        in   r4, LEFTI
        cmpi r4, 7                  ; never 8: a full packet tells the computer's driver that more follows, and it keeps what it has
        beq  p5
        in   r1, SRXSTAT
        andi r1, 0x20
        bne  chr
        cmpi r4, 0
        beq  tx
p5:     jal  r1, yield
        in   r1, INTOG
        out  r1, BULK
        ldi  r2, 0x88
        xor  r1, r2
        out  r1, INTOG
tx:     jal  r1, yield
        in   r1, REQUEST
        beq  p0
        out  r0, REQUEST
        cmpi r1, 1
        bne  advance
        jal  r1, ctl
p0:     in   r1, LEFTO
        beq  p6
        cmpi r1, 255
        bcs  p7
        jal  r1, yield
        in   r2, LEFTO              ; a packet has come: 95 bits less those behind the PID. How many bytes without the checksum?
        shri r2, 8
        ldi  r1, 79
        sub  r1, r2
        shri r1, 3
        out  r1, LEFTO
        jal  r1, yield
        li   r1, OBYTES
        out  r1, OPTR
        in   r1, OUTTOG
        ldi  r2, 0x88
        xor  r1, r2
        out  r1, OUTTOG
        b    app
p6:     in   r1, YES
        st   r1, [r0+ROOM]
        b    app
p7:     in   r1, STXSTAT
        andi r1, 0x40
        bne  app
        jal  r1, yield
        in   r2, OPTR               ; counts bytes
        addi r4, r2, 1
        out  r4, OPTR
        shri r2, 1
        ld   r1, [r2]
        andi r4, 1
        bne  p1
        shri r1, 8
p1:     out  r1, STXF
        jal  r1, yield
        in   r1, LEFTO
        addi r1, r1, -1
        out  r1, LEFTO
        b    app

obuf:   nop                         ; 1D2: the words of a packet, in the middle of the program. The address is an ACK as well (ROOM)
        nop
        nop
        nop
        nop
        nop
        nop

q_line: ldi  r1, LINE
        ldi  r2, 7
        b    give
advance: jal r1, yield
        in   r1, CPTR
        addi r1, r1, 4
        out  r1, CPTR
        in   r2, LEFTC
        addi r2, r2, -8
        out  r2, LEFTC
        in   r1, END
        sub  r2, r1
        bpl  g2
        jal  r1, yield
        ld   r1, [r0+NEW]           ; SET_ADDRESS: from the end of the request on
        beq  d11
        st   r0, [r0+NEW]
        ldi  r2, 0x14               ; CRC5 with the unit for CRC16. The start value stands for five zeros in front
        out  r2, CRCPOLY
        ldi  r2, START5
        out  r2, CRC
        mov  r2, r1
        shli r2, 5
        out  r2, FEED
        ldi  r4, 0x1F               ; a byte takes eight clocks
        shri r2, 8
        out  r2, FEED
        nop
        in   r2, CRC
        xor  r2, r4
        shli r2, 11
        or   r2, r1
        mov  r6, r2
        out  r2, TOKEN
        lui  r1, 0x7F
        out  r1, ADDRESS
        in   r1, POLY
        out  r1, CRCPOLY
        b    d11
"""

DEVICE = bytes.fromhex("1201 1001 02 00 00 08 0912 0100 0001 00 00 00 01")
CONFIGS = bytes.fromhex(
    "09 02 4300 02 01 00 80 32"                                 # two interfaces, 100 mA from the bus
    "09 04 00 00 01 02 02 01 00" "05 24 00 1001" "05 24 01 00 01" "04 24 02 02" "05 24 06 00 01"  # CDC, abstract control
    "07 05 82 03 0800 FF"                                       # endpoint 2: notices, never one
    "09 04 01 00 02 0A 00 00 00" "07 05 01 02 0800 00" "07 05 81 02 0800 00")  # endpoint 1: the data, 8 bytes a packet
REQUESTS = "q_stat s_halt stall stall stall s_addr q_desc stall q_conf s_conf stall nothing stall nothing q_line nothing".split()
REFLEX = "ADDRESS YES TASK REQUEST BULK NAK NOTICE GOOD ODD APART TOKEN INTOG OUTTOG LEFTO OPTR LEFTI".split()     # in the engines' reflex tables
UNITS = dict(POLY=0xA1, END=0xA2, NOW=0xA3, MASK=0xA4, CTOG=0xA5, LEFTC=0xA6, CPTR=0x94)                  # and in the second checksum unit, which has no work here
PLACES = {n: k // 4 * 0x20 + 0x10 + k % 4 * 2 for k, n in enumerate(REFLEX)} | UNITS
PLACES |= dict(CONFIG=1, ROOM=2, NEW=3, IBUF=4, SETUP=8, S0=8, S1=9, S2=10, S3=11, TABLE=13)
CODE, OBUF = 76, 0x1D2
PLACES |= dict(LINE=29, ZERO=31, DEVICE=33, CONFIGS=42, OBYTES=2 * OBUF)


def token16(address, endpoint):
    return int.from_bytes(usb.token("IN", address, endpoint)[1:], "little")


def words(data):
    data = bytes(data) + bytes(len(data) % 2)
    return [data[k] | data[k + 1] << 8 for k in range(0, len(data), 2)]


def start5():
    """From which value five zeros lead to 1F"""
    def after(c):
        for _ in range(5):
            c = c >> 1 ^ (0x14 if c & 1 else 0)
        return c
    return next(c for c in range(32) if after(c) == 0x1F)


def image():
    """({address: word}, {register: word}, the labels, the first free address)"""
    code, labels = basm(PORT, origin=CODE, consts=PLACES | dict(N_CONFIGS=len(CONFIGS), START5=start5()))
    assert CODE + len(code) <= 512 and labels["obuf"] == OBUF, (CODE + len(code), labels["obuf"])
    mem = dict.fromkeys(range(512), 0) | dict(enumerate(code, CODE))
    mem.update(enumerate(basm(f"ldi r1, 0\nin r7, {PLACES['APART']}\njal r2, {labels['reset']}")[0]))
    zero = token16(0, 0)
    ports = {n: 0 for n in REFLEX} | dict(
        NOTICE=token16(0, 2) ^ token16(0, 1), GOOD=int(f"{0x800D:016b}"[::-1], 2), ODD=0xF801, MASK=0x5FFE, APART=zero ^ token16(0, 1), TOKEN=zero, POLY=0xA001, NAK=0xFF5A, YES=OBUF)
    for n, w in dict(LINE=words((115200).to_bytes(4, "little") + bytes([0, 0, 8])), TABLE=[labels[n] for n in REQUESTS],
                     DEVICE=words(DEVICE), CONFIGS=words(CONFIGS)).items():
        mem.update(enumerate(w, PLACES[n]))
    return mem, {PLACES[n]: v for n, v in ports.items()}, labels, CODE + len(code)


async def setup(h, baud=115200, late=LATE):
    """Everything over the host port, then start"""
    pads = R.lane_in(R.ui(DP_IN), R.ui(DM_IN))
    p = assemble(USB_RX)
    await h.setup_engine(RX, p, div=1, shift=R.shift_cfg(rx_bits=16, autopush=True, autopull=False),
                         code=R.code_cfg(rx="nrzi", stuff_n=6, ones_only=True, rx_destuff=True), lanein0=pads)
    await h.write(R.eng(RX, R.E_START), p.labels["again"])       # where it goes on after every answer of ours
    p = assemble(USB_TX.format(late=late, soon=SOON))
    await h.setup_engine(TX, p, div=1, shift=R.shift_cfg(tx_bits=8, autopull=False, autopush=False),
                         code=R.code_cfg(tx="nrzi", stuff_n=6, ones_only=True, tx_stuff=True),
                         lanecfg=R.lane_cfg({n: {"oe"} for n in range(3)}), lanein0=pads, sscfg=R.SS_DIFF)
    await h.write(R.eng(TX, R.E_START), p.labels["stop"])
    await h.write(R.eng(TX, R.E_PC), 0b0001)                    # lanes: J, the driver off
    for lane, pin in enumerate((DP_OUT, DM_OUT, OE)):
        await h.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(TX, lane))
    div, frac = divmod(round(60e6 / 8 / baud * 256), 256)
    await h.setup_engine(SER_TX, assemble(LINE_TX), div=div, frac=frac, shift=R.shift_cfg(tx_bits=8, autopull=False, autopush=False),
                         lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.eng(SER_TX, R.E_PC), 1)
    await h.write(R.glob(R.G_PINSEL) + R.uo(SER_OUT), R.pinsel(SER_TX, 0))
    await h.setup_engine(SER_RX, assemble(LINE_RX), div=div, frac=frac, shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False),
                         lanein0=R.lane_in(R.ui(SER_IN)))
    await h.write(R.glob(R.CRC0), [15 | 1 << 5 | 1 << 6 | RX << 7 | 1 << 9 | 1 << 10, 0xA001, 0, 0xFFFF, 0])
    mem, ports, _, _ = image()
    ports[0x11] = 0x88                                          # the only entry in use: after eight bits compare
    for port, v in ports.items():
        await h.write(R.glob(port), v)
    await h.write(R.SRAM_BASE, [mem[a] for a in range(512)])
    await h.write(R.glob(R.G_CTRL), 1 << TX)
    await h.write(R.eng(TX, R.E_FLAGS), 8)                      # it told of its start
    await h.write(R.glob(R.G_CTRL), 0x100 | 15 - (1 << TX))


if __name__ == "__main__":
    mem, ports, labels, end = image()
    print(f"{end - CODE} words of program, {512 - end} left")
