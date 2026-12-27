"""Proofs: FIFO, CRC unit, byte-engine and host port agree with their models from any state."""

import os

import z3

from lib.prove import check_paths, valid
from lib.rtl import Rtl
from lib.sym import Sym
from model.byte_engine import ByteEngine
from model.feeder import CHANNELS, Feeder
from model.host import HostPort
from model.parts import Crc, Fifo

_cache = {}


def load(src, module):
    if (src, module) not in _cache:
        _cache[src, module] = Rtl([os.path.join(src, module + ".v")], module)
    return _cache[src, module]


def named(r):
    return {n: Sym(v) for n, v in r.inputs.items()}


def fifo(src):
    """For each of the 20 reachable pointer positions, with any contents."""
    r, n = load(src, "braavos_fifo"), 0
    i, mem = named(r), [r.state[f"mem{k}"] for k in range(4)]
    for rp in range(4):
        for count in range(5):
            at = [r.state["rp"] == rp, r.state["cnt"] == count, r.inputs["rst"] == 0]
            if "wp" in r.state:                 # a queue may also work it out from the other two
                at.append(r.state["wp"] == (rp + count) % 4)

            def run():
                q = Fifo(Sym(mem[(rp + k) % 4]) for k in range(count))
                out = [("level", q.level, r.outputs["level"]), ("empty", int(q.level == 0), r.outputs["empty"]),
                       ("full", int(q.level == 4), r.outputs["full"])]
                if q.words:
                    out.append(("head", q.head, r.outputs["rdata"]))
                pop = bool(i["pop"])
                q.step(i["push"], i["wdata"], pop)
                rp2 = (rp + 1) % 4 if pop and count else rp
                out += [("count", q.level, r.next["cnt"]), ("rp", rp2, r.next["rp"])]
                out += [("wp", (rp2 + q.level) % 4, r.next["wp"])] if "wp" in r.next else []
                return out + [(f"word {k}", w, r.next[f"mem{(rp2 + k) % 4}"]) for k, w in enumerate(q.words)]
            n += check_paths(run, at)
    valid(z3.And([r.subst(r.next[x], {"rst": 1}) == 0 for x in ("cnt", "rp", "wp") if x in r.next]))
    return n


def _generic(src, module, cls, regs, step, assume=(), extra=None, lists=()):
    r = load(src, module)
    fresh = lambda regs_from: cls(**{f: ([0] + [Sym(regs_from[f"{v}_{k}_"]) for k in range(1, 8)] if f in lists else Sym(regs_from[v]))
                                     for f, v in regs.items()})

    def pairs(m, at):
        out = []
        for f, v in regs.items():
            if f in lists:
                out += [(f"{f}{k}", getattr(m, f)[k], at[f"{v}_{k}_"]) for k in range(1, 8)]
            else:
                out.append((f, getattr(m, f), at[v]))
        return out

    def run():
        m = fresh(r.state)
        out = extra(m, r) if extra else []
        step(m, named(r))
        return out + pairs(m, r.next)
    n = check_paths(run, [r.inputs["rst"] == 0] + [a(r) for a in assume])
    valid(z3.And([r.subst(t, {"rst": 1}) == v for _, v, t in pairs(cls(), r.next)]))
    return n


def crc(src):
    regs = dict(cfg="cfg", poly="poly", init="init", crc="crc", tap_v="tap_v", tap_bit="tap_bit", tap_init="tap_ini",
                feed="feed_sr", feed_left="feed_cnt")
    return _generic(src, "braavos_crc", Crc, regs, lambda m, i: m.step(
        (i["tx_v"], i["tx_bit"]), (i["rx_v"], i["rx_bit"]), i["init_tx"], i["init_rx"], i["csr_we"], i["csr_addr"], i["csr_wdata"]),
        extra=lambda m, r: [("read", m.read(Sym(r.inputs["csr_addr"])), r.outputs["csr_rdata"])])


BYTE_REGS = dict(phase="state", pc="pc", ir="ir", r="r", z="fz", c="fc", n="fn", dest="ld_rd", req="bus_req", we="bus_we",
                 addr="bus_addr", data="bus_wdata", halted="halted", stopped="hlt")


def byte_engine(src, phase, op):
    where = [lambda r: r.state["state"] == phase]
    if op is not None:
        where.append(lambda r: z3.Extract(15, 12, r.state["ir"]) == op)
    return _generic(src, "braavos_byte_engine", ByteEngine, BYTE_REGS, lambda m, i: m.step(
        i["run"], i["bus_gnt"], i["bus_rvalid"], i["bus_rdata"], i["events"]), where, lists=("r",),
        extra=lambda m, r: [(f, getattr(m, f), r.outputs[o]) for f, o in
                            (("req", "bus_req"), ("we", "bus_we"), ("addr", "bus_addr"), ("data", "bus_wdata"),
                             ("halted", "halted"), ("pc", "pc_o"))])


