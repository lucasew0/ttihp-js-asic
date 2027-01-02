"""SHT1x controller: engine 0 does the whole exchange (engine0.bit), the host starts it and checks the checksum."""
import os

from braavos import regs as R
from braavos.bitasm import assemble

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = {"SCK": "uo0", "DATA": "uio0"}

MEASURE_HUMIDITY = 0x05
RUN, RESTART = 1, 2                                     # E_CTRL
ST_RUN = 1 << 4                                         # E_STATUS
ACK, LEAVE = 0, 1                                       # ninth bit of a word


def load(host):
    with open(os.path.join(HERE, "engine0.bit")) as f:
        program = assemble(f.read())
    host.write(R.eng(0, R.E_PC), 0b1101)                # SCK low, DATA let go, before any pin is connected
    host.setup_engine(0, program, div=8,
                      shift=R.shift_cfg(tx_bits=9, rx_bits=9, tx_lsb=False, rx_lsb=False, autopull=False, autopush=True),
                      lanecfg=R.lane_cfg({0: {"od"}, 1: {"oe"}}),
                      lanein0=R.lane_in(R.uio(0), R.uo(0)),
                      sscfg=1)                          # side-set drives lane 1
    host.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 1))
    host.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(0, 0))


def checksum(data):
    """What the sensor sends: CRC-8, x^8 + x^5 + x^4 + 1, start 0, then the register in reverse order"""
    c = 0
    for byte in data:
        for i in range(7, -1, -1):
            differ = (c >> 7 ^ byte >> i) & 1
            c = (c << 1 & 0xFF) ^ (0x31 if differ else 0)
    return int(f"{c:08b}"[::-1], 2)


def measure(host):
    for byte, ninth in ((MEASURE_HUMIDITY, LEAVE), (0xFF, ACK), (0xFF, ACK), (0xFF, LEAVE)):
        host.write(R.eng(0, R.E_TXFIFO), byte << 1 | ninth)
    host.write(R.eng(0, R.E_CTRL), RUN | RESTART)
    while True:
        host.sleep_us(200)
        status = host.read(R.eng(0, R.E_STATUS))
        if not status & ST_RUN:
            break
    words = [host.read(R.eng(0, R.E_RXFIFO)) for _ in range(status >> 11 & 7)]
    if words[0] & 1:
        return "no acknowledge"
    first, second, check = (w >> 1 & 0xFF for w in words[1:4])
    if check != checksum([MEASURE_HUMIDITY, first, second]):
        return "crc wrong"
    return first << 8 | second


def do(host, command, *args):
    if command == "measure":
        return measure(host)
    raise ValueError(command)
