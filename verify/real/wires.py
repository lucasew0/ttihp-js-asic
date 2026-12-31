"""python real/wires.py [word ...]            every recording (whose name has all the words) through the chip and through sigrok; what differs is printed
python real/wires.py --damage [word ...]   the control: one pulse of one line is lost on the way to the chip. How often is that noticed?

A job is a recording with what one has to know about it: the channels, the speed, the format. The programs are those of test/ and of the
other directories, not written for this. SIGROK_DUMPS is the folder with the recordings (git clone https://github.com/sigrokproject/sigrok-dumps)."""

import difflib
import glob
import os
import random
import re
import sys
import time
import zipfile
from collections import Counter, namedtuple
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores", "../../test")]

import test as basic  # noqa: E402
import test_can as can_fw  # noqa: E402
import test_jtag as jtag_fw  # noqa: E402
import test_ps2 as ps2_fw  # noqa: E402
import test_swd as swd_fw  # noqa: E402
import test_usb_ls as usb_fw  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from protocols import can, jtag, ps2, swd, usb_ls as usb  # noqa: E402
from real.recording import DUMPS, Listener, R, Recording, collection  # noqa: E402
from touch.touch import LISTEN as I2C_LISTEN  # noqa: E402

Job = namedtuple("Job", "kind path lines how")
CLOCK = 60e6


def tick(rate):
    n = round(CLOCK / rate * 256)
    return {"div": n >> 8, "frac": n & 255}


# ---------------------------------------------------------------- UART

def uart(rec, how):
    """`how`: baud rate and format, as in 9600 7e1. The parity bit is one more data bit to us. A line that idles low is turned round."""
    baud, form = how.split()
    bits, parity = int(form[0]), form[1]
    n = bits + (parity != "n")
    program = assemble(basic.UART_RX.replace("ld x 7", f"ld x {n - 1}"))
    bit = CLOCK / float(baud)
    rec.end_at_rest(int(bit * (n + 2)))
    ears = Listener({0: (program, dict(**tick(2 * float(baud)), shift=R.shift_cfg(rx_bits=n, autopush=True, autopull=False), lanein0=R.lane_in(R.ui(0))))})
    words = ears.hear(rec, int(bit * (n + 3)), idle=int(bit * (n + 6)))
    ours = [w & (1 << bits) - 1 for w in words]
    stack = f"uart:rx={rec.names[0]}:baudrate={baud}:data_bits={bits}:parity={dict(n='none', e='even', o='odd')[parity]}:stop_bits=1.0"              # the receiver never asks for a second one
    if rec.turn:
        stack += ":invert_rx=yes"
    theirs = [int(t, 16) for _, _, t in rec.sigrok(stack, "uart=rx-data")]
    return ours, theirs


UART = [("counter/uart_count_19200_9n1", "tx", None), ("counter/*", "tx", "19200 {4}"), ("errors/ampel64_4800*", "TX", "4800 {3}"), ("errors/glitch_0x4f_0x4b_0x0a", "TX", "115200 8n1"),
        ("errors/glitch*", "RX", "115200 8n1"), ("flow_control/*", "RX", "125000 8n1"), ("hello_world/*/*", "TX", "{4} {3}"),
        ("kern*/*9600*", "RX", "9600 8o2"), ("kern*/*_0g", "0", "1200 8n2"), ("kern*/*", "RX", "1200 8n2"), ("maxim_max3232e/*", "MAX3232E DIN1", "57600 8n1"),
        ("midi/art*/*", "0", "31250 8n1"), ("midi/falco*/*", "CH1", "31250 8n1"), ("midi/rock*/*", "RX", "31250 8n1"),
        ("modbus_rtu/flow*/*", "RXTX", "9600 8n1"), ("modbus_rtu/wiz*/*", "RX", "9600 8n1"), ("modbus_rtu/wiz*/*", "TX", "9600 8n1"),
        ("panasonic*/*", "TX", "115200 8n1"), ("panasonic*/*", "RX", "115200 8n1"), ("panasonic*/s*/*", "Recv PAN1321/FTDI TX", "115200 8n1"),
        ("panasonic*/s*/*", "Recv PAN1321/FTDI RX", "115200 8n1"), ("panasonic*/s*/*", "Sender PAN1321 TX", "115200 8n1"), ("panasonic*/s*/*", "Sender PAN1321 RX", "115200 8n1"), ("rxtx*/*", "RX", "115200 8n1"), ("rxtx*/*", "TX", "115200 8n1"),
        ("nfc/**/*", "RX", "115200 8n1"), ("nfc/**/*", "TX", "115200 8n1"), ("toim4243/*snippet", "TOIM4243 TD_232", "57600 8n1"), ("toim4243/*snippet", "TOIM4243 RD_232", "57600 8n1"),
        ("tondaj*/*", "RX", "9600 8e1"), ("tondaj*/*", "TX", "9600 8e1"), ("trekstor*/*", "TX", "115200 8n1"), ("uni-t_ut-d04*/*", "RX", "2400 8n1"),
        ("uni-t_ut61e/*", "SDO", "19200 7o1"), ("gps/**/*", "TX", "9600 8n1"), ("cyrustek*/*", "RX", "2400 7e1"), ("v_and_a*/*", "RX", "2400 8n1"),
        ("unitsize/zp_a0*", "A0", "115200 8n1"), ("unitsize/zp_b4*", "B4", "115200 8n1")]


