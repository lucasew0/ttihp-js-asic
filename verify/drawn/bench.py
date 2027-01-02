"""The bench of the drawn protocols: the wires of one protocol, with the chip at one end and a partner written in Python at the other.

    python bench.py JUDGE.py SOLUTION.py                 the chip, running the solution's programs (the chip's own Verilog, simulated)
    python bench.py JUDGE.py REFERENCE.py --reference    a device written in Python in the place of the chip, to test a judge without a chip
      --runs 10        so many runs of each scenario, each with its own random numbers
      --first 0        number of the first run
      --seed TEXT      random numbers come from this text, the scenario's name and the number of the run
      --only NAME      one scenario
      --vcd FILE       write the wires of the first failed run (or of the last run) to a VCD file
      --jobs 4         runs at the same time
      --draw US,NS     with --only and --first: run once and print the wires from US microseconds on, one character for NS nanoseconds

BENCH.md explains what a judge, a solution and a reference contain."""

import argparse
import ctypes
import hashlib
import heapq
import importlib.util
import inspect
import os
import random
import subprocess
import sys
import tempfile
import threading
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "..", "..", "sw"), os.path.join(HERE, "sw")):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

CLOCK_NS = 1e3 / 60
HALF_NS = CLOCK_NS / 2
KINDS = ("in", "out", "od", "io", "io-down")


# ---------------------------------------------------------------------------------------------------------------- time and wires

class Task:
    """A process that runs beside the others. `await task` waits for its end and gives its result."""

    def __init__(self, kernel, coro, side):
        self.kernel, self.coro, self.side = kernel, coro, side
        self.done, self.result, self.waiters, self.stopped = False, None, [], False

    def cancel(self):
        if not self.done:
            self.done = self.stopped = True
            self.coro.close()
            self._wake()

    def _wake(self):
        for t in self.waiters:
            self.kernel.ready(t, self.result)
        self.waiters = []

    def _step(self, value):
        if self.done:
            return
        try:
            ask = self.coro.send(value)
        except StopIteration as e:
            self.done, self.result = True, e.value
            self._wake()
            return
        except Stop:
            self.done = self.stopped = self.kernel.over = True
            return
        ask(self)

    def __await__(self):
        if not self.done:
            yield lambda t: self.waiters.append(t)
        return self.result


class Stop(Exception):
    """Ends a run early: the verdict is already clear."""


class Signal:
    def __init__(self, name, kind):
        if kind not in KINDS:
            raise ValueError(f"signal {name}: kind {kind!r} is none of {KINDS}")
        self.name, self.kind = name, kind
        self.pull = 0 if kind == "io-down" else 1
        self.partner, self.chip = None, None        # what each side drives: 0, 1 or None
        self.level = self.pull
        self.log = []                               # [(ns, level)]
        self.chip_log = []                          # [(ns, what the chip drives: 0, 1 or None)]


