"""Bit programs and byte programs for the ten protocols of recordings.py. Engine 0 sends, engine 1 listens, both on one wire."""

# ---------------------------------------------------------------- bit programs
# Serial bytes, {n} bits with the parity bit if there is one. {t}: ticks per bit; the wire rests high
TALK = """
.wrap_target
        pull block
        out l0 0 [{w}]
        ld x {last}
bit:    out l0 tsr [{w}]
        jmp x-- bit
        out l0 1 [{w}]
.wrap"""
HEAR = """
.wrap_target
start:  wait fall l0 resync {half}
        jmp pin l0 start            ; a spike
        ld x {last}
        nop {wait}
bit:    in l0 [{w}]
        jmp x-- bit
        in l0                       ; the stop bit: a byte counts when it is over, not one bit earlier
.wrap"""

# The length of a low pulse is the bit, a longer one starts a message; the pause between pulses is always the same. 25 us a tick.
# An engine cannot branch on the bit it is about to send, but on a pin: lane 1 shows it on a spare one.
PULSES_OUT = """
.wrap_target
        wait txavail
        ld x {last}
        out l0 0 [7]
        nop [{sync}]
        out l0 1 [2]
bit:    out l1 tsr
        out l0 0 [2]
        jmp !pin l1 short
        nop [3]                     ; a 1 stays low 100 us longer
short:  out l0 1 [1]
        jmp x-- bit
.wrap"""
PULSES_IN = """
.wrap_target
low:    wait fall l0 resync
        nop [4]
        in l0                       ; after 150 us
        jmp pin l0 low
        nop [1]
        jmp pin l0 low              ; after 250 us
        push                        ; what an odd number of bits left behind, and the start pulse itself
        clr rx
.wrap"""

# Upside down and without a start pulse: 13 high pulses, a 1 twice as long. 18 ticks for a short one, looked at after 24
HIGHS_IN = """
quiet:  ld x 50
q:      jmp pin l0 quiet
        jmp x-- q
        ld y 12
bit:    wait rise l0 resync [7]
        nop [7]
        nop [7]
        in l0
        jmp y-- bit
        jmp quiet
"""
SAME_PERIOD = """
.wrap_target
        wait txavail
        ld x 12
bit:    out l0 1 [3]
        out l0 tsr [3]
        out l0 0 [2]
        jmp x-- bit
        ld x 10
rest:   nop [2]                     ; silence says that a message is over
        jmp x-- rest
.wrap"""
SAME_PAUSE = """
.wrap_target
        wait txavail
        ld x 12
bit:    out l1 tsr
        out l0 1 [7]
        jmp !pin l1 short
        nop [7]
        nop
short:  out l0 0 [2]
        jmp x-- bit
        ld x 20
rest:   nop [2]
        jmp x-- rest
.wrap"""

# ---------------------------------------------------------------- byte programs
HEAD = """
TX = 0x0C
SEEN = 0x2B
RX = 0x2D
VAL = 0x95
FEED = 0x97
MBOX = 0xB0
MSTAT = 0xB1
TIMER = 0xB8
OUT = 448
        b    main
LOST:   .word {lost}
BACK:   .word 0
BACK2:  .word 0
SENT:   .word 0
ME:     .word {me}
FIRST:  .word {first}               ; the timer's start and how often it runs over: the longest pause inside a message
TURNS:  .word {turns}
AFTER10: .word {after10}
BIT:    .word {bit}

get:    ld   r1, [r0+FIRST]         ; r1: the next byte. Silence instead: on at LOST
        out  r1, TIMER
        ld   r2, [r0+TURNS]
g1:     waitev 0x82
        in   r1, SEEN
        andi r1, 0x20
        bne  g2
        addi r2, r2, -1
        bne  g1
        ld   r1, [r0+LOST]
        jr   r1
g2:     in   r1, RX
        andi r1, 0xFF
        jr   r7

put:    st   r7, [r0+BACK]          ; sends r1 and hears it come back: someone else on the wire is noticed
        st   r1, [r0+SENT]
        out  r1, TX
        call get
        ld   r2, [r0+SENT]
        sub  r2, r1
        bne  clash
        ld   r7, [r0+BACK]
        jr   r7
"""

