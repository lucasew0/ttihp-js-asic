"""What the demos share: building a simulation, loading the chip the way a host does, reading waves and drawing them."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path[:0] = [os.path.join(ROOT, "sw")]

from braavos import regs as R  # noqa: E402,F401

SRC = os.path.join(ROOT, "src")
CHIP = [os.path.join(SRC, f + ".v") for f in ("project", "braavos_bit_engine", "braavos_halfedge", "braavos_fifo", "braavos_byte_engine",
                                              "braavos_crc", "braavos_host_spi", "braavos_store", "braavos_feeder")]
CHIP.append(os.path.join(ROOT, "verify", "fuzz", "sram_fast.v"))        # the SRAM macro's behaviour
WORK = os.path.join(tempfile.gettempdir(), "braavos-demos")


# ---------------------------------------------------------------------------------------------------- simulation
def build(files, top="bench"):
    """Compile once per content. Returns the command that runs it, and the simulator's name. Verilator 5 if it is there, else Icarus,
    which gives the same results and takes about 25 times as long"""
    files = [os.path.abspath(f) for f in files]
    key = hashlib.sha256(b"".join(open(f, "rb").read() for f in files)).hexdigest()[:16]
    d = os.path.join(WORK, key)
    v = shutil.which("verilator") and subprocess.run(["verilator", "--version"], capture_output=True, text=True).stdout.split()
    if v and int(v[1].split(".")[0]) >= 5:
        exe, name = os.path.join(d, "v", "V" + top), "Verilator " + v[1]
        cmd = ["verilator", "--binary", "--timing", "--trace", "-O3", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--timescale", "1ns/1ps",
               "--x-initial", "0", "-j", "4", "-Mdir", os.path.join(d, "v"), "--top-module", top, *files]
        run = [exe]
    elif shutil.which("iverilog"):
        exe, name = os.path.join(d, "sim"), "Icarus Verilog"
        cmd, run = ["iverilog", "-g2012", "-s", top, "-o", exe, *files], ["vvp", "-n", exe]
    else:
        sys.exit("Please install a simulator first: apt install verilator (5 or newer), or iverilog")
    if not os.path.exists(exe):
        os.makedirs(d, exist_ok=True)
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stderr[-3000:])
    return run, name


def together(jobs):
    """Run these calls beside each other, one for each core"""
    with ThreadPoolExecutor(os.cpu_count() or 1) as p:
        return [f.result() for f in [p.submit(*j) for j in jobs]]


def boot_file(transfers, path):
    """[(address, words)] as the bytes on the chip's SPI port, bit 8 marks the last of a transfer. Returns the plus-arguments for bench.v"""
    data = []
    for addr, words in transfers:
        b = [2, addr >> 8, addr & 255] + [x for w in words for x in (w >> 8, w & 255)]
        data += b[:-1] + [b[-1] | 0x100]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("".join(f"{x:03x}\n" for x in data))
    return [f"+boot={path}", f"+length={len(data)}"]


# ---------------------------------------------------------------------------------------------------- results
class Report:
    """Lines `ok 40 of 40  what`, and one last line that says PASS or FAIL"""

    def __init__(self, title):
        self.good, self.all = 0, 0
        print(title)

    def line(self, good, count, what):
        self.good, self.all = self.good + good, self.all + count
        print(f"  {'ok ' if good == count else 'BAD'}  {good} of {count}  {what}", flush=True)

    def end(self):
        print(f"{'PASS' if self.good == self.all else 'FAIL'} {self.good} of {self.all}")
        sys.exit(self.good != self.all)


# ---------------------------------------------------------------------------------------------------- waves
def read_vcd(path):
    """{name: [(us, value)]}"""
    names, waves, t, unit = {}, {}, 0, 1e-6
    with open(path) as f:
        text = f.read()
    m = re.search(r"\$timescale\s+(\d+)\s*(ps|ns)", text)
    unit = int(m.group(1)) * {"ps": 1e-6, "ns": 1e-3}[m.group(2)]
    head, body = text.split("$enddefinitions", 1)
    for code, name in re.findall(r"\$var\s+\w+\s+\d+\s+(\S+)\s+(\w+)", head):
        names[code] = name
    for line in body.splitlines():
        if line[:1] == "#":
            t = int(line[1:]) * unit
        elif line[:1] in "01xz" and line[1:] in names:
            waves.setdefault(names[line[1:]], []).append((t, int(line[0] == "1")))
        elif line[:1] == "b":
            v, code = line[1:].split()
            waves.setdefault(names[code], []).append((t, int(re.sub("[xz]", "0", v), 2)))
    return waves


def at(wave, t):
    """The value at this moment"""
    v = 0
    for when, level in wave:
        if when > t:
            break
        v = level
    return v


INK, SOFT, PEER, CHIP_COLOR, CARD, LINE = "#1f2328", "#59636e", "#1a6fd4", "#d1541a", "#ffffff", "#d1d9e0"


class Picture:
    """An SVG on its own white card, so that it reads on a light and on a dark page"""

    def __init__(self, width, height, title):
        self.w, self.h, self.title, self.parts = width, height, title, []

    def text(self, x, y, s, size=12, color=INK, anchor="start", weight=400, mono=False):
        s = str(s).replace("&", "&amp;").replace("<", "&lt;")
        family = "ui-monospace,Menlo,Consolas,monospace" if mono else "system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif"
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}" '
                          f'font-family="{family}">{s}</text>')

    def path(self, points, color, width=1.8, fill="none"):
        d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points)
        self.parts.append(f'<path d="{d}" fill="{fill}" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"/>')

    def box(self, x, y, w, h, color, opacity=1.0, r=3):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{color}" fill-opacity="{opacity}"/>')

    def span(self, x0, x1, y, label, color=SOFT, size=11):
        """A bracket under or over a piece of a wave, with its meaning"""
        self.path([(x0 + 1.5, y - 4), (x0 + 1.5, y), (x1 - 1.5, y), (x1 - 1.5, y - 4)], color, 1)
        self.text((x0 + x1) / 2, y + size + 2, label, size, color, "middle")

    def wave(self, wave, t0, t1, x0, x1, y, height, color, width=1.8):
        """A digital signal from t0 to t1. `color` may be a function of the time"""
        scale = (x1 - x0) / (t1 - t0)
        level, x, run = at(wave, t0), x0, []
        def put(a, b, v, t):
            c = color(t) if callable(color) else color
            self.path([(a, y - height * v), (b, y - height * v)], c, width)
        last = t0
        for t, v in [w for w in wave if t0 < w[0] < t1] + [(t1, None)]:
            if v == level:
                continue
            nx = x0 + (t - t0) * scale
            put(x, nx, level, (last + t) / 2)
            if v is not None:
                c = color((last + t) / 2 if v else t + 1e-3) if callable(color) else color
                self.path([(nx, y - height * level), (nx, y - height * v)], c, width)
            level, x, last = v, nx, t

    def save(self, path):
        with open(path, "w") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img">'
                    f'<title>{self.title}</title><rect width="{self.w}" height="{self.h}" rx="8" fill="{CARD}"/>'
                    f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="8" fill="none" stroke="{LINE}"/>' + "\n".join(self.parts) + "</svg>\n")