def uart_jobs():
    seen = set()
    for pattern, line, how in UART:
        for p in sorted(glob.glob(os.path.join(DUMPS, "uart", pattern + ".sr"), recursive=True)):
            if (p, line) in seen or how is None:
                seen.add((p, line))
                continue
            name, own = os.path.basename(p)[:-3].split("_"), how
            if "{" in how:
                form = next(x for x in name if re.fullmatch("[5-9][neo][12]", x))
                own = f"{how.split()[0] if '{' not in how.split()[0] else name[-1]} {form}"
                seen.add((p, line))
            if (p, "any") in seen and "kern" in p:
                continue
            seen |= {(p, line), (p, "any")}
            yield Job("uart", os.path.relpath(p, DUMPS), (line,), own)


# ---------------------------------------------------------------- I2C

def i2c(rec, how):
    """The two lines are SCL and SDA. Items: S, the address byte with its acknowledge, data bytes with theirs."""
    shift = R.shift_cfg(tx_bits=16, rx_bits=15, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False)
    ears = Listener({0: (assemble(I2C_LISTEN), dict(div=1, shift=shift, lanecfg=R.lane_cfg({2: {"inv_in"}}), lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(1))))})
    ours = []
    for w in ears.hear(rec, 600):
        if not w:
            ours.append("S")
        elif ours and ours[-1] == "S":
            ours.append(f"{w >> 2 & 0x7F:02X}{'WR'[w >> 1 & 1]}{'+-'[w & 1]}")
        else:
            ours.append(f"{~w >> 2 & 0xFF:02X}{'-+'[w >> 1 & 1]}")
    kept = "start repeat-start address-read address-write ack nack data-read data-write"
    theirs = []
    for _, _, t in sorted(rec.sigrok(f"i2c:scl={rec.names[0]}:sda={rec.names[1]}", "i2c=" + ":".join(kept.split()))):
        word, _, value = t.partition(": ")
        if word.startswith("Start"):
            theirs.append("S")
        elif word in ("Read", "Write"):
            continue
        elif word in ("ACK", "NACK"):
            theirs[-1] += "+-"[word == "NACK"]
        else:
            theirs.append(value + (word[8].upper() if word.startswith("Address") else ""))
    return ours, theirs


def names(path):
    with zipfile.ZipFile(path) as z:
        return [n.strip() for n in re.findall(r"probe\d+\s*=\s*(.*)", z.read("metadata").decode())]


def i2c_jobs():
    for p in sorted(glob.glob(os.path.join(DUMPS, "i2c", "**", "*.sr"), recursive=True)):
        have = {n.upper(): n for n in names(p)}
        if "SCL" in have and "SDA" in have:
            yield Job("i2c", os.path.relpath(p, DUMPS), (have["SCL"], have["SDA"]), None)


# ---------------------------------------------------------------- SPI

# Clock, controller's data, device's data, selected (turned round if it is active low). Both data lines at every clock, 16 bits to a word.
SPI_LISTEN = """
idle:   clr rx
off:    jmp !pin l3 off
.wrap_target
low:    jmp !pin l3 idle
        jmp pin l0 low
high:   jmp !pin l3 idle
        jmp !pin l0 high
        in l1
        in l2
.wrap
"""


SPI_FAST = """
.wrap_target
        wait rise l0
        in l1
        in l2
.wrap
"""


