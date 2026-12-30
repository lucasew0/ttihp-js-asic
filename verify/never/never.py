"""Two chips that never speak the same protocol twice.

Every other program for this chip speaks a protocol that somebody has written down. Here both ends hold a key, time is cut into slots of
265 us, and for every slot the byte-engine works out a wire format that nobody has seen before, writes the programs of two bit-engines
for it, and throws them away after one message. On the three wires there are always two messages at once, one on a single wire and one on
a pair; one of them is real and the other is noise, and which is which comes from the key as well.

  slot      even numbers belong to the master, odd ones to the slave. A slot is always used, with or without something to say.
  format    drawn with SPECK32/64 from key and slot number: see `format.py`, which is written from the description and not from this file
  message   48 bits: header, a word of data (both encrypted), and 16 bits of tag
  lost      a word is sent again until the other end has said that it has it
  apart     the slave follows the master's clock at every message. After 64 slots without one it takes a slot in the future, waits there with
            its format, and moves on when that slot must be over

Host: words to send go into the mailbox, words received come out of it. Nothing else is needed after the start. If one chip has to be loaded again
while the other one goes on, the number of the slot must not go back, and in each direction one word may be missing: the first one after the start, or
the one that was on its way (../again/back.py). So the first word should be one that the host can do without."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz")]

import design  # noqa: E402,F401  (first: it sets the paths)
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

SLOT, LEAD = 15872, 300                 # clocks
VARS, KEYS = 1, 30                      # where they begin in the SRAM

# Lane 0 is the first wire, lane 1 the second. Eight ticks to a bit, all lanes rest at 0, and a wire of the other polarity is turned round at the
# pins. Every message begins with a mark, all wires low for a bit time whatever the polarity (the loader changes the first word for that), and two
# bit times of rest.
SEND = """
        set l0=0 l1=0 [7]
        set l0=0 l1=0 [7]
        nop [6]
        ld x 47
"""
TAKE = """
        set l0=0 l1=0
        clr rx
        ld x 47
        wait fall l2
        irq
        nop [7]
        nop [7]
"""
BODY = 6                                # words; a program is one of the two beginnings and one of these
TAKING = ["""
        wait rise l0
        nop [7]
        nop [2]
bit:    in l0 [6]
        jmp x-- bit
        halt
""", """
bit:    wait rise l0
        nop [2]
        in l0
        jmp x-- bit
        halt
""", """
bit:    wait rise l0
        in l1
        jmp x-- bit
        halt
""", """
bit:    jmp pin l0 got
        jmp !pin l1 bit
got:    in l0
        wait low l0
        wait low l1
        jmp x-- bit                     ; and then the halt that always stands behind it
"""]
SENDING = ["""
        out l0 1 [7]
bit:    out l0 tsr [6]
        jmp x-- bit
        set l0=0 [7]
        halt
""", """
bit:    out l0 1 [1]
        out l0 tsr [3]
        out l0 0
        jmp x-- bit
        halt
""", """
bit:    out l1 tsr [1]
        set l0=1 [3]
        set l0=0
        jmp x-- bit
        set l1=0
        halt
""", """
bit:    out l0 tsr [3]                  ; the other wire gets the opposite
        set l0=0 l1=0 [2]
        jmp x-- bit
        halt
"""]
# All wires high for 4,000 clocks: between two messages of the master, and never inside one
QUIET = """
again:  ld x 250
look:   jmp !pin l0 again
        jmp !pin l1 again
        jmp !pin l2 again
        jmp x-- look
        irq
        halt
"""

NAMES = """NLO NHI F0 F1 M0 M1 T0 T1 G0 G1 OM0 OM1 OT0 OT1 HAVE WORD SEQ LAST SLAVE MISS CAMP L7 NOWN LASTT MARKT FIXED C0 C1 TAG""".split()

# r7 is the return address, r5 is work, r6 says what this slot is for: 0x88 for sending
FIRMWARE = """
        b    begin
        .space
begin:  li   r1, {first}
        out  r1, TIMER
        ldi  r1, 0
        call ahead

