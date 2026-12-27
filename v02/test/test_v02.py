"""
BRAAVOS v0.2 Hybrid — Live RTL cocotb Verification Suite (iverilog + real IHP SRAM models).

Tests:
  1. Host SPI ID + 512x32 Dual-SRAM Code Store + SRAM #3/#4 + CSR Readback
  2. Simultaneous Full-Duplex 10BASE-T Ethernet (10 Mbps TX + RX on 3-slot wheel [0,1,2])
     with independent differential Manchester waveform check (l1 == ~l0 on BOTH phases)
     + hardware CRC-32 verification + clean EOF termination
  3. Half-Duplex Push-Pull Turnaround (ARM SWD-style dynamic per-instruction OE switching,
     0 bus contention) + 1-Cycle Pin-CLC Hardware Trap (USB_SE0) + 24-bit Timestamp Capture
  4. 6-Rule Wildcard TCAM Reflex Accelerator: 1-Cycle (16.7 ns) I2C ACK & CAN Arb Kill
     bypassing 4-slot TDM latency (66.7 ns)
  5. 60 MHz RLE Logic Analyzer Capture (SRAM #4, 100% bit-exact trace reconstruction)
     + Deterministic 1-Cycle (16.7 ns) Glitch Fuzzer Injection
"""

from __future__ import annotations

import os
import sys
import zlib

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
_SW_DIR = os.path.join(os.path.dirname(_TEST_DIR), "sw")
if _SW_DIR not in sys.path:
    sys.path.insert(0, _SW_DIR)

import v02_defs as D  # noqa: E402
from v02_asm import V02Asm  # noqa: E402

SCK, CSN, MOSI = 7, 6, 5
MISO = 7


class V02Host:
    """Bit-banged Host SPI Master matching src/braavos_host_spi.v."""

    def __init__(self, dut, half: int = 5):
        self.dut = dut
        self.half = half
        self.ui = 1 << CSN
        dut.ui_in.value = self.ui

    def _set(self, bit: int, val: int):
        if val:
            self.ui |= 1 << bit
        else:
            self.ui &= ~(1 << bit)
        self.dut.ui_in.value = self.ui

    async def xfer(self, data):
        clk = self.dut.clk
        out = []
        self._set(CSN, 0)
        await ClockCycles(clk, self.half)
        for byte in data:
            rx = 0
            for i in range(7, -1, -1):
                self._set(MOSI, (byte >> i) & 1)
                await ClockCycles(clk, self.half)
                rx = (rx << 1) | ((int(self.dut.uo_out.value) >> MISO) & 1)
                self._set(SCK, 1)
                await ClockCycles(clk, self.half)
                self._set(SCK, 0)
            out.append(rx)
        await ClockCycles(clk, self.half)
        self._set(CSN, 1)
        await ClockCycles(clk, self.half)
        return out

    async def write(self, addr: int, words):
        if isinstance(words, int):
            words = [words]
        data = [0x02, (addr >> 8) & 0xFF, addr & 0xFF]
        for w in words:
            data += [(w >> 8) & 0xFF, w & 0xFF]
        await self.xfer(data)

    async def read(self, addr: int, n: int = 1):
        rx = await self.xfer([0x03, (addr >> 8) & 0xFF, addr & 0xFF, 0x00] + [0x00] * (2 * n))
        d = rx[4:]
        words = [(d[2 * i] << 8) | d[2 * i + 1] for i in range(n)]
        return words[0] if n == 1 else words

    async def load_program(self, tid: int, asm: V02Asm, origin: int = 0):
        words_u16 = asm.to_u16_words()
        await self.write(D.code_addr_lo(tid, origin), words_u16)

    async def set_wheel(self, slots, **constraints):
        tdm_cfg, w0, w1 = D.pack_wheel(slots, **constraints)
        await self.write(D.csr_addr(D.TDM_WHEEL0), [w0, w1])
        await self.write(D.csr_addr(D.TDM_CFG), tdm_cfg)


async def reset_dut(dut, period_ns: float = 16.668) -> V02Host:
    cocotb.start_soon(Clock(dut.clk, period_ns, unit="ns").start())
    dut.ena.value = 1
    dut.ui_in.value = 1 << CSN
    dut.uio_ext_low.value = 0
    dut.uio_ext_oe.value = 0
    dut.uio_ext_val.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    return V02Host(dut)


# =============================================================================
# TEST 1: Host SPI ID + 512x32 Dual-SRAM Code Store + SRAM #3/#4 + CSRs
# =============================================================================
@cocotb.test()
async def test_01_host_spi_sram_and_csrs(dut):
    """Verify CHIP_ID 0xC402, all 4 IHP SRAM macros, TDM wheel, CLC, TCAM, and 24-bit timer."""
    host = await reset_dut(dut)

    # 1. Check CHIP_ID
    chip_id = await host.read(D.csr_addr(D.G_ID))
    assert chip_id == D.CHIP_ID, f"Expected CHIP_ID 0x{D.CHIP_ID:04X}, got 0x{chip_id:04X}"
    dut._log.info(f"CHIP_ID = 0x{chip_id:04X} (BRAAVOS v0.2 Hybrid)")

    # 2. Verify 512x32 dual-SRAM code store across all 4 thread banks (SRAM #1 LO + SRAM #2 HI)
    test_patterns = [
        (0, 0,  0xA55A_1234),
        (0, 17, 0xDEAD_BEEF),
        (1, 0,  0xCAFE_BABE),
        (2, 63, 0x1357_9BDF),
        (3, 127, 0xF00D_FACE),
    ]
    for tid, pc, word32 in test_patterns:
        await host.write(D.code_addr_lo(tid, pc), [word32 & 0xFFFF, (word32 >> 16) & 0xFFFF])

    for tid, pc, word32 in test_patterns:
        lo, hi = await host.read(D.code_addr_lo(tid, pc), n=2)
        got = (hi << 16) | lo
        assert got == word32, f"Code SRAM mismatch T{tid} PC={pc}: exp 0x{word32:08X}, got 0x{got:08X}"

    # 3. Verify Byte-Engine SRAM #3 (0x0000..) and LA SRAM #4 (0x6000..)
    be_pat = [0x1111, 0x2222, 0x3333, 0x4444]
    la_pat = [0xAA55, 0x55AA, 0x0FF0, 0xF00F]
    await host.write(D.BE_SRAM_BASE + 16, be_pat)
    await host.write(D.LA_SRAM_BASE + 32, la_pat)
    assert await host.read(D.BE_SRAM_BASE + 16, n=4) == be_pat, "BE SRAM #3 readback mismatch"
    assert await host.read(D.LA_SRAM_BASE + 32, n=4) == la_pat, "LA SRAM #4 readback mismatch"

    # 4. Verify TDM wheel, Pin-CLC, TCAM CSRs, and live 24-bit timer
    await host.set_wheel([0, 1, 2])
    tdm_cfg = await host.read(D.csr_addr(D.TDM_CFG))
    assert (tdm_cfg & 0xF) == ((1 << 3) | 2), f"TDM_CFG mismatch: 0x{tdm_cfg:04X}"

    await host.write(D.clc_csr(0, 0), [0x1234, 0x7610, 0x0005])
    assert await host.read(D.clc_csr(0, 0), n=3) == [0x1234, 0x7610, 0x0005], "CLC0 CSR mismatch"

    await host.write(D.tcam_csr(5, 0), [0x00A5, 0x00FF, 0x8039])
    assert await host.read(D.tcam_csr(5, 0), n=3) == [0x00A5, 0x00FF, 0x8039], "TCAM rule 5 CSR mismatch"

    t0_lo = await host.read(D.csr_addr(D.TMR_LO))
    await ClockCycles(dut.clk, 200)
    t1_lo = await host.read(D.csr_addr(D.TMR_LO))
    delta = (t1_lo - t0_lo) & 0xFFFF
    assert delta > 200, f"24-bit timer did not advance properly: delta={delta}"
    dut._log.info(f"TEST 1 PASS: All 4 SRAM macros + CSRs verified, timer delta={delta} cycles")