def spi(rec, how):
    """`how`: mode, or ? to find the clock's edge at which the data lines rest, and l if the lowest bit comes first"""
    clk, mosi, miso, cs = rec.names
    mode = how[0]
    if mode == "?":
        near, runs = Counter(), rec.runs
        for i in range(1, len(runs)):
            if (runs[i][1] ^ runs[i - 1][1]) & 6:
                for j in (i - 1, i, i + 1):
                    if 0 < j < len(runs) and (runs[j][1] ^ runs[j - 1][1]) & 1 and abs(runs[j][0] - runs[i][0]) <= 1:
                        near[runs[j][1] & 1] += 1
        mode = "1" if near[1] > near[0] else "0"
    falling = mode in "12"
    ticks = [n for (_, a), (n, b) in zip(rec.runs, rec.runs[1:]) if b & ~a & 1]
    if len(ticks) < 9:
        return [], []
    period = sorted(b - a for a, b in zip(ticks, ticks[1:]))[len(ticks) // 20] / rec.rate * CLOCK
    if period < (8.5 if cs else 5.5):                           # SPI_LISTEN takes eight instructions for a clock, SPI_FAST three and never sees "selected"
        KNOWN[f"left out, clock over {'7' if cs else '11'} MHz"] += 1
        return [], []
    shift = R.shift_cfg(rx_bits=16, autopush=True, autopull=False)
    ears = Listener({0: (assemble(SPI_LISTEN if cs else SPI_FAST), dict(div=1, shift=shift, lanecfg=R.lane_cfg({0: {"inv_in"}} if falling else {}),
                                                    lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2), R.ui(3))))})

    def byte(w, at):
        bits = [w >> 2 * i + at & 1 for i in range(8)]
        return sum(b << (i if "l" in how else 7 - i) for i, b in enumerate(bits))
    ours = [byte(w, 0) << 8 | byte(w, 1) for w in ears.hear(rec, 1, least=600)]
    theirs = {}
    for name, line, at in (("mosi", mosi, 8), ("miso", miso, 0)):
        if line:
            stack = f"spi:clk={clk}:{name}={line}:cpol={int(mode) >> 1}:cpha={int(mode) & 1}:bitorder={'lsb' if 'l' in how else 'msb'}-first"
            if cs:
                stack += f":cs={cs}:cs_polarity=active-{'low' if rec.turn & 8 else 'high'}"
            for start, _, t in rec.sigrok(stack, f"spi={name}-data"):
                theirs[start] = theirs.get(start, 0) | int(t, 16) << at
    return ours, [v for _, v in sorted(theirs.items())]


SPI = [("allmodes/*", None), ("cc1101/*", "CLK MOSI MISO ~CS 0"), ("max3420e/**/*", "CLK MOSI MISO ~CS# 0"), ("max7219/*", "CLK MOSI - ~CS# 0"), ("max7301/*", "CLK MOSI MISO ~CS 0"),
       ("mrf24j40/ecg/*", "SCK SDI SDO ~CS# 0"), ("mrf24j40/sensormote/*", "SCK SDI SDO ~nCS 0"), ("mx25l1605d/*", "SCLK MOSI MISO ~CS# ?"), ("spiflash/*/adesto_at45*", "CLK MOSI MISO ~CS ?"), ("spi_atmega32/*", "2 0 1 ~ ?"),
       ("ssi32/*", "CLK MOSI MISO ~CS# ?"), ("wordwidths/[1-8]*", "CLK MOSI MISO ~ ?"), ("wordwidths/9*", "CLK MOSI - ~CS# ?"), ("adf4351/*", "CLK MOSI - ~CS# 0"), ("ade7758/*", "CLK MOSI MISO ~ ?"), ("adns5020/*", "SCK SDIO - ~NCS ?"),
       ("x2444m/*", "CLK MOSI MISO CS ?"), ("spi-count-msb", "0 2 - ~ ?"), ("spi-count-lsb", "0 2 - ~ ?l"), ("nrf24l01/*-[rt]x", "1 2 3 ~0 0"), ("nrf24l01/*-test-*", "CLK MOSI MISO ~CS 0"), ("nrf24l01/*communication", "rpi_CLK rpi_MOSI rpi_MISO ~rpi_CSN 0"), ("nrf24l01/*communication", "uc_CLK uc_MOSI uc_MISO ~uc_CSN 0"), ("spiflash_dualio/*", "CLK MOSI MISO ~CS ?")]


