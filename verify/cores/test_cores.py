"""The chip talks to protocol cores that other people wrote, and sigrok reads the same wires.

Nothing on the far side of the wires comes from this project: the cores are in cores/ip (fetch.sh)
and the decoders are sigrok's. The chip's firmware is the one that the cocotb tests use."""

import contextlib
import os
import tempfile

import cocotb
import pytest

# The cocotb tests are read for their firmware only; their test decorators are not needed
cocotb.test = lambda *a, **k: (lambda f: f)
cocotb.parametrize = lambda *a, **k: (lambda f: f)

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R, run  # noqa: E402  (also makes test/ importable)

import test as basic  # noqa: E402
import test_can as can_fw, test_jtag as jtag_fw, test_ps2 as ps2_fw, test_swd as swd_fw, test_usb_ls as usb_fw  # noqa: E401,E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from firmware import I2C_CONTROLLER, SPI_TARGET  # noqa: E402
from protocols import jtag, sigrok, swd  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
IP = os.path.join(HERE, "ip")


def bench(top, cores, defines=(), **inputs):
    # The bench holds all protocols, so each build keeps only its own module
    text = open(os.path.join(HERE, "bench.v")).read()
    head, *modules = text.split("\nmodule ")
    mine = next(m for m in modules if m.startswith(top + " "))
    d = os.path.join(tempfile.gettempdir(), "verify-bench")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, top + ".v")
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(head + "\nmodule " + mine.split("endmodule")[0] + "endmodule\n")
    os.replace(tmp, path)
    if not os.path.exists(os.path.join(d, "timescale.v")):       # included by the OpenCores JTAG TAP
        with open(tmp, "w") as f:
            f.write("`timescale 1ns/1ps\n")
        os.replace(tmp, os.path.join(d, "timescale.v"))
    return Board(CHIP + [path] + [os.path.join(IP, c) for c in cores], top, defines, **inputs)


def bench_chip():
    """The chip alone; ui[4:0] are driven through `host.set_input`."""
    return Board(CHIP, TOP, uio_in=0xFF, ena=1)


@contextlib.contextmanager
def borrowed(module, board, **stubs):
    """Let a cocotb test module's set-up functions run on this board."""
    async def reset(_):
        return board.host

    async def clock_cycles(_, n, *a):
        board.clock(n)
    class Dut:
        clk = None
    new = dict(reset=reset, ClockCycles=clock_cycles, **stubs)
    old = {n: getattr(module, n) for n in new if hasattr(module, n)}
    for n, v in new.items():
        setattr(module, n, v)
    try:
        yield Dut()
    finally:
        for n, v in old.items():
            setattr(module, n, v)


def merged(board, *names):
    """Several recorded wires as one waveform of tuples."""
    times = sorted({t for n in names for t, _ in board.waves[n]})
    out, now_, at = [], [board.waves[n][0][1] for n in names], [0] * len(names)
    for t in times:
        for i, n in enumerate(names):
            w = board.waves[n]
            while at[i] < len(w) and w[at[i]][0] <= t:
                now_[i] = w[at[i]][1]
                at[i] += 1
        out.append((t, tuple(now_)))
    return out


def decode(board, names, stack, annotation, idle, rate=20e6):
    return sigrok._run(merged(board, *names), list(names), stack, annotation, idle, rate)


def collect(board, valid, data):
    """Everything that a core hands over with a one-clock valid signal."""
    got = []
    board.every_clock.append(lambda s: got.append(getattr(s, data)) if getattr(s, valid) else None)
    return got