# =============================================================================
# TEST 2: Simultaneous Full-Duplex 10BASE-T Ethernet (10 Mbps on [0,1,2] Wheel)
# =============================================================================
@cocotb.test()
async def test_02_10baset_full_duplex_3slot(dut):
    """
    Run 10 Mbps 10BASE-T TX (Thread 0) and RX (Thread 1) SIMULTANEOUSLY on the
    3-slot TDM wheel [0, 1, 2] (20 MHz/thread = exact 3 clocks/half-bit @ 60 MHz).
    Verify differential Manchester validity (l1 == ~l0 on BOTH phases!), bit-exact
    TX and RX payloads, hardware CRC-32, and clean EOF termination.
    """
    host = await reset_dut(dut)

    # Configure 3-slot TDM wheel [0, 1, 2] -> exact 3.00 clocks/slot = 50 ns half-bit!
    await host.set_wheel([0, 1, 2], exact_issue_periods={0: 3, 1: 3})

    # Crossbar: Thread 0 lane0 -> uio[0] (TD+), lane1 -> uio[1] (TD-)
    await host.write(D.csr_addr(D.PINSEL_BASE + 0), D.pinsel_val(1, 0, 0))
    await host.write(D.csr_addr(D.PINSEL_BASE + 1), D.pinsel_val(1, 0, 1))

    # Thread 0 (TX): 16-bit LSB-first, autopull=1
    t0_shift = (15 << 0) | (15 << 4) | (1 << 8) | (1 << 9)
    await host.write(D.thr_csr(0, D.T_PC_CFG), 0)
    await host.write(D.thr_csr(0, D.T_DIV), 0)
    await host.write(D.thr_csr(0, D.T_SHIFT), t0_shift)
    await host.write(D.thr_csr(0, D.T_LANECFG), 0)  # push-pull, init out=0, oe=0

    # Assemble 4-instruction 10BASE-T TX program (IEEE 802.3 differential Manchester)
    tx_prog = V02Asm()
    tx_prog.insn(tx="PULL", crc="INIT")
    tx_prog.label("bit_loop")
    tx_prog.insn(tx="DIFF_PEEK", oe="DIFF_DRV", crc="TX")          # Phase 1 (3 clks): l0=~b, l1=b
    tx_prog.jflag("TSR_HAS", "bit_loop", tx="DIFF_SHIFT")          # Phase 2 (3 clks): l0=b, l1=~b, shift+autopull
    tx_prog.halt(tx="IDLE_DIFF")                                   # Clean EOF: l0=0, l1=0, oe=00
    await host.load_program(0, tx_prog)

    # Thread 1 (RX): 16-bit LSB-first, autopush=1; lane2=uio[4] (RD+), lane3=uio[5] (RD-)
    t1_shift = (15 << 0) | (15 << 4) | (1 << 8) | (1 << 10)
    await host.write(D.thr_csr(1, D.T_PC_CFG), 0)
    await host.write(D.thr_csr(1, D.T_DIV), 0)
    await host.write(D.thr_csr(1, D.T_SHIFT), t1_shift)
    await host.write(D.thr_csr(1, D.T_LANECFG), 0)
    await host.write(D.thr_csr(1, D.T_LANEIN1), (5 << 8) | 4)      # lane2=uio[4], lane3=uio[5]

    # Assemble 4-instruction 10BASE-T RX program
    rx_prog = V02Asm()
    rx_prog.wait("DIFF_ACT")                                       # Wake on 1st half-bit (RD+ != RD-)
    rx_prog.label("samp")
    rx_prog.jflag("EOF", "done", rx="SAMP_DIFF")                   # Sample 2nd half-bit (RD+ == true bit!)
    rx_prog.jflag("DIFF_IDLE", "done")                             # Next slot = 1st half-bit; check EOF
    rx_prog.jmp("samp")
    rx_prog.label("done")
    rx_prog.halt()
    # Wait: PC=2 is 1st half-bit, PC=3 would add 3 clocks if we JMP on PC=3!
    # Look! On PC=2 (1st half-bit of next bit), we want to branch BACK to PC=1 if NOT idle!
    # So use JFLAG(DIFF_IDLE -> done) vs JFLAG! Even cleaner:
    #   PC=0: WAIT(DIFF_ACT)               -- 1st half-bit of bit 0
    #   PC=1: SAMP_DIFF, JFLAG(EOF->3)     -- 2nd half-bit of bit k
    #   PC=2: JFLAG(NOT_DIFF_IDLE -> 1)    -- wait: we have JF_DIFF_IDLE, so invert order!
    # Check: if we check DIFF_IDLE on PC=2:
    #   PC=0: WAIT(DIFF_ACT)               -- fires in 1st half of bit 0 -> goes to PC=1
    #   PC=1: SAMP_DIFF, JFLAG(EOF->3)     -- fires in 2nd half of bit k -> goes to PC=2
    #   PC=2: JMP(1) if active? Wait: if PC=2 jumps to PC=1 unconditionally, then when EOF hits
    #         on 1st half after last bit, PC=2 runs during EOF (no-op), PC=1 runs 3 clks later
    #         (still in EOF!), sees RD+==RD-, sets flag_eof=1, and JFLAG(EOF->3) jumps straight to HALT!!
    # YES!! That's ONLY 4 instructions AND executes 1 sample every EXACT 6 clocks (PC=1, PC=2, PC=1, PC=2...)!
    rx_prog = V02Asm()
    rx_prog.wait("DIFF_ACT")                                       # PC=0: wake on 1st half-bit (3 clks before 2nd half)
    rx_prog.label("samp")
    rx_prog.jflag("EOF", "done", rx="SAMP_DIFF")                   # PC=1: 2nd half-bit -> sample bit or EOF->done
    rx_prog.jmp("samp")                                            # PC=2: 1st half-bit -> loop back to PC=1 (0 flushes!)
    rx_prog.label("done")
    rx_prog.halt()                                                 # PC=3: clean halt on EOF
    await host.load_program(1, rx_prog)

    # Configure CRC0 for IEEE 802.3 CRC-32 (reflected poly 0xEDB88320, init 0xFFFFFFFF) tapping Thread 0 TX
    crc0_cfg = 31 | (1 << 5) | (1 << 6) | (0 << 7) | (0 << 9)
    await host.write(D.csr_addr(D.CRC0_BASE + 0), [
        crc0_cfg, 0x8320, 0xEDB8, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF
    ])

    # Pre-load Thread 0 TX FIFO with 32-bit payload [0xBEEF, 0xDEAD]
    tx_words = [0xBEEF, 0xDEAD]
    for w in tx_words:
        await host.write(D.thr_csr(0, D.T_TXDATA), w)

    # Set external RX pins (uio[4], uio[5]) to idle (0, 0) using push-pull external driver
    dut.uio_ext_oe.value = (1 << 4) | (1 << 5)
    dut.uio_ext_val.value = 0

    # Prepare simultaneous 10 Mbps IEEE 802.3 differential Manchester RX stimulus: [0xCAFE, 0x1234]
    rx_words = [0xCAFE, 0x1234]
    rx_bits = [(w >> b) & 1 for w in rx_words for b in range(16)]

    tx_trace = []  # list of (td_p, td_n, oe_p, oe_n) recorded every 60 MHz clock

    async def drive_rx_and_record_tx():
        # Wait for exact cycle G_CTRL launches Thread 0 & Thread 1 simultaneously
        while int(dut.user_project.t_running.value) != 0x3:
            await RisingEdge(dut.clk)

        # Small lead-in while T0 pulls word 0 & T1 enters WAIT(DIFF_ACT)
        for _ in range(12):
            await RisingEdge(dut.clk)
            uout = int(dut.uio_out.value)
            uoe = int(dut.uio_oe.value)
            tx_trace.append(((uout >> 0) & 1, (uout >> 1) & 1, (uoe >> 0) & 1, (uoe >> 1) & 1))

        # Drive 32 bits of 10 Mbps IEEE 802.3 differential Manchester (3 clks/half-bit)
        for bit in rx_bits:
            # 1st half-bit: RD+ = ~bit, RD- = bit (3 clocks)
            p1, n1 = 1 - bit, bit
            dut.uio_ext_val.value = (p1 << 4) | (n1 << 5)
            for _ in range(3):
                await RisingEdge(dut.clk)
                uout = int(dut.uio_out.value)
                uoe = int(dut.uio_oe.value)
                tx_trace.append(((uout >> 0) & 1, (uout >> 1) & 1, (uoe >> 0) & 1, (uoe >> 1) & 1))
            # 2nd half-bit: RD+ = bit, RD- = ~bit (3 clocks)
            p2, n2 = bit, 1 - bit
            dut.uio_ext_val.value = (p2 << 4) | (n2 << 5)
            for _ in range(3):
                await RisingEdge(dut.clk)
                uout = int(dut.uio_out.value)
                uoe = int(dut.uio_oe.value)
                tx_trace.append(((uout >> 0) & 1, (uout >> 1) & 1, (uoe >> 0) & 1, (uoe >> 1) & 1))

        # Clean EOF: RD+ = 0, RD- = 0
        dut.uio_ext_val.value = 0
        for _ in range(60):
            await RisingEdge(dut.clk)
            uout = int(dut.uio_out.value)
            uoe = int(dut.uio_oe.value)
            tx_trace.append(((uout >> 0) & 1, (uout >> 1) & 1, (uoe >> 0) & 1, (uoe >> 1) & 1))

    # Launch Thread 0 (TX) and Thread 1 (RX) simultaneously!
    rec_task = cocotb.start_soon(drive_rx_and_record_tx())
    await host.write(D.csr_addr(D.G_CTRL), 0x0003)  # start T0 & T1 together
    await rec_task

    # --- Independent 60 MHz Differential Manchester TX Waveform Decoder ---
    active_samples = [s for s in tx_trace if s[2] or s[3]]
    assert len(active_samples) == 32 * 6, (
        f"Expected exactly {32 * 6} active 60MHz cycles (32 bits x 6 clks/bit), got {len(active_samples)}"
    )

    # Check l1 == ~l0 AND oe == 11 on EVERY SINGLE active clock cycle (BOTH phases!)
    for idx, (td_p, td_n, oe_p, oe_n) in enumerate(active_samples):
        assert oe_p == 1 and oe_n == 1, f"OE not differential at active cycle {idx}: ({oe_p},{oe_n})"
        assert td_n == (1 - td_p), f"Differential violation l1!=~l0 at cycle {idx}: ({td_p},{td_n})"

    # Decode 32 IEEE 802.3 Manchester bits (each bit = 3 clocks phase1 + 3 clocks phase2)
    decoded_tx_bits = []
    for b in range(32):
        h1 = [active_samples[b * 6 + k][0] for k in range(3)]
        h2 = [active_samples[b * 6 + 3 + k][0] for k in range(3)]
        assert h1[0] == h1[1] == h1[2], f"Phase 1 glitch on bit {b}: {h1}"
        assert h2[0] == h2[1] == h2[2], f"Phase 2 glitch on bit {b}: {h2}"
        assert h1[0] == (1 - h2[0]), f"Manchester mid-bit transition missing on bit {b}: {h1[0]}->{h2[0]}"
        decoded_tx_bits.append(h2[0])

    got_tx_w0 = sum(decoded_tx_bits[i] << i for i in range(16))
    got_tx_w1 = sum(decoded_tx_bits[16 + i] << i for i in range(16))
    assert [got_tx_w0, got_tx_w1] == tx_words, (
        f"TX decoded mismatch: exp {[hex(x) for x in tx_words]}, got {[hex(got_tx_w0), hex(got_tx_w1)]}"
    )

    # Verify clean EOF termination (tail samples are oe=00, out=00) and both threads halted!
    assert tx_trace[-1] == (0, 0, 0, 0), f"TX did not terminate cleanly in EOF: {tx_trace[-1]}"
    g_stat = await host.read(D.csr_addr(D.G_CTRL))
    assert (g_stat & 0x3) == 0, f"Expected T0 and T1 halted on EOF, G_CTRL=0x{g_stat:04X}"

    # Verify Thread 1 RX FIFO received exact simultaneous [0xCAFE, 0x1234]!
    got_rx_w0 = await host.read(D.thr_csr(1, D.T_RXDATA))
    got_rx_w1 = await host.read(D.thr_csr(1, D.T_RXDATA))
    assert [got_rx_w0, got_rx_w1] == rx_words, (
        f"RX FIFO mismatch: exp {[hex(x) for x in rx_words]}, got {[hex(got_rx_w0), hex(got_rx_w1)]}"
    )

    # Verify hardware CRC-32 matches Python zlib.crc32 on TX payload bytes!
    tx_bytes = bytes([
        tx_words[0] & 0xFF, (tx_words[0] >> 8) & 0xFF,
        tx_words[1] & 0xFF, (tx_words[1] >> 8) & 0xFF,
    ])
    exp_crc32 = (zlib.crc32(tx_bytes) ^ 0xFFFFFFFF) & 0xFFFFFFFF  # raw post-shift state before final XOR
    crc_lo, crc_hi = await host.read(D.csr_addr(D.CRC0_BASE + 5), n=2)
    got_crc32 = (crc_hi << 16) | crc_lo
    assert got_crc32 == exp_crc32, f"CRC-32 mismatch: exp 0x{exp_crc32:08X}, got 0x{got_crc32:08X}"

    dut._log.info(
        f"TEST 2 PASS: Full-Duplex 10BASE-T @ 10.00 Mbps on [0,1,2] wheel! "
        f"TX={[hex(x) for x in tx_words]} (192/192 cycs valid l1==~l0), "
        f"RX={[hex(got_rx_w0), hex(got_rx_w1)]}, CRC32=0x{got_crc32:08X}"
    )