def spi_jobs():
    for pattern, how in SPI:
        for p in sorted(glob.glob(os.path.join(DUMPS, "spi", pattern + ".sr"), recursive=True)):
            if how:
                *lines, own = how.split()
            else:
                mode = re.search(r"cpol(.)_cpha(.)", p)
                lines = ["CLK", "MOSI", "MISO", "CS#" if "CS#" in names(p) else "CS"]
                if "csactivehigh" not in p:
                    lines[3] = "~" + lines[3]
                own = str(int(mode[1]) * 2 + int(mode[2])) + "l" * ("lsbfirst" in p)
            yield Job("spi", os.path.relpath(p, DUMPS), tuple("" if x == "-" else x for x in lines), own)


# ---------------------------------------------------------------- CAN

TWO_KINDS = """
        li   r4, 32
loop:   waitev EVENTS
        in   r1, STAT
        andi r1, 0x20
        beq  end
        in   r1, FIFO
        ldi  r5, 0
        b    put
end:    li   r5, 0x8000
        in   r1, NOTE
{after}
put:    st   r5, [r4]
        st   r1, [r4+1]
        addi r4, r4, 2
        addi r6, r6, 2
        st   r6, [r0+31]
        mov  r3, r4
        shri r3, 9
        beq  loop
        li   r4, 32
        b    loop
"""


def pairs(words):
    return list(zip(words[::2], words[1::2]))


def can_bus(rec, how):
    n = round(CLOCK / float(how) * 256 * 0.967 / 4)
    rec.end_at_rest(int(CLOCK / float(how) * 11))
    firmware = "\n".join([f"EVENTS = {0x41 << can_fw.RX}", f"STAT = {R.eng(can_fw.RX, R.E_RXFIFO) - 2 & 0xFF}", f"FIFO = {R.eng(can_fw.RX, R.E_RXFIFO) & 0xFF}",
                          f"NOTE = {R.eng(can_fw.RX, 0x18) & 0xFF}", TWO_KINDS.format(after=f"        ldi  r3, {8 << can_fw.RX}\n        out  r3, 0x0E")])
    ears = Listener({can_fw.RX: (assemble(can_fw.CAN_LISTEN), dict(div=n >> 8, frac=n & 255, shift=R.shift_cfg(rx_bits=16, rx_lsb=False, autopull=False),
                                                                  code=R.code_cfg(dpll=True), lanein0=R.lane_in(R.ui(0))))}, firmware=firmware)
    ours, bits = [], []
    for kind, w in pairs(ears.hear(rec, int(14 * CLOCK / float(how)), least=20, idle=int(20 * CLOCK / float(how)))):
        if not kind:
            bits += can.msb_first(w, 16)
            continue
        used = w >> 8                                           # the last word holds only this many
        if used < 16:
            bits = bits[:-16] + bits[len(bits) - used:]
        r = can.parse_bits(bits + [1] * 3)
        f = r.frame
        ours.append("broken" if f is None or r.errors else f"{f.id:x}{' ext' if f.ext else ''}{' rtr' if f.rtr else ''} {f.data.hex()} {'ACK' if r.acked else 'NACK'}")
        bits = []
    theirs, now = [], {}
    for _, _, t in rec.sigrok(f"can:can_rx={rec.names[0]}:nominal_bitrate={how}"):
        word, _, value = t.partition(": ")
        if t == "Start of frame":
            now = dict(data="", ext="")
        elif word in ("Identifier", "Full Identifier"):
            now["id"] = value.split("(0x")[1][:-1]
        elif word == "Identifier extension bit":
            now["ext"] = " ext" * value.startswith("ext")
        elif word == "Remote transmission request":
            now["rtr"] = " rtr" * value.startswith("remote")
        elif word.startswith("Data byte"):
            now["data"] += value[2:]
        elif word == "ACK slot":
            theirs.append(f"{int(now['id'], 16):x}{now['ext']}{now.get('rtr', '')} {now['data']} {value}")
    return ours, theirs


def can_jobs():
    for p in sorted(glob.glob(os.path.join(DUMPS, "can", "microchip*", "*.sr"))):
        yield Job("can", os.path.relpath(p, DUMPS), ("CAN_RX",), "125000")
    for p in sorted(glob.glob(os.path.join(DUMPS, "can", "nmea2000", "**", "*.sr"), recursive=True)):
        yield Job("can", os.path.relpath(p, DUMPS), (names(p)[0],), "250000")


