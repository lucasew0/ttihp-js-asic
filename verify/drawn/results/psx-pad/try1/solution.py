"""The chip as a digital pad on the controller port of the PlayStation.

Engine 0 follows an exchange and sends on DAT, engine 1 makes the /ACK pulse when engine 0 asks for one on uo0
(heard inside the chip). The answer lies in the chip's memory: 5A41h, then the buttons as one word of 16 bits.
Engine 0 asks for both words at every fall of ATT; a feeder channel (LOOK) brings them. The byte-engine is not used.
"""
from braavos import regs as R
from braavos.bitasm import assemble

PINS = {"ATT": "ui0", "CLK": "ui1", "CMD": "ui2", "DAT": "uio0", "ACK": "uio1"}

ANSWER = 0x100                  # place of the answer in memory, a ring of 4 words
BUTTONS = ANSWER + 1

# One tick is 12 clocks, 0.2 us. Lane 0: hears CLK, drives DAT. Lane 1: hears ATT, drives the request to engine 1 (low).
# Lane 2: hears CMD. A guard starts the program again from the top whenever ATT rises.
PAD = """
.wrap_target
start:  set l0=1 l1=1           ; let go of everything
        wait fall l1            ; ATT falls: an exchange begins
        undo tx                 ; what an exchange that was broken off has left behind
        clr reflex rx
        push                    ; an empty word, 0: bring me the answer from place 0 on
        ld x 7
first:  wait rise l0 resync     ; byte 1, DAT stays let go
        in l2
        jmp x-- first
        jmp !reflex start       ; not 01h (slot 0): keep still until ATT falls again
        clr reflex
        ld y 3                  ; four bytes to send
        jmp ack
next:   jmp !reflex start       ; byte 2 was not 42h (slot 1). After that the hit stays for bytes 3 and 4
ack:    nop [7]                 ; /ACK falls about 5.5 us after the last rise of CLK
        nop [6]
        set l1=0 [2]
        set l1=1
        ld x 7
bit:    wait fall l0 resync
        out l0 tsr              ; 0.25 us after the fall
        wait rise l0 resync
        in l2
        jmp x-- bit
        nop [6]                 ; the last bit stays for 1.8 us after the rise
        set l0=1
        jmp y-- next
.wrap                           ; byte 5: no /ACK, and wait for the next fall of ATT
"""

# One tick is 30 clocks, 0.5 us. Lane 0 drives ACK, lane 1 hears the request.
ACK = """
.wrap_target
        wait fall l1 resync side 0      ; the side-set comes as the wait ends, some clocks after the request
        nop [6]
        out l0 1                        ; 4 us later
.wrap
"""


def load(host):
    host.write(ANSWER, [0x5A41, 0xFFFF, 0xFFFF, 0xFFFF])
    host.setup_engine(0, assemble(PAD), div=12,
                      shift=R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=True, rx_lsb=False, autopull=True, autopush=False),
                      lanecfg=R.lane_cfg({0: {"od", "oe"}, 1: {"oe"}}),
                      lanein0=R.lane_in(R.ui(1), R.ui(0)), lanein1=R.lane_in(R.ui(2)))
    host.setup_engine(1, assemble(ACK), div=30,
                      lanecfg=R.lane_cfg({0: {"od", "oe"}}), lanein0=R.lane_in(0, R.LOOP_UO(0)), sscfg=0)
    # The last 8 bits received, the first one highest: 01h reads 80h after 8 bits, 42h reads 42h after 16
    host.write(R.eng(0, R.E_REFLEX), R.reflex(8, 0xFF, 0x80, 1) + R.reflex(16, 0xFF, 0x42, 1))
    # ATT (ui0) high: lanes 0 and 1 of engine 0 let go, and its program starts again
    host.write(R.glob(R.GUARD) + 0, R.ui(0) | 1 << 5 | 1 << 6 | 1 << 8 | 0b0011 << 12)
    # Feeder channel 0: a word from engine 0 is a place in the ring of 4 words; two words go back to engine 0
    host.write(0x80C1, [ANSWER, 2])
    host.write(0x80C0, 0 | 1 << 4 | 1 << 7 | 1 << 10 | 0 << 11)
    host.write(R.glob(R.G_PINSEL) + R.uio(0), [R.pinsel(0, 0), R.pinsel(1, 0)])
    host.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 1))
    host.write(R.glob(R.G_CTRL), 0b0011)


def do(host, command, *args):
    if command == "set_buttons":
        host.write(BUTTONS, args[0] & 0xFFFF)
        return None
    raise ValueError(command)