# =============================================================================
# TEST 3: Half-Duplex Push-Pull Turnaround (SWD) + 1-Cycle Pin-CLC Trap (SE0)
# =============================================================================
@cocotb.test()
async def test_03_half_duplex_turnaround_and_pin_clc_trap(dut):
    """
    Phase A: ARM SWD-style half-duplex push-pull TX (8b 0xA5) -> 1-slot Hi-Z
             turnaround (dynamic OE_L0_HIZ, 0 bus contention!) -> RX 16b 0x5A3C.
    Phase B: Pin-CLC0 configured as sustained USB_SE0 (uio[2]==0 & uio[3]==0
             for 2 cycles) triggers a 1-cycle hardware trap aborting Thread 0
             to its trap_pc handler + capturing the 24-bit hardware timestamp.
    """
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])  # 4-slot balanced wheel (15 MHz/thread)

    # Crossbar: T0 lane0 -> uio[0] (SWDIO), lane1 -> uio[1] (SWCLK), lane2 -> uio[6] (trap indicator)
    await host.write(D.csr_addr(D.PINSEL_BASE + 0), D.pinsel_val(1, 0, 0))
    await host.write(D.csr_addr(D.PINSEL_BASE + 1), D.pinsel_val(1, 0, 1))
    await host.write(D.csr_addr(D.PINSEL_BASE + 6), D.pinsel_val(1, 0, 2))

    # Configure Pin-CLC0: USB_SE0 = (uio[2] == 0) & (uio[3] == 0), sustain = 2 cycles
    se0_lut = D.make_lut4(lambda i0, i1, i2, i3: (i0 == 0) and (i1 == 0))
    clc0_in = (D.CLC_UIO2 << 0) | (D.CLC_UIO3 << 4) | (D.CLC_CONST1 << 8) | (D.CLC_CONST1 << 12)
    clc0_cfg = 1 | (2 << 1)  # en=1, sustain=2 cycles
    await host.write(D.clc_csr(0, 0), [se0_lut, clc0_in, clc0_cfg])

    # Keep uio[2]=1, uio[3]=1 (non-SE0 idle) during Phase A
    dut.uio_ext_oe.value = (1 << 2) | (1 << 3)
    dut.uio_ext_val.value = (1 << 2) | (1 << 3)

    # Assemble Thread 0:
    #   - Pull 8-bit request 0xA5, drive SWDIO push-pull with SWCLK side-set via zero-overhead RPT(2, 8)
    #   - Dynamic OE_L0_HIZ turnaround (1 clock cycle Hi-Z)
    #   - Receive 16-bit response from peer on uio[0] with SWCLK side-set via RPT(2, 16)
    #   - Push RX word, then enter infinite wait loop until Pin-CLC0 USB_SE0 hardware trap fires!
    #   - Trap handler drives uio[6]=1 (lane2) and halts!
    prog = V02Asm()
    prog.insn(tx="PULL", oe="L0_DRV", ss="L1_0")                    # PC=0: pull 0xA5, OE=1, CLK=0
    prog.rpt(body_len=2, count=8)                                   # PC=1: zero-overhead RPT 8 bits
    prog.insn(tx="TSR", ss="L1_0")                                  # PC=2: drive data bit, CLK=0
    prog.insn(ss="L1_1")                                            # PC=3: CLK=1 (peer samples!)
    # Turnaround: release uio[0] immediately via dynamic OE_L0_HIZ!
    prog.insn(oe="L0_HIZ", ss="L1_0")                               # PC=4: Hi-Z turnaround, CLK=0
    prog.insn(ss="L1_1")                                            # PC=5: turnaround CLK=1
    prog.rpt(body_len=2, count=16)                                  # PC=6: zero-overhead RPT 16 RX bits
    prog.insn(ss="L1_0", dly=1)                                     # PC=7: CLK=0 (peer drives bit, +1 slot settle for 2-FF sync)
    prog.insn(rx="SAMP_L0", ss="L1_1")                              # PC=8: CLK=1 + sample uio[0] into RSR!
    prog.insn(rx="PUSH", ss="L1_0")                                 # PC=9: push 16-bit response to RX FIFO
    prog.label("wait_se0")
    prog.jmp("wait_se0")                                            # PC=10: spin until 1-cycle Pin-CLC0 trap!
    prog.label("trap_handler")
    prog.insn(tx="L2_1", oe="ALL_HIZ")                              # PC=11: trap reached!
    prog.halt()                                                     # PC=12: halt

    trap_pc = prog.labels["trap_handler"]
    await host.load_program(0, prog)

    # Thread 0 config: 8-bit TX, 16-bit RX, LSB-first, trap_clc_mask = 0x1 (CLC0)
    t0_shift = (7 << 0) | (15 << 4) | (1 << 8)
    t0_lanecfg = (0x1 << 12)  # trap_clc_mask = bit 0 (CLC0)
    await host.write(D.thr_csr(0, D.T_PC_CFG), (trap_pc << 8) | 0)
    await host.write(D.thr_csr(0, D.T_DIV), 0)
    await host.write(D.thr_csr(0, D.T_SHIFT), t0_shift)
    await host.write(D.thr_csr(0, D.T_LANECFG), t0_lanecfg)
    await host.write(D.thr_csr(0, D.T_LANEIN0), 0)  # lane0 = uio[0]
    await host.write(D.thr_csr(0, D.T_TXDATA), 0x00A5)

    # Independent SWD Peer coroutine + formal contention assertion on EVERY clock!
    swd_req_bits = []
    swd_resp = 0x5A3C
    contention_cycles = 0

    async def swd_peer():
        nonlocal contention_cycles
        while (int(dut.user_project.t_running.value) & 1) == 0:
            await RisingEdge(dut.clk)
        prev_clk = 0
        phase = "REQ"
        resp_idx = 0
        for _ in range(600):
            await RisingEdge(dut.clk)
            cont = int(dut.uio_contention.value)
            if cont != 0:
                contention_cycles += 1
            sclk = (int(dut.uio_out.value) >> 1) & 1
            sdio = int(dut.uio_in.value) & 1
            rise = (sclk == 1) and (prev_clk == 0)
            fall = (sclk == 0) and (prev_clk == 1)
            prev_clk = sclk

            if phase == "REQ":
                if rise:
                    swd_req_bits.append(sdio)
                    if len(swd_req_bits) == 8:
                        phase = "TRN"
            elif phase == "TRN":
                if rise:
                    # Turnaround cycle complete; verify chip released uio[0] (OE==0)!
                    assert (int(dut.uio_oe.value) & 1) == 0, "Chip still driving uio[0] during SWD turnaround!"
                    phase = "RESP"
            elif phase == "RESP":
                if fall and resp_idx < 16:
                    # Drive next response bit on uio[0] (keeping uio[2]=1, uio[3]=1)
                    b = (swd_resp >> resp_idx) & 1
                    dut.uio_ext_oe.value = (1 << 0) | (1 << 2) | (1 << 3)
                    dut.uio_ext_val.value = (b << 0) | (1 << 2) | (1 << 3)
                    resp_idx += 1
                elif rise and resp_idx == 16:
                    # Release uio[0] after last bit sampled
                    dut.uio_ext_oe.value = (1 << 2) | (1 << 3)
                    dut.uio_ext_val.value = (1 << 2) | (1 << 3)
                    phase = "DONE"
            elif phase == "DONE":
                break

    peer_task = cocotb.start_soon(swd_peer())
    await host.write(D.csr_addr(D.G_CTRL), 0x0001)  # Start Thread 0
    await peer_task

    assert contention_cycles == 0, f"Bus contention detected on {contention_cycles} cycles!"
    got_req = sum(swd_req_bits[i] << i for i in range(8))
    assert got_req == 0xA5, f"SWD peer received wrong request: exp 0xA5, got 0x{got_req:02X}"

    # Verify Thread 0 captured 0x5A3C in RX FIFO and is spinning in wait_se0 (still running)
    got_resp = await host.read(D.thr_csr(0, D.T_RXDATA))
    assert got_resp == swd_resp, f"SWD RX mismatch: exp 0x{swd_resp:04X}, got 0x{got_resp:04X}"
    t0_ctrl = await host.read(D.thr_csr(0, D.T_CTRL))
    assert (t0_ctrl & 1) == 1, f"Thread 0 should still be running in wait_se0 before SE0: 0x{t0_ctrl:04X}"

    # Phase B: Drive USB_SE0 (uio[2]=0, uio[3]=0) -> verify 1-cycle Pin-CLC0 hardware trap + 24-bit timestamp!
    tmr_before = await host.read(D.csr_addr(D.TMR_LO))
    dut.uio_ext_val.value = 0x00  # SE0!
    await ClockCycles(dut.clk, 20)
    dut.uio_ext_val.value = (1 << 2) | (1 << 3)  # release SE0

    t0_ctrl = await host.read(D.thr_csr(0, D.T_CTRL))
    clc_stat = await host.read(D.csr_addr(D.CLC_STAT))
    tcap_lo, tcap_hi = await host.read(D.csr_addr(D.TCAP_LO), n=2)
    tcap_src = (tcap_hi >> 8) & 0xFF
    tcap24 = ((tcap_hi & 0xFF) << 16) | tcap_lo

    assert (clc_stat & 0x10) != 0, f"CLC0 sticky latch not set: CLC_STAT=0x{clc_stat:04X}"
    assert (t0_ctrl & (1 << 7)) != 0, f"Thread 0 trap_flag not set: T_CTRL=0x{t0_ctrl:04X}"
    assert (t0_ctrl & 0x3) == 0x2, f"Thread 0 did not execute trap handler & halt: T_CTRL=0x{t0_ctrl:04X}"
    assert tcap_src == 0xC1, f"Expected TCAP_SRC 0xC1 (CLC0), got 0x{tcap_src:02X}"
    assert ((tcap_lo - tmr_before) & 0xFFFF) < 500, f"Captured timestamp out of window: tmr={tmr_before}, tcap={tcap24}"

    dut._log.info(
        f"TEST 3 PASS: SWD req=0x{got_req:02X}, 0-contention turnaround, resp=0x{got_resp:04X}; "
        f"Pin-CLC0 SE0 trapped T0 to PC={trap_pc} @ 24b timestamp={tcap24} (src=0x{tcap_src:02X})"
    )


