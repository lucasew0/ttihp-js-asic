"""Load Verilog as pure functions: (inputs, state) -> (outputs, next state), as z3 terms.

Yosys reads the RTL and its functional backend writes one SMT-LIB function per module, so nothing
here interprets Verilog. State variables keep their Verilog register names. Submodules named in
`cut` are removed and their pins become ports of the module (`cell.pin`), which lets each module be
proved alone."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
YOSYS = (os.environ.get("YOSYS") or shutil.which("yowasp-yosys")
         or shutil.which("yowasp-yosys", path=os.path.dirname(sys.executable)) or "yosys")


def _run_yosys(script, cwd):
    with open(os.path.join(cwd, "run.ys"), "w") as f:
        f.write(script)
    r = subprocess.run([YOSYS, "-q", "run.ys"], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"yosys failed: {r.stderr[-2000:] or r.stdout[-2000:]}")


class Registers(dict):
    """Yosys drops a register that never changes or that nothing reads. Such a one is then any value at all, so a proof that
    speaks about it fails with a counterexample instead of a crash (and one that holds for every value still holds)."""

    def __init__(self, items, files, prefix):
        super().__init__(items)
        self.source = files if isinstance(files, str) else "\n".join(open(f).read() for f in files)
        self.prefix = prefix

    def __missing__(self, name):
        plain = re.sub(r"(_\d+_)?$", "", name.split(".")[-1])
        for m in re.finditer(r"\breg\s*(?:\[\s*(\d+)\s*:\s*0\s*\])?([^;()]*);", self.source):
            if re.search(rf"(^|[\s,]){re.escape(plain)}\b", m[2]):
                self[name] = z3.BitVec(f"{self.prefix}gone:{name}", int(m[1] or 0) + 1)
                return self[name]
        raise KeyError(name)

    def each(self, change, without=()):
        """The same with every term changed."""
        return Registers({n: change(t) for n, t in self.items() if n not in without}, self.source, self.prefix)


class Rtl:
    """`inputs` and `state` map a name to a fresh z3 constant, `outputs` and `next` to a term over them."""

    def __init__(self, files, top, cut=(), defines=(), prefix="", params=None, phases=False):
        """`phases`: one step is half a clock, and the clock is an input. So a latch can be read too."""
        cache = os.path.join(tempfile.gettempdir(), "verify-smt-cache")
        os.makedirs(cache, exist_ok=True)
        key = hashlib.sha256(repr((top, sorted(cut), sorted(defines), params, *["phases"] * phases)).encode())
        for f in files + [os.path.join(HERE, "ff_map.v"), __file__]:
            with open(f, "rb") as fh:
                key.update(fh.read())
        path = os.path.join(cache, key.hexdigest() + ".smt2")
        if not os.path.exists(path):
            with tempfile.TemporaryDirectory() as d:
                names = []
                for i, f in enumerate(files):
                    names.append(f"f{i}_{os.path.basename(f)}")
                    shutil.copy(f, os.path.join(d, names[-1]))
                shutil.copy(os.path.join(HERE, "ff_map.v"), d)
                chparam = "".join(f"chparam -set {k} {v} {top}\n" for k, v in (params or {}).items())
                _run_yosys(f"read_verilog -sv {' '.join('-D' + x for x in defines)} {' '.join(names)}\n"
                           f"{chparam}hierarchy -check -top {top}\n"
                           + "".join(f"expose -evert t:{c} t:*?{c}?*\n" for c in cut) +
                           "proc\nflatten\nmemory_map\n" + "clk2fflogic\n" * phases + "setundef -undriven -expose\nopt -nodffe -nosdff\ndffunmap\n"
                           "techmap -map ff_map.v\nopt_clean\nrename -wire\nrename -top top\n"
                           "write_functional_smt2 out.smt2\n", d)
                shutil.move(os.path.join(d, "out.smt2"), path + f".{os.getpid()}")
                os.replace(path + f".{os.getpid()}", path)
        self._load(open(path).read(), prefix)
        self.state, self.next = Registers(self.state, files, prefix + "S:"), Registers(self.next, files, prefix + "N:")

    def _load(self, text, prefix):
        def fields(kind):
            m = re.search(rf"\(declare-datatype top_{kind}\n(.*?)\)\)\)\n?(?=\(declare|\(define)", text, re.S)
            return re.findall(rf"\(top_{kind}_(\S+) \(_ BitVec (\d+)\)\)", m.group(1) + ")))")
        self.widths = {}
        decl, args = [], {}
        for kind in ("Inputs", "State"):
            args[kind] = []
            for n, w in fields(kind):
                decl.append(f"(declare-const |{prefix}{kind[0]}:{n}| (_ BitVec {w}))")
                args[kind].append(f"|{prefix}{kind[0]}:{n}|")
        def ctor(kind):
            return f"(top_{kind} {' '.join(args[kind])})" if args[kind] else f"top_{kind}"
        call = f"(top {ctor('Inputs')} {ctor('State')})"
        probe = []
        outs = [("O", n, w, f"(top_Outputs_{n} (first {call}))") for n, w in fields("Outputs")]
        outs += [("N", n, w, f"(top_State_{n} (second {call}))") for n, w in fields("State")]
        for k, n, w, e in outs:
            decl.append(f"(declare-const |{prefix}{k}:{n}| (_ BitVec {w}))")
            probe.append(f"(assert (= |{prefix}{k}:{n}| {e}))")
        body = re.sub(r"\(assert\s+\(=\s*\(top_State_.*", "", text, flags=re.S)     # drop initial values
        body = re.sub(r"\(declare-const top-initial \S+\)", "", body)
        terms = z3.parse_smt2_string(body + "\n".join(decl + probe))
        clean = lambda n: n[:-3] if n.endswith("$ff") else n
        self.inputs = {n: z3.BitVec(f"{prefix}I:{n}", int(w)) for n, w in fields("Inputs")}
        self.state = {clean(n): z3.BitVec(f"{prefix}S:{n}", int(w)) for n, w in fields("State")}
        self.outputs, self.next = {}, {}
        for (k, n, w, _), t in zip(outs, terms):
            e = z3.simplify(t.arg(1))
            (self.outputs if k == "O" else self.next)[clean(n) if k == "N" else n] = e

    def fix(self, values):
        """The same module with these inputs/state always at `values`; what is fixed is no longer listed."""
        self.outputs = {n: z3.simplify(self.subst(t, values)) for n, t in self.outputs.items()}
        self.next = self.next.each(lambda t: z3.simplify(self.subst(t, values)), without=values)
        self.state = self.state.each(lambda v: v, without=values)
        self.inputs = {n: v for n, v in self.inputs.items() if n not in values}
        return self

    def subst(self, term, values):
        """`term` with inputs/state (given by name) replaced; values are z3 terms or ints."""
        pairs = []
        for n, v in values.items():
            c = self.inputs.get(n, self.state.get(n))
            pairs.append((c, z3.BitVecVal(v, c.size()) if isinstance(v, int) else v))
        return z3.substitute(term, *pairs)
