"""Pack host writes for the independent symbol engines on BRAAVOS C412/C413."""
from v02_defs import CHIP_ID, SYMBOL_BASE, SYMBOL_CMD, csr_addr


def load_symbols(bank, bits, phases, *, idle=0, pins=1, chip_id=CHIP_ID):
    """Return (bus address, words) pairs; configure the pin crossbar separately.

    phases[bit] holds one or two (pin levels, duration in clocks) entries.
    A fractional duration is rounded to 1/256 clock. The hardware carries the
    remainder across the stream, starting with zero at arm. Bit 0 is sent first.
    """
    if bank not in range(4) or pins not in (1, 2, 3) or idle not in range(4):
        raise ValueError("Invalid symbol bank, output claim or idle pin levels")
    bits = tuple(bits)
    capacities = {0xC412: 8192, 0xC413: 4096}
    if chip_id not in capacities:
        raise ValueError("Unknown symbol-bank chip ID")
    capacity = capacities[chip_id]
    if not 1 <= len(bits) <= capacity or any(bit not in (0, 1) for bit in bits):
        raise ValueError(f"A bank needs 1 to {capacity} binary symbols")
    if len(phases) != 2 or len(phases[0]) not in (1, 2) or len(phases[0]) != len(phases[1]):
        raise ValueError("Define one or two phases for each symbol")
    dual = len(phases[0]) == 2
    levels = 0
    durations = [0] * 4
    for bit, pattern in enumerate(phases):
        for phase, (level, clocks) in enumerate(pattern):
            if level not in range(4) or not 1 <= clocks <= 1 + 65535 / 256:
                raise ValueError("Invalid pin levels or phase duration")
            entry = 2 * bit + phase
            levels |= level << (2 * entry)
            durations[entry] = round(clocks * 256) - 256
    words = [sum(bit << offset for offset, bit in enumerate(bits[i:i + 16]))
             for i in range(0, len(bits), 16)]
    base = csr_addr(SYMBOL_BASE + bank * 8)
    config = pins | (idle << 2) | (int(dual) << 4)
    return [(0x5000 + bank * 512, words), (base, [config, len(bits)-1, levels]),
            (base + 4, durations)]


def launch_symbols(banks, threads=0):
    """One write starts the selected banks and VLIW threads together."""
    if banks not in range(16) or threads not in range(16):
        raise ValueError("Use a four-bit mask for banks and threads")
    return csr_addr(SYMBOL_CMD), banks | threads << 8