# =============================================================================
# TEST 4: 6-Rule Wildcard TCAM Reflex (1-Cycle / 16.7 ns Pin Reaction)
# =============================================================================
@cocotb.test()
async def test_04_tcam_wildcard_1cycle_reflex(dut):
    """
    Prove 6-rule Wildcard TCAM Reflex fires BOTH:
      - Rule 0 (I2C ACK): falling edge on SCL (uio[1]) -> pulls SDA (uio[2]) low in 1 clock cycle!
      - Rule 1 (CAN Arb Kill): dominant 0 on CAN_RX (uio[3]) -> kills TX driver (uio[0] OE<=0)
        AND traps Thread 0 in 1 clock cycle (16.7 ns), completely bypassing 4-slot TDM latency (66.7 ns)!
    """
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])  # 4-slot wheel = 66.7 ns slot period

    # Crossbar: Thread 0 lane0 -> uio[0] (CAN TX), initially driving recessive 1 (out=1, oe=1)
    await host.write(D.csr_addr(D.PINSEL_BASE + 0), D.pinsel_val(1, 0, 0))
    prog = V02Asm()
    prog.label("tx_loop")
    prog.insn(tx="C1", oe="L0_DRV")
    prog.jmp("tx_loop")
    prog.label("arb_lost")
    prog.halt(oe="L0_HIZ")
    trap_pc = prog.labels["arb_lost"]
    await host.load_program(0, prog)
    await host.write(D.thr_csr(0, D.T_PC_CFG), (trap_pc << 8) | 0)
    await host.write(D.thr_csr(0, D.T_LANECFG), (1 << 8) | (1 << 4))  # init oe[0]=1, out[0]=1

    # Idle external bus: uio[1]=1 (SCL high), uio[3]=1 (CAN_RX recessive)
    dut.uio_ext_oe.value = (1 << 1) | (1 << 3)
    dut.uio_ext_val.value = (1 << 1) | (1 << 3)
    await ClockCycles(dut.clk, 6)

    # TCAM 16-bit key = {clc_out[1:0] (15:14), tcam_state[1:0] (13:12), prev_uio[5:0] (11:6), uio_s2[5:0] (5:0)}
    # Rule 0 (Wildcard I2C ACK): state==0, prev_uio[1]==1, live_uio[1]==0 (SCL fall), ALL other bits X!
    r0_val  = (0 << 12) | (1 << (6 + 1)) | (0 << 1)
    r0_mask = (3 << 12) | (1 << (6 + 1)) | (1 << 1)
    r0_act  = D.pack_tcam_act(pin=2, drv_en=1, out_val=0, oe_val=1, hold=1, next_state=1, upd_state=1, cap_ts=1, en=1)
    await host.write(D.tcam_csr(0, 0), [r0_val, r0_mask, r0_act])

    # Rule 1 (Wildcard CAN Arb Kill): state==1, live_uio[3]==0 (dominant collision), ALL other bits X!
    r1_val  = (1 << 12) | (0 << 3)
    r1_mask = (3 << 12) | (1 << 3)
    r1_act  = D.pack_tcam_act(pin=0, drv_en=1, out_val=0, oe_val=0, hold=1, next_state=2, upd_state=1,
                              trap_en=1, trap_tid=0, cap_ts=1, en=1)
    await host.write(D.tcam_csr(1, 0), [r1_val, r1_mask, r1_act])

    # Enable TCAM global (state=0) and start Thread 0
    await host.write(D.csr_addr(D.TCAM_CTRL), 0x0009)  # en=1, set_state=1, state=0
    await host.write(D.csr_addr(D.G_CTRL), 0x0001)
    await ClockCycles(dut.clk, 10)

    # Confirm T0 is driving uio[0] (oe=1, out=1) and uio[2] (I2C SDA) is released (oe=0)
    assert (int(dut.uio_oe.value) & 1) == 1 and (int(dut.uio_out.value) & 1) == 1
    assert (int(dut.uio_oe.value) & (1 << 2)) == 0

    # --- Reflex 1: Drop SCL (uio[1]=0) and measure exact cycle latency from uio_s2 to uio_oe[2] ---
    dut.uio_ext_val.value = (0 << 1) | (1 << 3)
    s2_seen_cyc = None
    ack_seen_cyc = None
    for cyc in range(10):
        await RisingEdge(dut.clk)
        s2_scl = (int(dut.user_project.uio_s2.value) >> 1) & 1
        oe2 = (int(dut.uio_oe.value) >> 2) & 1
        out2 = (int(dut.uio_out.value) >> 2) & 1
        if s2_scl == 0 and s2_seen_cyc is None:
            s2_seen_cyc = cyc
        if oe2 == 1 and out2 == 0 and ack_seen_cyc is None:
            ack_seen_cyc = cyc

    assert s2_seen_cyc is not None and ack_seen_cyc is not None, "I2C ACK TCAM reflex failed to fire!"
    ack_lat = ack_seen_cyc - s2_seen_cyc
    assert ack_lat == 1, f"Expected 1-cycle (16.7 ns) I2C ACK reflex, got {ack_lat} cycles!"

    # --- Reflex 2: Assert CAN dominant 0 (uio[3]=0) -> verify 1-cycle TX OE kill + T0 trap! ---
    dut.uio_ext_val.value = (0 << 1) | (0 << 3)
    can_s2_cyc = None
    kill_cyc = None
    for cyc in range(10):
        await RisingEdge(dut.clk)
        s2_rx = (int(dut.user_project.uio_s2.value) >> 3) & 1
        oe0 = int(dut.uio_oe.value) & 1
        if s2_rx == 0 and can_s2_cyc is None:
            can_s2_cyc = cyc
        if oe0 == 0 and kill_cyc is None:
            kill_cyc = cyc

    assert can_s2_cyc is not None and kill_cyc is not None, "CAN arb kill TCAM reflex failed to fire!"
    kill_lat = kill_cyc - can_s2_cyc
    assert kill_lat == 1, f"Expected 1-cycle (16.7 ns) CAN arb kill reflex, got {kill_lat} cycles!"

    await ClockCycles(dut.clk, 12)
    tcam_stat = await host.read(D.csr_addr(D.TCAM_STAT))
    t0_ctrl = await host.read(D.thr_csr(0, D.T_CTRL))
    assert (tcam_stat & 0x3) == 0x3, f"Expected Rules 0 & 1 hit, TCAM_STAT=0x{tcam_stat:04X}"
    assert ((tcam_stat >> 14) & 0x3) == 2, f"Expected tcam_state==2, TCAM_STAT=0x{tcam_stat:04X}"
    assert (t0_ctrl & (1 << 7)) != 0 and (t0_ctrl & 0x3) == 0x2, (
        f"Expected T0 trapped & halted by Rule 1, T_CTRL=0x{t0_ctrl:04X}"
    )

    dut._log.info(
        f"TEST 4 PASS: Wildcard TCAM Reflex fired I2C ACK in {ack_lat} cyc (16.7 ns) AND "
        f"CAN Arb Kill + T0 Trap in {kill_lat} cyc (16.7 ns), bypassing 4-slot TDM (66.7 ns)!"
    )


