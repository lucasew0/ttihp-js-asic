"""Proof: the store made of latches is the store made of flip-flops, at every moment, whatever comes in.

keeper.py tries a few thousand clocks. Yosys can also turn latches into logic that a prover reads, once `clk2fflogic` has made the
clock an ordinary input: a step is then no longer a clock but any moment at which something changes, and the clock may stay, rise or
fall, with the other inputs moving at the same time or between two edges. The second store is ../samechip/store.v, the description
with registers on which `samechip` and the random tests build; nobody had shown that the latches do the same.

  SETTLES  whatever the latches hold after power-up: as soon as the clock is low, every gate and the held data are as they should be
  STARTS   from the first rising edge on, whatever was there before, the two stores agree in everything but the words
  SAME     if the two stores agree and the latches have settled, this is still so at the next moment. So it is so for ever
  FILLS    and whatever the words hold after power-up: a word that is written agrees from then on, and one that agrees stays so
  READS    then both read ports say the same, for every address
  GATES    a word's gate opens only when the clock rises and closes only when it falls, never two at a time, and while a gate is
           open the data behind it stands still

Delays are not in it: that the latch of a gate is faster than its clock is for the timing analysis of the layout to say."""

import os
import sys
import tempfile

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

from lib.prove import Counterexample, valid
from lib.rtl import Rtl, _run_yosys

SRC = os.environ.get("VERIFY_SRC") or os.path.join(HERE, "..", "..", "src")
FILE, FLOPS = "braavos_store.v", os.path.join(HERE, "..", "samechip", "store.v")
PAIR = """module pair (input clk, we, input [4:0] waddr, input [15:0] wdata, input [4:0] raddr, output [15:0] latches, flops);
  braavos_store l (clk, we, waddr, wdata, raddr, latches);
  store_of_flops f (clk, we, waddr, wdata, raddr, flops);
endmodule
"""


class Pair(Rtl):
    """Both stores side by side. Every named wire inside is an output, a function of the inputs and of what was there a moment ago."""

    def __init__(self, src=None):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(src or SRC, FILE)) as f, open(FLOPS) as g:
                real, flops = f.read(), g.read()
            assert flops.count("module braavos_store ") == 1
            for name, text in (("real.v", real), ("flops.v", flops.replace("module braavos_store ", "module store_of_flops ")), ("pair.v", PAIR)):
                with open(os.path.join(d, name), "w") as f:
                    f.write(text)
            _run_yosys("read_verilog -sv real.v flops.v pair.v\nhierarchy -check -top pair\nproc\nflatten\nmemory_map\nclk2fflogic -nopeepopt\n"
                       "expose w:l.* w:f.*\nsetundef -undriven -expose\nopt_clean\nrename -wire\nrename -top top\nwrite_functional_smt2 out.smt2\n", d)
            with open(os.path.join(d, "out.smt2")) as f:
                self._load(f.read(), "")


def moments(r):
    """the same wires at one moment and at the next, from any state and for any inputs at both"""
    later = {n: z3.BitVec(f"later:{n}", v.size()) for n, v in r.inputs.items()}
    then = [(r.inputs[n], later[n]) for n in r.inputs] + [(r.state[n], r.next[n]) for n in r.state]
    return {**r.inputs, **r.outputs}, {**later, **{n: z3.substitute(t, *then) for n, t in r.outputs.items()}}


def claims(r):
    """name -> (claim, assumptions)"""
    a, b = moments(r)
    word = lambda x, k, store="l": x[f"{store}.g_word_{k}_.word"]
    gate = lambda x, k: x[f"l.g_word_{k}_.u_cg.gclk"] == 1
    kept = lambda x, k: x[f"l.g_word_{k}_.u_cg.en_l"]
    meant = lambda x, k: z3.If(z3.And(x["l.we_q"] == 1, x["l.waddr_q"] == k), z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))
    settled = lambda x: z3.Implies(x["clk"] == 0, z3.And(x["l.wdata_l"] == x["l.wdata_q"], *[kept(x, k) == meant(x, k) for k in range(32)]))
    agree = lambda x: z3.And(x["l.we_q"] == x["f.we_q"], z3.Implies(x["l.we_q"] == 1, z3.And(*[x["l." + n] == x["f." + n] for n in ("waddr_q", "wdata_q")])))
    alike = lambda x, k: word(x, k) == word(x, k, "f")
    written = lambda x: z3.And([z3.Implies(gate(x, k), word(x, k) == x["l.wdata_l"]) for k in range(32)])
    one = lambda x: z3.And([z3.Implies(z3.And(x["clk"] == 1, kept(x, k) == 1), z3.And([kept(x, j) == 0 for j in range(32) if j != k])) for k in range(32)])
    sound = lambda x: z3.And(settled(x), agree(x), written(x), one(x))                          # says nothing about the words
    fine = lambda x: z3.And(sound(x), *[alike(x, k) for k in range(32)])
    rises, falls = z3.And(a["clk"] == 0, b["clk"] == 1), z3.And(a["clk"] == 1, b["clk"] == 0)
    gates = [z3.And(z3.Implies(z3.And(z3.Not(gate(a, k)), gate(b, k)), rises), z3.Implies(z3.And(gate(a, k), z3.Not(gate(b, k))), falls),
                    z3.Implies(z3.And(gate(a, k), gate(b, k)), a["l.wdata_l"] == b["l.wdata_l"]),
                    *[z3.Not(z3.And(gate(b, k), gate(b, j))) for j in range(k)]) for k in range(32)]
    fills = z3.And([z3.Implies(z3.Or(alike(a, k), z3.And(rises, a["l.we_q"] == 1, a["l.waddr_q"] == k)), alike(b, k)) for k in range(32)])
    return {"settles": (settled(a), []), "starts": (z3.Implies(rises, sound(b)), []), "same": (fine(b), [fine(a)]), "fills": (z3.And(sound(b), fills), [sound(a)]), "reads": (a["latches"] == a["flops"], [fine(a)]), "gates": (z3.And(gates), [fine(a)])}


def prove(src=None):
    """the names of all claims; raises Counterexample at the first that fails"""
    done = []
    for name, (claim, given) in claims(Pair(src)).items():
        try:
            valid(claim, given)
        except Counterexample as e:
            raise Counterexample(f"{name}: {e}") from None
        done.append(name)
    return done


if __name__ == "__main__":
    print("proved:", ", ".join(prove()))