def host(src):
    regs = dict(sck_d="sck_d", bits="bit_cnt", count="bidx", shift_in="sr_in", shift_out="sr_out", cmd="cmd", high="hi_byte",
                next_addr="addr", fetched="rbuf", current="cur", req="bus_req", we="bus_we", addr="bus_addr", data="bus_wdata",
                spec="bus_spec")
    return _generic(src, "braavos_host_spi", HostPort, regs, lambda m, i: m.step(
        i["sck"], i["csn"], i["mosi"], i["bus_rvalid"], i["bus_rdata"]),
        extra=lambda m, r: [("miso", m.miso, r.outputs["miso"])])


OPS = "ALU ADDI LDI LUI LD ST IN OUT B JAL JR WAITEV CMPI ANDI SHI HALT/NOP".split()


FEEDER = dict(run="run", done="fin", endless="endless", dir="dir", eng="eng", ring="ring", addr="addr", left="left")


def feeder(src, phase):
    """It does what the model does on every clock, and what the top level counts on: it asks only for a free bus, and only
    for memory or a queue that is ready; with every channel off it asks for nothing and stays off until it is started."""
    r = load(src, "braavos_feeder")
    i, s, o = named(r), r.state, r.outputs
    bits = lambda at, v, k: z3.Extract(k, k, at[v]) if v in at else at[f"{v}_{k}_"]
    cells = lambda at: {f: [bits(at, v, k) for k in range(CHANNELS)] for f, v in FEEDER.items()}
    quiet = z3.Implies(r.inputs["csr_we"] == 1, o["bus_req"] == 0)       # one access a clock

    def run():
        m = Feeder(**{f: [Sym(x) for x in v] for f, v in cells(s).items()}, phase=phase, ch=Sym(s["ch"]), hold=Sym(s["hold"]))
        req, we, addr, data = m.access(i["bus_free"], i["tx_space"], i["rx_avail"])
        out = [("req", req, o["bus_req"]), ("we", we, o["bus_we"]), ("data", data, o["bus_wdata"]),
               ("done", m.done[0] | m.done[1] | m.done[2] | m.done[3], o["done"]), ("read", m.read(i["csr_addr"]), o["csr_rdata"])]
        if phase in (1, 3):
            out.append(("addr", addr, o["bus_addr"]))
        m.step(i["csr_we"], i["csr_addr"], i["csr_wdata"], i["bus_free"], i["tx_space"], i["rx_avail"], i["bus_rvalid"], i["bus_rdata"])
        out += [("phase", m.phase, r.next["state"]), ("ch", m.ch, r.next["ch"]), ("hold", m.hold, r.next["hold"])]
        return out + [(f"{f}{k}", getattr(m, f)[k], x) for f, v in cells(r.next).items() for k, x in enumerate(v)]
    n = check_paths(run, [r.inputs["rst"] == 0, s["state"] == phase, quiet])
    valid(z3.Implies(o["bus_req"] == 1, r.inputs["bus_free"] == 1))
    e, a = z3.Extract(6, 5, o["bus_addr"]), o["bus_addr"]
    flag = lambda v: z3.Extract(0, 0, z3.LShR(v, z3.ZeroExt(2, e))) == 1
    valid(z3.Or(z3.ULE(a, 511), z3.And(a & 0xFF9F == 0x800C, o["bus_we"] == 1, flag(r.inputs["tx_space"])),
                z3.And(a & 0xFF9F == 0x800D, o["bus_we"] == 0, flag(r.inputs["rx_avail"]))), [o["bus_req"] == 1])
    off = lambda at: z3.And(at["run"] == 0, at["fin"] == 0, at["state"] == 0)
    started = z3.And(r.inputs["csr_we"] == 1, r.inputs["csr_addr"] & 3 == 0, z3.Extract(7, 7, r.inputs["csr_wdata"]) == 1)
    valid(z3.And(o["bus_req"] == 0, o["done"] == 0, z3.Or(started, off(r.next))), [off(s), r.inputs["rst"] == 0])
    valid(z3.substitute(off(r.next), (r.inputs["rst"], z3.BitVecVal(1, 1))))
    return n


def jobs(src):
    out = [("FIFO", fifo, (src,)), ("CRC unit", crc, (src,)), ("host port", host, (src,))]
    out += [(f"feeder: {n}", feeder, (src, k)) for k, n in enumerate(("pick", "read", "wait", "write"))]
    out += [(f"byte-engine: {n}", byte_engine, (src, 2, k)) for k, n in enumerate(OPS)]
    return out + [(f"byte-engine: {n} phase", byte_engine, (src, k, None)) for k, n in
                  ((0, "fetch"), (1, "fetch wait"), (3, "bus"), (4, "bus wait"), (5, "sleep"))]