next:   ld   r1, [r0+NLO]
        ld   r2, [r0+SLAVE]
        xor  r1, r2
        andi r1, 1
        bne  listen
        call seal
        ldi  r6, 0x88
        ldi  r2, 0x20
        call load
        b    ready
listen: ldi  r6, 0
ready:  ldi  r2, 0
        call load
        ld   r1, [r0+CAMP]
        bne  camp
        waitev 128
        in   r1, TIMER
        li   r2, {again}
        add  r1, r2
        out  r1, TIMER
        mov  r1, r6
        beq  hear
        ldi  r2, {wait}
lead:   addi r2, r2, -1
        bne  lead
        ldi  r1, 3
        out  r1, GCTRL
        b    spent
hear:   ldi  r1, 1
        out  r1, GCTRL
        ldi  r2, {patience}
mark:   in   r1, STATUS
        andi r1, 8
        bne  heard
        addi r2, r2, -1
        bne  mark
        b    spent
heard:  out  r1, FLAGS
        ld   r1, [r0+SLAVE]
        beq  spent
        li   r1, {synced}
        out  r1, TIMER
spent:  ldi  r1, 1
        call ahead
        call silence
        mov  r1, r6
        bne  next
        call open
        bne  next
        ld   r1, [r0+SLAVE]
        beq  next
        ld   r1, [r0+MISS]
        shri r1, 5
        beq  next
        st   r1, [r0+CAMP]              ; lost: wait for a slot in the future
        out  r0, TIMER
        st   r0, [r0+LASTT]
        ld   r1, [r0+NLO]
        st   r1, [r0+NOWN]
        andi r1, 1
        ldi  r2, 64
        add  r1, r2
new:    call ahead
        call silence
        b    listen

; waiting for one slot, not knowing when it comes
camp:   ldi  r1, 8
        out  r1, GCTRL
        li   r3, {quiet}
        call irq
        ldi  r1, 1
        out  r1, GCTRL
        li   r3, {ears}
        call irq
        in   r1, TIMER
        st   r1, [r0+MARKT]
        li   r1, {air}
air:    addi r1, r1, -1
        bne  air
        call keep
        call silence
        call open
        beq  camp
        st   r0, [r0+CAMP]
        in   r1, TIMER
        ld   r2, [r0+MARKT]
        sub  r1, r2
        li   r2, {found}
        add  r1, r2
        out  r1, TIMER
        ldi  r1, 2
        call ahead
        b    next

; until the engine with status register r3 has raised its flag. Meanwhile the timer goes round once in 4 slots
irq:    ld   r1, [r3]
        andi r1, 8
        bne  irq2
        in   r1, TIMER
        ld   r2, [r0+LASTT]
        st   r1, [r0+LASTT]
        sub  r1, r2
        bcc  irq
        in   r1, TIMER
        li   r2, {round}
        add  r1, r2
        out  r1, TIMER
        st   r1, [r0+LASTT]
        ld   r1, [r0+NOWN]
        addi r1, r1, 4
        st   r1, [r0+NOWN]
        ld   r2, [r0+NLO]
        sub  r1, r2
        bmi  irq
        shri r1, 4
        beq  irq
        ldi  r1, 64                     ; that slot is over, take a later one
        b    new
irq2:   st   r1, [r3+3]
        ret

keep:   ld   r1, [r0+M0]
        st   r1, [r0+OM0]
        ld   r1, [r0+M1]
        st   r1, [r0+OM1]
        ld   r1, [r0+T0]
        st   r1, [r0+OT0]
        ld   r1, [r0+T1]
        st   r1, [r0+OT1]
        ret

silence: ldi r1, 0xF0
        out  r1, GCTRL
        out  r0, PINS
        out  r0, PINS1
        out  r0, PINS2
        ret

block:  ldi  r3, 42
block3: ld   r1, [r0+NHI]
        add  r2, r1
        ld   r1, [r0+NLO]
speck:  mov  r5, r1
        shri r5, 7
        shli r1, 9
        or   r1, r5
        add  r1, r2
        ld   r5, [r3+KEYS]
        xor  r1, r5
        mov  r5, r2
        shri r5, 14
        shli r2, 2
        or   r2, r5
        xor  r2, r1
        addi r3, r3, -2
        bpl  speck
        ret