# A board of the washing machine. Messages for us are answered with our number and A, or 7 if the checksum is wrong.
# A word in the mailbox: send what lies in memory at OUT (length, target, ...), up to four times, until the target says A.
WASHER = HEAD + """
BUF = 416
main:   li   r1, frame
        st   r1, [r0+LOST]
quiet:  call get                    ; a message starts after a silence
        b    quiet
frame:  li   r1, frame
        st   r1, [r0+LOST]
        waitev 0x22
        in   r1, SEEN
        andi r1, 0x20
        beq  send
        out  r0, VAL
        in   r1, RX
        andi r1, 0xFF
        cmpi r1, 28
        bcc  quiet                  ; longer than our memory
        li   r4, BUF
        st   r1, [r4]
        out  r1, FEED
        mov  r3, r1
        addi r3, r3, 3
more:   call get
        out  r1, FEED
        addi r4, r4, 1
        st   r1, [r4]
        addi r3, r3, -1
        bne  more
        nop
        nop
        li   r4, BUF
        ld   r5, [r4+1]
        shri r5, 4
        shli r5, 4
        ldi  r3, 0x0A
        in   r2, VAL
        or   r2, r2
        beq  whole
        ldi  r3, 7
whole:  ld   r1, [r0+ME]
        sub  r1, r5
        bne  tell
        ld   r2, [r0+BIT]           ; the asker's last bit has to end first
        out  r2, TIMER
        waitev 0x80
        or   r5, r3
        out  r5, TX
tell:   out  r3, MBOX
        b    quiet

send:   in   r1, MBOX
        ldi  r6, 4
again:  li   r1, noack
        st   r1, [r0+LOST]
        out  r0, VAL
        li   r4, OUT
        ld   r3, [r4]
        addi r3, r3, 2
s1:     ld   r1, [r4]
        addi r4, r4, 1
        out  r1, FEED
        call put
        addi r3, r3, -1
        bne  s1
        in   r5, VAL
        mov  r1, r5
        shri r1, 8
        call put
        mov  r1, r5
        andi r1, 0xFF
        call put
        li   r4, OUT
        ld   r5, [r4+1]
        shri r5, 4
        shli r5, 4
        beq  all
        call get
        addi r5, r5, 0x0A
        sub  r1, r5
        bne  noack
done:   li   r1, 0x100
        out  r1, MBOX
        b    main
all:    ld   r1, [r0+ME]            ; to everybody: the sender answers itself
        addi r1, r1, 0x0A
        call put
        b    done
clash:
noack:  addi r6, r6, -1
        beq  fail
        in   r3, VAL                ; 5 to 8 byte times
        andi r3, 3
        addi r3, r3, 5
n1:     li   r1, 3035
        out  r1, TIMER
        waitev 0x80
        addi r3, r3, -1
        bne  n1
        in   r1, SEEN               ; what came meanwhile is not for us
        andi r1, 0x20
        beq  again
        in   r1, RX
        b    again
fail:   li   r1, 0x1FF
        out  r1, MBOX
        b    main
"""

# The e-bike's display or motor: answers what is asked of it. ANSWERS: command and number of data bytes, the data; 0 ends the list
BIKE = HEAD + """
BUF = 416
ANSWERS = 384
clash:
main:   li   r1, idle
        st   r1, [r0+LOST]
idle:   waitev 2
        in   r1, RX
        andi r1, 0xFF
        cmpi r1, 0x10
        bne  idle
ten:    call get
        cmpi r1, 0x10
        beq  ten
head:   ld   r2, [r0+AFTER10]
        out  r2, VAL
        out  r1, FEED
        mov  r5, r1                 ; r5: target and kind
        ldi  r6, 0
        ldi  r3, 0
        mov  r2, r1
        andi r2, 15
        beq  tail                   ; your turn: nothing follows
        call getd
        out  r1, FEED
        mov  r6, r1                 ; r6: sender and length
        mov  r2, r5
        andi r2, 15
        cmpi r2, 3
        bcc  tail                   ; ping and pong carry nothing
        mov  r3, r6
        andi r3, 15
        addi r3, r3, 1
        li   r4, BUF
body:   call getd
        out  r1, FEED
        st   r1, [r4]
        addi r4, r4, 1
        addi r3, r3, -1
        bne  body
tail:   call get                    ; the one recorded checksum of 10 stands there once, perhaps not shown raw
        out  r1, FEED
        cmpi r1, 0x10
        bne  t1
        li   r2, 535                ; if a second 10 does come, let it pass before we answer
        out  r2, TIMER
        waitev 0x80
        in   r1, SEEN
        andi r1, 0x20
        beq  t1
        in   r1, RX
t1:     nop
        nop
        ldi  r2, 7
        in   r1, VAL
        or   r1, r1
        bne  tell
        ldi  r2, 10
tell:   out  r2, MBOX
        cmpi r2, 10
        bne  idle
        mov  r1, r5
        shri r1, 4
        shli r1, 4
        ld   r2, [r0+ME]
        sub  r1, r2
        bne  idle
        mov  r2, r5
        andi r2, 15
        mov  r1, r6
        shri r1, 4
        shli r1, 4
        cmpi r2, 4
        beq  pong
        cmpi r2, 1
        bne  idle
        li   r4, BUF
        ld   r5, [r4]               ; r5: the command
        li   r4, ANSWERS
find:   ld   r3, [r4]
        or   r3, r3
        beq  found                  ; not in the list: the bare answer
        mov  r2, r3
        shri r2, 8
        andi r3, 15
        sub  r2, r5
        beq  found
        add  r4, r3
        addi r4, r4, 1
        b    find
found:  addi r1, r1, 2
        call begin
        ld   r1, [r0+ME]
        or   r1, r3
        call putd
        mov  r1, r5
        call putd
        or   r3, r3
        beq  end
data:   addi r4, r4, 1
        ld   r1, [r4]
        call putd
        addi r3, r3, -1
        bne  data
end:    nop
        nop
        in   r1, VAL
        call put
        b    idle
pong:   addi r1, r1, 3
        call begin
        ld   r1, [r0+ME]
        call putd
        b    end

begin:  st   r7, [r0+BACK2]
        ld   r2, [r0+BIT]           ; the asker's last bit has to end first
        out  r2, TIMER
        waitev 0x80
        ld   r2, [r0+AFTER10]
        out  r2, VAL
        mov  r6, r1
        ldi  r1, 0x10
        call put
        mov  r1, r6
        ld   r7, [r0+BACK2]
putd:   st   r7, [r0+BACK2]         ; into the checksum and out, 10 twice
        out  r1, FEED
        call put
        cmpi r1, 0x10
        bne  p1
        call put
p1:     ld   r7, [r0+BACK2]
        jr   r7
getd:   st   r7, [r0+BACK2]
        call get
        ld   r7, [r0+BACK2]
        cmpi r1, 0x10
        bne  g3
        call get
        ld   r7, [r0+BACK2]
        cmpi r1, 0x10
        beq  g3
        li   r7, head               ; a single 10 starts a message, whatever was before
g3:     jr   r7
"""