class Kernel:
    def __init__(self, signals, rng):
        self.now, self.rng, self.heap, self.seq = 0.0, rng, [], 0
        self.sig = {n: Signal(n, k) for n, k in signals.items()}
        self.edge_waiters = []                      # [task, names, kind, alive flag]
        self.failures, self.notes, self.recording = [], [], False
        self.runnable, self.over = [], False
        self.on_partner = None                      # called when the partner's side of a wire changes

    # processes
    def start(self, coro, side=None):
        t = Task(self, coro, side)
        self.ready(t, None)
        return t

    def ready(self, task, value):
        self.runnable.append((task, value))

    def at(self, ns, fn):
        self.seq += 1
        heapq.heappush(self.heap, (ns, self.seq, fn))

    def settle(self):
        while self.runnable and not self.over:
            t, v = self.runnable.pop(0)
            t._step(v)

    # wires
    def drive(self, name, side, v):
        s = self.sig[name]
        if v is not None:
            v = int(v)
        if s.kind == "od" and v == 1:
            if side == "chip":
                self.fail(f"{name} is an open-drain wire, and the chip drives it high")
            v = None
        if side == "partner":
            if s.kind == "out":
                raise ValueError(f"{name} belongs to the chip; the partner can't drive it")
            if s.partner == v:
                return
            s.partner = v
        else:
            if s.kind == "in" and v is not None:
                self.fail(f"the chip drives {name}, which belongs to the partner")
            if s.chip == v:
                return
            s.chip = v
            if self.recording:
                s.chip_log.append((self.now, v))
        if s.partner is not None and s.chip is not None and s.partner != s.chip and s.kind != "od":
            self.at(self.now + 40, lambda: self._clash(s))          # 40 ns of overlap are forgiven
        given = [x for x in (s.partner, s.chip) if x is not None]
        level = min(given) if given else s.pull
        if level != s.level:
            s.level = level
            if self.recording:
                s.log.append((self.now, level))
            kind = "rise" if level else "fall"
            hit = [w for w in self.edge_waiters if name in w[1] and w[2] in ("any", kind)]
            if hit:
                self.edge_waiters = [w for w in self.edge_waiters if w not in hit]
                for w in hit:
                    w[3][0] = False
                    self.ready(w[0], (name, self.now))
        if self.on_partner:
            self.on_partner()

    def _clash(self, s):
        if s.partner is not None and s.chip is not None and s.partner != s.chip:
            self.fail(f"{s.name}: both sides drive it, the chip {s.chip} and the partner {s.partner}")

    def wait_edge(self, names, kind, timeout):
        def ask(task):
            alive = [True]
            w = [task, names, kind, alive]
            self.edge_waiters.append(w)
            if timeout is not None:
                def late():
                    if alive[0]:
                        alive[0] = False
                        self.edge_waiters.remove(w)
                        self.ready(task, None)
                self.at(self.now + timeout, late)
        return ask

    def fail(self, why):
        if len(self.failures) < 20:
            self.failures.append((self.now, why))


class Wait:
    def __init__(self, ask):
        self.ask = ask

    def __await__(self):
        return (yield self.ask)


class Side:
    """What a partner (in a judge) or a reference (in the place of the chip) can do with the wires. Times are in ns."""

    def __init__(self, kernel, side):
        self._k, self._side = kernel, side
        self.rng = kernel.rng
        self._t0 = 0.0

    @property
    def now(self):
        """ns since the start of the run"""
        return self._k.now - self._t0

    def level(self, name):
        return self._k.sig[name].level

    def drive(self, name, level):
        """Drive a wire 0 or 1. On an open-drain wire 1 lets go."""
        self._k.drive(name, self._side, level)

    def release(self, name):
        self._k.drive(name, self._side, None)

    def delay(self, ns):
        """await w.delay(ns)"""
        k = self._k
        return Wait(lambda t: k.at(k.now + max(0.0, ns), lambda: k.ready(t, None)))

    def until(self, ns):
        """await w.until(ns): wait for that time of the run (at once if it is over)"""
        return self.delay(ns - self.now)

    async def edge(self, names, kind="any", timeout=None):
        """The next edge ("rise", "fall" or "any") on a wire or on one of several, that comes after this call.
        One name: gives its time. A list of names: gives (name, time). None if `timeout` ns go by first."""
        one = isinstance(names, str)
        r = await Wait(self._k.wait_edge([names] if one else list(names), kind, timeout))
        if r is None:
            return None
        return r[1] - self._t0 if one else (r[0], r[1] - self._t0)

    async def rise(self, name, timeout=None):
        return await self.edge(name, "rise", timeout)

    async def fall(self, name, timeout=None):
        return await self.edge(name, "fall", timeout)

    async def wait_level(self, name, level, timeout=None):
        """Until the wire has this level. Gives the time, at once if it has it already; None after `timeout` ns."""
        if self.level(name) == level:
            return self.now
        return await self.edge(name, "rise" if level else "fall", timeout)

    def start(self, coro):
        """Run a coroutine beside this one. Gives a task: `await task`, `task.done`, `task.result`, `task.cancel()`"""
        return self._k.start(coro, self._side)


