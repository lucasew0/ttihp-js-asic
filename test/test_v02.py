# SPDX-License-Identifier: Apache-2.0
"""v0.2 engine and pin features, each used by a protocol that needs it.

Direction changes, traps, the interval counter, free flow, signal flags, logic cells and programs
longer than one store. The other ends of the wires are models that know nothing about the chip."""

import random

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge, ValueChange

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import eth10, swd, usb_ls as usb
from wire import Net, Recorder, now, play, until

CLK = 16.668


class Pins:
    """Outside drivers on the bidirectional pins, push-pull or open-drain, with a default level.

    The test bench has pull-ups, so a pin that should read 0 is pulled low whenever the chip does not
    drive it. If both sides drive a push-pull pin at once, the time goes into `contention`."""

    def __init__(self, dut, idle):
        self.dut, self.idle, self.level, self.contention = dut, idle, {p: None for p in idle}, []
        self._apply()
        cocotb.start_soon(self._follow())

    def _apply(self):
        oe, low = int(self.dut.uio_oe.value), 0
        for pin, idle in self.idle.items():
            level = self.level[pin]
            if (oe >> pin) & 1:
                if level is not None:
                    self.contention.append((now(), pin))
            elif (idle if level is None else level) == 0:
                low |= 1 << pin
        self.dut.uio_ext_low.value = low

    async def _follow(self):
        while True:
            await ValueChange(self.dut.uio_oe)
            self._apply()

    def drive(self, pin, level):
        self.level[pin] = level
        self._apply()

    def read(self, pin):
        return (int(self.dut.uio_in.value) >> pin) & 1


async def connect(h, pin, engine, lane):
    await h.write(R.glob(R.G_PINSEL) + pin, R.pinsel(engine, lane))


async def options(h, engine, trap=0, tlim=0, cfg2=0):
    await h.write(R.eng(engine, R.E_TRAP), [trap, tlim, cfg2])


async def set_cell(h, n, words):
    await h.write(R.glob(R.CELL) + 2 * n, words)


def edge_times(wave):
    return [round((t - wave[0][0]) / CLK) for t, _ in wave]


# ---------------------------------------------------------------------------------------------
# Free flow: loop jumps and loads take no tick
# ---------------------------------------------------------------------------------------------

UART_TX = """
.wrap_target
        pull block
        ld x 7
        out l0 0
bit:    out l0 tsr
        jmp x-- bit
        out l0 1
.wrap
"""


@cocotb.test()
@cocotb.parametrize(div=[5, 520])
async def test_uart_one_tick_per_bit(dut, div):
    """One tick per bit (v0.1 needs two): 12 Mbit/s and 115,384 bit/s, back to back, every bit even."""
    h = await reset(dut)
    await h.setup_engine(0, assemble(UART_TX), div=div, shift=R.shift_cfg(autopull=False, autopush=False),
                         lanecfg=R.lane_cfg({0: {"oe"}}))
    await options(h, 0, cfg2=R.cfg2(free=True))
    await connect(h, R.uo(0), 0, 0)
    data = [0x55, 0xA3, 0x00, 0xFF]
    await h.write(R.SRAM_BASE, basm("li r1, D\nldi r2, 4\nl: ld r3, [r1]\nout r3, 0x0C\naddi r1, r1, 1\n"
                                    "addi r2, r2, -1\nbne l\nhalt", consts={"D": 32})[0])
    await h.write(32, data)
    rec = Recorder(dut.uo_out, lambda v: v & 1)
    await h.write(R.glob(R.G_CTRL), 0x101)
    await ClockCycles(dut.clk, 60 * div + 400)
    wave = rec.wave[1:] + [(now(), 1)]
    levels = []
    for (t, v), (u, _) in zip(wave, wave[1:]):
        levels += [v] * min(12, round((u - t) / CLK / div))
        assert u == wave[-1][0] or v or round((u - t) / CLK) % div == 0
    got, i = [], 0
    while len(got) < 4:
        if levels[i]:
            i += 1
            continue
        got.append(sum(b << n for n, b in enumerate(levels[i + 1:i + 9])))
        assert levels[i + 9] == 1, "stop bit"
        i += 10
    assert got == data, got


ETH_TX = """
.wrap_target
        wait txavail
bit:    out l0 tsr
        jmp txavail bit
        set l0=1 l1=0 [5]           ; the end of a frame is 300 ns high
        set l0=0 l1=1
.wrap
"""