# ---------------------------------------------------------------------------------------------
# UART: verilog-uart
# ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("bit", [16, 64, 520])
def test_uart(bit):
    """Both directions at once. A bit is 16 clocks (3.75 Mbaud) up to 520 (115.4 kbaud)."""
    b = bench("bench_uart", ["uart/rtl/uart.v", "uart/rtl/uart_tx.v", "uart/rtl/uart_rx.v"], prescale=bit // 8)
    got, errors = collect(b, "rx_valid", "rx_data"), collect(b, "frame_error", "frame_error")
    b.record(tx=lambda s: s.wire_tx, rx=lambda s: s.wire_rx)
    b.setup_engine(0, assemble(basic.UART_TX), div=bit // 2, shift=R.shift_cfg(tx_bits=8, autopull=False, autopush=False),
                   lanecfg=R.lane_cfg({0: {"oe"}}))
    b.setup_engine(1, assemble(basic.UART_RX), div=bit // 2, shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False),
                   lanein0=R.lane_in(R.ui(0)))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    b.clock(4 * bit)
    b.write(R.glob(R.G_CTRL), 0b0011)
    b.clock(12 * bit)
    got.clear(), errors.clear()                     # the line was low before the chip was set up
    there, back = [0x55, 0x00, 0xFF, 0xA3], [0x80, 0x01, 0x7E, 0xC4]
    t = b.ns
    b.write(R.eng(0, R.E_TXFIFO), there[0])
    b.write(R.eng(0, R.E_TXFIFO), there[1])
    b.write(R.eng(0, R.E_TXFIFO), there[2])
    b.write(R.eng(0, R.E_TXFIFO), there[3])
    for v in back:
        b.sim.tx_data, b.sim.tx_valid = v, 1
        b.until(lambda s: s.tx_ready, 20 * bit)
        b.clock()
        b.sim.tx_valid = 0
        b.clock()
    b.clock(60 * bit)
    assert (got, errors) == (there, [])
    assert [b.read(R.eng(1, R.E_RXFIFO)) for _ in back] == back
    assert b.read(R.eng(1, R.E_STATUS)) & 7 == 0
    for wire, sent in (("tx", there), ("rx", back)):
        b.waves[wire] = [(t, 1)] + [e for e in b.waves[wire] if e[0] > t]
        seen = decode(b, [wire], f"uart:rx={wire}:baudrate={round(60e6 / bit)}:format=hex", "uart=rx-data", 1, 60e6)
        assert [int(x, 16) for x in seen] == sent, wire


# ---------------------------------------------------------------------------------------------
# SPI: Jan Schiefer's verilog_spi as target, nandland's SPI_Master as controller
# ---------------------------------------------------------------------------------------------

def spi_seen(b):
    lines = decode(b, ("clk", "mosi", "miso", "cs"), "spi:clk=clk:mosi=mosi:miso=miso:cs=cs", "spi=mosi-data:miso-data",
                   (0, 0, 0, 1))
    return sorted(int(x, 16) for x in lines)


def test_spi_controller():
    b = bench("bench_spi_slave", [f"spi-slave/{f}.v" for f in ("spi_module", "pos_edge_det", "neg_edge_det")])
    b.setup_engine(3, assemble(basic.SPI_CONTROLLER), div=4, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 3: {"oe"}}), lanein1=R.lane_in(R.ui(0), 0))
    for pin, lane in ((1, 0), (2, 1), (3, 3)):
        b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(3, lane))
    b.write(R.glob(R.G_CTRL), 0b1000)
    b.clock(100)
    b.record(clk=lambda s: s.wire_clk, mosi=lambda s: s.wire_mosi, miso=lambda s: s.wire_miso, cs=lambda s: s.wire_cs)
    mosi, miso, got, back = [0x9F, 0x00, 0xA5, 0xFF], [0x11, 0xC2, 0x7E, 0x80], [], []
    for there, reply in zip(mosi, miso):
        b.sim.tx_data = reply
        b.write(R.eng(3, R.E_TXFIFO), there)
        b.clock(400)
        got.append(b.sim.rx_data)
        back.append(b.read(R.eng(3, R.E_RXFIFO)))
    assert (got, back) == (mosi, miso)
    assert spi_seen(b) == sorted(mosi + miso)


def test_spi_target():
    b = bench("bench_spi_master", ["spi-master/Verilog/source/SPI_Master_With_Single_CS.v",
                                   "spi-master/Verilog/source/SPI_Master.v"])
    got = collect(b, "rx_valid", "rx_data")
    b.setup_engine(0, assemble(SPI_TARGET), div=1, shift=R.shift_cfg(tx_lsb=False, rx_lsb=False),
                   lanecfg=R.lane_cfg({3: {"oe"}}), lanein0=R.lane_in(R.ui(0), R.ui(1)))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 3))
    b.write(R.glob(R.G_CTRL), 1)
    b.record(clk=lambda s: s.wire_clk, mosi=lambda s: s.wire_mosi, miso=lambda s: s.wire_miso, cs=lambda s: s.wire_cs)
    mosi, miso, back = [0x9F, 0x00, 0xA5, 0xFF], [0x11, 0xC2, 0x7E, 0x80], []
    for v in miso:
        b.write(R.eng(0, R.E_TXFIFO), v)
    b.sim.tx_count = len(mosi)
    for v in mosi:
        b.until(lambda s: s.tx_ready, 1000)
        b.sim.tx_data, b.sim.tx_valid = v, 1
        b.clock()
        b.sim.tx_valid = 0
        b.clock()
    b.clock(600)
    back = [b.read(R.eng(0, R.E_RXFIFO)) for _ in mosi]
    assert (got, back) == (miso, mosi)
    assert spi_seen(b) == sorted(mosi + miso)