class World(Side):
    """The `w` of a judge: the partner's side of the wires, the host, and the verdict."""

    def __init__(self, kernel, run_command):
        super().__init__(kernel, "partner")
        self._run_command = run_command

    def host(self, command, *args):
        """Give the host a command, as the task describes it. Commands are done one after another.
        Gives a task at once; `await w.host(...)` waits for the command's result."""
        return self._run_command(command, args)

    def check(self, condition, why):
        """If not `condition`, the run has failed. It goes on, to find more. Gives the condition back."""
        if not condition:
            self._k.fail(why)
        return bool(condition)

    def fail(self, why):
        """The run has failed, and ends here."""
        self._k.fail(why)
        raise Stop

    def note(self, text):
        """Only for the log"""
        self._k.notes.append((self._k.now, str(text)))

    def edges(self, name, since=0.0):
        """[(ns, level)] of a wire since that time"""
        return [(t - self._t0, v) for t, v in self._k.sig[name].log if t - self._t0 >= since]

    def chip_drives(self, name, since=0.0):
        """[(ns, 0, 1 or None)]: what the chip did with its side of the wire. None: it let go"""
        return [(t - self._t0, v) for t, v in self._k.sig[name].chip_log if t - self._t0 >= since]


# --------------------------------------------------------------------------------------------------------------------- the chip

def library():
    """The chip as a C library: chip.so beside this file, or built from src/ with Verilator."""
    ready = os.path.join(HERE, "chip.so")
    if os.path.exists(ready):
        return ready
    src, top = os.path.join(HERE, "..", "..", "src"), "tt_um_lucasew0_braavos"
    files = [os.path.join(src, f) for f in sorted(os.listdir(src)) if f.endswith(".v") and f != "sram_bb.v"]
    files.append(os.path.join(HERE, "..", "fuzz", "sram_fast.v"))
    shim = os.path.join(HERE, "chip.cpp")
    key = hashlib.sha256(b"".join(open(f, "rb").read() for f in files + [shim])).hexdigest()[:20]
    lib = os.path.join(tempfile.gettempdir(), f"drawn-chip-{key}.so")
    if not os.path.exists(lib):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["verilator", "--cc", "--build", "-j", "4", "-O3", "--x-assign", "unique", "--x-initial", "unique", "--no-timing",
                            "-Wno-fatal", "-Wno-lint", "-Wno-TIMESCALEMOD", "-CFLAGS", "-O2 -fPIC", "-Mdir", d, "--top-module", top,
                            "-I" + src, *files], check=True, capture_output=True)
            root = subprocess.run(["verilator", "--getenv", "VERILATOR_ROOT"], capture_output=True, text=True).stdout.strip()
            subprocess.run(["g++", "-O2", "-fPIC", "-shared", "-o", lib + str(os.getpid()), shim, "-I" + d, f"-I{root}/include", f"-I{root}/include/vltstd",
                            "-Wl,--whole-archive", os.path.join(d, f"V{top}__ALL.a"), "-Wl,--no-whole-archive",
                            *[f"{root}/include/{c}" for c in ("verilated.cpp", "verilated_threads.cpp")]], check=True, capture_output=True)
            os.rename(lib + str(os.getpid()), lib)
    return lib


class HostError(Exception):
    pass


