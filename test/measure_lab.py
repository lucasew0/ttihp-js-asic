# SPDX-License-Identifier: Apache-2.0
"""Measurement, not a test: how the byte-engine uses its memory. make COCOTB_TEST_MODULES=measure_lab"""

import cocotb
from cocotb.triggers import RisingEdge

from braavos_host import R, reset
from braavos.byteasm import assemble as basm
from braavos import lab as L

COPY = """
        li  r1, SRC
        li  r2, DST
        ldi r3, 100
loop:   ld  r4, [r1+0]
        st  r4, [r2+0]
        addi r1, r1, 1
        addi r2, r2, 1
        addi r3, r3, -1
        bne loop
        halt
"""


@cocotb.test()
async def measure(dut):
    h = await reset(dut)
    for name, src, dst in (("own memory to own memory", 0x100, 0x180), ("own memory to trace memory", 0x100, L.TRACE_BASE)):
        await h.write(R.SRAM_BASE, basm(COPY, consts={"SRC": src, "DST": dst})[0])
        await h.write(R.SRAM_BASE + 0x100, list(range(101)))
        await h.write(R.glob(R.G_CTRL), 0x500)
        u = dut.user_project
        n = own = trace = waits = execs = 0
        while int(u.be_run.value) == 0:
            await RisingEdge(dut.clk)
        while int(u.be_run.value):
            await RisingEdge(dut.clk)
            n += 1
            own += int(u.sram_men.value)
            trace += int(u.u_lab.s_men.value)
            waits += int(u.be_req.value) & (1 - int(u.be_gnt.value))
            execs += int(u.u_be.state.value) == 2
        dut._log.info(f"RESULT {name}: {n} clocks, {execs} instructions, {n / execs:.2f} clocks each, own memory busy "
                      f"{100 * own / n:.0f} %, trace memory busy {100 * trace / n:.0f} %, clocks waiting for the bus {waits}")
