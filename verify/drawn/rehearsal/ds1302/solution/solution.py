"""The chip as a DS1302. Four engines and the byte-engine keep the contents and talk; the host is needed only for its own four commands."""
import os
from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

PINS = {"CE": "ui0", "SCLK": "ui1", "IO": "uio0"}
CE, SCLK, IO, GATE = R.ui(0), R.ui(1), R.uio(0), R.uo(0)

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = 0x100                                   # the ring of 256 words in which a command looks up its answer
CLOCK, CLOCK_BURST = TABLE + 0x80, TABLE + 0x9F
RAM, RAM_BURST, RAM_BURST_REST = TABLE + 0xE0, TABLE + 0xFF, TABLE       # the ring goes round after the first burst word
BURST_WORDS = 17                                # 31 bytes and one more word for the pulse that may follow
ENGINE_GATE, ENGINE_ANSWER, ENGINE_WRITE = 1, 2, 3
FEEDER = 0xC0


def _text(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read()


GATE_PROG, ANSWER_PROG, WRITE_PROG = (assemble(_text(n)) for n in ("gate.bit", "answer.bit", "write.bit"))
STORE_PROG, _ = byte_assemble(_text("store.byte"))
assert len(STORE_PROG) <= TABLE


def _guard(pin, level, lanes, restart=False):
    return pin | level << 5 | 1 << 6 | int(restart) << 8 | lanes << 12


def _pairs(b):
    b = b + [0] * (len(b) % 2)
    return [b[i] | b[i + 1] << 8 for i in range(0, len(b), 2)]


def load(host):
    host.write(0, STORE_PROG)
    host.write(TABLE, [0] * 256)
    host.setup_engine(ENGINE_GATE, GATE_PROG, div=1, shift=R.shift_cfg(rx_bits=8, rx_lsb=True, autopull=False, autopush=True),
                      lanecfg=R.lane_cfg({3: {"oe"}}), lanein0=R.lane_in(SCLK, IO), lanein1=R.lane_in(CE, 0), sscfg=3)
    host.setup_engine(ENGINE_ANSWER, ANSWER_PROG, div=1, shift=R.shift_cfg(tx_bits=16, tx_lsb=True, autopull=True, autopush=False),
                      lanecfg=R.lane_cfg({1: {"oe"}}), lanein0=R.lane_in(GATE, IO), lanein1=R.lane_in(CE, 0))
    host.setup_engine(ENGINE_WRITE, WRITE_PROG, div=1, shift=R.shift_cfg(rx_bits=9, rx_lsb=True, autopull=False, autopush=True),
                      lanecfg=R.lane_cfg({3: {"inv_in"}}), lanein0=R.lane_in(SCLK, IO), lanein1=R.lane_in(CE, CE))
    host.write(R.glob(R.G_PINSEL) + GATE, R.pinsel(ENGINE_GATE, 3))
    host.write(R.glob(R.GUARD) + ENGINE_GATE, _guard(CE, 0, 1 << 3, restart=True))      # CE low: the gate shows 1
    host.write(R.glob(R.GUARD) + ENGINE_ANSWER, _guard(GATE, 1, 1 << 1))                # the gate is 1: IO is free
    host.write(R.glob(R.GUARD) + ENGINE_WRITE, _guard(CE, 0, 0, restart=True))
    host.write(R.glob(R.G_PINSEL) + IO, R.pinsel(ENGINE_ANSWER, 1))
    # channel 0: the command is a place in the table, the word there goes to the answering engine; channel 1 sends the words behind it
    host.write(R.glob(FEEDER) + 1, [TABLE, BURST_WORDS])
    host.write(R.glob(FEEDER), ENGINE_GATE | 7 << 4 | 1 << 7 | 1 << 10 | ENGINE_ANSWER << 11)
    host.write(R.glob(R.G_CTRL), 1 << ENGINE_GATE | 1 << ENGINE_ANSWER | 1 << ENGINE_WRITE | 1 << 8 | 1 << 10 | 1 << 11)


def do(host, command, *args):
    if command == "set_clock":
        b = list(args[0])
        host.write(CLOCK, b)
        host.write(CLOCK_BURST, _pairs(b[:8]))
    elif command == "set_ram":
        b = list(args[0])
        host.write(RAM, b + _pairs(b)[:1])
        host.write(RAM_BURST_REST, _pairs(b)[1:])
    elif command == "get_clock":
        return [w & 0xFF for w in host.read(CLOCK, 9)]
    elif command == "get_ram":
        return [w & 0xFF for w in host.read(RAM, 31)]
    else:
        raise ValueError(command)