; go on by r1 slots and do the four blocks of that slot: format, mask, noise with the first key, the first half of the tag with the second
ahead:  st   r7, [r0+L7]
        mov  r4, r1
        call keep
        ld   r2, [r0+NLO]
        add  r2, r4
        st   r2, [r0+NLO]
        bcc  below
        ld   r1, [r0+NHI]
        addi r1, r1, 4
        st   r1, [r0+NHI]
below:  ldi  r2, 0
        call block
        ld   r5, [r0+FIXED]
        bne  same
        st   r1, [r0+F0]
        st   r2, [r0+F1]
same:   ldi  r2, 1
        call block
        st   r1, [r0+M0]
        st   r2, [r0+M1]
        ldi  r2, 2
        call block
        st   r1, [r0+G0]
        st   r2, [r0+G1]
        ldi  r2, 3
        ldi  r3, 43
        call block3
        st   r1, [r0+T0]
        st   r2, [r0+T1]
back:   ld   r7, [r0+L7]
        mov  r1, r6
        ret

tagged: ld   r1, [r0+C0]
        ld   r3, [r0+OT0]
        xor  r1, r3
        ld   r2, [r0+C1]
        ld   r3, [r0+OT1]
        xor  r2, r3
        ldi  r3, 43
        b    speck

; what has arrived. r6 is 0 before and 1 after a good message
open:   st   r7, [r0+L7]
        in   r1, STATUS
        shri r1, 11
        cmpi r1, 3
        bne  bad
        in   r1, RX
        st   r1, [r0+C0]
        in   r1, RX
        st   r1, [r0+C1]
        in   r1, RX
        st   r1, [r0+TAG]
        call tagged
        ld   r2, [r0+TAG]
        sub  r1, r2
        bne  bad
        ld   r3, [r0+C0]
        ld   r4, [r0+OM0]
        xor  r3, r4                     ; header: 1 a word is there, 2 its number, 4 number of the last word that the sender of this has
        mov  r1, r3
        shri r1, 3
        bne  bad                        ; its other 13 bits are 0: with the tag, 29 bits that a forger must hit
        st   r0, [r0+MISS]
        ldi  r6, 1
        ld   r2, [r0+SEQ]
        mov  r1, r3
        shri r1, 2
        xor  r1, r2
        bne  notyet
        ld   r1, [r0+HAVE]
        beq  notyet
        st   r0, [r0+HAVE]
        xor  r2, r6
        st   r2, [r0+SEQ]
notyet: mov  r1, r3
        andi r1, 1
        beq  back
        shri r3, 1
        andi r3, 1
        ld   r1, [r0+LAST]
        xor  r1, r3
        beq  back
        in   r1, BOXES
        andi r1, 0x20
        bne  back                       ; the host has not made room: it will be sent again
        st   r3, [r0+LAST]
; the tag once more, and without the right one the word does not come out: whoever gets here because a bit of this program has turned over (see
; accident.py) has nothing to say
        call tagged
        ld   r2, [r0+TAG]
        xor  r1, r2
        bne  bad
        ld   r2, [r0+C1]
        xor  r1, r2
        ld   r2, [r0+OM1]
        xor  r1, r2
        out  r1, BOX
        b    back
bad:    in   r1, STATUS                 ; empty the queue
        andi r1, 0x20
        beq  empty
        in   r1, RX
        b    bad
empty:  ld   r1, [r0+MISS]
        addi r1, r1, 1
        st   r1, [r0+MISS]
        b    back

; the message of slot N, into the queues
seal:   st   r7, [r0+L7]
        ld   r1, [r0+HAVE]
        bne  full
        in   r1, BOXES
        andi r1, 0x40
        beq  full
        in   r1, BOX
        st   r1, [r0+WORD]
        ldi  r1, 1
        st   r1, [r0+HAVE]
