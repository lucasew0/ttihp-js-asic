"""Which chip is under test. VERIFY_SRC: directory of the Verilog; VERIFY_V01=1: the chip before the fixes."""

import os

from hypothesis import HealthCheck, Phase, settings

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.environ.get("VERIFY_SRC", os.path.join(ROOT, "src"))
FIXES = not os.environ.get("VERIFY_V01")
TOP = "tt_um_lucasew0_braavos"
CHIP = [os.path.join(SRC, f) for f in ("project.v", "braavos_bit_engine.v", "braavos_fifo.v", "braavos_byte_engine.v",
                                       "braavos_crc.v", "braavos_host_spi.v", "braavos_store.v")]
ENGINE = CHIP[1:3]
HALF = os.path.join(SRC, "braavos_halfedge.v")              # the half-clock chip; model/ describes it with those pins off
if os.path.exists(HALF):
    CHIP.append(HALF)
    ENGINE.append(HALF)
CHIP.append(os.path.join(ROOT, "verify", "fuzz", "sram_fast.v"))
# VERIFY_GATES: directory written by gates/netlist.py; the whole-chip test then runs the finished gates
GATES = os.environ.get("VERIFY_GATES")
if GATES:
    TOP, CHIP = "gates_top", [os.path.join(GATES, "netlist.v"), os.path.join(GATES, "cells.v"), CHIP[-1]]

# The same examples every time by default, so that a result can be repeated; FUZZ_RANDOM=1 explores
# FUZZ_FIRST=1 stops at the first failure without looking for the smallest one (for mutation testing)
PHASES = [p for p in Phase if p not in (Phase.shrink, Phase.explain) or not os.environ.get("FUZZ_FIRST")]
settings.register_profile("verify", deadline=None, database=None, derandomize=not os.environ.get("FUZZ_RANDOM"),
                          suppress_health_check=list(HealthCheck), print_blob=False, phases=PHASES)
settings.load_profile("verify")


def examples(n):
    return max(1, int(n * float(os.environ.get("FUZZ_SCALE", "1"))))
