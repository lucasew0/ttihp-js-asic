"""Take the programs out of the tests, so that what stands here is what was tested.

    python examples/make.py            write the folders and README.md again
    python examples/make.py --check    say whether they are up to date

Each test's own set-up runs against a host that only writes down what it is told, up to the moment the chip is started. Nothing is
simulated here; the tests themselves are in test/ and verify/cores/. Needs `pip install -r test/requirements.txt`."""

import os
import sys
from unittest.mock import MagicMock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "sw"), os.path.join(ROOT, "test"), os.path.join(ROOT, "verify"), os.path.join(ROOT, "verify", "fuzz"),
                os.path.join(ROOT, "verify", "cores")]

import cocotb  # noqa: E402
cocotb.test = cocotb.parametrize = lambda *a, **k: (lambda f: f)
cocotb.start_soon = lambda c: c.close()

import braavos_host  # noqa: E402
from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

# folder, (test file, function, arguments), what the chip is, what was tried, who judges besides our own models
UART, I2C = "[verilog-uart](https://github.com/alexforencich/verilog-uart), sigrok", "[verilog-i2c](https://github.com/alexforencich/verilog-i2c), sigrok"
ROLES = [
    ("uart", ("test", "test_uart_loopback"), "UART, sending on one engine and receiving on another", "115.4 kbaud to 3.75 Mbaud, 8 data bits", UART),
    ("spi-controller", ("test", "test_spi_controller_mode0"), "SPI controller", "mode 0, 3.75 MHz", "[verilog_spi](https://github.com/janschiefer/verilog_spi), sigrok"),
    ("spi-target", ("test_cores", "test_spi_target"), "SPI target", "mode 0, 2 MHz", "[spi-master](https://github.com/nandland/spi-master), sigrok"),
    ("i2c-controller", ("test_cores", "test_i2c_controller"), "I2C controller that waits for a target which stretches the clock", "about 370 kHz", I2C),
    ("i2c-target", ("test", "test_i2c_target_reflex_ack"), "I2C target that acknowledges its own address and no other", "about 400 kHz", I2C),
    ("usb-sniffer", ("test_usb_ls", "test_usb_listen"), "Low-speed USB: writes down every packet", "1.5 Mbit/s, sender up to 1.5 % off", ""),
    ("usb-mouse", ("test_usb_ls", "test_usb_device_enumerates"), "Low-speed USB: a mouse that a host enumerates", "1.5 Mbit/s",
     "[usb_hid_host](https://github.com/nand2mario/usb_hid_host), sigrok"),
    ("ethernet-sniffer", ("test_eth10", "test_eth_listen", {"payload": 46}), "10BASE-T: writes down whole frames", "10 Mbit/s, edges up to 8 ns early or late", ""),
    ("ethernet-sender", ("test_eth10", "test_eth_send", {"payload": 0}), "10BASE-T: sends frames from its memory", "10 Mbit/s", ""),
    ("ethernet-arp", ("test_eth10", "test_eth_arp_station"), "10BASE-T: a station that answers ARP requests for its address", "10 Mbit/s", ""),
    ("can-sniffer", ("test_can", "test_can_listen", {"bitrate": 500_000, "ppm": 0}), "CAN 2.0: writes down every bit of every frame", "500 kbit/s and 1 Mbit/s", ""),
    ("can-sender", ("test_can", "test_can_send", {"bitrate": 500_000}), "CAN 2.0: sends frames, and backs off when another node wins", "500 kbit/s and 1 Mbit/s", "sigrok"),
    ("can-node", ("test_can", "test_can_node_emulates_an_ecu", {"bitrate": 500_000}), "CAN 2.0: a car's engine controller that acknowledges and answers",
     "500 kbit/s and 1 Mbit/s", "[FPGA-CAN](https://github.com/WangXuan95/FPGA-CAN) at 500 kbit/s, sigrok"),
    ("jtag-sniffer", ("test_jtag", "test_jtag_listen", {"tck_mhz": 5}), "JTAG: writes down every clock", "1 and 5 MHz", ""),
    ("jtag-target", ("test_jtag", "test_jtag_target"), "JTAG target: IDCODE, BYPASS and a register of its own", "200 kHz; 500 also passed, 600 failed", "sigrok"),
    ("jtag-probe", ("test_jtag", "test_jtag_probe", {"tck_mhz": 3}), "JTAG probe", "1 and 3 MHz", "[OpenCores TAP](https://github.com/freecores/jtag), sigrok"),
    ("swd-sniffer", ("test_swd", "test_swd_listen", {"khz": 5000}), "Serial Wire Debug: writes down every clock", "1 and 5 MHz", ""),
    ("swd-target", ("test_swd", "test_swd_target"), "SWD target: a debug port that a probe identifies and powers up", "400 kHz; 700 also passed, 850 failed", "sigrok"),
    ("swd-probe", ("test_swd", "test_swd_probe", {"khz": 5000}), "SWD probe", "1 and 5 MHz", "[OpenDAP](https://github.com/Wren6991/OpenDAP), sigrok"),
    ("ps2-sniffer", ("test_ps2", "test_ps2_listen"), "PS/2: writes down both directions", "10 to 16.7 kHz", ""),
    ("ps2-keyboard", ("test_ps2", "test_ps2_keyboard"), "PS/2 keyboard with its commands", "10 to 16.7 kHz", "[OpenCores ps2](https://github.com/freecores/ps2)"),
    ("ps2-host", ("test_ps2", "test_ps2_host"), "PS/2 host: takes keys, sends commands", "10 to 16.7 kHz", ""),
]


