"""Build the bench, write its files, and say what a device that never fails would have answered."""
import functools
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "sw"))
from nottoday import chips  # noqa: E402

CORE = os.path.join(ROOT, "sw", "nottoday", "core.asm")
TOP = "tt_um_lucasew0_braavos"
FILES = ["project.v", "braavos_bit_engine.v", "braavos_byte_engine.v", "braavos_crc.v", "braavos_fifo.v", "braavos_halfedge.v",
         "braavos_host_spi.v", "braavos_learn.v", "braavos_store.v", "braavos_feeder.v"]


@functools.lru_cache(None)         # a long run is not disturbed by an editor
def build(src=None):
    if src and os.path.exists(os.path.join(src, "braavos_v02_top.v")):
        return make([f for f in sorted(glob.glob(os.path.join(src, "*.v"))) if not f.endswith("project.v")], "tt_um_lucasew0_braavos_v02", ("braavos_v02_pin_fe", "u_pin_fe__DOT__timer"))
    src = src or os.path.join(ROOT, "src")
    files = [os.path.join(src, f) for f in FILES if os.path.exists(os.path.join(src, f))]
    return make(files, TOP, (TOP, "timer"))


def make(files, TOP, timer):
    files = [f for f in files if not f.endswith("sram_bb.v")] + [os.path.join(ROOT, "verify", "fuzz", "sram_fast.v")]
    bench = os.path.join(HERE, "bench.cpp")
    key = hashlib.sha256()
    for f in files + [bench]:
        key.update(open(f, "rb").read())
    d = os.path.join(tempfile.gettempdir(), "nottoday-" + key.hexdigest()[:16])
    exe = os.path.join(d, "V" + TOP)
    if not os.path.exists(exe):
        t = tempfile.mkdtemp(prefix="nottoday-build-")
        with open(os.path.join(t, "bench_top.h"), "w") as f:
            f.write(f'#include "V{TOP}.h"\n#include "V{TOP}___024root.h"\n')
        with open(os.path.join(t, "timer.vlt"), "w") as f:
            f.write(f'`verilator_config\npublic_flat_rw -module "{timer[0]}" -var "timer"\n')
        r = subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "4", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                            "--no-timing", "-Wno-fatal", "-Wno-lint", "-Wno-TIMESCALEMOD", "--top-module", TOP, "-CFLAGS",
                            f"-O3 -march=native -std=c++17 -DMODEL=V{TOP} -DHEADER='<bench_top.h>' -DTOP__DOT__timer={TOP}__DOT__{timer[1]} -I{t}",
                            "-I" + os.path.dirname(files[0]), "-Mdir", t, os.path.join(t, "timer.vlt"), *files, bench], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr[-2000:] + r.stdout[-2000:])
        try:
            os.rename(t, d)
        except OSError:                 # another process was faster
            shutil.rmtree(t)
    return exe


def run(exe, image, script, kills=(), **options):
    """script: [("w", addr, [bytes]), ("r", addr, n), ("p", clocks), (".",)]; kills: [(clock, kind, *more)]"""
    d = tempfile.mkdtemp(prefix="nt")
    a, b = os.path.join(d, "image"), os.path.join(d, "script")
    with open(a, "w") as f:
        for addr, words in image:
            f.write(" ".join(f"{w:x}" for w in [addr, *words]) + "\n")
    with open(b, "w") as f:
        for t in script:
            f.write({"w": lambda: "w %x " % t[1] + " ".join("%x" % x for x in t[2]), "r": lambda: "r %x %d" % t[1:],
                     "p": lambda: "p %d" % t[1], ".": lambda: "."}[t[0]]() + "\n")
        for k in kills:
            f.write("K " + " ".join(map(str, k)) + "\n")
    r = subprocess.run([exe, a, b, *[f"{k}={int(v)}" for k, v in options.items()]], capture_output=True, text=True)
    if r.returncode or "never" in r.stdout:
        raise RuntimeError(r.stdout + r.stderr)
    out = []
    for line in r.stdout.splitlines():
        k, log, regs, num = [x.strip() for x in line.split("|")]
        n = list(map(int, num.split()))
        out.append(dict(kill=int(k.split()[0]), kind=int(k.split()[1]), log=log, regs=regs, cycles=n[0], end=n[1], stretch=n[2], saves=n[3]))
    os.remove(a), os.remove(b), os.rmdir(d)
    return out
