"""The chip as the host of an EPP parallel port. See TASK.md; the programs are in data.bit and control.bit.

Everything is laid ready before a command's first edge. From the start of engine 3 until it halts, the host only asks whether it has halted."""
import os

from braavos import regs as R
from braavos.bitasm import assemble

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = {**{f"AD{i}": f"uio{i}" for i in range(8)},
        "nWRITE": "uo0", "nDATASTB": "uo1", "nADDRSTB": "uo2", "nRESET": "uo3", "nWAIT": "ui0", "nINTR": "ui1"}

DATA = assemble(open(os.path.join(HERE, "data.bit")).read())
CONTROL = open(os.path.join(HERE, "control.bit")).read()
ENTRY = {True: DATA.labels["write"], False: DATA.labels["read"]}
SPLIT = [(0, 7), (3, 7), (6, 3)]                # engine e has these bits of a byte: shift, mask
BLOCK = 16                                      # words of memory for each engine, at e * BLOCK
CHANNEL, RUN, TO_MEMORY, IRQ, BUSY = 0x80C0, 1 << 7, 1 << 2, 1 << 3, 1 << 4


def control(count, write, strobe):
    text = CONTROL
    for name, value in (("COUNT1", count - 1), ("WRITE", int(not write)), ("STB", strobe)):
        text = text.replace(name, str(value))
    return assemble(text)


def load(host):
    # the four outputs first: the guards below listen to nWRITE
    host.setup_engine(3, control(1, False, "l0"), div=1, lanecfg=R.lane_cfg({i: {"oe"} for i in range(4)}),
                      lanein0=R.lane_in(R.ui(0), R.ui(0)), lanein1=R.lane_in(R.ui(0), R.ui(0)))
    for pin, lane in enumerate((2, 0, 1, 3)):
        host.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(3, lane))
    for e, (first, _) in enumerate(SPLIT):
        host.write(R.glob(R.GUARD) + e, R.uo(0) | 1 << 5 | 1 << 6 | 0xF << 12)          # nWRITE high: let go
        last = min(first + 2, 7)
        host.setup_engine(e, DATA, div=1, shift=R.shift_cfg(tx_bits=3, rx_bits=3, autopull=False, autopush=True),
                          lanecfg=R.lane_cfg({i: {"oe"} for i in range(3)}),
                          lanein0=R.lane_in(R.uio(first), R.uio(first + 1)), lanein1=R.lane_in(R.uio(last), R.ui(0)))
        for pin in range(first, last + 1):
            host.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(e, pin - first))


def cycles(host, strobe, count, values=None):
    """`count` cycles; gives the bytes read (an empty list after writes), or None after a timeout"""
    write = values is not None
    # the feeder's channels: stop, place in memory, number of words (the fourth word, KEPT, is read only)
    host.write(CHANNEL, [w for e in range(3) for w in (0, e * BLOCK, count, 0)][:-1])
    for e in range(3):
        host.write(R.eng(e, R.E_START), ENTRY[write])
        host.write(R.eng(e, R.E_CTRL), 3)
    if write:
        words = [v >> shift & mask for shift, mask in SPLIT for v in values + [0] * (BLOCK - count)]
        host.write(R.SRAM_BASE, words[:2 * BLOCK + count])
    for e in range(3):
        host.write(CHANNEL + 4 * e, e | RUN | (0 if write else TO_MEMORY))
    host.write(R.BANK_BASE + 3 * R.STORE_WORDS, control(count, write, strobe).words)
    host.write(R.eng(3, R.E_FLAGS), 0x1F)
    host.write(R.eng(3, R.E_CTRL), 3)
    while (status := host.read(R.eng(3, R.E_STATUS))) & BUSY:
        pass
    if not status & IRQ:
        return None
    if write:
        return []
    words = host.read(R.SRAM_BASE, 2 * BLOCK + count)
    return [sum((words[e * BLOCK + k] & mask) << shift for e, (shift, mask) in enumerate(SPLIT)) for k in range(count)]


def do(host, command, *args):
    strobe = "l1" if command.endswith("address") else "l0"
    if command.startswith("write"):
        values = list(args[0]) if command == "write_data" else [args[0]]
        return "timeout" if cycles(host, strobe, len(values), values) is None else "ok"
    got = cycles(host, strobe, args[0] if command == "read_data" else 1)
    return "timeout" if got is None else got if command == "read_data" else got[0]