# =============================================================================
# TEST 5: 60 MHz RLE Logic Analyzer Capture (SRAM #4) + 1-Cycle Glitch Fuzzer
# =============================================================================
@cocotb.test()
async def test_05_rle_la_capture_and_deterministic_glitch_fuzzer(dut):
    """
    Part A: Capture a live protocol burst into dedicated SRAM #4 via 60 MHz RLE
            Logic Analyzer, burst-read RLE words via Host SPI, decode in Python,
            and assert 100% bit-exact cycle-exact reconstruction + compression!
    Part B: Inject an exact 1-cycle (16.7 ns) deterministic glitch fault on uio[0]
            via the Glitch Fuzzer, verifying exact timing & 1-cycle width both on
            live pins AND inside the RLE Logic Analyzer capture!
    """
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])  # 15 MHz thread slot

    # Crossbar: T0 lane0 -> uio[0], lane1 -> uio[1]
    await host.write(D.csr_addr(D.PINSEL_BASE + 0), D.pinsel_val(1, 0, 0))
    await host.write(D.csr_addr(D.PINSEL_BASE + 1), D.pinsel_val(1, 0, 1))

    # --- PART A: Live SPI-like burst captured by 60 MHz RLE LA ---
    prog_burst = V02Asm()
    prog_burst.insn(tx="PULL", oe="L0_DRV", ss="L1_0")
    prog_burst.rpt(body_len=2, count=16)
    prog_burst.insn(tx="TSR", ss="L1_0", dly=1)    # 8 clocks per phase -> strong RLE compression!
    prog_burst.insn(ss="L1_1", dly=1)
    prog_burst.halt(tx="C1", ss="L1_0")
    await host.load_program(0, prog_burst)

    t0_shift = (15 << 0) | (15 << 4) | (1 << 8)  # 16-bit LSB-first
    await host.write(D.thr_csr(0, D.T_PC_CFG), 0)
    await host.write(D.thr_csr(0, D.T_DIV), 0)
    await host.write(D.thr_csr(0, D.T_SHIFT), t0_shift)
    await host.write(D.thr_csr(0, D.T_LANECFG), (0x3 << 8) | (0x1 << 4))  # init oe[1:0]=11, out=01, push-pull
    await host.write(D.thr_csr(0, D.T_TXDATA), 0xA53C)

    # Record exact ground-truth uio_s2 during LA capture (start BEFORE arming!)
    gt_trace = []

    async def monitor_la_gt():
        while True:
            await RisingEdge(dut.clk)
            u_la = dut.user_project.u_la_fuzz
            if int(u_la.trig_fire.value) == 1:
                gt_trace.append(int(dut.user_project.uio_s2.value))
            elif int(u_la.la_running.value) == 1:
                if int(u_la.stop_cmd.value) == 0:
                    gt_trace.append(int(dut.user_project.uio_s2.value))
            elif int(u_la.la_done.value) == 1 and len(gt_trace) > 0:
                break

    mon_task = cocotb.start_soon(monitor_la_gt())
    # Arm LA (8-ch / 8-bit RLE, immediate trigger)
    await host.write(D.csr_addr(D.LA_CTRL), 0x0001)  # arm=1, mode_4ch=0, trig_en=0
    await host.write(D.csr_addr(D.G_CTRL), 0x0001)
    await ClockCycles(dut.clk, 320)
    await host.write(D.csr_addr(D.LA_CTRL), 0x0002)  # stop & flush!
    await mon_task

    la_stat = await host.read(D.csr_addr(D.LA_STAT))
    la_cyc_lo, la_cyc_hi = await host.read(D.csr_addr(D.LA_CYC_LO), n=2)
    wptr = la_stat & 0x3FF
    total_cyc = ((la_cyc_hi & 0xFF) << 16) | la_cyc_lo
    assert wptr > 0 and wptr < 512, f"Unexpected LA wptr={wptr}"

    # Read compressed RLE words from dedicated SRAM #4 (0x6000..) via Host SPI
    rle_words = await host.read(D.LA_SRAM_BASE, n=wptr)
    reconstructed = []
    for w in rle_words:
        samp = w & 0xFF
        run_len = ((w >> 8) & 0xFF) + 1
        reconstructed.extend([samp] * run_len)

    assert len(reconstructed) == total_cyc, (
        f"RLE cycle count mismatch: decoded {len(reconstructed)} != LA_CYC {total_cyc}"
    )
    assert reconstructed == gt_trace, (
        f"RLE reconstruction mismatch! len(rec)={len(reconstructed)}, len(gt)={len(gt_trace)}"
    )
    comp_ratio = total_cyc / wptr
    assert comp_ratio > 5.0, f"Expected >5x RLE compression, got {comp_ratio:.2f}x"
    dut._log.info(
        f"Part A PASS: Captured {total_cyc} cycles @ 60 MHz in {wptr} RLE words "
        f"({comp_ratio:.2f}x lossless compression, 100% bit-exact reconstruction!)"
    )

    # --- PART B: Deterministic 1-Cycle (16.7 ns) Glitch Fuzzer Injection ---
    # Thread 0 holds uio[0] = 1 steady (oe=1)
    prog_steady = V02Asm()
    prog_steady.label("hold")
    prog_steady.insn(tx="C1", oe="L0_DRV")
    prog_steady.jmp("hold")
    await host.load_program(0, prog_steady)
    await host.write(D.csr_addr(D.G_CTRL), 0x0001)
    await ClockCycles(dut.clk, 16)

    # Program Glitch Fuzzer: pin=0, op=FUZZ_FORCE_0 (0), width=1 clock (16.7 ns!),
    # from_la=1, delay=20 cycles after LA trigger!
    glitch_delay = 20
    await host.write(D.csr_addr(D.FUZZ_DLY_LO), [glitch_delay, 0])
    fuzz_ctrl = (1 << 0) | (0 << 1) | (1 << 2) | (0 << 3) | (D.FUZZ_FORCE_0 << 6) | (1 << 8)
    await host.write(D.csr_addr(D.FUZZ_CTRL), fuzz_ctrl)

    # Arm LA (4-ch / 12-bit RLE mode!) -> triggers LA AND starts Glitch Fuzzer countdown!
    pin0_live = []

    async def capture_glitch_live():
        while int(dut.user_project.u_la_fuzz.trig_fire.value) == 0:
            await RisingEdge(dut.clk)
        for _ in range(120):
            await RisingEdge(dut.clk)
            pin0_live.append(int(dut.uio_out.value) & 1)

    gl_task = cocotb.start_soon(capture_glitch_live())
    await host.write(D.csr_addr(D.LA_CTRL), 0x0005)  # arm=1, mode_4ch=1
    await gl_task
    await host.write(D.csr_addr(D.LA_CTRL), 0x0002)  # stop & flush

    # Verify live uio_out[0] dropped to 0 for EXACTLY ONE 60 MHz CLOCK CYCLE!
    zero_indices = [i for i, v in enumerate(pin0_live) if v == 0]
    assert len(zero_indices) == 1, f"Expected EXACTLY 1-cycle glitch on uio_out[0], got {zero_indices}"

    # Verify fuzz_fired sticky flag is set
    fuzz_hi = await host.read(D.csr_addr(D.FUZZ_DLY_HI))
    assert (fuzz_hi & (1 << 10)) != 0, f"FUZZ_FIRED flag not set: 0x{fuzz_hi:04X}"

    # Verify 4-ch/12-bit RLE LA ALSO captured the exact 1-cycle glitch in SRAM #4!
    la_stat2 = await host.read(D.csr_addr(D.LA_STAT))
    wptr2 = la_stat2 & 0x3FF
    rle2 = await host.read(D.LA_SRAM_BASE, n=wptr2)
    rec2 = []
    for w in rle2:
        samp = w & 0xF
        run_len = ((w >> 4) & 0xFFF) + 1
        rec2.extend([samp & 1] * run_len)
    la_zero_indices = [i for i, v in enumerate(rec2) if v == 0]
    assert len(la_zero_indices) == 1, (
        f"Expected LA 4-ch RLE to capture exact 1-cycle glitch, got zeros at {la_zero_indices}"
    )

    dut._log.info(
        f"TEST 5 PASS: 60 MHz RLE LA ({comp_ratio:.2f}x lossless) + Deterministic 1-Cycle (16.7 ns) "
        f"Glitch injected at cycle {zero_indices[0]} & verified in 4-ch RLE SRAM #4 ({wptr2} words)!"
    )