class Started(Exception):
    pass


class Tape(braavos_host.Host):
    def __init__(self):
        super().__init__(MagicMock())
        self.writes = []

    async def write(self, addr, words):
        words = [words] if isinstance(words, int) else list(words)
        self.writes.append((addr, words))
        ctrl = [R.eng(e, R.E_CTRL) for e in range(4)]
        if addr == R.glob(R.G_CTRL) and words[0] or addr in ctrl and words[0] & 1:
            raise Started

    async def read(self, addr, n=1):
        raise AssertionError("a read before the start")


class Board(MagicMock):
    """verify/cores drives its chip without `await`"""
    def setup_engine(self, *a, **k):
        try:
            self.tape.setup_engine(*a, **k).send(None)
        except StopIteration:
            pass

    def write(self, addr, words):
        try:
            self.tape.write(addr, words).send(None)
        except StopIteration:
            pass


def capture(module, function, args=None):
    """What the test writes before it starts the chip, and the program texts that went into it"""
    m, tape, texts = __import__(module), Tape(), []

    async def reset(*_):
        return tape

    async def nothing(*_, **__):
        pass

    def bits(text, origin=0):
        p = assemble(text, origin)
        texts.append((text, {}, p.words))
        return p

    def code(text, origin=0, consts=None):
        words, labels = basm(text, origin=origin, consts=consts)
        texts[:] = [t for t in texts if t[0] is not text]               # some tests assemble twice, first for the length only
        texts.append((text, dict(consts or {}), words))
        return words, labels

    def bench(*_, **__):
        b = Board()
        b.tape = tape
        return b
    stubs = dict(reset=reset, ClockCycles=nothing, until=nothing, Recorder=MagicMock(), OpenDrain=MagicMock(), UsbBus=MagicMock(), CanBus=MagicMock(),
                 now=lambda: 0, assemble=bits, basm=code, bench=bench)
    old = {n: getattr(m, n) for n in stubs if hasattr(m, n)}
    for n in old:
        setattr(m, n, stubs[n])
    try:
        r = getattr(m, function)(*[MagicMock()] * (module != "test_cores"), **args or {})
        r.send(None)
    except Started:
        return tape.writes, texts
    finally:
        for n, v in old.items():
            setattr(m, n, v)
    raise AssertionError(function + " did not start the chip")


def tidy(text):
    lines = [x.rstrip() for x in text.strip("\n").splitlines()]
    return "\n".join(lines) + "\n"