# ---------------------------------------------------------------- PS/2, SWD, JTAG: a bit at every clock

def ps2_line(rec, how):
    ears = Listener({0: (assemble(ps2_fw.LISTEN), dict(div=ps2_fw.LISTEN_DIV, shift=R.shift_cfg(tx_bits=11, rx_bits=11, autopull=False, autopush=True), lanein0=R.lane_in(R.ui(0), R.ui(1))))})
    ours = []
    for w in ears.hear(rec, 6000, idle=9000, least=20):
        byte, _, errors = ps2.unpack([w >> i & 1 for i in range(11)])
        ours.append(f"{byte:02x}{'!' * bool(errors)}")
    return ours, [t[6:] for _, _, t in rec.sigrok(f"ps2:clk={rec.names[0]}:data={rec.names[1]}", "ps2=word")]


def ps2_jobs():
    for p in sorted(glob.glob(os.path.join(DUMPS, "ps2", "**", "*.sr"), recursive=True)):
        yield Job("ps2", os.path.relpath(p, DUMPS), ("Clock", "Data"), None)
    for p in sorted(glob.glob(os.path.join(DUMPS, "mouse_sensors", "agilent_hdns_2000", "*.sr"), recursive=True)):
        yield Job("ps2", os.path.relpath(p, DUMPS), ("PS2_C", "PS2_D"), None)


def at_clocks(rec, n):
    """The other lines when the first one rises, as the recording has them"""
    return [tuple(b >> i & 1 for i in range(1, n)) for (_, a), (_, b) in zip(rec.runs, rec.runs[1:]) if b & ~a & 1]


def swd_line(rec, how):
    ears = Listener({0: (assemble(swd_fw.LISTEN), dict(div=1, shift=R.shift_cfg(rx_bits=16, autopull=False, autopush=True), lanein0=R.lane_in(R.ui(0), R.ui(1)),
                                                       lanein1=R.lane_in(swd_fw.ZERO, swd_fw.ZERO), lanecfg=R.lane_cfg({3: {"inv_in"}})))})
    bits = [w >> i & 1 for w in ears.hear(rec, 1, least=600) for i in range(16)]
    ours = []
    for t in swd.decode(bits):
        if t == "RESET":
            ours.append(t)
        elif t.ack is None:
            ours.append("?")
        else:
            ours.append(f"{'WR'[t.read]}{'DA'[t.ap]}{t.addr:x} " + (f"{t.data:08x}" if t.ack == swd.OK else {2: "WAIT", 4: "FAULT", 7: "nobody"}.get(t.ack, str(t.ack))) + "!" * bool(t.errors))
    theirs = []
    names = {"IDCODE": "RD0", "R CTRL/STAT": "RD4", "R RESEND": "RD8", "RDBUFF": "RDc", "W ABORT": "WD0", "W CTRL/STAT": "WD4", "W SELECT": "WD8", "W WCR": "WD4", "R WCR": "RD4"}
    for _, _, t in rec.sigrok(f"swd:swclk={rec.names[0]}:swdio={rec.names[1]}"):
        if t == "LINERESET":
            theirs.append("RESET")
        elif t == "OK":
            theirs[-1] += " "
        elif t in ("WAIT", "FAULT", "NOREPLY", "ERROR"):
            theirs[-1] += " " + {"NOREPLY": "nobody", "ERROR": "?"}.get(t, t)
        elif t.startswith("0x"):
            theirs[-1] += t[2:]
        elif t != "JTAG->SWD":
            theirs.append(names.get(t, f"{t[0]}A{t[-1]}" if "AP" in t else t))
    return [x for x in ours if x != "?"], [x for x in theirs if x[-1] != "?"]         # what neither can read, before the first line reset


def swd_jobs():
    for p in sorted(glob.glob(os.path.join(DUMPS, "swd", "**", "*.sr"), recursive=True)):
        have = {n.upper(): n for n in names(p)}
        yield Job("swd", os.path.relpath(p, DUMPS), (have["SWCLK"], have["SWDIO"]), None)


