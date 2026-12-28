"""Sample programs without the faults that the errata sheets describe. The ones they replace are in test/test.py and cores/firmware.py."""

# Eight ticks to a bit. A start bit has to stay low for its first half; the usual program looks at it once, in the middle, and takes the
# end of a glitch in the stop bit for the start.
UART_RX = """
.wrap_target
start:  wait fall l0 resync
        jmp pin l0 start
        jmp pin l0 start
        jmp pin l0 start
        jmp pin l0 start
        ld x 7
bit:    nop [5]
        in l0                   ; middle of each data bit
        jmp x-- bit
.wrap
"""

# As in cores/firmware.py, but the STOP waits for SCL as every other bit does: the target may stretch the clock after its last ACK
I2C_CONTROLLER = """
        wait txavail
        set l0=0 [7]            ; START
        set l1=0 [7]
byte:   pull
        ld x 8
bit:    out l0 tsr [7]          ; SDA changes while SCL is low
        set l1=1
        wait high l1            ; the target may hold SCL low
        nop [3]
        in l0 [3]
        set l1=0 [3]
        jmp x-- bit
        jmp txavail byte
        set l0=0 [7]
        set l1=1
        wait high l1
        nop [7]
        set l0=1                ; STOP
        halt
"""
