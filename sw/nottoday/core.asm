; NOT TODAY: keeps a device alive that sits behind the chip.
;
; The computer talks to one side of the chip (H), the device hangs on the other (D). Every write that the
; device has accepted is kept in a journal. When the device goes silent, hangs the bus or wakes up with an
; empty memory, the chip cuts its power, starts it again, repeats the journal and carries on in the middle of
; the transfer at which it stopped. Meanwhile the computer is held by clock stretching.
;
; Two rules make this exact:
;   1. A byte from the computer is acknowledged only after the device has acknowledged it.
;   2. A byte from the device is handed on only after the device has shown, LATER, that it still has its
;      settings. It shows that with the canary: a value that the chip itself has put into a register that the
;      computer never touches. Whatever broke the device before that moment would have cost it the canary.
;
; The same source serves every chip of the family: names in capitals that are not set here come from chips.py.
; r6 links the wire calls, r7 the ones above them, deeper ones keep their link in memory.
; Every call from daddr upwards returns r1 = 0 and the zero flag when all went well.

        jal r0, boot            ; (a jal that links r0 is a jump to anywhere)
; ---- settings, written by the host before the start
ADDR:   .word 0                 ; address of the device, 7 bits
CREG:   .word 0                 ; canary: its register
CVAL:   .word 0x8000            ; and its value, not the one after a reset. 0x8000: a device without registers
MODE:   .word 1                 ; 1: registers that count up while they are read or written, in any order
                                ; 0: anything else: every write is kept, and repeated as it was
OFF:    .word 1                 ; how long the power stays off, in timer rounds of 1.09 ms
WAKE:   .word 1                 ; how long the device needs after power-up, same unit
PAT:    .word 1                 ; how often to ask a silent device again, a round apart, before cutting its power
TRIES:  .word 5                 ; power cycles before giving up
BEAT:   .word 100               ; look after the device every so many rounds while idle
RESET:  .word 0xFFFF            ; the device's own reset command: register, value (FFFF: none)
KEEP:   .word JBASE             ; end of what the host has put into the journal: the canary, if there is one
LASTN:  .word 1                 ; how much the computer took last time, so how much to fetch at once
JOUR:   .word JBASE             ; begin of the journal: words with 0x100 begin a transaction
BUFP:   .word BUF               ; its end, and bytes on their way to the computer
TS:     .word JBASE             ; where the last transaction begins
JEND:   .word JBASE             ; first free word
; ---- result
SAVES:  .word 0                 ; how often the device was brought back
; ---- memory
PTR:    .word 0                 ; the register that the computer reads next
N:      .word 0
END:    .word 0
IDLE:   .word 0
L1:     .word 0
L2:     .word 0
L3:     .word 0
L4:     .word 0
L5:     .word 0
MASK:   .word 0xFF

; ==== wire calls on the device's side, link r6. Result in r1, minus when nothing came
dbyte:  out r1, D_TX            ; nine bits: byte and acknowledge
        ldi r2, D_BYTE
        b drun
dstop:  ldi r2, D_STOP
        b drun
dstart: ldi r2, D_START
drun:   out r2, D_PC
        ldi r2, D_GO
        out r2, GCTRL
        ldi r2, 2               ; one to two timer rounds
dwait:  waitev D_WAKE           ; the device's engine, or a timer round
        in r1, D_STAT
        andi r1, D_RDY
        bne dgot
        addi r2, r2, -1
        bne dwait
        ldi r2, D_HALT
        out r2, GCTRL
        in r1, D_RX             ; in case it finished just now
        addi r1, r0, -1
        jr r6
dgot:   in r1, D_RX
        jr r6

; ==== START and address (r5: 0 write, 1 read), or one byte. Link r7
daddr:  jal r6, dstart
        addi r1, r1, -1
        bne back                ; somebody holds the data line
        ld r1, [r0+ADDR]
        shli r1, 1
        or r1, r5