# ---------------------------------------------------------------------------------------------
# I2C: verilog-i2c
# ---------------------------------------------------------------------------------------------

def i2c_bench(**inputs):
    b = bench("bench_i2c", ["i2c/rtl/i2c_master.v", "i2c/rtl/i2c_slave.v"], prescale=38, **inputs)      # 60 MHz / 4 / 38
    b.record(scl=lambda s: s.wire_scl, sda=lambda s: s.wire_sda)
    return b


def i2c_seen(b):
    return decode(b, ("scl", "sda"), "i2c:scl=scl:sda=sda", "i2c=addr-data", (1, 1))


def test_i2c_target():
    """The chip at 0x50 acknowledges a write to it and leaves one to 0x51 alone."""
    b = i2c_bench()
    b.setup_engine(2, assemble(basic.I2C_TARGET), div=1, shift=R.shift_cfg(rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({1: {"od"}}), lanein0=R.lane_in(R.uio(1), R.uio(0)))
    b.write(R.eng(2, R.E_REFLEX), R.reflex(count=8, mask=0xFE, match=0x50 << 1, value=0))
    b.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(2, 1))
    b.write(R.glob(R.G_CTRL), 0b0100)
    missed = collect(b, "missed_ack", "missed_ack")
    s = b.sim
    got = []
    for address, missing in ((0x50, 0), (0x51, 1), (0x50, 0)):
        missed.clear()
        s.m_tx_data, s.m_tx_valid = 0x3C, 1
        s.cmd_address, s.cmd_start, s.cmd_write, s.cmd_stop, s.cmd_valid = address, 1, 1, 1, 1
        b.until(lambda s: s.cmd_ready, 1000)
        b.clock()
        s.cmd_valid = 0
        b.clock(10)
        b.until(lambda s: not s.m_busy, 20000)
        s.m_tx_valid = 0
        b.clock(1000)
        # A controller that is not acknowledged still sends the byte, which nobody acknowledges either
        assert bool(missed) == bool(missing), hex(address)
        while b.read(R.eng(2, R.E_STATUS)) & 0x20:
            got.append(b.read(R.eng(2, R.E_RXFIFO)))
    assert got == [0xA0, 0x3C, 0xA2, 0xA0, 0x3C], [hex(x) for x in got]
    text = i2c_seen(b)
    assert text.count("Address write: 50") == 2 and text.count("Address write: 51") == 1 and text.count("Data write: 3C") >= 2, text