# =============================================================================
# TEST 6: 60 MHz Turbo Mode [0,0,0,0] Zero-Overhead RPT (60 Mbps NRZ / 30 Mbps)
#         + 4-Thread Simultaneous Concurrency on [0,1,2,3]
# =============================================================================
@cocotb.test()
async def test_06_turbo_60mhz_rpt_and_4thread_concurrency(dut):
    """
    Part A: Program TDM wheel to Turbo [0,0,0,0] (d=1, 60 MHz single-thread) and
            stream 16-bit NRZ pattern 0xA55A at 60.0 Mbps (1 clock/bit!) using
            zero-overhead hardware RPT with ZERO pipeline bubbles!
    Part B: Switch TDM wheel to [0,1,2,3] and run ALL 4 hardware threads (T0..T3)
            simultaneously toggling uio[0..3] with independent patterns and zero hazards.
    """
    host = await reset_dut(dut)

    # --- PART A: 60 MHz Turbo [0,0,0,0] -> 60.0 Mbps NRZ (1 clock/bit!) ---
    await host.set_wheel([0, 0, 0, 0])
    await host.write(D.csr_addr(D.PINSEL_BASE + 0), D.pinsel_val(1, 0, 0))
    await host.write(D.csr_addr(D.PINSEL_BASE + 1), D.pinsel_val(1, 0, 1))

    # Notice: in d=1 Turbo, FLOW_RPT commits in EX (2 clocks after IF), so put
    # 2 setup instructions between RPT? No, RPT sets start=pc+1, end=pc+1+len_m1!
    # With body_len=2 (PC=3, PC=4), RPT at PC=2 commits in EX right as PC=4 enters IF!
    # So 2-insn RPT body runs at FULL 60.0 Mbps (1 bit/clock = 2 bits per 2-insn iter)!
    turbo_prog = V02Asm()
    turbo_prog.insn(tx="PULL", oe="L0_DRV")                  # PC=0: pull 0xA55A
    turbo_prog.insn(ss="L1_1")                               # PC=1: sync marker high
    turbo_prog.rpt(body_len=2, count=8)                      # PC=2: 8 x 2 bits = 16 bits @ 60 Mbps!
    turbo_prog.insn(tx="TSR", ss="L1_1")                     # PC=3: emit bit 2k   (1 clock!)
    turbo_prog.insn(tx="TSR", ss="L1_1")                     # PC=4: emit bit 2k+1 (1 clock!)
    turbo_prog.halt(ss="L1_0", oe="L0_HIZ")                  # PC=5: end marker low, halt
    await host.load_program(0, turbo_prog)

    t0_shift = (15 << 0) | (15 << 4) | (1 << 8)  # 16-bit LSB-first
    await host.write(D.thr_csr(0, D.T_PC_CFG), 0)
    await host.write(D.thr_csr(0, D.T_DIV), 0)
    await host.write(D.thr_csr(0, D.T_SHIFT), t0_shift)
    await host.write(D.thr_csr(0, D.T_LANECFG), 0)
    pattern = 0xA55A
    await host.write(D.thr_csr(0, D.T_TXDATA), pattern)

    turbo_trace = []

    async def rec_turbo():
        while (int(dut.user_project.t_running.value) & 1) == 0:
            await RisingEdge(dut.clk)
        for _ in range(40):
            await RisingEdge(dut.clk)
            uout = int(dut.uio_out.value)
            uoe = int(dut.uio_oe.value)
            turbo_trace.append(((uout >> 0) & 1, (uout >> 1) & 1, (uoe >> 0) & 1))

    rtask = cocotb.start_soon(rec_turbo())
    await host.write(D.csr_addr(D.G_CTRL), 0x0001)
    await rtask

    # Extract cycles where valid marker uio[1]==1 AND data oe[0]==1
    # Note PC=1 sets L1=1 (1 cycle), PC=2 keeps L1=1 (1 cycle), then 16 consecutive 1-clock bits!
    marked = [bit0 for (bit0, mk, oe0) in turbo_trace if mk == 1 and oe0 == 1]
    assert len(marked) >= 18, f"Expected >=18 marked Turbo cycles, got {len(marked)}"
    # Last 16 cycles before halt are the 16 consecutive 60 Mbps NRZ bits!
    bits16 = marked[-16:]
    got_pat = sum(bits16[i] << i for i in range(16))
    assert got_pat == pattern, f"60 Mbps Turbo NRZ mismatch: exp 0x{pattern:04X}, got 0x{got_pat:04X} (bits={bits16})"

    # --- PART B: 4 Concurrent Threads on [0,1,2,3] ---
    await host.set_wheel([0, 1, 2, 3])
    expected_bytes = [0xA5, 0x3C, 0x5A, 0xC3]
    for tid in range(4):
        await host.write(D.csr_addr(D.PINSEL_BASE + tid), D.pinsel_val(1, tid, 0))
        p = V02Asm()
        p.insn(tx="PULL", oe="L0_DRV")
        p.rpt(body_len=1, count=8)
        p.insn(tx="TSR")
        p.halt(oe="L0_HIZ")
        await host.load_program(tid, p)
        await host.write(D.thr_csr(tid, D.T_PC_CFG), 0)
        await host.write(D.thr_csr(tid, D.T_DIV), 0)
        await host.write(D.thr_csr(tid, D.T_SHIFT), (7 << 0) | (7 << 4) | (1 << 8))
        await host.write(D.thr_csr(tid, D.T_LANECFG), 0)
        await host.write(D.thr_csr(tid, D.T_TXDATA), expected_bytes[tid])

    conc_trace = []

    async def rec_4t():
        while int(dut.user_project.t_running.value) != 0xF:
            await RisingEdge(dut.clk)
        for _ in range(80):
            await RisingEdge(dut.clk)
            conc_trace.append((int(dut.uio_out.value) & 0xF, int(dut.uio_oe.value) & 0xF))

    t4task = cocotb.start_soon(rec_4t())
    await host.write(D.csr_addr(D.G_CTRL), 0x000F)  # start all 4 threads simultaneously!
    await t4task

    # Decode each thread's independent 15 Mbps (4 clocks/bit) NRZ stream on uio[0..3]
    for tid in range(4):
        act = [(out >> tid) & 1 for (out, oe) in conc_trace if ((oe >> tid) & 1) == 1]
        # Pull (4 clks) + RPT (4 clks) + 8 bits x 4 clks = 40 active clocks; last 32 are the 8 bits!
        assert len(act) == 40, f"T{tid}: expected 40 active cycles, got {len(act)}"
        bits8 = [act[8 + b * 4] for b in range(8)]
        for b in range(8):
            chunk = act[8 + b * 4 : 8 + (b + 1) * 4]
            assert all(x == chunk[0] for x in chunk), f"T{tid} bit {b} glitch: {chunk}"
        got_b = sum(bits8[i] << i for i in range(8))
        assert got_b == expected_bytes[tid], (
            f"T{tid} concurrent TX mismatch: exp 0x{expected_bytes[tid]:02X}, got 0x{got_b:02X}"
        )

    dut._log.info(
        f"TEST 6 PASS: 60.0 Mbps Turbo [0,0,0,0] RPT NRZ=0x{got_pat:04X} (1 clk/bit, 0 bubbles) + "
        f"4-Thread Simultaneous [0,1,2,3] TX={[hex(x) for x in expected_bytes]}!"
    )


@cocotb.test()
async def test_paired_checkpoint_transport(dut):
    """Same two programs, same wheel, host FIFO comparison vs on-chip comparison."""
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])
    for tid in (0, 1):
        prog = V02Asm()
        for _ in range(4):
            prog.insn(rx="PUSH")
        prog.halt()
        await host.load_program(tid, prog)
        await host.write(D.thr_csr(tid, D.T_PC_CFG), 0)
    await host.write(D.csr_addr(D.G_CTRL), 3)
    await ClockCycles(dut.clk, 100)
    for _ in range(4):
        left = await host.read(D.thr_csr(0, D.T_RXDATA))
        right = await host.read(D.thr_csr(1, D.T_RXDATA))
        assert left == right == 0
    await host.write(D.csr_addr(D.PAIR_CTRL), 0x0701)
    await host.write(D.csr_addr(D.G_CTRL), 3)
    await ClockCycles(dut.clk, 100)
    status, count = await host.read(D.csr_addr(D.PAIR_STATUS), 2)
    assert status & 0x0F == 4 and count == 4, (status, count)
    for tid in (0, 1):
        assert await host.read(D.thr_csr(tid, D.T_TXDATA)) & 7 == 0

    # Change only the second peer's program. A sample of an inverted low pad
    # yields a nonzero checkpoint, and the first mismatch must survive later pushes.
    dut.uio_ext_low.value = 1
    good = V02Asm()
    good.insn(rx="PUSH")
    good.halt()
    await host.load_program(0, good)
    bad = V02Asm()
    bad.insn(rx="SAMP_L0_INV")
    bad.insn(rx="PUSH")
    bad.halt()
    await host.load_program(1, bad)
    await host.write(D.thr_csr(1, D.T_LANEIN0), 0)
    await host.write(D.csr_addr(D.PAIR_CTRL), 0x0F01)
    await host.write(D.csr_addr(D.G_CTRL), 3)
    await ClockCycles(dut.clk, 100)
    status, count, first, second = await host.read(D.csr_addr(D.PAIR_STATUS), 4)
    assert status & 3 == 1 and count == 0 and first != second, (status, count, first, second)

@cocotb.test()
async def test_paired_two_serial_peers(dut):
    """Two pin-level peers return independent bytes on separate source-synchronous links."""
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])
    for tid in (0, 1):
        await host.write(D.csr_addr(D.PINSEL_BASE + 2 + tid), D.pinsel_val(1, tid, 1))
        await host.write(D.thr_csr(tid, D.T_LANECFG), 2 << 8)
        await host.write(D.thr_csr(tid, D.T_LANEIN0), tid)
        prog = V02Asm()
        for _ in range(8):
            prog.insn(ss="L1_0", dly=1)
            prog.insn(ss="L1_1", rx="SAMP_L0")
        prog.insn(ss="L1_0", rx="PUSH")
        prog.halt()
        await host.load_program(tid, prog)

    async def peers(replies):
        # Each peer advances on its own falling clock edge. Neither sees the wheel or PC.
        bits = [7, 7]
        previous = 0
        for _ in range(2000):
            dut.uio_ext_val.value = sum(((reply >> max(0, bit)) & 1) << tid
                                        for tid, (reply, bit) in enumerate(zip(replies, bits)))
            await RisingEdge(dut.clk)
            clocks = (int(dut.uio_out.value) >> 2) & 3
            for tid in (0, 1):
                if (previous & ~clocks) & (1 << tid):
                    bits[tid] -= 1
            if max(bits) < 0:
                return
            previous = clocks
        raise AssertionError(f"Missing serial clock edges, remaining bits {bits}")

    dut.uio_ext_oe.value = 3
    for replies in ((0x96, 0x96), (0x96, 0x97)):
        await host.write(D.csr_addr(D.PAIR_CTRL), 0x0701)
        peer_task = cocotb.start_soon(peers(replies))
        await host.write(D.csr_addr(D.G_CTRL), 3)
        await peer_task
        status, count, first, second = await host.read(D.csr_addr(D.PAIR_STATUS), 4)
        assert (first, second) == replies
        assert (status & 3, count) == ((0, 1) if replies[0] == replies[1] else (1, 0))

