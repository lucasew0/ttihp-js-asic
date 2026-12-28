"""Firmware: a debug port onto the chip itself. An ordinary SWD debugger reads and writes everything that the SPI host can: registers,
bit programs, memory. Byte address = 2 x the chip's word address, so 0x00000 is the SRAM, 0x08000 the bit programs and 0x10000 the
registers; both 32-bit and 16-bit accesses work. Engines 0 to 2 and the byte-engine carry the port, engine 3 is free for the program that
is to be debugged. Grown out of the target in test/test_swd.py; bit programs unchanged."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

import test_cores  # noqa: E402,F401  (paths)
import test_swd as fw  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from protocols import swd  # noqa: E402

DPIDR = 0x00001001                      # DPv1, no maker
IDR = 0x00010001                        # a memory access port, no maker

PORT = """
CTRL  = 0x00
SHIFT = 0x05
FIFO  = 0x0D
RESET = 0x2D
TX    = 0x4C
        li   r7, idle
locked: waitev 0x02                 ; silent until a line reset
        in   r1, RESET
        in   r1, FIFO
        in   r1, FIFO
        in   r1, FIFO
        in   r1, FIFO
ready:  ld   r1, [r0+S8]
        out  r1, SHIFT
        ldi  r1, 3
        out  r1, CTRL
        jr   r7                     ; what is left to do after the last transfer
idle:   ld   r3, [r0+TABLE]         ; after damaged data another table, which refuses most requests
        li   r7, idle
        waitev 0x01
        in   r1, FIFO
        mov  r2, r1
        andi r2, 0x1E
        shli r2, 1
        add  r2, r3
        ld   r6, [r2]
        sub  r6, r1
        bne  locked                 ; not a valid request
        ld   r5, [r2+2]
        ld   r6, [r5]
        out  r6, TX                 ; ACK: this one is urgent
        ld   r6, [r2+1]
        out  r6, SHIFT
        st   r1, [r0+REQ]
        ld   r6, [r2+3]
        jr   r6
h_refuse: waitev 0x01
        in   r1, FIFO
        b    ready
; ---- the target sends: ignore our own bits
h_ap:   li   r7, p_ap
h_read: ld   r6, [r5+1]
        out  r6, TX
        ld   r6, [r5+2]
        out  r6, TX
        waitev 0x01
        in   r1, FIFO
        ld   r1, [r0+S16]
        out  r1, SHIFT
        waitev 0x01
        in   r1, FIFO
        waitev 0x01
        in   r1, FIFO
        b    ready
; ---- the probe sends: r3 low half, r4 high half, r5 parity bit
h_abort: li  r7, p_abort
        b    h_write
h_ctrl: li   r7, p_ctrl
        b    h_write
h_sel:  li   r7, p_sel
        b    h_write
h_apw:  li   r7, p_apw
        b    h_write
h_none: li   r7, p_none
h_write: ld  r6, [r0+S16]
        ld   r5, [r0+S1]
        waitev 0x01
        out  r6, SHIFT
        in   r1, FIFO
        waitev 0x01
        in   r3, FIFO
        waitev 0x01
        out  r5, SHIFT
        in   r4, FIFO
        waitev 0x01
        in   r5, FIFO
        b    ready
; ---- after the transfer
check:  st   r7, [r0+BACK]          ; returns only if the parity is right
        call parity
        ld   r7, [r0+BACK]
        sub  r2, r5
        bne  bad
        ret
bad:    ldi  r1, 0x80               ; WDATAERR
        st   r1, [r0+STICKY]
        li   r1, REFUSALS
        st   r1, [r0+TABLE]
        b    status
p_none: call check
        b    idle2
p_abort: call check
        andi r3, 8                  ; WDERRCLR
        beq  idle2
        st   r0, [r0+STICKY]
        li   r1, RECORDS
        st   r1, [r0+TABLE]
        b    status
idle2:  li   r1, idle
        jr   r1
p_ctrl: call check                  ; power-up requests are granted at once
        li   r1, 0x0F00
        and  r3, r1
        li   r1, 0x5000
        and  r4, r1
        mov  r1, r4
        shli r1, 1
        or   r4, r1
        st   r3, [r0+CTRLLO]
        st   r4, [r0+CTRLHI]
status: ld   r3, [r0+CTRLLO]
        ld   r4, [r0+CTRLHI]
        ld   r1, [r0+STICKY]
        or   r3, r1
        li   r5, W_CTRL
        b    pack
p_sel:  call check                  ; SELECT: r2 = 0 for the first four AP registers, 4 for the last four, 8 for none
        ldi  r2, 8
        shri r4, 8
        bne  s1
        andi r3, 0xF0
        cmpi r3, 0xF0
        bne  s2
        ldi  r2, 4
s2:     cmpi r3, 0
        bne  s1
        ldi  r2, 0
s1:     st   r2, [r0+SEL]
        b    idle2
p_ap:   ldi  r3, 0
        ldi  r4, 0
        ld   r2, [r0+SEL]
        cmpi r2, 8
        beq  give
        call which
        cmpi r1, 3
        beq  fetch
        shli r1, 1
        li   r2, APREGS
        add  r2, r1
        ld   r3, [r2]
        ld   r4, [r2+1]
give:   li   r5, W_RDBUFF           ; the next AP read returns it
; three words of an answer from r4:r3
pack:   call parity
        shli r2, 11
        mov  r1, r4
        shri r1, 5
        or   r2, r1
        st   r2, [r5+2]
        mov  r1, r4
        andi r1, 0x1F
        shli r1, 7
        mov  r2, r3
        shri r2, 9
        or   r1, r2
        st   r1, [r5+1]
        shli r3, 3
        ldi  r1, 1
        or   r3, r1
        li   r1, 0xFFF
        and  r3, r1
        st   r3, [r5]
        b    idle2