@cocotb.test()
async def test_ethernet_send_with_the_manchester_coder(dut):
    """10 Mbit/s with 3 clocks per half bit: the coder in a loop that can end a frame (v0.1 cannot)."""
    h = await reset(dut)
    frame = eth10.frame(b"\xff" * 6, b"\x02\0\0\0\0\1", 0x88B5, bytes(random.Random(1).randbytes(46)))
    raw = eth10.PREAMBLE + frame
    words = [raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2)]
    await h.setup_engine(0, assemble(ETH_TX), div=3,
                         shift=R.shift_cfg(tx_bits=16, autopush=False),
                         code=R.code_cfg(tx="manchester"), lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}), sscfg=4)
    await options(h, 0, cfg2=R.cfg2(free=True))
    await h.write(R.eng(0, R.E_PC), 0b0010)
    await connect(h, R.uo(0), 0, 0)
    await connect(h, R.uo(1), 0, 1)
    await h.write(R.SRAM_BASE, basm("""
        li r1, D
        ldi r2, N
l:      ld r3, [r1]
        out r3, 0x0C
        addi r1, r1, 1
w:      in r4, 0x0B
        andi r4, 0x40
        bne w
        addi r2, r2, -1
        bne l
        halt""", consts={"D": 64, "N": len(words)})[0])
    await h.write(64, words)
    p, n = Recorder(dut.uo_out, lambda v: v & 1), Recorder(dut.uo_out, lambda v: 1 - ((v >> 1) & 1))
    await h.write(R.glob(R.G_CTRL), 0x101)
    await ClockCycles(dut.clk, len(raw) * 48 + 600)
    for wave in (p.wave, n.wave):                       # both halves of the pair
        got = eth10.decode(wave)
        assert len(got) == 1 and got[0].raw == frame and not got[0].errors, got


# ---------------------------------------------------------------------------------------------
# Direction changes: push-pull lines that turn around
# ---------------------------------------------------------------------------------------------

SWD_READ = """
        set l0=0 l1=0
        drive l1
.wrap_target
        pull block
        ld x 7
req:    out l1 tsr side 0           ; request, SWDIO changes while SWCLK is low
        nop side 1
        jmp x-- req
        release l1 side 0           ; turnaround
        ld x 35
        set l1=0 side 1
data:   nop side 0
        in l1 side 1                ; ACK, data, parity
        jmp x-- data
        nop side 0                  ; turnaround
        nop side 1
        drive l1 side 0             ; one idle clock with a 0
        nop side 1
        nop side 0
.wrap
"""


@cocotb.test()
@cocotb.parametrize(half=[3, 6])
async def test_swd_probe_push_pull(dut, half):
    """SWD reads at 10 and 5 MHz on one push-pull pin; one engine, no byte-engine."""
    h = await reset(dut)
    pins = Pins(dut, {0: 1})
    target = swd.Target()
    target.locked = False
    lines = []

    async def model():
        while True:
            await ValueChange(dut.uo_out)
            clk = int(dut.uo_out.value) & 1
            if clk and not model.last:
                lines.append(pins.read(0))
                out = target.step(lines[-1])
                await until(now() + 5)
                pins.drive(0, out)
            model.last = clk
    model.last = 0
    await h.setup_engine(0, assemble(SWD_READ), div=half, shift=R.shift_cfg(tx_bits=8, rx_bits=12, autopull=False),
                         lanein0=R.lane_in(0, R.uio(0)), lanecfg=R.lane_cfg({0: {"oe"}}))
    await options(h, 0, cfg2=R.cfg2(free=True))
    await h.write(R.eng(0, R.E_PC), 0)
    await connect(h, R.uo(0), 0, 0)
    await connect(h, R.uio(0), 0, 1)
    await h.write(R.glob(R.G_CTRL), 1)
    await ClockCycles(dut.clk, 40)
    cocotb.start_soon(model())
    for want, req in ((0x2BA01477, swd.request(0, 1, swd.DP_DPIDR)), (0, swd.request(0, 1, swd.DP_CTRL))):
        await h.write(R.eng(0, R.E_TXFIFO), req)
        await ClockCycles(dut.clk, 120 * half)
        w = [await h.read(R.eng(0, R.E_RXFIFO)) for _ in range(3)]
        v = w[0] | w[1] << 12 | w[2] << 24
        assert v & 7 == swd.OK and (v >> 3) & 0xFFFFFFFF == want and v >> 35 == swd.parity(want), hex(v)
    assert not pins.contention, pins.contention[:3]