def jtag_line(rec, how):
    ears = Listener({0: (assemble(jtag_fw.LISTEN), dict(div=1, shift=R.shift_cfg(rx_bits=15, autopull=False, autopush=True), lanein0=R.lane_in(R.ui(0), R.ui(1)),
                                                        lanein1=R.lane_in(R.ui(2), R.ui(3))))})
    steps = [tuple(w >> 3 * i + k & 1 for k in range(3)) for w in ears.hear(rec, 1, least=600) for i in range(5)]
    ours = [f"{s.kind} {''.join(map(str, bits[::-1]))}" for s in jtag.decode(steps, "IDLE") for bits in (s.tdi, s.tdo)]
    tck, tms, tdi, tdo = rec.names
    theirs = [t for _, _, t in rec.sigrok(f"jtag:tck={tck}:tms={tms}:tdi={tdi}:tdo={tdo}", "jtag=bitstring-tdi:bitstring-tdo")]
    theirs = [f"{t[:2]} {re.search('[01]*', t.split(': ')[1])[0]}" for t in theirs]
    wrong = as_sigrok(steps)
    for i, (a, b, w) in enumerate(zip(ours, theirs, wrong)):
        if a != b == w:
            theirs[i] = a
            KNOWN["sigrok adds a bit at each pause of a scan"] += 1
    return ours, theirs


def as_sigrok(steps):
    """sigrok's JTAG decoder also takes a bit when it leaves EXIT1, and at the end drops the newest one. Right without a pause; with one
    there is a bit too many. (Read in decoders/jtag/pd.py; still so in the newest version of October 2024.)"""
    out, state, di, do = [], "IDLE", "", ""
    for tms, i, o in steps:
        if state[:5] in ("SHIFT", "EXIT1"):
            di, do = f"{i}{di}", f"{o}{do}"
        state = jtag.NEXT[state][tms]
        if state.startswith("UPDATE"):
            out += [f"{state[-2:]} {di[1:]}", f"{state[-2:]} {do[1:]}"]
            di = do = ""
    return out


def jtag_jobs():
    for d in ("glyn*", "keil*", "olimex*"):
        for p in sorted(glob.glob(os.path.join(DUMPS, "jtag", d, "*.sr"))):
            yield Job("jtag", os.path.relpath(p, DUMPS), ("TCK", "TMS", "TDI", "TDO"), None)


# ---------------------------------------------------------------- USB low speed

def usb_line(rec, how):
    rec.end_at_rest(1000)
    shift = R.shift_cfg(rx_bits=8, autopush=True, autopull=False)
    lines = R.lane_in(R.ui(0), R.ui(1))
    firmware = "\n".join([f"EVENTS = {1 << usb_fw.RX | 1 << usb_fw.EOP}", f"STAT = {R.eng(usb_fw.RX, R.E_RXFIFO) - 2 & 0xFF}", f"FIFO = {R.eng(usb_fw.RX, R.E_RXFIFO) & 0xFF}",
                          f"NOTE = {R.eng(usb_fw.EOP, R.E_RXFIFO) & 0xFF}", TWO_KINDS.format(after=f"        ldi  r3, 3\n        out  r3, {R.eng(usb_fw.RX, R.E_CTRL) & 0xFF}")])
    ears = Listener({usb_fw.RX: (assemble(usb_fw.USB_RX), dict(div=usb_fw.RX_DIV, shift=shift, lanein0=lines, sscfg=R.SS_DPLL_HALF,
                                                               code=R.code_cfg(rx="nrzi", stuff_n=6, ones_only=True, rx_destuff=True, dpll=True))),
                     usb_fw.EOP: (assemble(usb_fw.USB_EOP), dict(div=usb_fw.EOP_DIV, shift=R.shift_cfg(autopush=False, autopull=False), lanein0=lines))}, firmware=firmware)
    ours, now = [], []
    for kind, w in pairs(ears.hear(rec, 4000, idle=5000, least=60)):
        if not kind:
            now.append(w & 0xFF)
            continue
        if now:                                                 # a keep-alive is an end without a packet
            raw = bytes(now[1:])
            ours.append(raw.hex(" ") + "!" * bool(now[0] != 0x81 or usb.check_bytes(raw)))
        now = []
    theirs = []                                                 # a line of sigrok for every field
    for _, _, t in rec.sigrok(f"usb_signalling:dm={rec.names[0]}:dp={rec.names[1]}:signalling=low-speed,usb_packet", "usb_packet"):
        theirs.append(t)
    return [usb_words(x) for x in ours], [t for t in theirs if re.match(r"(SETUP|IN|OUT|SOF|DATA0|DATA1|ACK|NAK|STALL|PRE)( |$)|UNKNOWN|Invalid", t)]