class Host:
    """What the solution's Python may do: it is the computer that sits on the chip's SPI port. Every call takes time on the wires of that port."""

    def __init__(self, ask):
        self._ask = ask

    def write(self, addr, words):
        """Write 16-bit words from this host address on"""
        words = [words] if isinstance(words, int) else list(words)
        if not words:
            return
        if any(type(w) is not int or not 0 <= w <= 0xFFFF for w in words):
            raise HostError(f"words are whole numbers from 0 to 65535, not {words}")
        self._ask(("spi", [0x02, addr >> 8, addr & 0xFF] + [b for w in words for b in (w >> 8, w & 0xFF)]))

    def read(self, addr, n=1):
        """Read n words; a number if n is 1, else a list. Only the first word of a read takes something out of a queue."""
        got = self._ask(("spi", [0x03, addr >> 8, addr & 0xFF, 0] + [0] * (2 * n)))[4:]
        words = [got[2 * i] << 8 | got[2 * i + 1] for i in range(n)]
        return words[0] if n == 1 else words

    def setup_engine(self, e, prog, div, shift=0, code=0, lanecfg=0, lanein0=0, lanein1=0, sscfg=0, frac=0):
        """As in docs/first-program.md: load an assembled program into bit-engine e and write its settings"""
        from braavos import regs as R
        R.check_divider(div, frac, sscfg)
        self.write(R.BANK_BASE + R.STORE_WORDS * e + prog.origin, prog.words)
        self.write(R.eng(e, R.E_START), [prog.start, prog.wrap_target << 8 | prog.wrap, div, frac, shift, code, lanecfg, lanein0, lanein1, sscfg])

    def sleep_us(self, us):
        self._ask(("sleep", us * 1e3))

    def irq(self):
        """The level of the chip's interrupt pin to the host (uo[6])"""
        return self._ask(("irq",))

    def now_us(self):
        return self._ask(("now",)) / 1e3


