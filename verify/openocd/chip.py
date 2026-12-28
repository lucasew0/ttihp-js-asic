"""The simulated chip as a debug target for OpenOCD, the program that people really debug chips with.

OpenOCD (unchanged; fetch.sh, as SWD over a socket is newer than 0.12.0) moves the pins through its remote_bitbang driver, a character per change over a socket. Each
change is followed by half a clock period of simulated time. OpenOCD does not know that the target is a simulation, and nobody
here wrote it."""

import os
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

import test_cores as cores  # noqa: E402
import test_jtag as jtag_fw  # noqa: E402
import test_swd as swd_fw  # noqa: E402
import port  # noqa: E402
from lib.board import Host, R, run  # noqa: E402


OPENOCD = os.environ.get("OPENOCD", os.path.join(HERE, "ip", "bin", "openocd"))


class Target:
    """ui[0] SWCLK, uio[0] SWDIO with a pull-up."""
    khz, wires, flip = swd_fw.TARGET_KHZ, "swd", 0

    def __init__(self, image=None):
        self.b = b = cores.bench_chip()
        self.dio, self.line, self.log = None, 1, []              # what the probe drives; the wire; its level at each rising edge
        b.every_clock.append(self._wire)
        self.start(image)
        b.clock(200)

    def start(self, image):
        b, f = self.b, swd_fw
        lanes = dict(lanein0=R.lane_in(R.ui(f.SWCLK), R.uio(f.SWDIO)))
        b.setup_engine(f.RX, f.assemble(f.TARGET_RX), div=1, shift=f.rx_shift(8), **lanes)
        b.setup_engine(f.DETECT, f.assemble(f.TARGET_RESET), div=1, shift=R.shift_cfg(autopush=False), **lanes)
        b.setup_engine(f.TX, f.assemble(f.TARGET_TX), div=1, shift=R.shift_cfg(tx_bits=12, autopush=False), lanecfg=R.lane_cfg({1: {"od"}}), **lanes)
        b.write(R.glob(R.G_PINSEL) + R.uio(f.SWDIO), R.pinsel(f.TX, 1))
        b.write(R.SRAM_BASE, image or f.target_image(0x2BA01477, 0x24770011))
        b.write(R.glob(R.G_CTRL), 0x107)

    def _wire(self, s):
        chip = 0 if s.uio_oe & ~s.uio_out & 1 else 1
        self.line = chip & (1 if self.dio is None else self.dio) ^ self.flip
        s.uio_in = 0xFE | self.line

    def do(self, c):
        """One character of the protocol; returns the answer, if there is one."""
        half = round(3e4 / self.khz)
        if c in "Oo":
            self.dio = (self.dio if self.dio is not None else 1) if c == "O" else None
        elif c == "c":
            return str(self.line)
        elif c in "defg":
            v = ord(c) - ord("d")
            if self.dio is not None:
                self.dio = v & 1
            if v >> 1 and not self.b.ui & 1:
                self.log.append(self.line)
            self.b.ui = self.b.ui & ~1 | v >> 1
            self.b.clock(half)


class Tap:
    """ui[0] TCK, ui[1] TMS, ui[2] TDI, uo[0] TDO."""
    khz, wires = jtag_fw.TAP_KHZ, "jtag"

    def __init__(self):
        self.b = b = cores.bench_chip()
        f = jtag_fw
        self.log = []
        b.setup_engine(0, f.assemble(f.TAP_IN), div=1, shift=R.shift_cfg(rx_bits=2, autopull=False),
                       lanein0=R.lane_in(R.ui(f.TCK), R.ui(f.TMS)), lanein1=R.lane_in(R.ui(f.TDI)))
        b.setup_engine(1, f.assemble(f.TAP_OUT), div=1, shift=R.shift_cfg(tx_bits=1, autopush=False), lanecfg=R.lane_cfg({1: {"oe"}}), lanein0=R.lane_in(R.ui(f.TCK)))
        b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(1, 1))
        b.write(R.SRAM_BASE, f.tap_image(f.IDCODE, 0x5AA5))
        b.write(R.glob(R.G_CTRL), 0x103)
        b.clock(500)

    def do(self, c):
        if c == "R":
            return str(self.b.sim.uo_out & 1)
        if c in "01234567":
            v = int(c)
            tck, tms, tdi = v >> 2, v >> 1 & 1, v & 1
            self.b.ui = tck << jtag_fw.TCK | tms << jtag_fw.TMS | tdi << jtag_fw.TDI
            self.b.clock(round(3e4 / self.khz))


def openocd(target, commands, config="", limit=120):
    """Run OpenOCD against `target`. `commands`: after start-up. Returns (exit status, its output)."""
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]
    text = ["adapter driver remote_bitbang", f"remote_bitbang port {port}", "remote_bitbang host 127.0.0.1", f"transport select {target.wires}",
            "gdb_port disabled", "tcl_port disabled", "telnet_port disabled", config]
    args = [a for t in text + [commands] if t for a in ("-c", t)]
    p = subprocess.Popen([OPENOCD, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    server.settimeout(10)
    try:
        s = server.accept()[0]
        s.settimeout(limit)
        while True:
            data = s.recv(4096)
            if not data:
                break
            out = ""
            for c in data.decode():
                if c == "Q":
                    break
                out += target.do(c) or ""
            if out:
                s.sendall(out.encode())
        s.close()
    except (TimeoutError, ConnectionError):
        pass
    finally:
        server.close()
    try:
        text = p.communicate(timeout=20)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        text = p.communicate()[0] + "\n(killed)"
    return p.returncode, text


JTAG = "jtag newtap chip cpu -irlen 4 -expected-id 0x1c401a5b"
SWD = "swd newdap chip cpu -expected-id 0x%08x; dap create chip.dap -chain-position chip.cpu"
MEMORY = "; target create chip.mem mem_ap -dap chip.dap -ap-num 0"


class Port(Target):
    """The debug port onto the chip itself (port.py). `damage`: numbers of the clocks in which the data line has the opposite level."""

    def __init__(self, khz=400, damage=()):
        self.khz, self.damage = khz, set(damage)
        super().__init__(port.image())

    def do(self, c):
        if c in "de":                                           # the whole clock is wrong, for both sides
            self.flip = len(self.log) in self.damage
        return super().do(c)

    def ask(self, *commands):
        """Runs commands of OpenOCD; returns (did all work, what they printed, everything)."""
        run = "; ".join(f"echo {{> }}; echo [{c}]" for c in commands)
        code, text = openocd(self, f"init; {run}; echo {{> }}; shutdown", SWD % port.DPIDR + MEMORY)
        return code == 0, [x.strip() for x in text.split("> \n")[1:-1]], text


def as_commands(setup):
    """What `setup(board)` would write over the host's SPI port, as commands for the debugger."""
    out = []

    class Paper(Host):
        async def write(self, addr, words):
            words = [words] if isinstance(words, int) else words
            out.append(f"chip.mem write_memory {2 * addr:#x} 16 {{{' '.join(map(str, words))}}}")

    class Desk:
        host = Paper(None)

        def write(self, addr, words):
            run(self.host.write(addr, words))

        def setup_engine(self, *a, **k):
            run(self.host.setup_engine(*a, **k))
    setup(Desk())
    return out


if __name__ == "__main__":
    ok, said, _ = Port().ask("chip.dap info 0", "mdw 0 8", "mdh 0x10100 4")
    print(ok, *said, sep="\n")