def usb_words(text):
    """As sigrok writes it"""
    raw = bytes.fromhex(text.rstrip("!"))
    if text[-1] == "!":
        return "broken " + text
    p = usb.Packet(raw, 0, 0, 0, 0)
    if p.name in usb.TOKENS:
        return f"{p.name} ADDR {p.addr} EP {p.endp}"
    return f"{p.name} [ {p.payload.hex(' ').upper()}{' ' * bool(p.payload)}]" if p.name in usb.DATAS else p.name


def usb_jobs():
    yield Job("usb", "usb/setup/usb_reset_and_setup_lowspeed.sr", ("DM", "DP"), None)
    for p in sorted(glob.glob(os.path.join(DUMPS, "usb/hid/keyboard_mouse_combo/riitek*/*.sr"))):
        yield Job("usb", os.path.relpath(p, DUMPS), tuple(names(p)[:2]), None)


KINDS = {"uart": (uart, uart_jobs), "i2c": (i2c, i2c_jobs), "spi": (spi, spi_jobs), "can": (can_bus, can_jobs), "ps2": (ps2_line, ps2_jobs), "swd": (swd_line, swd_jobs),
         "jtag": (jtag_line, jtag_jobs), "usb": (usb_line, usb_jobs)}
EDGES = 4000
KNOWN = Counter()


def one(job, damage=None):
    try:
        baud = float(job.how.split()[0]) if job.kind == "uart" else 1e6
        rec = Recording(job.path, job.lines, 300 if baud < 5000 else 1000 if baud < 40000 else EDGES)
        if damage is not None and len(rec.runs) > 3:
            rec.end_at_rest = lambda clocks: None
            rec.damage(random.Random(f"{damage}{job.path}{job.lines}"))
        if len(rec.runs) < 3:
            return job, None, None, {}
        t = time.time()
        KNOWN.clear()
        found = KINDS[job.kind][0](rec, job.how)
        if time.time() - t > 30:
            print("slow", job, round(time.time() - t), file=sys.stderr, flush=True)
        return job, *found, dict(KNOWN)
    except Exception as e:
        return job, None, f"{type(e).__name__}: {str(e)[-300:]}", {}


def differences(ours, theirs):
    return [(op, ours[a:b], theirs[c:d], c) for op, a, b, c, d in difflib.SequenceMatcher(None, ours, theirs, False).get_opcodes() if op != "equal"]


def damaged(job):
    return one(job, 0)


def show(v):
    return f"{v:#x}" if isinstance(v, int) else str(v)


if __name__ == "__main__":
    collection()
    control = "--damage" in sys.argv
    words = [w for w in sys.argv[1:] if w != "--damage"]
    jobs = [j for k in KINDS.values() for j in k[1]() if all(w in f"{j.kind} {j.path} {j.lines}" for w in words)]
    tally = Counter()
    with Pool(4) as pool:
        for job, ours, theirs, known in pool.imap(damaged if control else one, jobs):
            for k, v in known.items():
                tally[job.kind, k] += v
            if theirs and ours is None:
                tally[job.kind, "failed"] += 1
                print(job.path, job.lines, theirs, flush=True)
                continue
            if ours is None or not ours and not theirs:
                tally[job.kind, "silent"] += not known
                continue
            d = differences(ours, theirs)
            tally[job.kind, "recordings"] += 1
            tally[job.kind, "items"] += len(theirs)
            if not control and len(d) == 1 and len(d[0][1]) + len(d[0][2]) <= (2 if job.kind in ("jtag", "swd") else 1) and d[0][3] >= len(theirs) - 2:
                tally[job.kind, "last item cut off"] += 1       # the recording ends in the middle of it
                continue
            tally[job.kind, "equal" if not d else "different"] += 1
            if (d or not theirs) and not control:
                print(job.path, job.lines, job.how, f"ours {len(ours)}, sigrok {len(theirs)}")
                for op, a, b, at in d[:4]:
                    print(f"    {op} at {at}: ours {[show(x) for x in a[:8]]} sigrok {[show(x) for x in b[:8]]}", flush=True)
    print(dict(tally))