full:   ld   r1, [r0+LAST]
        shli r1, 1
        ld   r2, [r0+SEQ]
        or   r1, r2
        shli r1, 1
        ld   r2, [r0+HAVE]
        or   r1, r2
        ld   r2, [r0+M0]
        xor  r1, r2
        st   r1, [r0+C0]
        out  r1, TX
        ld   r1, [r0+WORD]
        ld   r2, [r0+M1]
        xor  r1, r2
        st   r1, [r0+C1]
        out  r1, TX
        call keep
        call tagged
        out  r1, TX
        ld   r1, [r0+G0]
        out  r1, TXB
        ld   r1, [r0+G1]
        out  r1, TXB
        out  r2, TXB
        b    back

; write the program of the real message (r2 = 0) or of the other one (0x20) into its engine
load:   st   r7, [r0+L7]
        li   r4, 0x8000
        add  r4, r2
        ld   r5, [r0+F0]
        mov  r3, r5                     ; which wire is alone: 0 to 2
        shri r3, 5
        andi r3, 0xFF
        mov  r1, r3
        shli r1, 1
        add  r3, r1
        shri r3, 8
        mov  r1, r5
        shri r2, 4
        xor  r1, r2
        andi r1, 2                      ; on two wires?
        beq  one
        ld   r5, [r0+F1]
        shli r3, 1
        mov  r2, r5
        shri r2, 1
        andi r2, 1
        add  r3, r2
        addi r3, r3, 3
one:    ldi  r2, WIRES
        add  r3, r2
        ld   r7, [r3]
        st   r7, [r4+8]
        st   r7, [r4+9]
        mov  r3, r5
        shri r3, 2
        andi r3, 1
        or   r1, r3
        mov  r3, r6
        shri r3, 5
        or   r1, r3                     ; number of the program
        addi r3, r1, 1
        shri r3, 1
        andi r3, 4
        st   r3, [r4+10]
        mov  r3, r1
        shli r1, 1
        add  r3, r1
        shli r3, 1
        li   r1, 0x4040
        add  r3, r1
        st   r3, [r0+TAG]
        mov  r1, r5
        shri r1, 13
        addi r1, r1, {fastest}
        st   r1, [r4+3]                 ; clocks to a tick
        mov  r1, r5
        andi r1, 8
        mov  r2, r1
        shli r1, 1
        or   r1, r2
        ldi  r2, 0x60
        or   r1, r2
        shli r1, 5
        st   r1, [r4+5]                 ; order of the bits
        andi r5, 0x11
        mov  r1, r5
        shli r1, 1
        add  r1, r5
        shli r1, 1
        or   r1, r6
        st   r1, [r4+7]                 ; polarities
        mov  r1, r5
        shri r1, 3
        or   r5, r1
        andi r5, 3
        ldi  r1, 3
        xor  r1, r5
        st   r1, [r4+15]                ; all wires high
        mov  r1, r6
        beq  copies
        mov  r1, r4
        shri r1, 3
        andi r1, 4
        ldi  r2, 0x11
        or   r1, r2
        li   r2, 0x8082
        mov  r3, r7
        shri r3, 8
        add  r3, r2
        st   r1, [r3]
        andi r7, 0xFF
        add  r7, r2
        addi r1, r1, -1
        st   r1, [r7]
copies: li   r1, 0xC000
        add  r1, r4
        ldi  r3, TAKE
        ldi  r2, 7
        mov  r4, r6
        beq  taking
        ldi  r3, SEND
        ldi  r2, 4
taking: call copy
        ld   r3, [r0+TAG]
        ldi  r2, {body}
        call copy
        ld   r7, [r0+L7]
        ret
copy:   ld   r4, [r3]
        or   r4, r5                     ; the mark is low whatever the polarity
        ldi  r5, 0
        st   r4, [r1]
        addi r1, r1, 1
        addi r3, r3, 1
        addi r2, r2, -1
        bne  copy
        ret
