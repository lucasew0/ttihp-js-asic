"""Any cable will do.

Up to four wires between two chips, plugged in any order; some may be open, touch each other or lie on ground. Nobody tells the chips. Every
pin has a bit-engine of its own that talks to whoever answers: one end asks, the other replies, and each wire goes on at its own pace, from
0.23 to 7.5 Mbit/s, as fast as that wire can take. The byte-engine deals the host's messages out to the wires that work and puts them in order at
the other end. A wire that dies in the middle of a message loses nothing, and one that comes back is used again.

  frame    a start bit and 64 bits: header, two words of data, check (CRC-16, begun differently in the two directions)
  header   0-4 number of the message, 5 there is one, 6-10 number of the message that has arrived, 11 there is one,
           12 next frame twice as fast, 13 half as fast, 14-15 the asking end's pin
  asking   the chip with ROLE 0. A wire without an answer carries nothing but questions, and only if it is quiet and high

Host: two words into the mailbox are a message; two words out of it are one from the other end."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

# Eight ticks to a bit
BITS = """
rx:     wait high l0
quiet:  wait fall l0 resync
        nop [3]
        jmp pin l0 rx                   ; only a spike
        nop [3]
        ld x 63
        clr rx
rbit:   in l0 [6]                       ; in the middle
        jmp x-- rbit
        jmp rx
tx:     set l0=1 [7]
        nop [7]
        ld x 63
        set l0=0 [7]
tbit:   out l0 tsr [6]
        jmp x-- tbit
        set l0=1 [7]
        halt
"""

GLOBALS = "BS HS RN LAST TK L1 SENDS H D0 D1 L2 MINE THEIRS ROLE".split()
FIELDS = "SLOT TO GOOD FAIL BAD HB CEIL BASE".split()       # of a wire
SLOWEST = 32                                                # clocks to a tick

# r6 is the wire, r5 its engine's registers. A message in TXS: its number + 0x100 waiting or 0x200 on its way, 0 when it has arrived
FIRMWARE = """
        b    main
        .space
main:   in   r1, TIMER
        ld   r2, [r0+LAST]
        mov  r3, r1
        sub  r3, r2
        shri r3, 10
        beq  same
        st   r1, [r0+LAST]
        ldi  r3, 1
same:   st   r3, [r0+TK]
        ldi  r6, WIRES
each:   call serve
served:
; from the host
        ld   r2, [r0+HS]
        ld   r1, [r0+BS]
        mov  r3, r2
        sub  r3, r1
        andi r3, 31
        cmpi r3, 8
        beq  give
        in   r1, BOXES
        andi r1, 7
        cmpi r1, 2
        bcs  give
        mov  r3, r2
        andi r3, 7
        ldi  r1, TXS
        add  r3, r1
        in   r1, BOX
        st   r1, [r3+8]
        in   r1, BOX
        st   r1, [r3+16]
        li   r1, 0x100
        or   r1, r2
        st   r1, [r3]
        addi r2, r2, 1
        andi r2, 31
        st   r2, [r0+HS]
; to the host
give:   ld   r2, [r0+RN]
        mov  r3, r2
        andi r3, 7
        ldi  r1, RXS
        add  r3, r1
        ld   r1, [r3]
        beq  next
        in   r1, BOXES
        shri r1, 3
        andi r1, 7
        cmpi r1, 3
        bcc  next
        st   r0, [r3]
        ld   r1, [r3+8]
        out  r1, BOX
        ld   r1, [r3+16]
        out  r1, BOX
        addi r2, r2, 1
        andi r2, 31
        st   r2, [r0+RN]
next:   addi r6, r6, 8
        cmpi r6, WEND
        bcs  each                       ; not "bne": should r6 ever be wrong, it ends here too
        b    main

; one wire
serve:  st   r7, [r0+L1]
        ld   r5, [r6+BASE]
        call free
        ld   r1, [r5+LANECFG]
        bne  busy
        ld   r1, [r0+ROLE]
        beq  hear
        call pace
hear:   ld   r1, [r5+STATUS]
        shri r1, 11
        cmpi r1, 4
        beq  frame
busy:   ld   r1, [r6+TO]
        ld   r2, [r0+TK]
        sub  r1, r2
        st   r1, [r6+TO]
        beq  late
done:   ld   r7, [r0+L1]
        ret