dsend:  ld r2, [r0+MASK]
        and r1, r2
        shli r1, 1
        addi r1, r1, 1
        mov r4, r1
        jal r6, dbyte
        xor r1, r4              ; the same byte must come back, with a 0 at its end
        addi r1, r1, -1
back:   ret

; ==== repeat the journal from r3 to END. The last transaction stays open
say:    st r7, [r0+L1]
say1:   ldi r5, 0
        call daddr
        bne leave1
say2:   ld r1, [r0+END]
        sub r1, r3
        beq leave1
        ld r1, [r3]
        call dsend
        bne leave1
        addi r3, r3, 1
        ld r1, [r0+END]
        sub r1, r3
        beq leave1
        ld r1, [r3]
        shri r1, 8
        beq say2
        jal r6, dstop           ; the next word begins another transaction
        b say1

; ==== is it alive, and is it still itself?
canary: st r7, [r0+L1]
        ldi r5, 0
        call daddr
        bne cend
        ld r2, [r0+CVAL]
        bmi cend                ; an acknowledge is all there is to ask for
        ld r1, [r0+CREG]
        call dsend
        bne cend
        ldi r5, 1
        call daddr
        bne cend
        addi r1, r0, -1
        jal r6, dbyte
        shri r1, 1
        ld r2, [r0+CVAL]
        xor r1, r2
cend:   mov r5, r1
        addi r1, r1, 2
        beq cend1
        jal r6, dstop
cend1:  mov r1, r5
leave1: ld r7, [r0+L1]
        or r1, r1
        ret

; ==== bring it back if it needs that, with everything up to r1 in the journal
heal:   ld r1, [r0+JEND]
healto: st r1, [r0+END]
        st r7, [r0+L2]
        ld r1, [r0+PAT]
heal1:  st r1, [r0+L3]
        call canary
        beq leave2
        addi r1, r1, 2
        beq heal0               ; something holds the clock: asking again only takes time
        ldi r1, 0
        jal r6, rounds
        ld r1, [r0+L3]
        addi r1, r1, -1
        bpl heal1
heal0:  ld r1, [r0+TRIES]
heal2:  st r1, [r0+L3]
        ldi r2, D_DARK          ; no power, and no current through the bus lines either
        jal r6, drun
        ld r1, [r0+OFF]
        jal r6, rounds
        jal r6, dstop           ; puts the power back on
        ld r1, [r0+WAKE]
        jal r6, rounds
        ld r3, [r0+JOUR]
        call say
        bne heal3
        jal r6, dstop
        call canary
        beq heal4
heal3:  ld r1, [r0+L3]
        addi r1, r1, -1
        bne heal2
        addi r1, r0, -1
        b leave2
heal4:  ld r1, [r0+SAVES]
        addi r1, r1, 1
        st r1, [r0+SAVES]
        ldi r1, 0
leave2: ld r7, [r0+L2]
        or r1, r1
        ret

rounds: addi r1, r1, 1          ; wait r1 timer rounds, link r6
rnd1:   waitev EV_TIMER
        addi r1, r1, -1
        bne rnd1
        jr r6

; ==== the same in the middle of a write, which is then taken up again where it was
reopen: st r7, [r0+L4]
        ld r1, [r0+TRIES]
ropen0: st r1, [r0+L5]
        ld r1, [r0+TS]
        call healto
        bne ropen1
        ld r3, [r0+TS]
        ld r1, [r0+JEND]
        st r1, [r0+END]
        call say
        beq ropen1
        ld r1, [r0+L5]          ; it died again just now
        addi r1, r1, -1
        bne ropen0
        addi r1, r0, -1
ropen1: ld r7, [r0+L4]
        or r1, r1
        ret

; ==== read the next N bytes into the buffer
fetch:  st r7, [r0+L2]
        st r0, [r0+L3]          ; bytes to skip
        ld r1, [r0+MODE]
        beq fetch1
        ldi r5, 0
        call daddr
        bne leave2
        ld r1, [r0+PTR]
        call dsend
        bne leave2
        b fetch2