"""


def round_keys(key):
    """SPECK32/64 (Beaulieu and others, 2013): 22 round keys from four words, the last one first used"""
    *more, k = key
    more = more[::-1]
    out = []
    for i in range(22):
        out.append(k)
        w = (k + (more[0] >> 7 | more[0] << 9) & 0xFFFF) ^ i
        k = (k << 2 | k >> 14) & 0xFFFF ^ w
        more = more[1:] + [w]
    return out


def image(key1, key2, slave, slot, camp=False, fixed=None, believe=False, places=None):
    """(the SRAM, the stores of engines 2 and 3, where the variables are). `fixed`: two words instead of the drawn format, and
`believe`: any tag and any header will do, both for comparison. `places`: a dictionary that gets the address of every name."""
    names = {n: VARS + i for i, n in enumerate(NAMES)}
    data, at = [0] * 44, {}
    for i, (a, b) in enumerate(zip(round_keys(key1), round_keys(key2))):
        data[42 - 2 * i], data[43 - 2 * i] = a, b
    for name, words in (("WIRES", [w | w << 8 for w in range(3)] + [(s + 1 + o) % 3 | (s + 2 - o) % 3 << 8 for s in range(3) for o in (0, 1)]),
                        ("TAKE", assemble(TAKE).words), ("SEND", assemble(SEND).words)):
        at[name] = KEYS + len(data)
        data.extend(words)
    halt, = assemble("halt").words
    bodies = []
    for at_, texts in ((len(assemble(TAKE).words), TAKING), (len(assemble(SEND).words), SENDING)):
        for t in texts:
            words = assemble("nop\n" * at_ + t).words[at_:]
            assert len(words) <= BODY
            bodies += words + [halt] * (BODY - len(words))
    spare = bodies + [halt] * (64 - len(bodies))
    quiet = assemble("nop\n" * (len(bodies) - 32) + QUIET).words[len(bodies) - 32:]
    spare[len(bodies):len(bodies) + len(quiet)] = quiet
    e0, e1, e3 = (R.eng(e, 0) & 0xFF for e in (0, 1, 3))
    ports = dict(STATUS=e0 + R.E_STATUS, FLAGS=e0 + R.E_FLAGS, RX=e0 + R.E_RXFIFO, TX=e0 + R.E_TXFIFO, TXB=e1 + R.E_TXFIFO, GCTRL=0x80,
                 PINS=0x82, PINS1=0x83, PINS2=0x84, TIMER=0xB8, BOX=R.MBOX & 0xFF, BOXES=R.MBOX_STAT & 0xFF, KEYS=KEYS)
    text = FIRMWARE.format(first=0x10000 - SLOT, again=0x10000 - SLOT + 24, wait=(LEAD - 20) // 8, patience=2 * LEAD // 23, synced=0x10000 - SLOT + LEAD + 180,
                           air=(LEAD + 4000) // 8, found=0x10000 - 2 * SLOT + LEAD + 60, round=0x10000 - 4 * SLOT, body=BODY, fastest=2,
                           quiet=0x8000 + e3 + R.E_STATUS, ears=0x8000 + e0 + R.E_STATUS)
    if believe:
        for look, instead in ("sub  r1, r2", "nop"), ("shri r1, 3", "nop"), ("ld   r2, [r0+TAG]\n        xor  r1, r2", "ldi  r1, 0"):
            look += "\n        "
            assert text.count(look + "bne  bad") == 1
            text = text.replace(look + "bne  bad", look + instead)
    space = [".word 0"] * len(NAMES) + [f".word {w}" for w in data]
    code, labels = basm(text.replace(".space", "\n".join(space)), origin=0, consts={**names, **at, **ports})[:2]
    if places is not None:
        places |= {**labels, **names, **at}
    size = len(code)
    ram = code + [0] * (512 - size)
    for n, v in dict(NLO=slot & 0xFFFF, NHI=slot >> 16 << 2, SLAVE=int(slave), LAST=1, CAMP=int(camp), NOWN=slot & 0xFFFF, FIXED=int(fixed is not None),
                     **(dict(F0=fixed[0], F1=fixed[1]) if fixed else {})).items():
        ram[names[n]] = v
    return ram, spare, names, size


if __name__ == "__main__":
    print(image([1, 2, 3, 4], [5, 6, 7, 8], False, 0)[3], "of 512 words")