; nothing came back
late:   call back
        ld   r1, [r6+HB]
        shri r1, 14
        shli r1, 14
        st   r1, [r6+HB]
        ld   r1, [r0+ROLE]
        bne  lost
        st   r0, [r6+GOOD]
        ld   r1, [r6+BAD]
        addi r1, r1, 8
        st   r1, [r6+BAD]
        ld   r1, [r6+FAIL]
        addi r1, r1, 1
        st   r1, [r6+FAIL]
        cmpi r1, 3
        bcs  retry
        bne  dead
        ld   r1, [r5+DIV]
        cmpi r1, SLOWEST
        beq  base
        shli r1, 1
base:   st   r1, [r6+CEIL]
        ldi  r1, SLOWEST
        st   r1, [r5+DIV]
dead:   st   r6, [r6+TO]                ; 16 to 40, another time for each wire: two that touch must not ask together for ever
        ld   r1, [r6+FAIL]
        andi r1, 3                      ; ask once in 2.2 ms: the wire may lie on the supply
        bne  again
        ld   r1, [r5+PC]                ; quiet and high since the last time?
        andi r1, 63
        cmpi r1, QUIET
        bne  again
        ld   r1, [r5+STATUS]
        andi r1, 0x20
        bne  again
retry:  jal  r4, send
again:  call listen
        b    done
lost:   st   r1, [r6+FAIL]
        ldi  r1, SLOWEST
        st   r1, [r5+DIV]
        ldi  r1, 255                    ; begin anew, but not so often that it falls into a question every time
        st   r1, [r6+TO]
        b    again

back:   ld   r3, [r6+SLOT]              ; the message goes to another wire
        beq  none
        ld   r1, [r3]
        li   r2, 0x300
        xor  r1, r2
        st   r1, [r3]
        st   r0, [r6+SLOT]
none:   ret

; let go of the wires whose message is out, and listen there. This may not wait: the answer comes soon
free:   in   r1, GCTRL
        andi r1, 15
        ld   r2, [r0+SENDS]
        mov  r3, r1
        or   r3, r2
        xor  r3, r1
        beq  none
        xor  r2, r3
        st   r2, [r0+SENDS]
        ldi  r2, 1
        li   r4, 0x8000
free1:  mov  r1, r3
        and  r1, r2
        beq  free2
        st   r0, [r4+LANECFG]
        ldi  r1, RXPC
        st   r1, [r4+START]
        ldi  r1, 3
        st   r1, [r4+CTRL]
free2:  addi r4, r4, 31
        addi r4, r4, 1
        shli r2, 1
        cmpi r2, 16
        bne  free1
        ret

listen: st   r0, [r5+LANECFG]
        ldi  r1, RXPC
        st   r1, [r5+START]
        ldi  r1, 3
        st   r1, [r5+CTRL]
wash:   ld   r1, [r5+STATUS]
        andi r1, 0x20
        beq  none
        ld   r1, [r5+RX]
        b    wash

; change the speed if bit 12 or 13 of HB says so
pace:   ld   r1, [r6+HB]
        mov  r2, r1
        shri r2, 12
        andi r2, 3
        beq  none
        ld   r3, [r5+DIV]
        cmpi r2, 1
        beq  faster
        shli r3, 2
faster: shri r3, 1
        st   r3, [r5+DIV]
        li   r2, 0xCFFF
        and  r1, r2
        st   r1, [r6+HB]
        ret

crc:    out  r3, CRCVAL
        ldi  r4, H
        ldi  r2, 3
crc1:   ld   r1, [r4]
        out  r1, FEED
        jal  r3, fed                    ; the unit takes a bit in a clock
        shri r1, 8
        out  r1, FEED
        jal  r3, fed
        addi r4, r4, 1
        addi r2, r2, -1
        bne  crc1
        in   r1, CRCVAL
        ret
fed:    jr   r3

frame:  ld   r1, [r5+RX]
        st   r1, [r0+H]
        ld   r1, [r5+RX]
        st   r1, [r0+D0]
        ld   r1, [r5+RX]
        st   r1, [r0+D1]
        ld   r3, [r0+THEIRS]
        call crc
        ld   r2, [r5+RX]
        sub  r1, r2
        bne  leave
        call free
        ld   r3, [r0+H]
        shri r3, 14
        ld   r1, [r0+ROLE]
        beq  asker
        ldi  r4, WIRES                  ; two pins of ours on one wire: only the first answers
twin:   ld   r1, [r4+HB]
        shri r1, 14
        sub  r1, r3
        bne  other
        ld   r1, [r4+FAIL]
        bne  other
        mov  r1, r4
        sub  r1, r6
        bne  leave
