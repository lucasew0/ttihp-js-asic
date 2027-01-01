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


def _ports(files, top):
    """[(name, "input"/"output", width)] from the module's header (one ANSI-style port per name)"""
    for f in files:
        text = re.sub(r"//[^\n]*|/\*.*?\*/", "", open(f).read(), flags=re.S)
        m = re.search(rf"\bmodule\s+{top}\s*(?:#\s*\(.*?\)\s*)?\((.*?)\)\s*;", text, re.S)
        if m:
            break
    out, way, width = [], None, 1
    for item in m.group(1).split(","):
        p = re.fullmatch(r"\s*(input|output)?\s*(?:wire|reg|logic)?\s*(?:signed)?\s*(?:\[\s*(\d+)\s*:\s*0\s*\])?\s*(\w+)\s*", item)
        if p.group(1):
            way, width = p.group(1), int(p.group(2) or 0) + 1
        out.append((p.group(3), way, width))
    if out[0][1] is None:               # a netlist lists the names only and says the rest in the body
        body = text[m.end():text.index("endmodule", m.end())]
        said = {n: (w, int(h or 0) + 1) for w, h, n in re.findall(r"^\s*(input|output)\s+(?:\[(\d+):0\]\s*)?(\w+)\s*;", body, re.M)}
        out = [(n, *said[n]) for n, _, _ in out]
    return out


def build(files, top, defines=()):
    """Compile once per content; returns (library path, ports)."""
    files = [os.path.abspath(f) for f in files]
    key = hashlib.sha256(repr((top, sorted(defines))).encode() + open(__file__, "rb").read())
    for f in files + [HARNESS]:
        key.update(open(f, "rb").read())
    d = os.path.join(tempfile.gettempdir(), "verify-sim-cache", key.hexdigest()[:24])
    lib, ports = os.path.join(d, "lib.so"), os.path.join(d, "ports.json")
    if not os.path.exists(ports):
        os.makedirs(os.path.dirname(d), exist_ok=True)
        t = tempfile.mkdtemp(dir=os.path.dirname(d))
        plist = _ports(files, top)
        code = ""
        for n, way, _ in plist:
            if n == "clk":
                continue
            code += f'uint32_t get_{n}(void *p) {{ return static_cast<MODEL *>(p)->{n}; }}\n'
            if way == "input":
                code += f'void set_{n}(void *p, uint32_t v) {{ static_cast<MODEL *>(p)->{n} = v; }}\n'
        outs = [n for n, way, _ in plist if way == "output"]
        code += ("uint32_t quiet(void *p, uint32_t n) {\n  auto m = static_cast<MODEL *>(p); uint32_t k = 0;\n"
                 + "".join(f"  auto o{i} = m->{n};\n" for i, n in enumerate(outs)) + "  while (k < n) {\n    clock_(p); k++;\n    if ("
                 + " || ".join(f"o{i} != m->{n}" for i, n in enumerate(outs)) + ") break;\n  }\n  return k;\n}\n")
        with open(os.path.join(t, "h.cpp"), "w") as f:
            f.write(open(HARNESS).read().replace("HEADER", f'"V{top}.h"').replace("ROOT", f'"V{top}___024root.h"').replace("MODEL", f"V{top}").replace(
                "PORTS\n", code.replace("MODEL", f"V{top}")))
        r = subprocess.run(["verilator", "--cc", "--build", "-j", "4", "-O3", "--x-assign", "unique",
                            "--x-initial", "unique", "-Wno-fatal", "--no-timing", "-Wno-lint", "-Wno-TIMESCALEMOD", "-CFLAGS", os.environ.get("VERIFY_OPT", "-O1") + " -fPIC", "-Mdir", "o",
                            "--top-module", top, *["-I" + d for d in sorted({os.path.dirname(f) for f in files})], *["-D" + x for x in defines], *files], cwd=t, capture_output=True, text=True)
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
    def __init__(self, files, top, defines=()):
        path, ports = build(files, top, defines)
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
        d["_pid"], d["_p"] = os.getpid(), self._lib.make()
        self._lib.state_size.argtypes, self._lib.state_size.restype = [ctypes.c_void_p], ctypes.c_uint32
        self._lib.edge.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._lib.clocks.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._lib.quiet.argtypes, self._lib.quiet.restype = [ctypes.c_void_p, ctypes.c_uint32], ctypes.c_uint32
        for f in ("state_get", "state_put"):
            getattr(self._lib, f).argtypes = [ctypes.c_void_p, ctypes.c_void_p]

    def __getattr__(self, n):
        try:
            return self.__dict__["_get"][n](self.__dict__["_p"])
        except KeyError:
            raise AttributeError(n) from None

    def __setattr__(self, n, v):
        self._set[n](self._p, v)

    def clock(self):
        self._lib.clock_(self._p)

    def edge(self, level):
        """Half a clock, for benches that look at the wires on half clocks: a rising edge (1), then a falling one (0)."""
        self._lib.edge(self._p, level)

    def clocks(self, n):
        self._lib.clocks(self._p, n)

    def quiet(self, n):
        """Clock until an output changes, `n` clocks at most. Returns how many were done."""
        return self._lib.quiet(self._p, n)

    def snapshot(self):
        """The whole state, to be given back to `restore` of this same object."""
        buf = ctypes.create_string_buffer(self._lib.state_size(self._p))
        self._lib.state_get(self._p, buf)
        return buf

    def restore(self, buf):
        self._lib.state_put(self._p, buf)

    def settle(self):
        self._lib.settle(self._p)

    def __del__(self):
        if self.__dict__.get("_p") and self._pid == os.getpid():        # a forked child has its parent's model but not Verilator's threads, and would wait for them for ever
            self._lib.destroy(self._p)