class Chip:
    """The simulated chip on the wires, and the host beside it"""

    SPI_HALF = 5 * CLOCK_NS             # the host's SCK: 6 MHz

    def __init__(self, kernel, solution):
        self.k, self.s = kernel, solution
        lib = self.lib = ctypes.CDLL(library())
        lib.make.restype = ctypes.c_void_p
        lib.run.argtypes, lib.run.restype = [ctypes.c_void_p, ctypes.c_uint32], ctypes.c_uint32
        lib.outputs.argtypes, lib.outputs.restype = [ctypes.c_void_p], ctypes.c_uint32
        lib.inputs.argtypes = [ctypes.c_void_p] + [ctypes.c_uint32] * 3
        lib.destroy.argtypes = [ctypes.c_void_p]
        self.p, self.h = lib.make(), 0          # h: half clocks done
        self.spi, self.rst = 0x40, 0
        self.pins = self._pins(solution.PINS)
        self.out = lib.outputs(self.p)
        self.transfers = 0
        self.host_rng = random.Random(kernel.rng.random())
        kernel.on_partner = self._inputs
        self._inputs()

    def _pins(self, given):
        """{signal: [pin numbers]}: 0-7 uio, 8-13 uo, 16-20 ui"""
        out, used = {}, {}
        if set(given) != set(self.k.sig):
            raise HostError(f"PINS has to name these signals: {sorted(self.k.sig)}")
        for name, pins in given.items():
            kind, out[name] = self.k.sig[name].kind, []
            for p in [pins] if isinstance(pins, str) else pins:
                group, num = p.rstrip("0123456789"), int(p[len(p.rstrip("0123456789")):])
                top = {"uio": 8, "uo": 6, "ui": 5}.get(group, 0)
                if num >= top:
                    raise HostError(f"no such protocol pin: {p}")
                if group == "ui" and kind == "out" or group == "uo" and kind == "in":
                    raise HostError(f"{name} can't be on {p}")
                n = num + {"uio": 0, "uo": 8, "ui": 16}[group]
                if n in used:
                    raise HostError(f"{p} is used twice")
                used[n] = name
                out[name].append(n)
            if kind in ("od", "io", "io-down") and any(8 <= n < 16 for n in out[name]):
                raise HostError(f"{name} is shared, and a uo pin can never let go of it")
        return out

    def _inputs(self):
        ui, uio = self.spi, 0xFF
        for name, pins in self.pins.items():
            if not self.k.sig[name].level:
                for p in pins:
                    if p < 8:
                        uio &= ~(1 << p)
            else:
                for p in pins:
                    if p >= 16:
                        ui |= 1 << p - 16
        self.lib.inputs(self.p, self.rst, ui, uio)

    def _outputs(self):
        new = self.lib.outputs(self.p)
        if (new ^ self.out) & 0xFFFF3F or self.out is None:
            self.out = new
            self.drive()
        self.out = new

    def drive(self):
        uo, val, oe = self.out & 0xFF, self.out >> 8 & 0xFF, self.out >> 16
        for name, pins in self.pins.items():
            given = [uo >> p - 8 & 1 if p >= 8 else val >> p & 1 for p in pins if 8 <= p < 16 or p < 8 and oe >> p & 1]
            if given and min(given) != max(given) and self.k.sig[name].kind != "od":
                self.k.fail(f"{name}: two pins of the chip drive it against each other")
            if self.k.sig[name].kind == "od" and 1 in given:
                self.k.fail(f"{name} is an open-drain wire, and the chip drives it high")
            self.k.drive(name, "chip", min(given) if given else None)

    def advance(self, ns):
        """Let the chip run up to this time, or to its next change of an output"""
        n = int(ns / HALF_NS + 1e-6) - self.h
        if n > 0:
            self.h += self.lib.run(self.p, min(n, 1 << 30))
            self.k.now = max(self.k.now, self.h * HALF_NS)
            self._outputs()

    # the host
    async def transfer(self, data):
        k, wait = self.k, Side(self.k, "chip")
        self.transfers += 1
        await wait.delay(self.host_rng.uniform(0, 10e3))             # a computer has other things to do as well
        half, t, got = self.SPI_HALF, k.now, []

        def put(v):
            self.spi = v
            self._inputs()
        async def half_bit():
            nonlocal t
            t += half
            await Wait(lambda task: k.at(t, lambda: k.ready(task, None)))
        put(0)
        await half_bit()
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                mosi = (byte >> i & 1) << 5
                put(mosi)
                await half_bit()
                v = v << 1 | self.out >> 7 & 1
                put(mosi | 0x80)
                await half_bit()
            got.append(v)
        put(0)
        await half_bit()
        put(0x40)
        await half_bit()
        return got

    async def call(self, fn, *args):
        """Run a function of the solution: it is ordinary Python in a thread of its own, and the bench's time stands still except while it waits for the chip"""
        ours, theirs, box = threading.Semaphore(0), threading.Semaphore(0), {}

        def ask(what):
            box["ask"] = what
            ours.release()
            theirs.acquire()
            return box["answer"]

        def body():
            try:
                box["result"] = fn(Host(ask), *args)
            except BaseException:
                box["error"] = traceback.format_exc()
            box["ask"] = None
            ours.release()
        threading.Thread(target=body, daemon=True).start()
        while True:
            ours.acquire()
            what = box["ask"]
            if what is None:
                break
            if what[0] == "spi":
                box["answer"] = await self.transfer(what[1])
            elif what[0] == "sleep":
                box["answer"] = await Side(self.k, "chip").delay(what[1])
            elif what[0] == "irq":
                box["answer"] = self.out >> 6 & 1
            else:
                box["answer"] = self.k.now
            theirs.release()
        if "error" in box:
            self.k.fail("the host's program stopped: " + box["error"].strip().splitlines()[-1])
            self.k.notes.append((self.k.now, box["error"]))
            raise Stop
        return box.get("result")

    async def begin(self):
        side = Side(self.k, "chip")
        await side.delay(10 * CLOCK_NS)
        self.rst = 1
        self._inputs()
        await side.delay(5 * CLOCK_NS)
        self.drive()
        await self.call(self.s.load)

    async def command(self, name, args):
        return await self.call(self.s.do, name, *args)

    async def idle(self):
        if hasattr(self.s, "idle"):
            await self.call(self.s.idle)
            return True

    def close(self):
        self.lib.destroy(self.p)