@cocotb.test()
async def test_paired_leading_and_silent_peers(dut):
    """Arm from SPI, execute both peers, and inspect only host-visible results."""
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])
    for leader in (0, 1, None):
        for tid in (0, 1):
            prog = V02Asm()
            if leader is not None:
                if tid != leader:
                    for _ in range(5):
                        prog.insn()
                prog.insn(rx="PUSH")
                prog.insn(rx="PUSH")
            prog.halt()
            await host.load_program(tid, prog)
        await host.write(D.csr_addr(D.PAIR_CTRL), 0xFF01)
        await host.write(D.csr_addr(D.G_CTRL), 3)
        await ClockCycles(dut.clk, 300)
        assert await host.read(D.csr_addr(D.G_CTRL)) & 3 == 0
        status, count, first, second = await host.read(D.csr_addr(D.PAIR_STATUS), 4)
        assert status & 0xC == 4 and count == 0 and first == second == 0
        if leader is None:
            assert status & 3 == 0
            assert count < 2  # expected two pairs; a fault-only host would miss this
        else:
            assert status & 3 == 2 and (status >> 4) & 1 == leader

# Pin-only protocol qualifications. These also run on the existing gate netlist.
import wire_programs as FW
from cocotb.triggers import FallingEdge


async def configure_wire(host, program, divider, *, lanes=(), config=0, shift=0x77, tid=0):
    await host.load_program(tid, program)
    await host.write(D.thr_csr(tid, D.T_DIV), divider)
    await host.write(D.thr_csr(tid, D.T_SHIFT), shift)
    await host.write(D.thr_csr(tid, D.T_LANECFG), config)
    for lane, pin in lanes:
        await host.write(D.csr_addr(D.PINSEL_BASE + pin), D.pinsel_val(1, tid, lane))


@cocotb.test()
async def test_paired_uart_8n1(dut):
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])
    for tid in (0, 1):
        await configure_wire(host, FW.uart_receiver(), 64, tid=tid, shift=0x177)
        await host.write(D.thr_csr(tid, D.T_LANEIN0), tid)
    dut.uio_ext_oe.value = 3
    for a, b, stop in [(0x69, 0x69, 1), (0x96, 0x97, 1), (0xAB, 0xAB, 0)]:
        dut.uio_ext_val.value = 3
        await host.write(D.csr_addr(D.PAIR_CTRL), 0xff01)
        await host.write(D.csr_addr(D.G_CTRL), 3)
        for bit in range(-1, 9):
            levels = 0 if bit == -1 else 3 * stop if bit == 8 else ((a >> bit) & 1) | (((b >> bit) & 1) << 1)
            dut.uio_ext_val.value = levels
            await ClockCycles(dut.clk, 521)  # independent 115,163 baud vs programmed 115,385
        await ClockCycles(dut.clk, 1200)
        status, count, first, second = await host.read(D.csr_addr(D.PAIR_STATUS), 4)
        if stop:
            assert sorted([first, second]) == sorted([a, b])
            assert (status & 3, count) == (int(a != b), int(a == b))
        else:
            assert count == 0 and status & 11 == 0


@cocotb.test()
async def test_paired_spi_mode0(dut):
    host = await reset_dut(dut)
    await host.set_wheel([0, 1, 2, 3])
    await configure_wire(host, FW.spi_exchange(), 2, lanes=[(0,0),(1,1),(3,3)], config=0xb80)
    await host.write(D.thr_csr(0, D.T_LANEIN1), 2)
    await host.write(D.thr_csr(0, D.T_TXDATA), 0xa6)
    dut.uio_ext_oe.value = 4
    async def peripheral():
        previous, active, samples, edges = 1, False, [], []
        for cycle in range(1500):
            dut.uio_ext_val.value = ((0x39 >> max(0,7-len(samples))) & 1) << 2
            await FallingEdge(dut.clk)
            pins = int(dut.uio_in.value)
            if not pins & 8:
                clock = (pins >> 1) & 1
                if active and not previous and clock:
                    samples.append(pins & 1)
                    edges.append(cycle)
                previous, active = clock, True
            elif active:
                assert samples == [int(x) for x in f"{0xa6:08b}"]
                assert all(b-a == 24 for a,b in zip(edges,edges[1:]))
                return
        raise AssertionError("SPI transfer did not finish")
    task = cocotb.start_soon(peripheral())
    await host.write(D.csr_addr(D.G_CTRL), 1)
    await task
    assert await host.read(D.thr_csr(0,D.T_RXDATA)) == 0x39


@cocotb.test()
async def test_paired_i2c_write_ack(dut):
    host = await reset_dut(dut)
    await host.set_wheel([0,1,2,3])
    await configure_wire(host, FW.i2c_write(), 12, lanes=[(0,0),(1,1)], config=0x333)
    async def target(ack_data):
        prev, active, bits = 3, False, []
        for cycle in range(6500):
            await FallingEdge(dut.clk)
            pins = int(dut.uio_in.value) & 3
            assert int(dut.uio_oe.value) & int(dut.uio_out.value) & 3 == 0
            if pins == 2 and prev == 3:
                active = True
            if active and pins & 2 and not prev & 2:
                bits.append(pins & 1)
            if active and prev & 2 and not pins & 2:
                dut.uio_ext_low.value = int(len(bits) == 8 or (len(bits) == 17 and ack_data))
            if active and prev == 2 and pins == 3:
                expected = [int(i) for i in "10100000"]+[0]+[int(i) for i in "01011010"]+[int(not ack_data)]
                assert bits == expected+[0], bits  # last SCL rise prepares STOP
                return
            prev = pins
        raise AssertionError("No I2C STOP")
    for ack in (True, False):
        for byte in [0xa0,0x5a]:
            await host.write(D.thr_csr(0,D.T_TXDATA), byte)
        task = cocotb.start_soon(target(ack))
        await host.write(D.csr_addr(D.G_CTRL), 1)
        await task
        assert await host.read(D.thr_csr(0,D.T_RXDATA)) == int(not ack)

@cocotb.test()
async def test_paired_can_data_ack(dut):
    host = await reset_dut(dut)
    await host.set_wheel([0,1,2,3])
    # Pin 0 models the logical dominant/recessive bus after a transceiver.
    await configure_wire(host, FW.can_base_data(0x123, b"\xff\x00"), 29,
                         lanes=[(0,0)], config=0x111)
    async def receiver():
        for _ in range(1500):
            await FallingEdge(dut.clk)
            if int(dut.uio_in.value) & 1 == 0:
                break
        else:
            raise AssertionError("No CAN start of frame")
        await ClockCycles(dut.clk, 60)
        bits, previous, run = [], None, 0
        # Standard 11-bit ID, two data bytes and 15 CRC bits.
        while len(bits) < 50 or run == 5:
            bit = int(dut.uio_in.value) & 1
            if run == 5:
                assert bit != previous, "Missing stuff bit"
                run = 1
            else:
                bits.append(bit)
                run = run + 1 if bit == previous else 1
            previous = bit
            await ClockCycles(dut.clk, 120)
        field = lambda seq: int("".join(map(str, seq)), 2)
        assert bits[0] == 0 and field(bits[1:12]) == 0x123 and field(bits[12:15]) == 0
        assert field(bits[15:19]) == 2 and field(bits[19:35]) == 0xff00
        dividend = field(bits)
        while dividend.bit_length() > 15:
            dividend ^= 0xc599 << (dividend.bit_length()-16)
        assert dividend == 0, "Invalid CAN frame CRC"
        assert int(dut.uio_in.value) & 1  # CRC delimiter
        await ClockCycles(dut.clk, 60)
        dut.uio_ext_low.value = 1
        await ClockCycles(dut.clk, 120)
        dut.uio_ext_low.value = 0
        for _ in range(8):
            await ClockCycles(dut.clk, 120)
            assert int(dut.uio_in.value) & 1
    task = cocotb.start_soon(receiver())
    await host.write(D.csr_addr(D.G_CTRL), 1)
    await task
    assert (await host.read(D.thr_csr(0,D.T_TXDATA))) & 7 == 1
    assert await host.read(D.thr_csr(0,D.T_RXDATA)) == 0


@cocotb.test()
async def test_paired_usb_ls_in_nak(dut):
    host = await reset_dut(dut)
    await host.set_wheel([0,1,2,3])
    await configure_wire(host, FW.usb_in(127, 1), 9, lanes=[(0,0),(1,1)])
    # Lane 0 is D- on this low-speed logical J/K interface.
    dut.uio_ext_low.value = 2
    async def device():
        for _ in range(1500):
            await FallingEdge(dut.clk)
            if int(dut.uio_oe.value) & 3 == 3:
                break
        else:
            raise AssertionError("No USB token")
        # Compensate for external idle pulldown while the host drives the pair.
        dut.uio_ext_low.value = 0
        await ClockCycles(dut.clk, 20)
        previous, packet = 1, []
        while len(packet) < 45:
            pair = int(dut.uio_out.value) & 3
            if pair == 0:
                break
            assert pair in (1,2)
            level = pair & 1
            packet.append(int(previous == level))
            previous = level
            await ClockCycles(dut.clk, 40)
        assert packet[:8] == [0]*7+[1]
        data, ones = [], 1
        for bit in packet[8:]:
            if ones == 6:
                assert bit == 0
                ones = 0
            else:
                data.append(bit)
                ones = ones + 1 if bit else 0
        # Independent CRC5 residue across the 11 token bits and transmitted check bits.
        field = lambda seq: sum(b << i for i,b in enumerate(seq))
        assert len(data) == 24 and field(data[:8]) == 0x69
        assert field(data[8:19]) == 0xff
        residue = 31
        for bit in data[8:]:
            top = (residue >> 4) ^ bit
            residue = ((residue << 1) & 31) ^ (5 if top else 0)
        assert residue == 0x0c
        await ClockCycles(dut.clk, 40)
        assert int(dut.uio_out.value) & 3 == 0
        await ClockCycles(dut.clk, 40)
        assert int(dut.uio_out.value) & 3 == 1
        await ClockCycles(dut.clk, 40)
        assert int(dut.uio_oe.value) & 3 == 0
        dut.uio_ext_oe.value = 3
        dut.uio_ext_val.value = 1
        await ClockCycles(dut.clk, 80)
        level = 1
        for byte in (0x80,0x5a):  # SYNC, NAK PID
            for i in range(8):
                level ^= 1 - ((byte >> i) & 1)
                dut.uio_ext_val.value = 1 if level else 2
                await ClockCycles(dut.clk,40)
        dut.uio_ext_val.value = 0
        await ClockCycles(dut.clk,80)
        dut.uio_ext_val.value = 1
    task = cocotb.start_soon(device())
    await host.write(D.csr_addr(D.G_CTRL), 1)
    await task
    assert await host.read(D.thr_csr(0,D.T_TXDATA)) & 7 == 1
    raw = await host.read(D.thr_csr(0,D.T_RXDATA))
    levels = [0]+[(raw >> i) & 1 for i in range(14,-1,-1)]
    prev, received = 1, []
    for level in levels:
        received.append(int(prev == level))
        prev = level
    assert received[:8] == [0]*7+[1] and sum(b<<i for i,b in enumerate(received[8:])) == 0x5a, hex(raw)


