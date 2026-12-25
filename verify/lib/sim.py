"""A Verilog module as a Python object, compiled with Verilator.

    s = Sim(files, "braavos_crc"); s.csr_we = 1; s.clock(); s.csr_rdata
`clock()` is one rising edge; inputs set before it are seen by it, outputs read after it are settled."""

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.join(HERE, "..", "fuzz", "harness.cpp")


def _ports(files, top, defines):
    """[(name, "input"/"output", width)] from Yosys"""
    from lib.rtl import YOSYS
    with tempfile.TemporaryDirectory() as d:
        names = []
        for i, f in enumerate(files):
            names.append(f"f{i}.v")
            shutil.copy(f, os.path.join(d, names[-1]))
        r = subprocess.run([YOSYS, "-q", "-p", f"read_verilog -sv {' '.join('-D' + x for x in defines)} {' '.join(names)}; "
                            f"hierarchy -top {top}; proc; write_json o.json"], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr[-2000:])
        j = json.load(open(os.path.join(d, "o.json")))
    return [(n, p["direction"], len(p["bits"])) for n, p in j["modules"][top]["ports"].items()]


def build(files, top, defines=(), port_files=None):
    """Compile once per content; returns (library path, ports)."""
    files = [os.path.abspath(f) for f in files]
    key = hashlib.sha256(repr((top, sorted(defines))).encode())
    for f in files + [HARNESS]:
        key.update(open(f, "rb").read())
    d = os.path.join(tempfile.gettempdir(), "verify-sim-cache", key.hexdigest()[:24])
    lib, ports = os.path.join(d, "lib.so"), os.path.join(d, "ports.json")
    if not os.path.exists(ports):
        os.makedirs(os.path.dirname(d), exist_ok=True)
        t = tempfile.mkdtemp(dir=os.path.dirname(d))
        plist = _ports(port_files or files, top, defines)
        code = ""
        for n, way, _ in plist:
            if n == "clk":
                continue
            code += f'uint32_t get_{n}(void *p) {{ return static_cast<MODEL *>(p)->{n}; }}\n'
            if way == "input":
                code += f'void set_{n}(void *p, uint32_t v) {{ static_cast<MODEL *>(p)->{n} = v; }}\n'
        with open(os.path.join(t, "h.cpp"), "w") as f:
            f.write(open(HARNESS).read().replace("HEADER", f'"V{top}.h"').replace("MODEL", f"V{top}").replace(
                "PORTS\n", code.replace("MODEL", f"V{top}")))
        r = subprocess.run(["verilator", "--cc", "--build", "-j", "4", "-O3", "--x-assign", "unique",
                            "--x-initial", "unique", "-Wno-fatal", "-Wno-lint", "-Wno-TIMESCALEMOD", "-CFLAGS", "-O1 -fPIC", "-Mdir", "o",
                            "--top-module", top, *["-D" + x for x in defines], *files], cwd=t, capture_output=True, text=True)
        if r.returncode:
            shutil.rmtree(t)
            raise RuntimeError("verilator: " + r.stderr[-1500:])
        root = subprocess.run(["verilator", "--getenv", "VERILATOR_ROOT"], capture_output=True, text=True).stdout.strip()
        objs = [os.path.join("o", f) for f in os.listdir(os.path.join(t, "o")) if f.endswith(".o") or f.endswith("__ALL.a")]
        archive = [o for o in objs if o.endswith(f"V{top}__ALL.a")]
        subprocess.run(["g++", "-O1", "-fPIC", "-shared", "-o", "lib.so", "h.cpp", f"-I{root}/include",
                        f"-I{root}/include/vltstd", "-Io", "-Wl,--whole-archive", *archive, "-Wl,--no-whole-archive",
                        *[f"{root}/include/{c}" for c in ("verilated.cpp", "verilated_threads.cpp")]],
                       cwd=t, check=True, capture_output=True)
        shutil.rmtree(os.path.join(t, "o"))
        json.dump(plist, open(os.path.join(t, "ports.json"), "w"))
        try:
            os.rename(t, d)
        except OSError:                 # another process was faster
            shutil.rmtree(t)
    return lib, json.load(open(ports))


class Sim:
    def __init__(self, files, top, defines=(), port_files=None):
        path, ports = build(files, top, defines, port_files)
        d = self.__dict__
        d["_lib"] = ctypes.CDLL(path)
        d["_set"], d["_get"] = {}, {}
        self._lib.make.restype = ctypes.c_void_p
        for n, way, _ in ports:
            if n != "clk":
                d["_get"][n] = g = getattr(self._lib, "get_" + n)
                g.argtypes, g.restype = [ctypes.c_void_p], ctypes.c_uint32
                if way == "input":
                    d["_set"][n] = s = getattr(self._lib, "set_" + n)
                    s.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        for f in ("destroy", "settle", "clock_"):
            getattr(self._lib, f).argtypes = [ctypes.c_void_p]
        d["_p"] = self._lib.make()

    def __getattr__(self, n):
        try:
            return self.__dict__["_get"][n](self.__dict__["_p"])
        except KeyError:
            raise AttributeError(n) from None

    def __setattr__(self, n, v):
        self._set[n](self._p, v)

    def clock(self):
        self._lib.clock_(self._p)

    def settle(self):
        self._lib.settle(self._p)

    def __del__(self):
        if self.__dict__.get("_p"):
            self._lib.destroy(self._p)