# One engine and two cells are the whole low-speed USB wire side, on the D+ and D- pins themselves.
USB_NODE = """
setup:  mode rxdestuff dpll
        clr rx
        crcinit rx
        trap on
poll:   jmp txavail reply
        jmp pin l0 poll             ; D- high: idle
        wait low l0 resync          ; first K
.wrap_target
        in l0 dec crc
.wrap
eop:    irq                         ; trap: both lines low
        wait high l0
        jmp setup
reply:  trap off
        mode txstuff nodpll
        set l0=1 l1=0
        drive l0 l1
bit:    out l0 tsr
        jmp txavail bit
        set l0=0 l1=0 [1]
        set l0=1
        release l0 l1
        jmp setup
"""
USB_FIRMWARE = """
        li   r6, 0xD280             ; SYNC and ACK
start:  ldi  r3, 0
loop:   waitev 0x41                 ; a byte, or the end of a packet
        in   r1, 0x0B
        andi r1, 0x20
        beq  end
        in   r1, 0x0D
        cmpi r3, 1
        bne  next
        mov  r5, r1                 ; PID
next:   addi r3, r3, 1
        b    loop
end:    ldi  r1, 8
        out  r1, 0x0E
        cmpi r5, 0xC3
        beq  ack
        cmpi r5, 0x4B
        beq  ack
        cmpi r5, 0x69
        bne  start
        li   r1, REPLY              ; IN: send the data packet
        ldi  r2, WORDS
put:    ld   r3, [r1]
        out  r3, 0x0C
        addi r1, r1, 1
full:   in   r3, 0x0B
        andi r3, 0x40
        bne  full
        addi r2, r2, -1
        bne  put
        b    start
ack:    out  r6, 0x0C
        b    start
"""