@cocotb.test()
async def test_paired_ethernet_frame(dut):
    """Stream an entire Ethernet frame from byte-engine SRAM through the real FIFO."""
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sw"))
    from braavos.byteasm import assemble
    host = await reset_dut(dut)
    await host.set_wheel([0,1,2], exact_issue_periods={0:3})
    program = V02Asm()
    program.insn(tx="PULL")
    program.label("bit")
    program.insn(tx="DIFF_PEEK", oe="DIFF_DRV")
    program.jflag("TSR_HAS","bit", tx="DIFF_SHIFT")
    program.halt(tx="IDLE_DIFF")
    await configure_wire(host, program, 0, lanes=[(0,0),(1,1)], shift=0x3ff)
    mac = bytes.fromhex("ffffffffffff02000000000188b5") + bytes(range(46))
    frame = b"\x55"*7+b"\xd5"+mac+zlib.crc32(mac).to_bytes(4,"little")
    words = [int.from_bytes(frame[i:i+2],"little") for i in range(0,len(frame),2)]
    for word in words[:4]:
        await host.write(D.thr_csr(0,D.T_TXDATA),word)
    feeder, _ = assemble(f"""
        li r1, 256
        ldi r2, {len(words)-4}
    poll: in r3, 0
        andi r3, 8
        bne poll
        ld r4, [r1]
        out r4, 7
        addi r1, r1, 1
        addi r2, r2, -1
        cmpi r2, 0
        bne poll
        halt
    """)
    await host.write(0,feeder)
    await host.write(256,words[4:])
    async def peer():
        levels = []
        for _ in range(5000):
            await FallingEdge(dut.clk)
            if int(dut.uio_oe.value) & 3 == 3:
                levels.append(int(dut.uio_out.value) & 3)
            elif levels:
                break
        assert len(levels) == 6*8*len(frame), len(levels)
        bits = []
        for i in range(0,len(levels),6):
            half, other = levels[i], levels[i+3]
            assert half in (1,2) and other == 3-half
            assert levels[i:i+6] == [half]*3+[other]*3
            bits.append(other & 1)
        rx = bytes(sum(bits[i+k]<<k for k in range(8)) for i in range(0,len(bits),8))
        assert rx[:8] == b"\x55"*7+b"\xd5" and rx[8:-4] == mac
        assert zlib.crc32(rx[8:]) == 0x2144df1c
    task = cocotb.start_soon(peer())
    await host.write(D.csr_addr(D.G_CTRL),0x101)
    await task

@cocotb.test()
async def test_paired_equal_bandwidth_different_deadlines(dut):
    """Same issue share and three-clock minimum gap, different pin deadlines."""
    host = await reset_dut(dut)
    program = V02Asm()
    for _ in range(17):
        program.insn(tx="TOG", oe="L0_DRV")
    program.halt(oe="L0_HIZ")
    await configure_wire(host, program, 0, lanes=[(0,0)])

    async def observe():
        edges, previous = [], None
        for cycle in range(1200):
            await FallingEdge(dut.clk)
            if int(dut.uio_oe.value) & 1:
                value = int(dut.uio_out.value) & 1
                if value != previous:
                    edges.append(cycle)
                previous = value
            elif edges:
                return [b-a for a,b in zip(edges,edges[1:])]
        raise AssertionError("Timed out observing pin transitions")

    for wheel, worst in [([0,1,2,3,0,1,2,3], 4), ([0,1,2,0,3,1,2,3], 5)]:
        await host.set_wheel(wheel)
        trace = cocotb.start_soon(observe())
        await host.write(D.csr_addr(D.G_CTRL), 1)
        intervals = await trace
        assert len(intervals) == 16 and sum(intervals) == 64
        assert max(intervals) == worst and min(intervals) == 8-worst, intervals
        dut._log.info(f"Pin issue gaps in clocks: {intervals}; mean=4, worst={worst}")


@cocotb.test()
async def test_paired_repeat_retirement(dut):
    """Count committed loop iterations through the host-visible receive FIFO."""
    host = await reset_dut(dut)
    for wheel in ([0], [0, 1, 2, 3]):
        await host.set_wheel(wheel)
        for count, stalls in ((1, False), (3, False), (3, True)):
            program = V02Asm()
            program.rpt(body_len=2 if stalls else 1, count=count)
            program.insn(rx="PUSH")
            if stalls:
                program.wait60(15)
            program.halt()
            await host.load_program(0, program)
            await host.write(D.csr_addr(D.G_CTRL), 1)
            await ClockCycles(dut.clk, 240)
            assert await host.read(D.csr_addr(D.G_CTRL)) & 1 == 0
            for _ in range(count):
                assert await host.read(D.thr_csr(0, D.T_CTRL)) & 0x10 == 0
                await host.read(D.thr_csr(0, D.T_RXDATA))
            assert await host.read(D.thr_csr(0, D.T_CTRL)) & 0x10


@cocotb.test()
async def test_paired_four_symbol_banks(dut):
    """Check all eight pins against independent fractional-deadline traces."""
    host = await reset_dut(dut)
    traces = []
    for bank in range(4):
        count = 17 + bank * 13
        bits = [int((k*k + bank*k + 5) % 7 < 3) for k in range(count)]
        words = [sum(bit << j for j, bit in enumerate(bits[i:i+16]))
                 for i in range(0, count, 16)]
        durations = [256 + bank * 64, 544, 400 + bank * 64, 272]
        levels = [1, 2, 3, 1]
        dual = bank % 2
        base = D.csr_addr(D.SYMBOL_BASE + 8*bank)
        await host.write(0x5000 + 512*bank, words)
        await host.write(base, [3 | (dual << 4), count-1,
                                sum(v << (2*j) for j,v in enumerate(levels))])
        await host.write(base+4, [d-256 for d in durations])
        for lane in range(2):
            await host.write(D.csr_addr(D.PINSEL_BASE + 2*bank + lane),
                             D.pinsel_val(1, bank, lane))
        trace = []
        deadline = 0
        for bit in bits:
            for phase in range(dual+1):
                entry = 2*bit + phase
                deadline += durations[entry]
                trace.extend([levels[entry]] * (deadline//256-len(trace)))
        traces.append(trace)

    async def observe():
        for _ in range(1600):
            await FallingEdge(dut.clk)
            if int(dut.uio_out.value):
                break
        else:
            raise AssertionError("No symbol-bank output after arm")
        for tick in range(max(map(len,traces))+2):
            expected = sum((tr[tick] if tick < len(tr) else 0) << (2*b)
                           for b,tr in enumerate(traces))
            assert int(dut.uio_oe.value) == 255
            assert int(dut.uio_out.value) == expected, (tick, expected)
            await FallingEdge(dut.clk)

    peer = cocotb.start_soon(observe())
    await host.write(D.csr_addr(D.SYMBOL_CMD), 15)
    await peer
    assert await host.read(D.csr_addr(D.SYMBOL_CMD)) == 0


@cocotb.test()
async def test_paired_compact_bank_full_depth(dut):
    """Play through both phases of bit 4095 and reject out-of-range writes."""
    host = await reset_dut(dut)
    assert await host.read(D.csr_addr(D.G_ID)) == 0xC413
    base = D.csr_addr(D.SYMBOL_BASE)
    words = [1] + [0] * 254 + [0x8000]
    await host.write(0x5000, words)
    await host.write(0x5100, 0)  # must not alias word 0
    await host.write(base, [3 | (1 << 4), 4095, 0xE5])
    await host.write(base + 1, 4096)  # invalid last bit must not replace 4095
    for pin in range(2):
        await host.write(D.csr_addr(D.PINSEL_BASE + pin), D.pinsel_val(1, 0, pin))

    async def observe():
        for _ in range(1600):
            await FallingEdge(dut.clk)
            if int(dut.uio_out.value) & 3:
                break
        else:
            raise AssertionError("Bank did not start")
        for bit in range(4096):
            for level in ((2, 3) if bit in (0, 4095) else (1, 1)):
                assert int(dut.uio_out.value) & 3 == level, (bit, level)
                assert int(dut.uio_oe.value) & 3 == 3
                await FallingEdge(dut.clk)
        assert int(dut.uio_out.value) & 3 == 0

    peer = cocotb.start_soon(observe())
    await host.write(D.csr_addr(D.SYMBOL_CMD), 1)
    await peer
    assert await host.read(D.csr_addr(D.SYMBOL_CMD)) == 0