class Reference:
    """A device in Python where the chip would be"""

    def __init__(self, kernel, module):
        self.k, self.c = kernel, Side(kernel, "chip")
        self.dev = module.Reference(self.c)
        self.transfers = 0

    async def begin(self):
        self.k.start(self.dev.main(), "chip")
        await self.c.delay(1)

    async def command(self, name, args):
        await self.c.delay(self.c.rng.uniform(0, 20e3))
        return await self.dev.do(name, *args)

    async def idle(self):
        pass

    def advance(self, ns):
        self.k.now = max(self.k.now, ns)

    def close(self):
        pass


# ----------------------------------------------------------------------------------------------------------------------- a run

def load_module(path):
    path = os.path.abspath(path)
    name = "m_" + hashlib.sha256(path.encode()).hexdigest()[:12]
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    sys.path.insert(0, os.path.dirname(path))
    try:
        spec.loader.exec_module(m)
    finally:
        sys.path.remove(os.path.dirname(path))
    return m


def one_run(judge, other, reference, scenario, seed, vcd=None, draw=None):
    """Returns (failures, notes, transfers): a run is right if there are no failures"""
    fn, limit_us = judge.SCENARIOS[scenario]
    k = Kernel(judge.SIGNALS, random.Random(f"{seed} {scenario}"))
    try:
        chip = (Reference if reference else Chip)(k, other)
    except HostError as e:
        return [(0, str(e))], [], 0
    queue, state = [], {}

    def submit(command, args):
        async def wait():
            k.ready(host_task, None) if state.pop("asleep", None) else None
            while "r" not in cell:
                await Wait(lambda t: cell.setdefault("w", []).append(t))
            return cell["r"]
        cell = {}
        queue.append((command, args, cell))
        return k.start(wait())

    async def host():
        while True:
            if queue:
                command, args, cell = queue.pop(0)
                try:
                    cell["r"] = await chip.command(command, args)
                except Stop:
                    k.over = True
                    return
                for t in cell.get("w", []):
                    k.ready(t, None)
            elif not await chip.idle():
                def ask(t):
                    state["asleep"] = True
                await Wait(ask)
            else:
                await Side(k, "chip").delay(1e3)

    w = World(k, submit)
    host_task = None

    async def main():
        nonlocal host_task
        # the partner sets its idle levels before the chip is loaded, if the judge says which
        for name, v in getattr(judge, "IDLE", {}).items():
            k.drive(name, "partner", v)
        await chip.begin()
        await w.delay(20e3)
        k.recording = True
        for s in k.sig.values():
            s.log, s.chip_log = [(k.now, s.level)], [(k.now, s.chip)]
        k.failures = []                     # what the wires did while the chip was being loaded doesn't count
        w._t0 = k.now
        if reference:
            chip.c._t0 = k.now
        host_task = k.start(host())
        k.at(k.now + limit_us * 1e3, lambda: (k.fail(f"not finished after {limit_us} us"), setattr(k, "over", True)))
        await fn(w)

    first = k.start(main())
    try:
        while not k.over:
            k.settle()
            if k.over or first.done:
                break
            if not k.heap and reference:
                k.fail("nothing more will happen")
                break
            when = k.heap[0][0] if k.heap else k.now + 1e6
            chip.advance(when)
            if k.runnable:
                continue
            if k.heap and int(k.heap[0][0] / HALF_NS + 1e-6) * HALF_NS <= k.now + 1e-6 or reference:
                t, _, f = heapq.heappop(k.heap)
                k.now = max(k.now, t)
                f()
    except Exception:
        k.fail("the judge or the reference stopped: " + traceback.format_exc().strip().splitlines()[-1])
        k.notes.append((k.now, traceback.format_exc()))
    if vcd:
        write_vcd(vcd, k, w._t0)
    if draw:
        for s in k.sig.values():
            at = [[v for t, v in s.log if t - w._t0 <= draw[0] * 1e3 + (i + 0.5) * draw[1]][-1:] for i in range(150)]
            print(f"{s.name:>12} " + "".join(" " if not v else "-" if v[0] else "_" for v in at))
    chip.close()
    return [(t - w._t0, why) for t, why in k.failures], [(t - w._t0, x) for t, x in k.notes], chip.transfers