@cocotb.test()
@cocotb.parametrize(ppm=[0, 14000, -14000])
async def test_usb_node_in_one_engine(dut, ppm):
    """Low-speed USB on two bidirectional pins: receive, end-of-packet, turnaround, stuffed reply."""
    h = await reset(dut)
    pins = Pins(dut, {0: 1, 1: 0})                      # D- pulled up, D+ pulled down
    DM, DP, SE0A, SE0 = R.uio(0), R.uio(1), 0, 1
    await set_cell(h, SE0A, R.cell_words(lambda a, b, d, q: not a and not b, DM, DP))
    await set_cell(h, SE0, R.cell_words(lambda a, b, d, q: a and d, R.cell(SE0A), R.cell(SE0A)))
    prog = assemble(USB_NODE)
    await h.setup_engine(0, prog, div=40, shift=R.shift_cfg(tx_bits=16, rx_bits=8),
                         code=R.code_cfg(tx="nrzi", rx="nrzi", stuff_n=6, ones_only=True, dpll=True),
                         lanein0=R.lane_in(DM, DP), lanein1=R.lane_in(0, R.cell(SE0)), sscfg=4 | 8)
    await options(h, 0, trap=R.trap_cfg(prog.labels["eop"], lane=3), cfg2=R.cfg2(free=True))
    await connect(h, DM, 0, 0)
    await connect(h, DP, 0, 1)
    payload = bytes([0xFF, 0xFF, 0x3F, 0x00, 0xFE, 0x7F])
    raw = bytes([0x80]) + usb.data("DATA1", payload)
    code, _ = basm(USB_FIRMWARE, consts={"REPLY": 200, "WORDS": len(raw) // 2})
    await h.write(R.SRAM_BASE, code)
    await h.write(200, [raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2)])
    rec = Recorder(dut.uio_in, lambda v: ((v >> 1) & 1, v & 1))
    await h.write(R.glob(R.G_CTRL), 0x101)
    await ClockCycles(dut.clk, 60)

    async def send(packet):
        wave = usb.waveform(packet, start_ns=now() + 3 * usb.BIT_NS, ppm=ppm, jitter_ns=20, seed=len(packet))
        await play(wave, lambda v: (pins.drive(1, v[0]), pins.drive(0, v[1])))
        await until(now() + usb.BIT_NS)
        pins.drive(0, None), pins.drive(1, None)
        return wave[-1][0]
    for packets, answer in (([usb.token("SETUP", 5, 0), usb.data("DATA0", bytes(range(8)))], usb.handshake("ACK")),
                            ([usb.token("IN", 5, 0)], raw[1:]), ([usb.token("SOF", 1, 0)], None),
                            ([usb.token("OUT", 5, 0), usb.data("DATA1", payload)], usb.handshake("ACK"))):
        for p in packets:
            ended = await send(p)
        await until(now() + 130 * usb.BIT_NS)
        seen = usb.decode([(ended, usb.J)] + [e for e in rec.wave if e[0] > ended + 100])
        if answer is None:
            assert not seen
            continue
        assert len(seen) == 1 and seen[0].raw == answer and not seen[0].errors, (answer, seen)
        gap = (seen[0].start_ns - ended) / usb.BIT_NS
        dut._log.info(f"answered after {gap:.1f} bit times")
        assert usb.TURNAROUND_BITS[0] <= gap <= usb.TURNAROUND_BITS[1], gap
    assert not pins.contention, pins.contention[:3]


# ---------------------------------------------------------------------------------------------
# Traps, logic cells and a program longer than one store: a complete I2C target
# ---------------------------------------------------------------------------------------------

I2C_TARGET = """
event:  trap on                     ; SDA moved while SCL was high
        out l1 1
        clr rx
        jmp pin l1 stop
        clr reflex                  ; START
        in l0                       ; flag 1: an address follows (SCL is still high)
        ld x 6
addr:   wait rise l0
        in l1
        wait fall l0
        jmp x-- addr
        wait rise l0
        in l1
        jmp pin l1 read
write:  wait fall l0
        out l1 reflex
        jmp !reflex stop
wbyte:  wait rise l0
        wait fall l0
        out l1 1
        in l2                       ; flag 0: data
        ld x 7
wbit:   wait rise l0
        in l1
        wait fall l0
        jmp x-- wbit
        out l1 0
        pull                        ; drop a byte left over from an earlier read
        jmp wbyte
stop:   jmp stop
read:   wait fall l0
        out l1 reflex
        jmp !reflex stop
        wait rise l0
        wait fall l0
rbyte:  set l0=0                    ; hold the clock until there is something to send
        pull block
        out l1 tsr
        set l0=1
        ld x 6
rbit:   wait rise l0
        wait fall l0
        out l1 tsr
        jmp x-- rbit
        wait rise l0
        wait fall l0
        out l1 1
        wait rise l0
        jmp pin l1 stop             ; no ACK: the controller has all it wants
        wait fall l0
        jmp rbyte
"""
# A memory with an address pointer, like a small EEPROM
I2C_FIRMWARE = """
        ldi  r5, 0                  ; pointer
        ldi  r4, 0                  ; next byte sets the pointer
loop:   in   r1, 0x0B
        mov  r2, r1
        andi r1, 0x20
        bne  got
        cmpi r4, 2                  ; reading: keep one byte ready
        bne  loop
        shri r2, 8                  ; TX FIFO level
        andi r2, 7
        bne  loop
        b    put
got:    in   r1, 0x0D
        mov  r2, r1
        shri r2, 8
        bne  addr
        cmpi r4, 0
        bne  data
        mov  r5, r1
        ldi  r4, 1
        b    loop
data:   li   r2, MEM
        add  r2, r5
        st   r1, [r2]
        addi r5, r5, 1
        b    loop
addr:   ldi  r4, 0
        andi r1, 1
        beq  loop
        ldi  r4, 2
put:    li   r2, MEM
        add  r2, r5
        ld   r1, [r2]
        out  r1, 0x0C
        addi r5, r5, 1
        b    loop
"""


class I2CController:
    """Bit-level controller that obeys clock stretching. SDA is uio[0], SCL uio[1]."""

    def __init__(self, dut, khz):
        self.pins, self.q, self.stretched = Pins(dut, {0: 1, 1: 1}), 2.5e5 / khz, 0

    async def _w(self, n=1):
        await until(now() + n * self.q)

    async def _scl_up(self):
        self.pins.drive(1, None)
        t = now()
        await until(now() + 1)
        while not self.pins.read(1):
            assert now() - t < 1e6, "the clock is held low"
            await until(now() + 20)
        self.stretched = max(self.stretched, now() - t)

    def sda(self, v):
        self.pins.drive(0, None if v else 0)

    async def start(self):
        """START, or a repeated START when the clock is low."""
        self.sda(1); await self._w()
        await self._scl_up(); await self._w(2)
        self.sda(0); await self._w(2)
        self.pins.drive(1, 0); await self._w()

    async def bit(self, v):
        await self._w(); self.sda(v); await self._w()
        await self._scl_up(); await self._w()
        got = self.pins.read(0)
        await self._w()
        self.pins.drive(1, 0)
        return got

    async def write(self, byte):
        for i in range(7, -1, -1):
            await self.bit((byte >> i) & 1)
        return await self.bit(1) == 0

    async def read(self, ack):
        v = 0
        for _ in range(8):
            v = v << 1 | await self.bit(1)
        await self.bit(0 if ack else 1)
        return v

    async def stop(self):
        await self._w(); self.sda(0); await self._w()
        await self._scl_up(); await self._w(2)
        self.sda(1); await self._w(2)


@cocotb.test()
@cocotb.parametrize(khz=[400, 1000])
async def test_i2c_memory(dut, khz):
    """Random accesses to an emulated I2C memory: repeated STARTs, clock stretching, aborted bytes."""
    h = await reset(dut)
    prog = assemble(I2C_TARGET, limit=64)
    assert len(prog.words) > R.STORE_WORDS, "this test is about a program that needs two stores"
    E, SDA, SCL = 0, R.uio(0), R.uio(1)
    # SDA changed while SCL was high: START or STOP
    await set_cell(h, 0, R.cell_words(lambda a, b, before, q: a and b != before, SCL, SDA, delay="b"))
    await h.setup_engine(E, prog, div=1, shift=R.shift_cfg(rx_bits=9, tx_lsb=False, rx_lsb=False, autopull=False),
                         lanein0=R.lane_in(SCL, SDA), lanein1=R.lane_in(31, R.cell(0)),
                         lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}))
    await options(h, E, trap=R.trap_cfg(0, lane=3), cfg2=R.cfg2(long=True))
    await h.write(R.eng(E, R.E_START), prog.labels["stop"])
    await h.write(R.eng(E, R.E_REFLEX), R.reflex(count=9, mask=0xFE, match=0x50 << 1, value=0))
    await connect(h, SDA, E, 1)
    await connect(h, SCL, E, 0)
    code, _ = basm(I2C_FIRMWARE, consts={"MEM": 128})
    memory = [(37 * i + 11) & 0xFF for i in range(256)]
    await h.write(R.SRAM_BASE, code)
    await h.write(128, memory)
    bus = I2CController(dut, khz)
    await h.write(R.glob(R.G_CTRL), 0x101)
    await ClockCycles(dut.clk, 200)
    rng = random.Random(khz)
    for step in range(14):
        kind = ("write", "read", "abort", "other")[step % 4] if step < 4 else rng.choice(("write", "read", "abort", "other"))
        at = rng.randrange(200)
        await bus.start()
        if kind == "other":
            assert not await bus.write(0x51 << 1)
        elif kind == "abort":                           # STOP or a new START in the middle of a byte
            assert await bus.write(0x50 << 1)
            for _ in range(rng.randrange(1, 8)):
                await bus.bit(rng.getrandbits(1))
            if rng.random() < 0.5:
                await bus.start()
                assert await bus.write(0x50 << 1)
        else:
            assert await bus.write(0x50 << 1), f"step {step}: no ACK"
            assert await bus.write(at)
            if kind == "write":
                for i in range(rng.randrange(1, 5)):
                    memory[at + i] = rng.getrandbits(8)
                    assert await bus.write(memory[at + i])
            else:
                await bus.start()
                assert await bus.write(0x50 << 1 | 1)
                n = rng.randrange(1, 6)
                got = [await bus.read(ack=i < n - 1) for i in range(n)]
                assert got == memory[at:at + n], (step, at, got, memory[at:at + n])
        await bus.stop()
    await ClockCycles(dut.clk, 400)
    assert await h.read(128, 210) == memory[:210]
    dut._log.info(f"longest clock stretch {bus.stretched:.0f} ns")