other:  addi r4, r4, 8
        cmpi r4, WEND
        bne  twin
        b    good
leave:  jal  r4, done
asker:  ld   r1, [r6+HB]
        shri r1, 14
        sub  r1, r3
        bne  leave
good:   st   r0, [r6+FAIL]
; has ours arrived?
        ld   r1, [r0+H]
        mov  r2, r1
        shri r2, 11
        andi r2, 1
        beq  take
        shri r1, 6
        andi r1, 31
        ld   r3, [r6+SLOT]
        beq  take
        ld   r2, [r3]
        andi r2, 31
        sub  r1, r2
        bne  take
        st   r0, [r3]
        st   r0, [r6+SLOT]
adv:    ld   r2, [r0+BS]
        ld   r1, [r0+HS]
        sub  r1, r2
        beq  take
        mov  r3, r2
        andi r3, 7
        ldi  r1, TXS
        add  r3, r1
        ld   r1, [r3]
        bne  take
        addi r2, r2, 1
        andi r2, 31
        st   r2, [r0+BS]
        b    adv
; take what it brings. r4: bits 6-11 of our next header
take:   ldi  r4, 0
        ld   r2, [r0+H]
        mov  r1, r2
        andi r1, 32
        beq  taken
        andi r2, 31
        ld   r3, [r0+RN]
        mov  r1, r2
        sub  r1, r3
        andi r1, 31
        cmpi r1, 8
        bcs  new
        cmpi r1, 16
        bcs  taken                      ; no room
        b    old
new:    mov  r3, r2
        andi r3, 7
        ldi  r1, RXS
        add  r3, r1
        ldi  r1, 1
        st   r1, [r3]
        ld   r1, [r0+D0]
        st   r1, [r3+8]
        ld   r1, [r0+D1]
        st   r1, [r3+16]
old:    mov  r4, r2
        ldi  r1, 32
        or   r4, r1
        shli r4, 6
taken:  ld   r1, [r0+ROLE]
        beq  asks
        ld   r1, [r0+H]                 ; pin and speed as the asking end says
        li   r2, 0xf000
        and  r1, r2
        or   r1, r4
        st   r1, [r6+HB]
        jal  r4, send
asks:   call pace
        ld   r1, [r6+HB]
        shri r1, 14
        shli r1, 14
        or   r4, r1
        ld   r3, [r5+DIV]
        ld   r1, [r6+BAD]
        beq  fine
        addi r1, r1, -1
        st   r1, [r6+BAD]
        cmpi r1, 32
        bcs  fine
        cmpi r3, SLOWEST
        beq  fine
        shli r3, 1                      ; more than one in nine lost
        st   r3, [r6+CEIL]
        st   r0, [r6+BAD]
        li   r1, 0x2000
        b    say
fine:   ld   r1, [r6+GOOD]
        addi r1, r1, 1
        st   r1, [r6+GOOD]
        ld   r2, [r6+CEIL]
        sub  r2, r3
        bcc  top                        ; as fast as it may be, or a "slower" got lost
        cmpi r1, 8
        bcs  keep
        st   r0, [r6+GOOD]
        li   r1, 0x1000
        b    say
top:    shri r1, 10                     ; after a long time try again whether it takes more
        beq  keep
        st   r0, [r6+GOOD]
        shri r3, 1
        beq  keep
        st   r3, [r6+CEIL]
keep:   ldi  r1, 0
say:    or   r4, r1
        st   r4, [r6+HB]

; the next frame
send:   st   r0, [r5+CTRL]
        call wash
        call free
        ld   r3, [r6+SLOT]
        bne  have
        ld   r1, [r6+FAIL]
        cmpi r1, 3
        bcc  empty
        ld   r2, [r0+BS]
pick:   ld   r1, [r0+HS]
        sub  r1, r2
        beq  empty
        mov  r3, r2
        andi r3, 7
        ldi  r1, TXS
        add  r3, r1
        ld   r1, [r3]
        shri r1, 8
        cmpi r1, 1
        beq  found
        addi r2, r2, 1
        andi r2, 31
        b    pick
found:  ld   r1, [r3]
        li   r2, 0x300
        xor  r1, r2
        st   r1, [r3]
        st   r3, [r6+SLOT]
have:   ld   r1, [r3+8]
        st   r1, [r0+D0]
        ld   r1, [r3+16]
        st   r1, [r0+D1]
        ld   r1, [r3]
        andi r1, 31
        ldi  r2, 32
        or   r1, r2
        b    head
