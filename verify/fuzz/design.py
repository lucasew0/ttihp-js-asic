"""Which chip is under test. VERIFY_SRC: directory of the Verilog; VERIFY_V01=1: the chip before the fixes.
VERIFY_GATES: netlist of a finished layout, for everything that looks at the chip from outside."""

import os

from hypothesis import HealthCheck, Phase, settings

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.environ.get("VERIFY_SRC", os.path.join(ROOT, "src"))
FIXES = not os.environ.get("VERIFY_V01")
TOP = "tt_um_lucasew0_braavos"
CHIP = [os.path.join(SRC, f) for f in ("project.v", "braavos_bit_engine.v", "braavos_halfedge.v", "braavos_fifo.v", "braavos_byte_engine.v",
                                       "braavos_crc.v", "braavos_host_spi.v", "braavos_store.v")]
CHIP += [os.path.join(SRC, f) for f in ("braavos_feeder.v", "braavos_learn.v") if os.path.exists(os.path.join(SRC, f))]
CHIP.append(os.path.join(ROOT, "verify", "fuzz", "sram_fast.v"))
ENGINE = CHIP[1:4]
SEARCH = int("SEARCH" in open(CHIP[5]).read())         # CRC1 can look for a flipped bit

AHEAD = int("input  wire        fast" in open(CHIP[4]).read())    # the byte-engine can fetch ahead
HAS_TWINS = "tw_on" in open(CHIP[0]).read()
EXTRAS = "tx_sum" in open(CHIP[1]).read()               # feeder, KEEP and UNDO, checksum bits in the engine
if "VERIFY_GATES" in os.environ:        # the netlist of a finished layout instead of the Verilog that it was made from
    CHIP = [os.environ["VERIFY_GATES"], os.path.join(ROOT, "verify", "gates", "cells.v"), CHIP[-1]]
    if os.path.isdir(os.environ["VERIFY_GATES"]):      # written by gates/netlist.py: much faster, and it can start at random
        TOP, CHIP = "gates_top", [os.path.join(os.environ["VERIFY_GATES"], f) for f in ("netlist.v", "cells.v")] + CHIP[-1:]

# The same examples every time by default, so that a result can be repeated; FUZZ_RANDOM=1 explores
# FUZZ_FIRST=1 stops at the first failure without looking for the smallest one (for mutation testing)
PHASES = [p for p in Phase if p not in (Phase.shrink, Phase.explain) or not os.environ.get("FUZZ_FIRST")]
settings.register_profile("verify", deadline=None, database=None, derandomize=not os.environ.get("FUZZ_RANDOM"),
                          suppress_health_check=list(HealthCheck), print_blob=False, phases=PHASES)
settings.load_profile("verify")


def examples(n):
    return max(1, int(n * float(os.environ.get("FUZZ_SCALE", "1"))))
