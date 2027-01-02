"""The chip as an OpenTherm master. Engine 0 sends (send.bit), engine 1 samples SOUT (sample.bit), the byte-engine does the rest (master.byte).
The host writes two words for a command, waits for the interrupt pin and reads two words."""
import os

from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = {"MOUT": "uo0", "SOUT": "ui0"}


def text(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read()


SEND, SAMPLE = assemble(text("send.bit")), assemble(text("sample.bit"))
MASTER, _ = byte_assemble(text("master.byte"))


def load(host):
    shift = R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=True, autopush=True)
    host.setup_engine(0, SEND, div=30000, shift=shift, lanecfg=R.lane_cfg({0: {"oe"}}))     # 500 us
    host.write(R.eng(0, R.E_PC), 0)                                     # the lanes are high after reset: low, before the pin shows lane 0
    host.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    host.setup_engine(1, SAMPLE, div=1200, shift=shift, lanein0=R.lane_in(R.ui(0)))         # 20 us
    host.write(R.SRAM_BASE, MASTER)
    host.write(R.glob(R.G_CTRL), 0x0103)


READ, WRITE = 0, 1
RESULTS = {0: "BAD-ANSWER", 1: "NO-ANSWER", 4: "ACK", 5: "ACK", 6: "DATA-INVALID", 7: "UNKNOWN-DATAID"}


def do(host, command, *args):
    kind, ident, value = {"status": lambda flags: (READ, 0, flags << 8),
                          "control_setpoint": lambda value: (WRITE, 1, value),
                          "boiler_temperature": lambda: (READ, 25, 0)}[command](*args)
    host.write(R.glob(R.MBOX), kind << 12 | ident)
    host.write(R.glob(R.MBOX), value)
    give_up = host.now_us() + 1_000_000                                 # the chip needs 290 ms at most
    while not host.irq():
        if host.now_us() > give_up:
            raise RuntimeError("the chip doesn't answer")
        host.sleep_us(200)
    what = RESULTS[host.read(R.glob(R.MBOX))]
    value = host.read(R.glob(R.MBOX))
    host.write(R.glob(R.HOST_IRQ), 0)
    return what, value if what == "ACK" else None