def write_vcd(path, k, t0):
    """Every wire, and for each wire what the chip drives (z: nothing)"""
    ev = []
    for i, s in enumerate(k.sig.values()):
        ev += [(t, 2 * i, v) for t, v in s.log] + [(t, 2 * i + 1, v) for t, v in s.chip_log]
    with open(path, "w") as f:
        f.write("$timescale 1 ps $end\n$scope module bench $end\n")
        for i, s in enumerate(k.sig.values()):
            f.write(f"$var wire 1 {chr(33 + 2 * i)} {s.name} $end\n$var wire 1 {chr(34 + 2 * i)} {s.name}_chip $end\n")
        f.write("$upscope $end\n$enddefinitions $end\n")
        for t, i, v in sorted(ev, key=lambda e: e[0]):
            f.write(f"#{round((t - t0) * 1000)}\n{'z' if v is None else v}{chr(33 + i)}\n")


def _job(a):
    judge, other, reference, scenario, seed = a
    return one_run(load_module(judge), load_module(other), reference, scenario, seed)


def trial(judge, other, reference=False, runs=10, first=0, seed="practice", only=None, jobs=4):
    """[(scenario, number, failures, notes, transfers)]"""
    import multiprocessing as mp
    names = [n for n in load_module(judge).SCENARIOS if only in (None, n)]
    if not reference:
        library()
    todo = [(n, i) for n in names for i in range(first, first + runs)]
    args = [(judge, other, reference, n, f"{seed} {i}") for n, i in todo]
    if jobs > 1 and len(todo) > 1:
        with mp.get_context("fork").Pool(jobs, maxtasksperchild=8) as pool:
            res = pool.map(_job, args, chunksize=1)
    else:
        res = [_job(a) for a in args]
    return [(n, i, *r) for (n, i), r in zip(todo, res)]


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("judge"), p.add_argument("other")
    p.add_argument("--reference", action="store_true")
    p.add_argument("--runs", type=int, default=10), p.add_argument("--first", type=int, default=0), p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--seed", default="practice"), p.add_argument("--only"), p.add_argument("--vcd"), p.add_argument("--notes", action="store_true")
    p.add_argument("--draw")
    a = p.parse_args()
    if a.draw:
        name = a.only or next(iter(load_module(a.judge).SCENARIOS))
        r = one_run(load_module(a.judge), load_module(a.other), a.reference, name, f"{a.seed} {a.first}", a.vcd, [float(x) for x in a.draw.split(",")])
        print(f"{name}, run {a.first}:", "right" if not r[0] else [f"at {t / 1e3:.3f} us: {why}" for t, why in r[0][:6]])
        return bool(r[0])
    res = trial(a.judge, a.other, a.reference, a.runs, a.first, a.seed, a.only, a.jobs)
    right, show = {}, None
    for n, i, failures, notes, _ in res:
        r = right.setdefault(n, [0, 0])
        r[0] += not failures
        r[1] += 1
        if failures and show is None:
            show = n, i
        if (failures and r[1] - r[0] <= 2) or a.notes:
            print(f"{n}, run {i}:" + ("" if failures else " right"))
            for t, why in failures[:6]:
                print(f"    at {t / 1e3:.3f} us: {why}")
            for t, x in notes[-12:] if failures or a.notes else []:
                print(f"    note at {t / 1e3:.3f} us: {x}")
    for n, (x, y) in right.items():
        print(f"{n}: {x} of {y} runs right")
    if a.vcd:
        n, i = show or res[-1][:2]
        one_run(load_module(a.judge), load_module(a.other), a.reference, n, f"{a.seed} {i}", a.vcd)
        print(f"{a.vcd}: {n}, run {i}")
    ok = all(x == y for x, y in right.values())
    print("PASS" if ok else "FAIL")
    return not ok


if __name__ == "__main__":
    sys.exit(main())
