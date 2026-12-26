"""Small host-loadable programs for the 60 MHz paired VLIW top."""
from v02_asm import V02Asm


def uart_receiver():
    program = V02Asm()
    program.wait("PIN_0", arg=0)
    # One issue per half bit. First data sample is three slots after START.
    program.insn()
    program.insn()
    for _ in range(8):
        program.insn(rx="SAMP_L0")
        program.insn()
    program.jpin(0, 0, "end")  # reject a low stop bit
    program.insn(rx="PUSH")
    program.label("end")
    return program.halt()


def spi_exchange():
    program = V02Asm()
    program.insn(tx="PULL", ss="L3_0")
    for _ in range(8):
        program.insn(tx="TSR", ss="L1_0")
        program.insn(rx="SAMP_L2", ss="L1_1")
    program.insn(rx="PUSH", ss="L1_0")
    return program.halt(ss="L3_1")


def i2c_write():
    program = V02Asm()
    program.insn(tx="C0", ss="L1_1")  # START
    program.insn(ss="L1_0")
    for _ in range(2):  # address+W and one data byte, both supplied by FIFO
        program.insn(tx="PULL")
        for _ in range(8):
            program.insn(tx="TSR")
            program.insn(ss="L1_1")
            program.insn(ss="L1_0")
        program.insn(tx="C1")
        program.insn(ss="L1_1")
        program.insn(ss="L1_0", rx="SAMP_L0")
    program.insn(tx="C0")
    program.insn(ss="L1_1")
    return program.halt(tx="C1", rx="PUSH")


def lsb_bits(value, width):
    return [(value >> i) & 1 for i in range(width)]


def usb_in(address, endpoint):
    token = lsb_bits(address, 7) + lsb_bits(endpoint, 4)
    crc = 31
    for bit in token:
        feedback = (crc ^ bit) & 1
        crc = (crc >> 1) ^ (0x14 if feedback else 0)
    packet = lsb_bits(0x80, 8) + lsb_bits(0x69, 8) + token + lsb_bits(crc ^ 31, 5)
    program = V02Asm()
    level, ones = 1, 0
    for bit in packet:
        if not bit:
            level ^= 1
        program.insn(tx="DIFF_J" if level else "DIFF_K", oe="DIFF_DRV")
        ones = ones + 1 if bit else 0
        if ones == 6:
            level ^= 1
            program.insn(tx="DIFF_J" if level else "DIFF_K")
            ones = 0
    program.insn(tx="SE0")
    program.insn(tx="SE0")
    program.insn(tx="DIFF_J")
    program.insn(oe="DIFF_HIZ")
    program.wait("PIN_0", arg=0)  # first K of SYNC; capture remaining seven and PID
    for _ in range(15):
        program.insn(rx="SAMP_L0")
    return program.halt(rx="PUSH")


def can_base_data(identifier, payload):
    def msb(value, width):
        return list(reversed(lsb_bits(value, width)))
    if not 0 <= identifier <= 0x7ff or len(payload) > 8:
        raise ValueError("Expected a classical CAN base-format data frame")
    body = [0] + msb(identifier, 11) + [0, 0, 0] + msb(len(payload), 4)
    for byte in payload:
        body.extend(msb(byte, 8))
    crc = 0
    for bit in body:
        feedback = (crc >> 14) ^ bit
        crc = ((crc << 1) & 0x7fff) ^ (0x4599 if feedback else 0)
    program = V02Asm()
    last, run = None, 0
    for bit in body + msb(crc, 15):
        program.insn(tx="C1" if bit else "C0")
        run = run + 1 if last == bit else 1
        last = bit
        if run == 5:
            last ^= 1
            program.insn(tx="C1" if last else "C0")
            run = 1
    program.insn(tx="C1")  # CRC delimiter
    program.insn(tx="C1")  # release ACK slot
    program.insn(rx="SAMP_L0")  # sample at the end of ACK
    for _ in range(7):
        program.insn(tx="C1")
    return program.halt(rx="PUSH")