fetch:  call place
        ld   r3, [r2]
        mov  r4, r3
        ldi  r5, 2
        cmpi r1, 1
        beq  f1
        ld   r4, [r2+1]
        ldi  r5, 4
f1:     call step
        b    give
p_apw:  call check
        ld   r2, [r0+SEL]
        cmpi r2, 0
        bne  idle3
        call which
        cmpi r1, 0
        beq  w_csw
        cmpi r1, 1
        beq  w_tar
        cmpi r1, 3
        bne  idle3
        call place                  ; DRW
        cmpi r1, 1
        beq  w_half
        st   r3, [r2]
        st   r4, [r2+1]
        ldi  r5, 4
        b    w1
w_half: ld   r5, [r0+TAR]           ; which half of the word
        andi r5, 2
        beq  w2
        mov  r3, r4
w2:     st   r3, [r2]
        ldi  r5, 2
w1:     call step
idle3:  li   r1, idle
        jr   r1
w_tar:  st   r3, [r0+TAR]
        st   r4, [r0+TARHI]
        b    idle3
w_csw:  mov  r1, r3
        andi r1, 7
        cmpi r1, 1                  ; 16 bits, otherwise 32
        beq  c1
        ldi  r1, 2
c1:     andi r3, 0x30               ; count up, or not
        beq  c2
        ldi  r3, 0x10
c2:     or   r1, r3
        ldi  r3, 0x40
        or   r1, r3
        st   r1, [r0+CSW]
        b    idle3
; r1 = which of the AP registers (r2: the bank)
which:  ld   r1, [r0+REQ]
        shri r1, 3
        andi r1, 3
        add  r1, r2
        ret
; r2 = the chip's address, r1 = 1 for 16 bits
place:  ld   r2, [r0+TAR]
        shri r2, 1
        ld   r1, [r0+TARHI]
        shli r1, 15
        or   r2, r1
        ld   r1, [r0+CSW]
        andi r1, 7
        ret
step:   ld   r1, [r0+CSW]
        andi r1, 0x10
        beq  s3
        ld   r1, [r0+TAR]
        add  r1, r5
        st   r1, [r0+TAR]
s3:     ret
; parity of r4:r3 in r2
parity: mov  r2, r3
        xor  r2, r4
        mov  r1, r2
        shri r1, 8
        xor  r2, r1
        mov  r1, r2
        shri r1, 4
        xor  r2, r1
        mov  r1, r2
        shri r1, 2
        xor  r2, r1
        mov  r1, r2
        shri r1, 1
        xor  r2, r1
        andi r2, 1
        ret
"""

VARS = "S8 S16 S1 TABLE STICKY REQ BACK SEL CTRLLO CTRLHI CSW CSWHI TAR TARHI X0 X1 DRW DRWHI F0 F1 CFG CFGHI BASE BASEHI IDLO IDHI".split()


def image():
    fixed = {n: i + 1 for i, n in enumerate(VARS)}
    fixed["APREGS"] = fixed["CSW"]
    base = 1 + len(VARS)
    names = ("RECORDS", "REFUSALS", "W_CTRL", "W_RDBUFF")
    size = len(assemble(PORT, origin=base, consts={**fixed, **dict.fromkeys(names, 0)})[0])
    at, where, data = base + size, {}, []

    def put(name, words):
        where[name] = at + len(data)
        data.extend(words)
    for name, v in (("W_DPIDR", DPIDR), ("W_CTRL", 0), ("W_ZERO", 0), ("W_RDBUFF", 0)):
        put(name, fw.answer(v))
    put("W_WRITE", [swd.OK | 0xFF8])
    put("W_REFUSE", [swd.FAULT | 0xFF8])
    where["RECORDS"] = at + len(data)
    where["REFUSALS"] = where["RECORDS"] + 64
    code, labels = assemble(PORT, origin=base, consts={**fixed, **{n: where[n] for n in names}})
    assert len(code) == size
    for n in range(32):
        ap, rd, addr = n & 1, n >> 1 & 1, (n >> 2 & 3) << 2
        if n >= 16 and (ap or (rd, addr) not in ((1, swd.DP_DPIDR), (1, swd.DP_CTRL), (0, swd.DP_ABORT))):
            data += [swd.request(ap, rd, addr), fw.rx_shift(5), where["W_REFUSE"], labels["h_refuse"]]
        elif rd:
            source = "W_RDBUFF" if ap or addr == swd.DP_RDBUFF else {swd.DP_DPIDR: "W_DPIDR", swd.DP_CTRL: "W_CTRL"}.get(addr, "W_ZERO")
            data += [swd.request(ap, rd, addr), fw.rx_shift(6), where[source], labels["h_ap" if ap else "h_read"]]
        else:
            h = "h_apw" if ap else {swd.DP_ABORT: "h_abort", swd.DP_CTRL: "h_ctrl", swd.DP_SELECT: "h_sel"}.get(addr, "h_none")
            data += [swd.request(ap, rd, addr), fw.rx_shift(5), where["W_WRITE"], labels[h]]
    v = dict.fromkeys(VARS, 0)
    v.update(S8=fw.rx_shift(8), S16=fw.rx_shift(16), S1=fw.rx_shift(1), TABLE=where["RECORDS"], CSW=0x42, CSWHI=0x2300,
             BASE=0xFFFF, BASEHI=0xFFFF, IDLO=IDR & 0xFFFF, IDHI=IDR >> 16)
    return [0x8000 | (base - 1)] + [v[n] for n in VARS] + code + data


if __name__ == "__main__":
    print(len(image()), "of 512 words")