fetch1: ld r1, [r0+CVAL]        ; nothing moves the pointer of a device without a canary
        bmi fetch2
        ld r3, [r0+TS]
        ld r1, [r0+JEND]
        st r1, [r0+END]
        call say
        bne leave2
        ld r1, [r0+LASTN]       ; from the beginning again, without what the computer already has
        st r1, [r0+L3]
fetch2: ldi r5, 1
        call daddr
        bne leave2
        ld r5, [r0+N]
        ld r1, [r0+L3]
        add r5, r1              ; r5: still to come
        ld r3, [r0+BUFP]
fetch3: ld r1, [r0+MASK]
        shli r1, 1
        cmpi r5, 1
        bne fetch4
        addi r1, r1, 1          ; the last one is not acknowledged
fetch4: jal r6, dbyte
        shri r1, 1
        st r1, [r3]
        ld r1, [r0+N]
        sub r1, r5
        bmi fetch5
        addi r3, r3, 1
fetch5: addi r5, r5, -1
        bne fetch3
        jal r6, dstop
        call canary             ; rule 2
        b leave2

; ==== the computer's side: words are 0x100 + byte, 1 for START, 0 for STOP
hnack:  ldi r1, 0x80
        b hbit
hack:   ldi r1, 0
hbit:   out r1, H_TX            ; one acknowledge clock, r1: what the line read
        waitev H_EV
        in r1, H_RX
        ldi r2, 2
        and r2, r1
        beq mark                ; a START or a STOP inside this very clock: some computers do that
        andi r1, 1
        ret
hbyte:  ld r1, [r0+MASK]        ; listen to a byte
hsay:   out r1, H_TX
        waitev H_EV
        in r1, H_RX
        mov r2, r1
        shri r2, 8              ; zero flag: no byte, but a START or a STOP
        ret

boot:   call heal               ; plants the canary
        bne boot                ; no device yet
        st r0, [r0+SAVES]
        out r1, MBOX            ; ready

top:    waitev H_WAKE           ; the computer, or a timer round
        in r1, H_STAT
        andi r1, H_RDY
        bne talk
        ld r1, [r0+IDLE]
        addi r1, r1, -1
        st r1, [r0+IDLE]
        bpl top
        ld r1, [r0+BEAT]
        st r1, [r0+IDLE]
        call heal
        b top
talk:   in r1, H_RX
mark:   cmpi r1, 1
        bne top
        call hbyte
        beq mark
        ldi r5, 1
        and r5, r1              ; r5: read
        andi r1, 0xFE
        ld r2, [r0+ADDR]
        shli r2, 1
        sub r1, r2
        beq ours
others: call hnack              ; not for us, or refused: listen until the next START or STOP
        call hbyte
        bne others
        b mark

ours:   or r5, r5
        beq write
        jal r0, read

; ---- the computer writes
write:  ld r1, [r0+JEND]
        ld r2, [r0+TS]
        mov r3, r1
        sub r3, r2
        cmpi r3, 1
        bne write1
        ld r3, [r0+MODE]
        beq write1
        mov r1, r2              ; the last write was a lone register number: no setting
write1: st r1, [r0+TS]
        st r1, [r0+JEND]
        ldi r5, 0
        call daddr
        beq write2
        call reopen
        bne write5
write2: call hack
        call hbyte
        beq write7
        ld r3, [r0+JEND]
        ld r2, [r0+TS]
        sub r2, r3
        beq write3              ; the first byte keeps its 0x100
        andi r1, 0xFF
write3: st r1, [r3]             ; behind the end: it counts only once the device has it
        ldi r1, 3