def test_i2c_controller():
    """The chip writes to and reads from a target that stretches the clock whenever it has no data yet."""
    b = i2c_bench(target_address=0x2A, target_on=1)
    received = collect(b, "t_rx_valid", "t_rx_data")
    b.setup_engine(1, assemble(I2C_CONTROLLER), div=30 // 4, shift=R.shift_cfg(tx_bits=9, rx_bits=9, tx_lsb=False, rx_lsb=False, autopull=False),
                   lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(0), R.uio(1)))
    b.write(R.eng(1, R.E_PC), 0b0011)
    for pin in (0, 1):
        b.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(1, pin))

    def transfer(words):
        b.write(R.eng(1, R.E_START), 0)
        for w in words:
            b.write(R.eng(1, R.E_TXFIFO), w)
        b.write(R.eng(1, R.E_CTRL), 3)
        b.until(lambda s: not s.wire_scl, 2000, "START")
        b.clock(20000)
        assert b.sim.wire_scl and b.sim.wire_sda, "the bus is not free"
        return [b.read(R.eng(1, R.E_RXFIFO)) for _ in words]

    assert transfer([0x2A << 2 | 1, 0xDE << 1 | 1, 0x01 << 1 | 1]) == [0x2A << 2, 0xDE << 1, 0x01 << 1]
    assert received == [0xDE, 0x01]
    assert transfer([0x2B << 2 | 1]) == [0x2B << 2 | 1], "acknowledged by nobody"
    # This core moves SDA together with its release of SCL and takes a rise of both for a STOP, so the
    # bytes that it is late with begin with a 0
    late = [0x43, 0x5A]

    def feed(s):
        if feed.taken:                                          # at the edge that has just passed
            s.t_tx_valid = 0
            late.pop(0)
            feed.at = b.n + 700
        elif late and b.n > feed.at:
            s.t_tx_data, s.t_tx_valid = late[0], 1
        s.settle()
        feed.taken = s.t_tx_ready and s.t_tx_valid
    feed.taken = 0
    feed.at = b.n + 5000
    b.every_clock.append(feed)
    assert transfer([(0x2A << 1 | 1) << 1 | 1, 0xFF << 1, 0xFF << 1 | 1]) == [(0x2A << 1 | 1) << 1, 0x43 << 1, 0x5A << 1 | 1]
    text = i2c_seen(b)
    assert [t for t in text if ":" in t] == ["Address write: 2A", "Data write: DE", "Data write: 01", "Address write: 2B",
                                             "Address read: 2A", "Data read: 43", "Data read: 5A"], text


# ---------------------------------------------------------------------------------------------
# CAN: WangXuan95's FPGA-CAN
# ---------------------------------------------------------------------------------------------

def test_can():
    """The chip as a car's engine controller: the core's frame is acknowledged and answered, and the core
    acknowledges the chip's frame."""
    from protocols import can
    b = bench("bench_can", ["can/RTL/can_top.v", "can/RTL/can_level_packet.v", "can/RTL/can_level_bit.v"])
    frames, data = [], []

    def receive(s):
        if s.rx_valid:
            data.append(s.rx_data)
            if s.rx_last:
                frames.append((s.rx_id, bytes(data)))
                data.clear()
    b.every_clock.append(receive)

    class Bus:
        def __init__(self, *_):
            pass
    asked = can.Frame(0x456, b"\x12\x34\x56\x78")               # the core always sends its own identifier
    answer = can.Frame(0x7E8, b"\x04\x41\x0C\x1A\xF8\xAA\xAA\xAA")
    with borrowed(can_fw, b, CanBus=Bus, OBD_REQUEST=asked, OBD_ANSWER=answer) as dut:
        run(can_fw.start_node(dut, 500_000))
    b.record(can=lambda s: s.wire_can, core=lambda s: s.core_txd)
    b.clock(12 * 120)
    b.sim.tx_data, b.sim.tx_valid = 0x12345678, 1
    b.until(lambda s: s.tx_ready, 100)
    b.clock()
    b.sim.tx_valid = 0
    b.clock(450 * 120)
    assert frames == [(0x7E8, answer.data)], frames
    log_end = b.read(R.SRAM_BASE + 7)
    assert can_fw.parse_log(b.read(R.SRAM_BASE + can_fw.LOG, log_end - can_fw.LOG))[0] == asked
    seen = can.decode(b.waves["can"][1:], 500_000)
    assert [(r.frame, r.acked, r.errors) for r in seen] == [(asked, True, []), (answer, True, [])], seen
    text = decode(b, ["can"], "can:can_rx=can:nominal_bitrate=500000:sample_point=75", "can", 1, 50e6)
    assert "error" not in " ".join(text).lower() and sum("ACK slot: ACK" in t for t in text) == 2, text


# ---------------------------------------------------------------------------------------------
# USB: nand2mario's usb_hid_host
# ---------------------------------------------------------------------------------------------

