"""Loaded before the project's own tests: every `reset(dut)` in them becomes scramble + revive, without the reset pin."""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

import braavos_host as BH
import revive as V

real, count = BH.reset, 0


async def reset(dut, period_ns=16.668):
    global count
    count += 1
    if count == 1:
        await real(dut, period_ns)                         # once, so that the simulator has no unknown values
        await ClockCycles(dut.clk, 20)
        h = BH.Host(dut)
    else:
        cocotb.start_soon(Clock(dut.clk, period_ns, unit="ns").start())
        dut.uio_ext_low.value = 0
        h = BH.Host(dut)
        await ClockCycles(dut.clk, 4)
    rng = random.Random(f"{os.environ.get('FLIPS_SEED', '1')}/{count}")
    await FallingEdge(dut.clk)
    kind = os.environ.get("FLIPS", "all")       # all | in-step: queue pointers agree with the count | none
    n = V.scramble(dut, rng, kind == "in-step") if kind != "none" else V.known(dut)
    await ClockCycles(dut.clk, rng.randint(3, 300))
    if os.environ.get("REVIVE", "yes") == "yes":
        await V.revive(h)
    dut._log.info(f"no reset: {n} register bits scrambled")
    return h


BH.reset = reset