write4: st r1, [r0+N]
        ld r3, [r0+JEND]
        ld r1, [r3]
        call dsend
        beq write6
        call reopen             ; refused or dead? look, repeat what this write has said so far, try again
        bne write5
        ld r1, [r0+N]
        addi r1, r1, -1
        bne write4              ; else it is alive and does not want this byte
write5: call wend
        b others
write6: addi r3, r3, 1
        ld r1, [r0+BUFP]
        sub r1, r3
        beq write5              ; the journal is full: better an error than a gap in the memory
        st r3, [r0+JEND]
        b write2
write7: st r1, [r0+N]
        call wend
        ld r1, [r0+N]
        b mark

; ---- a write is over
wend:   jal r6, dstop
        ld r3, [r0+TS]
        ld r4, [r0+JEND]
        sub r4, r3              ; r4: its length
        beq wend1
        ld r1, [r3]
        mov r5, r1
        add r1, r4
        addi r1, r1, -1
        st r1, [r0+PTR]
        cmpi r4, 2
        bne wend2
        shli r5, 8              ; is it the device's own reset command?
        ld r1, [r3+1]
        or r5, r1
        ld r1, [r0+RESET]
        xor r1, r5
        bne wend2
        ld r3, [r0+KEEP]        ; then the past no longer counts
        st r3, [r0+TS]
        st r3, [r0+JEND]
wend1:  ret
wend2:  ld r3, [r0+KEEP]        ; registers: a new write replaces the older one to the same place
        ld r1, [r0+MODE]
        beq wend1
wend3:  ld r1, [r0+TS]
        sub r1, r3
        beq wend1
        mov r5, r3
wend4:  addi r5, r5, 1
        ld r1, [r5]
        shri r1, 8
        beq wend4               ; r5: where the next one begins
        mov r1, r5
        sub r1, r3
        sub r1, r4
        bne wend5
        ld r1, [r3]
        ld r2, [r0+TS]
        ld r2, [r2]
        sub r1, r2
        beq wend6
wend5:  mov r3, r5
        b wend3
wend6:  ld r1, [r5]             ; same length, same first register: close the gap
        st r1, [r3]
        addi r3, r3, 1
        addi r5, r5, 1
        ld r1, [r0+JEND]
        sub r1, r5
        bne wend6
        st r3, [r0+JEND]
        sub r3, r4
        st r3, [r0+TS]
        ret

; ---- the computer reads
read:   ld r1, [r0+LASTN]
        bne read0
        ldi r1, 1               ; last time it took none at all
read0:  st r0, [r0+LASTN]
read1:  cmpi r1, BUFLEN
        bcs read2
        ldi r1, BUFLEN
read2:  st r1, [r0+N]
        ld r1, [r0+TRIES]
read3:  st r1, [r0+L4]
        call fetch
        beq read5
        call heal
        bne read4
        ld r1, [r0+L4]
        addi r1, r1, -1
        bne read3
read4:  ld r1, [r0+LASTN]       ; it cannot be saved
        beq rfar
lost:   ldi r1, 0xFF            ; in the middle of a read nobody can say no
        call hsay
        beq rmark
        call hnack
        beq lost
read7:  call hbyte
rmark:  jal r0, mark
rfar:   jal r0, others
read5:  ld r1, [r0+LASTN]
        bne read6
        call hack               ; the address
read6:  ld r3, [r0+BUFP]
read8:  ld r1, [r3]
        call hsay
        beq rmark
        ld r1, [r0+PTR]
        addi r1, r1, 1
        st r1, [r0+PTR]
        ld r1, [r0+LASTN]
        addi r1, r1, 1
        st r1, [r0+LASTN]
        call hnack              ; let go: the computer says whether it wants more
        bne read7
        addi r3, r3, 1
        ld r2, [r0+BUFP]
        ld r5, [r0+N]
        add r2, r5
        sub r2, r3
        bne read8
        mov r1, r5              ; more than last time: twice as much at once
        shli r1, 1
        b read1
; the journal follows, then the buffer
