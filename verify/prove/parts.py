"""Proofs: FIFO, CRC unit, byte-engine and host port agree with their models from any state."""

import functools
import os

import z3

from lib.prove import check_paths, valid
from lib.rtl import Rtl
from lib.sym import Sym
from model.byte_engine import ByteEngine
from model.host import HostPort
from model.parts import Crc, Fifo

_cache = {}


def load(src, module, params=()):
    if (src, module, params) not in _cache:
        _cache[src, module, params] = Rtl([os.path.join(src, module + ".v")], module, params=dict(params))
    return _cache[src, module, params]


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


def _generic(src, module, cls, regs, step, assume=(), extra=None, lists=(), params=()):
    r = load(src, module, params)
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


def crc(src, off=False, without=False):
    """`off`: a unit that can search, against the model of one that can't, as long as nobody switches the search on.
    `without`: the unit built without the search (CRC0)."""
    regs = dict(cfg="cfg", poly="poly", init="init", crc="crc", tap_v="tap_v", tap_bit="tap_bit", tap_init="tap_ini",
                feed="feed_sr", feed_left="feed_cnt")
    cls, where, params = Crc, (), ()
    if without:
        params = (("SEARCH", 0),)
    elif "left" in load(src, "braavos_crc").state:
        if off:
            where = (lambda r: z3.Extract(11, 11, r.state["cfg"]) == 0,
                     lambda r: z3.Not(z3.And(r.inputs["csr_we"] == 1, r.inputs["csr_addr"] == 0, z3.Extract(11, 11, r.inputs["csr_wdata"]) == 1)))
        else:
            regs["left"], cls = "left", functools.partial(Crc, can_search=1)
    return _generic(src, "braavos_crc", cls, regs, lambda m, i: m.step(
        (i["tx_v"], i["tx_bit"]), (i["rx_v"], i["rx_bit"]), i["init_tx"], i["init_rx"], i["csr_we"], i["csr_addr"], i["csr_wdata"]), where,
        extra=lambda m, r: [("read", m.read(Sym(r.inputs["csr_addr"])), r.outputs["csr_rdata"])], params=params)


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


def jobs(src):
    out = [("FIFO", fifo, (src,)), ("CRC unit", crc, (src,)), ("host port", host, (src,))]
    if "SEARCH" in open(os.path.join(src, "braavos_crc.v")).read():
        out += [("CRC unit, search off", crc, (src, True)), ("CRC unit without search", crc, (src, False, True))]
    out += [(f"byte-engine: {n}", byte_engine, (src, 2, k)) for k, n in enumerate(OPS)]
    return out + [(f"byte-engine: {n} phase", byte_engine, (src, k, None)) for k, n in
                  ((0, "fetch"), (1, "fetch wait"), (3, "bus"), (4, "bus wait"), (5, "sleep"))]