def test_usb():
    """The host core resets the bus, enumerates the chip and recognises a mouse."""
    b = bench("bench_usb", ["usb/rtl/usb_hid_host_min.v"],
              ("SIM_FAST", f'USB_ROM="{IP}/usb/rtl/usb_hid_host_min_rom.hex"'))
    clashes = collect(b, "both_drive", "both_drive")

    class Bus:
        def __init__(self, *_):
            pass
    requests = {**usb_fw.MOUSE, (6, 2, 24): usb_fw.CONFIG_DESC[:24]}    # all that this host wants to read
    with borrowed(usb_fw, b, UsbBus=Bus, MOUSE=requests) as dut:
        run(usb_fw.start_device(dut))
    b.record(dp=lambda s: s.wire_dp, dm=lambda s: s.wire_dm)
    try:
        b.until(lambda s: s.device_type, 1_000_000, "enumeration")
    finally:
        text = decode(b, ("dp", "dm"), "usb_signalling:signalling=low-speed:dp=dp:dm=dm,usb_packet", "usb_packet", (0, 1), 50e6)
        print(text)
    b.clock(100_000)
    assert b.sim.device_type == 2 and b.sim.connected and not clashes
    assert not any("ERR" in t.upper() for t in text), text


# ---------------------------------------------------------------------------------------------
# JTAG: Igor Mohor's TAP. SWD: Luke Wren's OpenDAP
# ---------------------------------------------------------------------------------------------

def probe(b, module, words, div, pins, tx_bits, rx_bits, **lanes):
    """The probe firmware streams words from SRAM and stores what comes back."""
    n = len(words)
    b.setup_engine(0, assemble(module.PROBE), div=div, shift=R.shift_cfg(tx_bits=tx_bits, rx_bits=rx_bits), **lanes)
    b.write(R.eng(0, R.E_PC), 0b0110)
    for pin, lane in pins:
        b.write(R.glob(R.G_PINSEL) + pin, R.pinsel(0, lane))
    code, _ = basm(module.STREAM, consts=dict(DATA=64, RESULT=64 + n, COUNT=n))
    b.write(R.SRAM_BASE, code)
    b.write(R.SRAM_BASE + 64, words)
    b.write(R.glob(R.G_CTRL), 0x101)