UART_RX_IDLE = """
.wrap_target
start:  wait fall l0 resync         ; restarts the interval
        jmp pin l0 start
        ld x 7
bit:    in l0
        jmp x-- bit
.wrap
gap:    irq                         ; trap: line quiet for too long
        trap on
        jmp start
"""


@cocotb.test()
async def test_uart_end_of_message(dut):
    """Modbus RTU framing: a silence of 3.5 characters ends a message; found by the timeout trap."""
    h = await reset(dut)
    h.set_inputs(1)
    bit = 32
    prog = assemble(UART_RX_IDLE)
    await h.setup_engine(1, prog, div=bit // 2, shift=R.shift_cfg(rx_bits=8, autopull=False),
                         lanein0=R.lane_in(R.ui(0)))
    await options(h, 1, trap=R.trap_cfg(prog.labels["gap"], timeout=True), tlim=(10 + 35) * bit,
                  cfg2=R.cfg2(mark_on_wait=True))
    await h.write(R.SRAM_BASE, basm("""
        li r4, LOG
loop:   waitev 0x42
        in r1, 0x2B
        andi r1, 0x20
        beq gap
        in r1, 0x2D
        st r1, [r4]
        addi r4, r4, 1
        b loop
gap:    ldi r1, 8
        out r1, 0x2E
        li r1, 0x100
        st r1, [r4]
        addi r4, r4, 1
        b loop""", consts={"LOG": 64})[0])
    await h.write(R.glob(R.G_CTRL), 0x102)
    log = []
    for message in ([1, 3, 0, 0xFF], [2], [0x80, 0x55]):
        for i, byte in enumerate(message):
            for v in [0] + [(byte >> n) & 1 for n in range(8)] + [1] * (1 if i % 2 else 12):
                h.set_inputs(v)
                await ClockCycles(dut.clk, bit)
        await ClockCycles(dut.clk, 60 * bit)
        log += message + [0x100]
    assert await h.read(64, len(log)) == log