def settings(e, words):
    """The engine's ten settings from START on, in words"""
    names = ("START", "WRAP", "DIV_INT", "DIV_FRAC", "SHIFT", "CODE", "LANECFG", "LANEIN0", "LANEIN1", "SSCFG")
    div = words[2] + (words[3] & 255) / 256
    return (f"; Engine {e}, one tick is {div:g} clock{'s' * (div != 1)} of 60 MHz. Settings (docs/registers.md):\n; "
            + " ".join(f"{n}={w:#x}" for n, w in zip(names, words)) + "\n")


def files():
    out, rows = {}, []
    for folder, (module, function, *args), what, tried, judge in ROLES:
        writes, texts = capture(module, function, *args)
        image, engines, count = [], {}, [0, 0]
        for addr, words in writes:
            image.append(f"{addr:04x}: " + " ".join(f"{w:04x}" for w in words))
            for e in range(4):
                if addr == R.eng(e, R.E_START) and len(words) == 10:
                    engines[e] = words
        where = "verify/cores/test_cores.py" if module == "test_cores" else f"test/{module}.py"
        head = f"; {what}\n; Tested by {function} in {where}\n"
        for text, consts, words in texts:
            e = next((e for e in range(4) if (R.BANK_BASE + R.STORE_WORDS * e, words) in writes), None)
            if e is None:                                                   # a program for the byte-engine
                name = "program.byte"
                body = head + "".join(f"{k} = {v:#x}\n" for k, v in consts.items()) + tidy(text)
                assert basm(body, origin=next(o for o in range(64) if basm(text, origin=o, consts=consts)[0] == words))[0] == words
                count[1] += len(words)
            else:
                name, body = f"engine{e}.bit", head + settings(e, engines[e]) + tidy(text)
                assert assemble(body).words == words
                count[0] += len(words)
            out[f"{folder}/{name}"] = body
        out[f"{folder}/load.txt"] = f"# {what}\n# One SPI write per line: 0x02, the address, then the words. The last one starts the chip.\n" + "\n".join(image) + "\n"
        rows.append(f"| [`{folder}`]({folder}) | {what} | {tried} | {count[0] or ''} | {count[1] or ''} | [{function}](../{where}) | {judge} |")
    out["README.md"] = README.replace("ROWS", "\n".join(rows))
    return out


README = """<!-- Written by examples/make.py. Change that file, not this one. -->
# Example programs, one folder for each protocol and role

| Folder | The chip is | Tried at | Instructions of the bit-engines | of the byte-engine | Test | Judge that we did not write |
|---|---|---|---|---|---|---|
ROWS

Where the last column is empty, the judge is our own model of the protocol in [`test/protocols`](../test/protocols), written from the standard and
checked against published packets, zlib and sigrok. All of it ran in simulation, not on hardware.

Each folder holds

- `engineN.bit`: the program of a bit-engine, with its settings,
- `program.byte`: the program of the byte-engine, if the role needs one,
- `load.txt`: everything the host writes over SPI before the chip runs, one write per line, tables and settings included.

Assemble one, or change it first:

    cd sw
    python -m braavos ../examples/uart/engine0.bit           # a listing
    python -m braavos ../examples/uart/engine0.bit --c       # a C array for the host's firmware

The programs are taken out of the tests by `python examples/make.py`, so what stands here is what was tested; `--check` says whether that still holds.
45 more protocols are in [`verify/heldout`](../verify/heldout), and a whole exchange from specification to checked wave in
[`demos/1-spec-to-wire`](../demos/1-spec-to-wire).
"""


def main():
    new = files()
    if "--check" in sys.argv:
        bad = [n for n, t in new.items() if not os.path.exists(os.path.join(HERE, n)) or open(os.path.join(HERE, n)).read() != t]
        sys.exit("out of date: " + ", ".join(bad) if bad else print(f"{len(new)} files are what the tests use"))
    for n, t in new.items():
        os.makedirs(os.path.dirname(os.path.join(HERE, n)), exist_ok=True)
        with open(os.path.join(HERE, n), "w") as f:
            f.write(t)
    print(f"{len(new)} files written")


if __name__ == "__main__":
    main()