empty:  ldi  r1, 0
head:   ld   r2, [r6+HB]
        or   r1, r2
        st   r1, [r0+H]
        ld   r3, [r0+MINE]
        call crc
        st   r1, [r0+L2]
        call free
        ld   r2, [r0+H]
        st   r2, [r5+TX]
        ld   r2, [r0+D0]
        st   r2, [r5+TX]
        ld   r2, [r0+D1]
        st   r2, [r5+TX]
        ld   r2, [r0+L2]
        st   r2, [r5+TX]
        ldi  r1, 8
        st   r1, [r5+LANECFG]
        ldi  r1, TXPC
        st   r1, [r5+START]
        ldi  r1, 3
        st   r1, [r5+CTRL]
        mov  r2, r5
        shri r2, 5
        ldi  r1, 1
        shl  r1, r2
        ld   r2, [r0+SENDS]
        or   r1, r2
        st   r1, [r0+SENDS]
        ld   r1, [r5+DIV]
        addi r1, r1, 8                  ; the asking end tries three times before the other one goes back to the slowest speed
        ld   r2, [r0+ROLE]
        shl  r1, r2
        st   r1, [r6+TO]
        jal  r4, done
"""


# For measuring: no host. Both chips send the numbers 0, 1, 2 ... and stop at a wrong one
FLOOD = (("""        in   r1, BOXES
        andi r1, 7
        cmpi r1, 2
        bcs  give
""", ""), ("""        in   r1, BOX
        st   r1, [r3+8]
        in   r1, BOX
        st   r1, [r3+16]
""", """        ld   r1, [r0+OUT]
        st   r1, [r3+8]
        st   r1, [r3+16]
        addi r1, r1, 1
        st   r1, [r0+OUT]
"""), ("""        in   r1, BOXES
        shri r1, 3
        andi r1, 7
        cmpi r1, 3
        bcc  next
""", ""), ("""        ld   r1, [r3+8]
        out  r1, BOX
        ld   r1, [r3+16]
        out  r1, BOX
""", """        ld   r1, [r3+8]
        ld   r3, [r0+IN]
        sub  r1, r3
        bne  stop
        addi r3, r3, 1
        st   r3, [r0+IN]
"""), ("main:   in ", "stop:   b    stop\nmain:   in "))


def image(role, flood=False, change=(), nop=None):
    """(the SRAM, the bit-engines' store, where everything is, words used). For controls: `change`, (text, other text) pairs; `nop`, an address to
    leave out"""
    text, globals_ = FIRMWARE, GLOBALS + ["OUT", "IN"] * flood
    for old, new in FLOOD * flood + tuple(change):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    bits = assemble(BITS)
    names, at = {n: 1 + i for i, n in enumerate(globals_)}, 1 + len(globals_)
    wires, txs, rxs = at, at + 32, at + 56
    ports = {n: getattr(R, "E_" + r) for n, r in dict(CTRL="CTRL", START="START", DIV="DIV_INT", LANECFG="LANECFG", STATUS="STATUS", TX="TXFIFO", RX="RXFIFO", FLAGS="FLAGS",
                                                     PC="PC").items()}
    consts = dict(names, WIRES=wires, WEND=wires + 32, TXS=txs, RXS=rxs, SLOWEST=SLOWEST, RXPC=bits.labels["rx"], TXPC=bits.labels["tx"], QUIET=bits.labels["quiet"],
                  TIMER=0xB8, GCTRL=0x80, BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, CRCVAL=0x95, FEED=0x97, **ports, **{f: i for i, f in enumerate(FIELDS)})
    size = rxs + 24 - 1
    code, labels = basm(text.replace(".space", ".word 0\n" * size), origin=0, consts=consts)[:2]
    ram = code + [0] * (512 - len(code))
    if nop is not None:
        ram[nop] = 0xF000
    ram[names["MINE"]], ram[names["THEIRS"]] = (0xFFFF, 0x1D0F) if role == 0 else (0x1D0F, 0xFFFF)
    ram[names["ROLE"]] = 2 * role
    for e in range(4):
        w = wires + 8 * e
        ram[w + 1], ram[w + 3], ram[w + 5], ram[w + 6], ram[w + 7] = 2 + 40 * e if role == 0 else 255, 3, e << 14, 1, 0x8000 + 0x20 * e
    return ram, bits.words, dict(labels, **names, WIRES=wires, TXS=txs, RXS=rxs), len(code)


if __name__ == "__main__":
    print(image(0)[3], "of 512 words")