# ---------------------------------------------------------------------------------------------
# The interval counter
# ---------------------------------------------------------------------------------------------

CAPTURE = """
        wait rise l0
        mark
.wrap_target
        wait fall l0
        stamp
        wait rise l0
        stamp
.wrap
"""
PLAY = """
.wrap_target
        wait time side ~
.wrap
"""


@cocotb.test()
async def test_play_and_capture_intervals(dut):
    """One instruction plays any pulse train, exact to the clock; four instructions measure it."""
    h = await reset(dut)
    await h.setup_engine(0, assemble(PLAY), div=1, shift=R.shift_cfg(), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.setup_engine(1, assemble(CAPTURE), div=1, shift=R.shift_cfg(), lanein0=R.lane_in(R.LOOP_UO(0)))
    await h.write(R.eng(0, R.E_PC), 0)
    await connect(h, R.uo(0), 0, 0)
    rng = random.Random(3)
    pulses = [500] + [rng.choice([rng.randrange(60, 200), rng.randrange(200, 3000)]) for _ in range(40)]
    await h.write(R.SRAM_BASE, basm("""
        li r1, D
        ldi r2, N
        li r5, OUT
l:      in r3, 0x0B
        andi r3, 0x40
        bne rx
        cmpi r2, 0
        beq rx
        ld r3, [r1]
        out r3, 0x0C
        addi r1, r1, 1
        addi r2, r2, -1
rx:     in r3, 0x2B
        andi r3, 0x20
        beq l
        in r3, 0x2D
        st r3, [r5]
        addi r5, r5, 1
        b l""", consts={"D": 64, "N": len(pulses), "OUT": 128})[0])
    await h.write(64, pulses)
    rec = Recorder(dut.uo_out, lambda v: v & 1)
    await h.write(R.glob(R.G_CTRL), 0x103)
    await ClockCycles(dut.clk, sum(pulses) + 500)
    t = edge_times(rec.wave[1:])
    assert [b - a for a, b in zip(t, t[1:])] == pulses[1:]
    assert await h.read(128, len(pulses) - 1) == pulses[1:]


ONE_WIRE = """
.wrap_target
idle:   wait fall l0
        mark
        wait high l0
        jmp !late idle              ; low for less than a reset
reset:  clr reflex rx
        mark
        wait after 11               ; 34 us
        set l0=0                    ; presence
        mark
        wait after 13               ; 137 us
        set l0=1
        ld x 7
cmd:    wait fall l0
        mark
        wait after 11               ; read the bit 34 us into the slot
        in l0
        wait high l0
        jmp late reset
        jmp x-- cmd
        jmp !reflex idle
        ld x 63
bit:    wait fall l0
        out l0 tsr                  ; a 0 holds the line
        mark
        wait after 11
        out l0 1
        wait high l0
        jmp late reset
        jmp x-- bit
.wrap
"""


@cocotb.test()
async def test_one_wire_device(dut):
    """Reset, presence, READ ROM; a reset in the middle of the answer starts again."""
    h = await reset(dut)
    prog = assemble(ONE_WIRE)
    rom = 0x5A00000123456728
    await h.setup_engine(0, prog, div=30, shift=R.shift_cfg(tx_bits=16, rx_bits=8),
                         lanein0=R.lane_in(R.uio(0)), lanecfg=R.lane_cfg({0: {"od"}}))
    await options(h, 0, tlim=14400, cfg2=R.cfg2(free=True))          # 240 us
    await h.write(R.eng(0, R.E_REFLEX), R.reflex(count=8, mask=0xFF, match=0x33, value=0))
    await connect(h, R.uio(0), 0, 0)
    pins = Pins(dut, {0: 1})

    def drive(v):
        pins.level[0] = v
        dut.uio_ext_low.value = int(v == 0)

    async def low(us, then):
        drive(0)
        await until(now() + us * 1000)
        drive(None)
        await until(now() + then * 1000)

    async def restart():
        await low(500, 70)
        assert pins.read(0) == 0, "no presence pulse"
        await until(now() + 410e3)
        assert pins.read(0) == 1

    async def send(byte):
        for i in range(8):
            await (low(5, 65) if (byte >> i) & 1 else low(60, 10))

    async def read_bit():
        await low(3, 9)
        v = pins.read(0)
        await until(now() + 55e3)
        return v
    await h.write(R.glob(R.G_CTRL), 1)
    await ClockCycles(dut.clk, 20)
    await restart()
    await send(0xCC)                                    # another command: silence
    assert [await read_bit() for _ in range(4)] == [1] * 4
    for i in range(4):
        await h.write(R.eng(0, R.E_TXFIFO), (rom >> (16 * i)) & 0xFFFF)
    await restart()
    await send(0x33)
    got = [await read_bit() for _ in range(64)]
    assert got == [(rom >> i) & 1 for i in range(64)], got
    for i in range(2):
        await h.write(R.eng(0, R.E_TXFIFO), 0x00FF)
    await restart()
    await send(0x33)
    assert [await read_bit() for _ in range(10)] == [1] * 8 + [0] * 2
    await restart()                                     # in the middle of the answer
    await send(0xCC)
    assert [await read_bit() for _ in range(4)] == [1] * 4
    dut._log.info(f"{len(prog.words)} instructions")


# ---------------------------------------------------------------------------------------------
# Signal flags and logic cells on their own
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_signals_between_engines(dut):
    """Engine 1 sees an edge and signals; engine 0 answers. 1 us worth of firmware becomes 2 clocks."""
    h = await reset(dut)
    await h.setup_engine(1, assemble(".wrap_target\nwait rise l0 side 1\nsignal 2 side 0\n.wrap"), div=1,
                         lanein0=R.lane_in(R.ui(0)), lanecfg=R.lane_cfg({1: {"oe"}}), sscfg=1)
    await h.setup_engine(0, assemble(".wrap_target\nwait sig 2 side ~\n.wrap"), div=1, lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.eng(0, R.E_PC), 0)
    await h.write(R.eng(1, R.E_PC), 0)
    await connect(h, R.uo(0), 0, 0)
    await connect(h, R.uo(1), 1, 1)
    await h.write(R.glob(R.G_CTRL), 3)
    direct, passed = Recorder(dut.uo_out, lambda v: (v >> 1) & 1), Recorder(dut.uo_out, lambda v: v & 1)
    for _ in range(5):
        h.set_inputs(1)
        await ClockCycles(dut.clk, 20)
        h.set_inputs(0)
        await ClockCycles(dut.clk, 20)
    seen = [t for t, v in direct.wave if v]
    answered = [t for t, _ in passed.wave[1:]]
    delays = [round((b - a) / CLK) for a, b in zip(seen, answered)]
    assert len(answered) == 5 and set(delays) == {2}, delays
    await h.write(R.glob(R.SIGNALS), 0x3)               # the CSR bus sets and clears them too
    assert await h.read(R.glob(R.SIGNALS)) & 15 == 3
    await h.write(R.glob(R.SIGNALS), 0x10)
    assert await h.read(R.glob(R.SIGNALS)) & 15 == 2


@cocotb.test()
async def test_cells_are_any_function(dut):
    """Random tables against a one-line model; one cell drives a pin with no engine running."""
    h = await reset(dut)
    rng = random.Random(9)
    for trial in range(4):
        table, late = rng.getrandbits(16), rng.choice("ab")
        words = [table, R.cell_words(lambda *a: 0, R.ui(1), R.ui(3), late)[1]]
        n = trial
        await set_cell(h, n, words)
        assert await h.read(R.glob(R.CELL) + 2 * n, 2) == words
        await h.write(R.glob(R.G_PINSEL) + R.uo(4), R.pin_cell(n))
        a = b = 0
        h.set_inputs(0)
        await ClockCycles(dut.clk, 8)
        out = (int(dut.uo_out.value) >> 4) & 1
        hist = []
        for _ in range(60):
            na, nb = rng.getrandbits(1), rng.getrandbits(1)
            h.set_inputs(na << 1 | nb << 3)
            hist.append((na, nb))
            await ClockCycles(dut.clk, 1)
            await cocotb.triggers.ReadOnly()
            hist[-1] += ((int(dut.uo_out.value) >> 4) & 1,)
            await cocotb.triggers.NextTimeStep()
        # out[t+1] = f(in[t-L], in[t-L-1], out[t]) for one fixed pin latency L
        fits = [L for L in range(1, 5) if all(
            hist[t + 1][2] == (table >> (hist[t + 1 - L][0] | hist[t + 1 - L][1] << 1 |
                                         hist[t - L][late == "b"] << 2 | hist[t][2] << 3)) & 1
            for t in range(6, 58))]
        assert 2 in fits or 3 in fits, (trial, fits)


# ---------------------------------------------------------------------------------------------
# Off by default
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_reset_state_is_version_1(dut):
    """After reset nothing new is on, so programs for v0.1 run unchanged (test.py runs them)."""
    h = await reset(dut)
    for e in range(4):
        assert await h.read(R.eng(e, R.E_TRAP), 3) == [0, 0, 0]
    assert await h.read(R.glob(R.SIGNALS)) == 0
    assert await h.read(R.glob(R.CELL), 8) == [0] * 8


@cocotb.test()
async def test_registers_read_back(dut):
    """The new registers are read by a path of their own: each one alone, and in bursts across its ends."""
    h = await reset(dut)
    rng, want = random.Random(5), {}
    for e in range(4):
        for off, mask in ((R.E_TRAP, 0x1FFF), (R.E_TLIM, 0xFFFF), (R.E_CFG2, 0x1F)):
            want[R.eng(e, off)] = rng.getrandbits(16) & mask
    for n in range(8):
        want[R.glob(R.CELL) + n] = rng.getrandbits(16) & (0x7FF if n & 1 else 0xFFFF)
    for a, v in want.items():
        await h.write(a, v)
    for a, v in want.items():
        got = await h.read(a)
        assert got == v, (hex(a), hex(got), hex(v))
    for e in range(4):
        a = R.eng(e, R.E_LANES)
        assert (await h.read(a, 4)) == [0xF] + [want[a + i] for i in range(1, 4)]
    a = R.glob(R.CELL)
    assert await h.read(a - 1, 10) == [0] + [want[a + i] for i in range(8)] + [0]


TRAPPED = """
.wrap_target
        nop [7]
.wrap
hit:    signal 0                    ; seen on a pin through a logic cell
        push
        trap on
        jmp 0
"""


@cocotb.test()
@cocotb.parametrize(by=["lane", "signal", "timeout"])
async def test_trap_rules(dut, by):
    """A trap cuts a delay short, comes once per event even if the level stays, and can be armed again."""
    h = await reset(dut)
    prog = assemble(TRAPPED)
    await h.setup_engine(3, prog, div=200, shift=R.shift_cfg(autopush=False), lanein1=R.lane_in(0, R.ui(0)))
    await options(h, 3, trap=R.trap_cfg(prog.labels["hit"], **{"lane": dict(lane=3), "signal": dict(signal=2),
                                                               "timeout": dict(timeout=True)}[by]),
                  tlim=100, cfg2=R.cfg2(unit=16, free=True))
    await set_cell(h, 0, R.cell_words(lambda a, b, d, q: a, R.sig(0), R.sig(0)))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pin_cell(0))
    rec = Recorder(dut.uo_out, lambda v: v & 1)

    async def event():
        if by == "lane":
            h.set_inputs(0)
            await ClockCycles(dut.clk, 5)
            t = now()
            h.set_inputs(1)                             # and stays high
        elif by == "signal":
            await h.write(R.glob(R.SIGNALS), 1 << 2)
            t = now() - 12 * CLK                        # the write lands before the transaction ends
        return t
    if by == "timeout":
        t = now()
        await h.write(R.glob(R.G_CTRL), 8)
        await ClockCycles(dut.clk, 2500)
        took = (rec.wave[1][0] - t) / CLK
        assert 1600 - 16 <= took <= 1600 + 16 + 500, took    # the start command itself takes some 400 clocks
        assert (await h.read(R.eng(3, R.E_STATUS)) >> 11) & 7 == 1     # once: the interval was not restarted
        return
    await h.write(R.glob(R.G_CTRL), 8)
    await ClockCycles(dut.clk, 300)
    for n in (1, 2):
        await h.write(R.glob(R.SIGNALS), 1 << 4)        # clear flag 0
        await ClockCycles(dut.clk, 10)
        t = await event()
        await ClockCycles(dut.clk, 60)
        assert rec.wave[-1][1] == 1 and 0 < rec.wave[-1][0] - t < 20 * CLK, (t, rec.wave[-1])
        await ClockCycles(dut.clk, 3000)
        assert (await h.read(R.eng(3, R.E_STATUS)) >> 11) & 7 == n
    assert await h.read(R.glob(R.SIGNALS)) & 4 == 0     # the trap took the flag


@cocotb.test()
async def test_trap_disarms_itself(dut):
    """Without `trap on` in the handler the second event does nothing; a restart arms the trap again."""
    h = await reset(dut)
    prog = assemble(TRAPPED.replace("        trap on\n", ""))
    await h.setup_engine(3, prog, div=1, shift=R.shift_cfg(autopush=False), lanein1=R.lane_in(0, R.ui(0)))
    await options(h, 3, trap=R.trap_cfg(prog.labels["hit"], lane=3))
    for events in (1, 2):
        await h.write(R.glob(R.G_CTRL), 8)
        for _ in range(3):
            h.set_inputs(1)
            await ClockCycles(dut.clk, 30)
            h.set_inputs(0)
            await ClockCycles(dut.clk, 30)
        assert (await h.read(R.eng(3, R.E_STATUS)) >> 11) & 7 == events
