"""Programs for the chip that the cocotb tests do not have: SPI target and I2C controller."""

# Mode 0, most significant bit first. The reply must be queued before the frame begins.
SPI_TARGET = """
bit:    out l3 tsr              ; MISO changes while SCK is low
        wait rise l0
        in l1
        wait fall l0
        jmp bit
"""

# One transfer: START, every queued byte, STOP. A FIFO word is the byte and its ACK bit (1 lets go),
# most significant bit first; the same nine bits come back as they were on the line.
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
        set l1=1 [7]
        set l0=1                ; STOP
        halt
"""