# The air conditioners: a listener that says A or 7 for each message, and a sender that adds the checksum to {n} bytes at OUT
LISTEN = HEAD + """
clash:
main:   li   r1, frame
        st   r1, [r0+LOST]
quiet:  call get
        b    quiet
frame:  waitev 0x22
        in   r1, SEEN
        andi r1, 0x20
        beq  send
        in   r1, RX
        andi r1, 0xFF
{begin}
more:   call get
{step}
        addi r3, r3, -1
        bne  more
{judge}
bad:    ldi  r1, 7
        out  r1, MBOX
        b    quiet
fine:   ldi  r1, 10
        out  r1, MBOX
        b    quiet
send:   in   r3, MBOX
        li   r4, OUT
{start}
s1:     ld   r1, [r4]
        addi r4, r4, 1
{step}
        call put
        addi r3, r3, -1
        bne  s1
{end}
        b    main
"""
SUM = "        add  r5, r1"
LISTENERS = dict(
    lg=dict(begin="        mov  r5, r1\n        ldi  r6, 0\n        ldi  r3, 12",
            step="        add  r5, r6\n        mov  r6, r1",            # the last byte is the sum and stays out of it
            judge="        ldi  r1, 0x55\n        xor  r5, r1\n        sub  r5, r6\n        andi r5, 0xFF\n        beq  fine",
            start="        ldi  r5, 0\n        ldi  r6, 0",
            end="        add  r5, r6\n        ldi  r1, 0x55\n        xor  r1, r5\n        andi r1, 0xFF\n        call put"),
    xye=dict(begin="        mov  r5, r1\n        call get\n        add  r5, r1\n        ldi  r3, 14\n        andi r1, 3\n        bne  more\n        ldi  r3, 30",
             step=SUM, judge="        addi r5, r5, 1\n        andi r5, 0xFF\n        beq  fine",
             start="        ldi  r5, 0",
             end="        ldi  r1, 0xAA\n        sub  r1, r5\n        andi r1, 0xFF\n        call put\n        ldi  r1, 0x55\n        call put"),
    midea=dict(begin="""        li   r2, 0xFFFF
        out  r2, VAL
        out  r1, FEED
        ldi  r3, 4
m1:     call get
        out  r1, FEED
        addi r3, r3, -1
        bne  m1
        mov  r3, r1
        addi r3, r3, 3""",
               step="        out  r1, FEED", judge="        nop\n        nop\n        in   r1, VAL\n        or   r1, r1\n        beq  fine",
               start="        li   r2, 0xFFFF\n        out  r2, VAL",
               end="        in   r5, VAL\n        mov  r1, r5\n        andi r1, 0xFF\n        call put\n        mov  r1, r5\n        shri r1, 8\n        call put"),
)