@pytest.mark.parametrize("mhz", [1, 3])
def test_jtag(mhz):
    b = bench("bench_jtag", ["jtag/tap/rtl/verilog/tap_top.v"])
    b.record(tck=lambda s: s.wire_tck, tms=lambda s: s.wire_tms, tdi=lambda s: s.wire_tdi, tdo=lambda s: s.wire_tdo)
    steps = jtag.reset() + jtag.scan("DR", jtag.bits(0, 32)) + jtag.scan("IR", jtag.bits(0xF, 4)) + \
        jtag.scan("DR", jtag.bits(0b1011001, 7)) + jtag.scan("IR", jtag.bits(0x2, 4)) + \
        jtag.scan("DR", jtag.bits(0xDEADBEEF, 32))
    steps += [(0, 1)] * (-len(steps) % 8)
    words = [sum((tms | tdi << 1) << 2 * i for i, (tms, tdi) in enumerate(steps[k:k + 8])) for k in range(0, len(steps), 8)]
    probe(b, jtag_fw, words, 15 // mhz, [(R.uo(i + 1), i) for i in range(3)], 16, 8,
          lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 2: {"oe"}}), lanein1=R.lane_in(0, R.ui(3)))
    b.clock(len(steps) * 60 // mhz + 600)
    result = b.read(R.SRAM_BASE + 64 + len(words), len(words))
    scans = [(s.kind, jtag.value(s.tdo)) for s in
             jtag.decode([(*s, result[i // 8] >> i % 8 & 1) for i, s in enumerate(steps)])]
    assert scans == [("DR", 0x149511C3), ("IR", 0b0101), ("DR", 0b0110010), ("IR", 0b0101), ("DR", 0x149511C3)], scans
    seen = [(k, v) for k, way, v, _ in sigrok.jtag_scans(merged(b, "tck", "tms", "tdi", "tdo")) if way == "TDO"]
    assert ("DR", 0x149511C3) in seen, seen


@pytest.mark.parametrize("khz", [1000, 5000])
def test_swd(khz):
    b = bench("bench_swd", ["swd/hdl/opendap_sw_dp.v", "swd/hdl/opendap_sw_dp_serial_comms.v",
                            "swd/hdl/opendap_swd_dormant_monitor.v", "swd/hdl/cells/opendap_swdio_registers.v"], pin=0)
    b.record(swclk=lambda s: s.wire_swclk, swdio=lambda s: s.wire_swdio)
    # This core starts asleep (DPv2), so the probe wakes it before the usual line reset
    wake = [1] * 8 + swd.bits(0x19BC0EA2E3DDAFE986852D956209F392, 128) + [0] * 4 + swd.bits(0x1A, 8)
    drive = wake + swd.line_reset() + swd.read(0, swd.DP_DPIDR) + swd.write(0, swd.DP_ABORT, 0x1E) + \
        swd.write(0, swd.DP_CTRL, 0x50000000) + swd.read(0, swd.DP_CTRL) + swd.write(0, swd.DP_SELECT, 0x030000F0) + \
        swd.write(1, 0x4, 0xC0FFEE11) + swd.read(1, 0xC) + swd.read(0, swd.DP_RDBUFF) + [0] * 8
    drive += [0] * (-len(drive) % 16)
    levels = [1 if d is None else d for d in drive]
    words = [swd.value(levels[i:i + 16]) for i in range(0, len(levels), 16)]
    probe(b, swd_fw, words, 15000 // khz, [(R.uo(0), 0), (R.uio(0), 1)], 16, 16,
          lanecfg=R.lane_cfg({0: {"oe"}, 1: {"od"}}), lanein0=R.lane_in(0, R.uio(0)))
    b.clock(len(levels) * 60000 // khz + 1000)
    log = b.read(R.SRAM_BASE + 64 + len(words), len(words))
    line = [w >> i & 1 for w in log for i in range(16)]
    got = [t for t in swd.decode(line[len(wake):]) if t != "RESET"]
    assert [(t.ack, t.errors) for t in got] == [(swd.OK, [])] * 8, got
    assert got[0].data == 0x0BC12477 and got[3].data & 0xF0000000 == 0xF0000000, got
    assert (b.sim.ap_written, b.sim.ap_where) == (0xC0FFEE11, 0x03 << 6 | 0xF4 >> 2)
    assert got[7].data == 0x03 << 24 | 0x2BEEF << 6 | 0xFC >> 2, hex(got[7].data)
    text = " ".join(sigrok.swd_items(merged(b, "swclk", "swdio")))
    assert "0x0bc12477" in text.lower(), text


# ---------------------------------------------------------------------------------------------
# PS/2: John Clayton's keyboard interface
# ---------------------------------------------------------------------------------------------

def test_ps2_keyboard():
    """Keys typed into the chip arrive in the core as ASCII, and the core's commands are answered."""
    b = bench("bench_ps2", ["ps2/ps2_keyboard.v"], clk_pin=ps2_fw.CLK, data_pin=ps2_fw.DATA)
    b.record(clk=lambda s: s.wire_clk, data=lambda s: s.wire_data)
    got = []

    def take(s):
        if s.ready and not s.taken:
            got.append((s.scan_code, s.ascii, s.released))
            s.taken = 1
        elif not s.ready:
            s.taken = 0
    b.every_clock.append(take)
    b.setup_engine(0, assemble(ps2_fw.DEVICE_BITS), div=ps2_fw.DEVICE_DIV,
                   shift=R.shift_cfg(tx_bits=11, rx_bits=16, autopull=False, autopush=False),
                   lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(ps2_fw.CLK), R.uio(ps2_fw.DATA)))
    for pin in (ps2_fw.CLK, ps2_fw.DATA):
        b.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(0, pin))
    b.write(R.SRAM_BASE, ps2_fw.keyboard_image())
    b.clock(10_000)                                             # the core's own power-up
    b.write(R.glob(R.G_CTRL), 0x101)
    b.until(lambda s: got, 300_000, "self test")
    assert got.pop()[0] == 0xAA
    for code in (0x1C, 0xF0, 0x1C, 0x32, 0x4D):                 # a down, a up, b down, p down
        b.until(lambda _: b.read(R.glob(R.MBOX_STAT)) & 1 == 0, 1_000_000, "room in the mailbox")
        b.write(R.glob(R.MBOX), code)
    b.until(lambda s: len(got) >= 4, 1_500_000, "keys")
    assert got == [(0x1C, ord("a"), 0), (0x1C, ord("a"), 1), (0x32, ord("b"), 0), (0x4D, ord("p"), 0)], got
    got.clear()
    b.clock(20_000)
    b.sim.tx_data, b.sim.tx_write = 0xED, 1                     # "set the lamps"
    b.until(lambda s: s.tx_ack, 1000)
    b.clock()
    b.sim.tx_write = 0
    b.until(lambda s: got, 1_000_000, "answer")
    assert got[0][0] == 0xFA and not b.sim.tx_error
