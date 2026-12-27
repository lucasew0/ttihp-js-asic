# SPDX-License-Identifier: Apache-2.0
"""CAN 2.0 on BRAAVOS: listen to a bus, send with arbitration, act as a node that acknowledges.

The chip talks to a CAN transceiver: ui[0] is RXD. uo[0] (frames) and uo[1] (acknowledge) are two
TXD signals that an AND gate joins, because one pin cannot be shared by two engines. The other
nodes are models built on protocols/can.py."""

import random

import cocotb
from cocotb.triggers import ClockCycles, First, Timer

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import can, sigrok
from wire import Net, Recorder, now, until

RX, IDLE, ACK, TX = 0, 1, 2, 3        # engines
LOG = 256

# ---------------------------------------------------------------------------------------------
# Bit-engine programs
# ---------------------------------------------------------------------------------------------

# Logs every bus bit, stuffed bits included, and knows where a frame ends: seven recessive bits.
# Both ways through the loop take four ticks. Sampled on the second.
CAN_LISTEN = """
        ld x 6
start:  wait fall l0 resync         ; SOF
.wrap_target
bit:    nop
        in l0
        jmp pin l0 one
        ld x 6                      ; dominant: start counting again
.wrap
one:    jmp x-- bit
        ld y rxcnt                  ; end of frame: how many bits are in the last word
        push block
        irq
        ld x 6
        jmp start
"""

# The same loop without the log: only reports the end of each frame.
CAN_IDLE = """
        ld x 6
start:  wait fall l0 resync
.wrap_target
bit:    nop [1]
        jmp pin l0 one
        ld x 6
.wrap
one:    jmp x-- bit
        irq
        ld x 6
        jmp start
"""

# Destuffs and feeds the CRC, one instruction per bit. The byte-engine restarts it for each frame.
CAN_RX = """
        wait fall l0 resync
.wrap_target
        in l0 dec crc [1]
.wrap
"""

# Sends stuffed bits up to the CRC delimiter, then looks for an acknowledge. Eight ticks per bit,
# bus read back on the sixth. Result: irq = sent, irq + coll = acknowledged, coll alone = lost arbitration.
CAN_TX = """
        wait txavail
bit:    out l0 tsr [4]
        in l0                       ; sets coll if we send recessive and read dominant
        jmp coll lost
        jmp txavail bit
        out l0 1 [4]                ; ACK slot
        in l0
        irq
        halt
lost:   jmp !txavail end            ; throw the rest away
        out l3 tsr
        jmp lost
end:    halt
"""


def ack_program(delay):
    """Waits delay + 1 ticks after the doorbell, then holds the bus dominant for one bit (24 ticks)."""
    return f"""
.wrap_target
        wait doorbell
        nop [{delay}]
        set l0=0 [7]
        nop [7]
        nop [7]
        set l0=1
        wait !doorbell
.wrap
"""


class Rate:
    """Divider settings for a bit rate. Listening loops tick 3 % fast and re-phase on every edge."""

    def __init__(self, bitrate):
        clocks = 60_000_000 // bitrate
        self.bitrate, self.bit_ns = bitrate, 1e9 / bitrate

        def div(ticks, scale=1.0):
            n = round(256 * clocks * scale / ticks)
            return dict(div=n >> 8, frac=n & 255)
        self.listen = div(4, 0.967)
        self.receive = div(2, 0.967)
        self.send = div(8)
        self.ack = div(24)
        # The doorbell rings about 0.6 of the way into the CRC delimiter; the rest is waited out in ticks
        self.ack_delay = {500_000: 6, 1_000_000: 3}[bitrate]


async def setup_listen(h, rate, program=CAN_LISTEN, engine=RX):
    await h.setup_engine(engine, assemble(program), **rate.listen,
                         shift=R.shift_cfg(rx_bits=16, rx_lsb=False, autopull=False),
                         code=R.code_cfg(dpll=True), lanein0=R.lane_in(R.ui(0)))


async def setup_tx(h, rate):
    await h.setup_engine(TX, assemble(CAN_TX), **rate.send,
                         shift=R.shift_cfg(tx_bits=16, tx_lsb=False, autopush=False),
                         lanecfg=R.lane_cfg({0: {"oe"}}), lanein0=R.lane_in(R.ui(0)))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(TX, 0))


# ---------------------------------------------------------------------------------------------
# The bus and the other nodes
# ---------------------------------------------------------------------------------------------

class CanBus:
    """Wired-AND bus. The chip sees it `delay_ns` late, as through a transceiver."""

    def __init__(self, dut, host, delay_ns=120):
        self.net = Net(lambda d: int(all(d.values())))
        self.host, self.delay = host, delay_ns
        host.set_input(0, 1)
        self.net.listeners.append(lambda v: cocotb.start_soon(self._late(v)))

        def chip(uo):
            level = int(all((uo >> p) & 1 for p in self.pins))
            self.net.set("chip", level)
            return level
        self.pins = ()                                        # the chip's TXD pins, once they are set up
        self.recorder = Recorder(dut.uo_out, chip)

    async def _late(self, v):
        await Timer(round(self.delay * 1000), unit="ps")
        self.host.set_input(0, v)


class CanNode:
    """Another node: receives everything, acknowledges good frames, sends what is in `queue`.

    A queued frame starts together with the next SOF on the bus if `join` is set, otherwise as
    soon as the bus has been idle for eleven bit times."""

    def __init__(self, bus, bitrate, name="node", ack=True, join=False, ppm=0, sample=0.75):
        self.net, self.name, self.ack, self.join = bus.net, name, ack, join
        self.bit = 1e9 / bitrate / (1 + ppm * 1e-6)
        self.sample = sample
        self.queue, self.received, self.sent, self.lost = [], [], [], 0
        self.net.set(name, 1)
        cocotb.start_soon(self._run())

    def _falls(self, after):
        return [t for t, v in self.net.wave if t > after and v == 0]

    async def _run(self):
        while True:
            t = now()
            while not self._falls(t):                         # bus idle
                if self.queue and not self.join and now() - t >= 11 * self.bit:
                    self.net.set(self.name, 0)
                    break
                self.net.changed.clear()
                await First(self.net.changed.wait(), Timer(round(self.bit * 250), unit="ps"))
            await self._frame(self._falls(t)[0])

    async def _frame(self, origin):
        rx = can.Receiver()
        frame = self.queue[0] if self.queue else None
        tx = None if frame is None else (frame if isinstance(frame, list) else frame.wire())
        i, seen = 0, origin
        while rx.state != "done":
            await until(origin)
            mine = 1
            if tx is not None:
                mine = tx[i] if i < len(tx) else 1
            elif rx.state == "ack" and self.ack and not rx.errors:
                mine = 0
            slot = rx.state
            self.net.set(self.name, mine)
            await until(origin + self.sample * self.bit)
            if mine:                                          # resynchronise on others' falling edges
                for t in self._falls(seen):
                    err = t - origin if t - origin < self.bit / 2 else t - origin - self.bit
                    origin += max(-0.2 * self.bit, min(0.2 * self.bit, err))
            seen = now()
            level = self.net.level
            if tx is not None and mine and not level and slot != "ack":
                tx, self.lost = None, self.lost + 1           # lost arbitration: carry on as a receiver
            rx.push(level)
            i += 1
            origin += self.bit
        self.net.set(self.name, 1)
        if tx is not None:
            if rx.acked:
                self.sent.append(self.queue.pop(0))
            else:
                self.sent.append((self.queue.pop(0), "not acknowledged"))
        self.received.append((rx.frame, rx.acked, rx.errors))
        if rx.errors:                                         # wait for the bus to be quiet again
            quiet = now()
            while now() - quiet < 8 * self.bit:
                await until(now() + self.bit / 4)
                if not self.net.level:
                    quiet = now()


def fields(received):
    """(frame, acknowledged, errors) with the errors as a plain count, for comparing."""
    return [(f, a, len(e)) for f, a, e in received]


def traffic(seed, n=5):
    rng = random.Random(seed)
    out = [can.Frame(0x7FF, b"\xff" * 8), can.Frame(0x000, b"\0" * 8), can.Frame(0x123, rtr=True, dlc=4),
           can.Frame(0x16, b"\x5a"),                       # ends in a stuffed bit after the CRC
           can.Frame(0x1ABCDE55, b"\x01\x80", ext=True)]
    for _ in range(n):
        ext = rng.random() < 0.5
        out.append(can.Frame(rng.getrandbits(29 if ext else 11), rng.randbytes(rng.randrange(9)), ext))
    return out


# ---------------------------------------------------------------------------------------------
# Listen
# ---------------------------------------------------------------------------------------------

LISTENER = """
STAT = 0x0B
FIFO = 0x0D
FLAG = 0x0E
YCNT = 0x18
        li   r4, LOG
frame:  mov  r5, r4                 ; one record per frame: bit count, then the bits
        addi r4, r4, 1
        ldi  r3, 0
word:   waitev 0x41
        in   r1, STAT
        andi r1, 0x20
        beq  end
        in   r1, FIFO
        st   r1, [r4]
        addi r4, r4, 1
        addi r3, r3, 16
        b    word
end:    in   r1, YCNT               ; the last word holds only this many
        shri r1, 8
        addi r3, r3, -16
        add  r3, r1
        st   r3, [r5]
        st   r4, [r0+30]
        ldi  r1, 8
        out  r1, FLAG
        b    frame
"""


async def listen(dut, bitrate, script):
    """Run `script(bus)` while the chip listens; returns one list of wire bits per frame."""
    h = await reset(dut)
    bus = CanBus(dut, h)
    await setup_listen(h, Rate(bitrate))
    code, _ = basm(LISTENER, consts={"LOG": 32})
    await h.write(R.SRAM_BASE, code + [0] * (31 - len(code)))
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << RX))
    await script(bus)
    await until(now() + 12e9 / bitrate)
    end = await h.read(R.SRAM_BASE + 30)
    log = await h.read(R.SRAM_BASE + 32, end - 32) if end > 32 else []
    frames, at = [], 0
    while at < len(log):
        n = log[at]
        words = log[at + 1:at + 1 + (n + 15) // 16]
        bits = []
        for i, w in enumerate(words):
            width = min(16, n - 16 * i)
            bits += can.msb_first(w, width)
        frames.append(bits)
        at += 1 + max(1, (n + 15) // 16 if n % 16 else n // 16 + 1)
    return frames


@cocotb.test()
@cocotb.parametrize((("bitrate", "ppm"), [(500_000, 0), (500_000, 4000), (500_000, -4000), (1_000_000, 1000)]))
async def test_can_listen(dut, bitrate, ppm):
    """The chip logs every bit of every frame: standard, extended, remote, stuffed, acknowledged or not."""
    sent = traffic(1)

    async def script(bus):
        a = CanNode(bus, bitrate, "a", ppm=ppm)
        CanNode(bus, bitrate, "b", ppm=-ppm)
        a.queue += sent
        while a.queue:
            await until(now() + 1e10 / bitrate)
    for f, bits in zip(sent, await listen(dut, bitrate, script), strict=True):
        rx = can.parse_bits(bits + [1] * 3)                   # the record ends at the seventh recessive bit
        assert (rx.frame, rx.acked, rx.errors) == (f, True, []), (f, rx.frame, rx.errors)


@cocotb.test()
async def test_can_listen_sees_errors(dut):
    """Debugging a sick bus: a frame nobody acknowledges, a wrong CRC, an error frame in the middle."""
    good = can.Frame(0x321, b"\x12\x34\x56")
    bad_crc = can.stuff(good.header_and_data() + can.msb_first(0x1234, 15)) + [1, 1, 1] + [1] * 7
    broken = good.wire()[:30] + [0] * 6 + [1] * 8

    async def script(bus):
        a = CanNode(bus, 500_000, "a")
        a.queue += [good, bad_crc, broken, good]
        while a.queue:
            await until(now() + 20_000)
    got = [can.parse_bits(b + [1] * 3) for b in await listen(dut, 500_000, script)]
    assert len(got) == 4
    assert (got[0].frame, got[0].acked, got[0].errors) == (good, False, [])
    assert got[1].errors == ["CRC error"]
    assert any("stuff error" in e for e in got[2].errors), got[2].errors
    assert (got[3].frame, got[3].errors) == (good, [])


# ---------------------------------------------------------------------------------------------
# Send
# ---------------------------------------------------------------------------------------------

SENT, ACKED, LOST = 0b1000, 0b1010, 0b0010                    # irq and coll flags


def tx_words(frame):
    """Stuffed bits up to the CRC delimiter as FIFO words, behind at least five recessive bits."""
    bits = can.stuff(frame.unstuffed()) + [1]
    pad = 5 + -(len(bits) + 5) % 16
    bits = [1] * pad + bits
    return [can.to_int(bits[n:n + 16]) for n in range(0, len(bits), 16)]


async def run_to_halt(h):
    t = now()
    while (await h.read(R.eng(TX, R.E_STATUS))) & 0x10:
        assert now() - t < 1e6, "the sender does not stop"


async def send(h, frame, bitrate):
    """Send one frame from the host; returns the engine's result flags."""
    words = tx_words(frame)
    await h.write(R.eng(TX, R.E_FLAGS), 0b1111)
    for w in words[:4]:
        await h.write(R.eng(TX, R.E_TXFIFO), w)
    await h.write(R.eng(TX, R.E_CTRL), 3)
    start = now()
    for i, w in enumerate(words[4:]):                         # paced: polling would be too slow at 1 Mbit/s
        await until(start + (16 * i + 1) * 1e9 / bitrate)
        await h.write(R.eng(TX, R.E_TXFIFO), w)
    await run_to_halt(h)
    flags = (await h.read(R.eng(TX, R.E_FLAGS))) & 0b1010
    if flags == LOST:                                         # words written after the loss are still queued
        prog = assemble(CAN_TX)
        await h.write(R.eng(TX, R.E_START), prog.labels["lost"])
        await h.write(R.eng(TX, R.E_CTRL), 3)
        await run_to_halt(h)
        await h.write(R.eng(TX, R.E_START), prog.start)
    await until(now() + 12e9 / bitrate)
    return flags


async def sender(dut, bitrate):
    h = await reset(dut)
    bus = CanBus(dut, h)
    await setup_tx(h, Rate(bitrate))
    bus.pins = (0,)
    return h, bus


@cocotb.test()
@cocotb.parametrize(bitrate=[500_000, 1_000_000])
async def test_can_send(dut, bitrate):
    """Frames from the chip are read by another node, by the model's timing check and by sigrok."""
    h, bus = await sender(dut, bitrate)
    node = CanNode(bus, bitrate)
    sent = traffic(2, n=2)
    for f in sent:
        t = now()
        assert await send(h, f, bitrate) == ACKED
        (r,) = can.decode(bus.net.since(t), bitrate)
        assert (r.frame, r.acked, r.errors) == (f, True, [])
        assert r.jitter_ns < 0.1e9 / bitrate
        if sigrok.available() and not f.rtr:
            text = " | ".join(sigrok.can_fields([e for e in bus.net.wave if e[0] > t], bitrate))
            assert "error" not in text.lower() and f"{f.id:#x}" in text, text
    assert fields(node.received) == [(f, True, 0) for f in sent]


@cocotb.test()
async def test_can_send_reports_a_missing_acknowledge(dut):
    h, bus = await sender(dut, 500_000)
    node = CanNode(bus, 500_000, ack=False)
    f = can.Frame(0x100, b"\x01")
    assert await send(h, f, 500_000) == SENT
    assert fields(node.received) == [(f, False, 0)]


@cocotb.test()
async def test_can_arbitration(dut):
    """Two nodes start together: the lower identifier gets through undamaged and the other backs off."""
    h, bus = await sender(dut, 500_000)
    other = CanNode(bus, 500_000, "other", join=True)
    CanNode(bus, 500_000, "third")
    mine = can.Frame(0x2A5, b"\xAA\x55")
    for theirs, result in ((can.Frame(0x2A4, b"\x77"), LOST), (can.Frame(0x2A6, b"\x77"), ACKED),
                           (can.Frame(0x2A5, rtr=True, dlc=2), ACKED), (can.Frame(0x0A5, b"\0" * 8), LOST)):
        t = now()
        other.queue = [theirs]
        assert await send(h, mine, 500_000) == result, theirs
        await until(t + 320_000)                              # the winner's frame is over
        (r,) = can.decode(bus.net.since(t), 500_000)
        winner = theirs if result == LOST else mine
        assert (r.frame, r.acked, r.errors) == (winner, True, []), (r, theirs)
        assert await send(h, mine, 500_000) == ACKED or result == ACKED, "stuck after losing"
        other.queue = []


# ---------------------------------------------------------------------------------------------
# Act as a node
# ---------------------------------------------------------------------------------------------

NODE = """
RX_CTRL  = 0x00
RX_SHIFT = 0x05
RX_STAT  = 0x0B
RX_FIFO  = 0x0D
RX_FLAG  = 0x0E
IDL_FLAG = 0x2E
ACK_FLAG = 0x4E
TX_CTRL  = 0x60
TX_STAT  = 0x6B
TX_FIFO  = 0x6C
TX_FLAG  = 0x6E
CRC      = 0x95
        li   r4, LOG
; ---- between frames: get the receiver ready
arm:    ldi  r1, 0
        out  r1, RX_CTRL
        in   r2, RX_FIFO
        in   r2, RX_FIFO
        in   r2, RX_FIFO
        in   r2, RX_FIFO
        out  r1, CRC
        ld   r1, [r0+S11]
        out  r1, RX_SHIFT
        ldi  r1, 15
        out  r1, RX_FLAG
        out  r1, IDL_FLAG
        out  r1, TX_FLAG
        ldi  r1, 3
        out  r1, RX_CTRL
        ld   r5, [r0+S1]
        ldi  r6, 0
        lui  r6, 1                  ; doorbell on
        mov  r7, r4                 ; start of this record
        ld   r1, [r0+PENDING]
        beq  hear
        li   r5, ANSWER1            ; our own frame is about to begin: three more words for it
        ldi  r3, 3
s0:     ld   r1, [r5]
        out  r1, TX_FIFO
        addi r5, r5, 1
        addi r3, r3, -1
        bne  s0
        ld   r5, [r0+S1]
; ---- header: SOF and 10 identifier bits; then the last one, RTR, IDE, r0, DLC
hear:   waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        ld   r2, [r0+S8]
        out  r2, RX_SHIFT
        waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4+1]
        addi r4, r4, 2
        mov  r2, r1
        andi r2, 0x20
        beq  std
        ld   r2, [r0+S4]            ; extended: 20 more bits, the last 7 again RTR, r1, r0, DLC
        out  r2, RX_SHIFT
        waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        ld   r2, [r0+S16]
        out  r2, RX_SHIFT
        waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4+1]
        addi r4, r4, 2
        ld   r2, [r0+S8]
        out  r2, RX_SHIFT
std:    ld   r2, [r0+PENDING]
        beq  theirs
        in   r2, TX_STAT            ; by now it is decided whose frame this is
        andi r2, 0x02
        beq  ours
theirs: mov  r3, r1                 ; also if it has beaten ours: then we are a receiver like any other
        andi r3, 15
        cmpi r3, 8
        bmi  len
        ldi  r3, 8
len:    andi r1, 0x40
        bne  crc                    ; remote frame: no data
        cmpi r3, 0
        beq  crc
data:   waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        addi r4, r4, 1
        addi r3, r3, -1
        bne  data
; ---- the CRC in one word, then the delimiter in a word of its own
crc:    ld   r2, [r0+S15]
        out  r2, RX_SHIFT
        waitev 0x01
        out  r5, RX_SHIFT
        in   r1, CRC                ; 0 if all is well
        bne  bad
        in   r1, RX_STAT
        andi r1, 0x04               ; stuff error
        bne  bad
        in   r1, RX_FIFO
        waitev 0x01
        out  r6, ACK_FLAG
        shli r6, 1                  ; doorbell off
        st   r4, [r0+LOGEND]
        out  r6, ACK_FLAG
; ---- is it the request we answer?
        li   r5, REQUEST
m1:     ld   r1, [r5]
        beq  match
        ld   r2, [r7]
        sub  r1, r2
        bne  idle
        addi r5, r5, 1
        addi r7, r7, 1
        b    m1
match:  ldi  r1, 1
        st   r1, [r0+PENDING]
        b    idle
bad:    mov  r4, r7                 ; forget it, and stay silent in the ACK slot
idle:   waitev 0x40                 ; end of frame: seven recessive bits. Ours begins with at least five more
        ldi  r1, 15
        out  r1, IDL_FLAG
        out  r1, TX_FLAG
        ld   r1, [r0+PENDING]
        beq  arm
; ---- send the answer; if it does not get through, try again after the next frame. The receiver listens to it too
        ldi  r1, 3
        out  r1, TX_CTRL
        ld   r1, [r0+FIRST]
        out  r1, TX_FIFO
        b    arm
ours:   mov  r4, r7                 ; our own frame does not go into the log
        li   r5, ANSWER4
        ldi  r3, LEFT
        cmpi r3, 0
        beq  s3
s2:     in   r1, TX_STAT
        andi r1, 0x40
        bne  s2
        ld   r1, [r5]
        out  r1, TX_FIFO
        addi r5, r5, 1
        addi r3, r3, -1
        bne  s2
s3:     in   r1, TX_STAT
        andi r1, 0x10
        bne  s3
        in   r1, TX_STAT
        ldi  r2, 15                 ; the sender's interrupt wakes us like the one at the end of the frame, for which we still have to wait
        out  r2, TX_FLAG
        andi r1, 0x0A
        cmpi r1, 0x0A               ; sent and acknowledged
        bne  idle
        st   r0, [r0+PENDING]
        b    idle
"""


def rx_shift(bits):
    return R.shift_cfg(rx_bits=bits, rx_lsb=False, autopull=False)


def node_image(request, answer):
    """SRAM image. Words 1 to 9 are constants and variables, where [r0+n] reaches them."""
    def record(f):                                            # as the receiver stores it: non-zero words
        b = f.header_and_data()
        return [can.to_int(b[:11]), can.to_int(b[11:19])] + list(f.data)
    base = 10
    names = dict(S11=1, S8=2, S4=3, S16=4, S15=5, S1=6, LOGEND=7, PENDING=8, FIRST=9, LOG=LOG)
    n = len(basm(NODE, origin=base, consts={**names, "REQUEST": 0, "ANSWER1": 0, "ANSWER4": 0, "LEFT": 0})[0])
    data = record(request)
    assert all(data), "a zero ends the list"
    names["REQUEST"] = base + n
    data += [0]
    words = tx_words(answer)
    words += [0xFFFF] * (4 - len(words))                      # the first four are sent without looking
    at = base + n + len(data)
    names.update(ANSWER1=at + 1, ANSWER4=at + 4, LEFT=len(words) - 4)
    data += words
    code, _ = basm(NODE, origin=base, consts=names)
    assert base + n + len(data) <= LOG
    return [0x8000 | (base - 1)] + [rx_shift(b) for b in (11, 8, 4, 16, 15, 1)] + [LOG, 0, words[0]] + code + data


def parse_log(log):
    """The node's log back to frames."""
    out = []
    while log:
        head = can.msb_first(log[0], 11) + can.msb_first(log[1], 8)
        log = log[2:]
        ext = head[13]
        if ext:
            head += can.msb_first(log[0], 4) + can.msb_first(log[1], 16)
            log = log[2:]
        rtr = head[32] if ext else head[12]
        dlc = can.to_int(head[-4:])
        n = 0 if rtr else min(dlc, 8)
        ident = can.to_int(head[1:12])
        if ext:
            ident = (ident << 18) | can.to_int(head[14:32])
        out.append(can.Frame(ident, bytes(log[:n]), bool(ext), bool(rtr), dlc if rtr else None))
        log = log[n:]
    return out


# A car's engine controller: asked for the engine speed (OBD-II service 1, PID 0x0C), it answers 1726 rpm
OBD_REQUEST = can.Frame(0x7DF, bytes([2, 1, 0x0C]) + b"\xAA" * 5)
OBD_ANSWER = can.Frame(0x7E8, bytes([4, 0x41, 0x0C, 0x1A, 0xF8]) + b"\xAA" * 3)


async def start_node(dut, bitrate):
    h = await reset(dut)
    bus = CanBus(dut, h)
    rate = Rate(bitrate)
    await setup_listen(h, rate, CAN_IDLE, IDLE)
    await h.setup_engine(RX, assemble(CAN_RX), **rate.receive, shift=rx_shift(11),
                         code=R.code_cfg(stuff_n=5, rx_destuff=True, dpll=True), lanein0=R.lane_in(R.ui(0)))
    await h.setup_engine(ACK, assemble(ack_program(rate.ack_delay)), **rate.ack, lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uo(1), R.pinsel(ACK, 0))
    await setup_tx(h, rate)
    bus.pins = (0, 1)
    tap = (1 << 6) | (RX << 7) | (1 << 9)
    await h.write(R.glob(R.CRC0), [14 | tap, can.CRC_POLY, 0, 0, 0])
    await h.write(R.SRAM_BASE, node_image(OBD_REQUEST, OBD_ANSWER))
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << IDLE) | (1 << ACK))
    await ClockCycles(dut.clk, 200)
    return h, bus


async def drain(node, bitrate):
    while node.queue:
        await until(now() + 1e10 / bitrate)
    await until(now() + 12e9 / bitrate)


@cocotb.test()
@cocotb.parametrize(bitrate=[500_000, 1_000_000])
async def test_can_node_acknowledges(dut, bitrate):
    """The chip is the only other node: it must acknowledge good frames in the right bit, and only those."""
    h, bus = await start_node(dut, bitrate)
    a = CanNode(bus, bitrate, "a")
    good = traffic(4, n=3)
    bad_crc = can.stuff(good[0].header_and_data() + can.msb_first(0x2BCD, 15)) + [1, 1, 1] + [1] * 7
    a.queue += good[:3] + [bad_crc] + good[3:]
    await drain(a, bitrate)
    assert fields(a.received[:3] + a.received[4:]) == [(f, True, 0) for f in good]
    assert (a.received[3][1], a.received[3][2]) == (False, ["CRC error"]), "acknowledged a bad CRC"
    end = await h.read(R.SRAM_BASE + 7)
    assert parse_log(await h.read(R.SRAM_BASE + LOG, end - LOG)) == good

    # The ACK bit's place, seen on the bus: the falling edge of each ACK slot, in whole bits from SOF
    offsets = []
    for r in can.decode(bus.net.wave[1:], bitrate):
        offsets.append(r.jitter_ns * bitrate / 1e9)
    dut._log.info(f"largest edge error {max(offsets) * 100:.0f} % of a bit")
    assert max(offsets) < 0.25


def gaps(bus, bitrate):
    """Bit times between the end of each frame and the start of the next."""
    frames = can.decode(bus.net.wave[1:], bitrate)
    return [(b.start_ns - a.start_ns) * bitrate / 1e9 - len(a.frame.wire()) for a, b in zip(frames, frames[1:])]


@cocotb.test()
@cocotb.parametrize(bitrate=[500_000, 1_000_000])
async def test_can_answer_waits_for_the_bus(dut, bitrate):
    """Three recessive bits belong between two frames. An answer that comes too soon is an overload condition to other nodes."""
    h, bus = await start_node(dut, bitrate)
    tester = CanNode(bus, bitrate, "tester")
    for _ in range(4):
        tester.queue += [OBD_REQUEST]
        await drain(tester, bitrate)
        await until(now() + 200e9 / bitrate)
    assert fields(tester.received) == [(OBD_REQUEST, True, 0), (OBD_ANSWER, True, 0)] * 4
    after = gaps(bus, bitrate)
    dut._log.info(f"bits between frames: {[round(g, 2) for g in after]}")
    assert min(after) > 2.95


@cocotb.test()
@cocotb.parametrize(bitrate=[500_000, 1_000_000])
async def test_can_node_emulates_an_ecu(dut, bitrate):
    """The chip plays a car's engine controller: request in, answer out, resent if it lost the bus."""
    h, bus = await start_node(dut, bitrate)
    tester = CanNode(bus, bitrate, "tester")
    noise = CanNode(bus, bitrate, "noise", join=True)
    tester.queue += [can.Frame(0x7DF, bytes([2, 1, 0x0D]) + b"\xAA" * 5)]     # vehicle speed: not ours
    await drain(tester, bitrate)
    await until(now() + 300_000)
    assert len(tester.received) == 1 and tester.received[0][1], "answered the wrong request"

    tester.queue += [OBD_REQUEST]
    await drain(tester, bitrate)
    await until(now() + 300_000)
    assert fields(tester.received[1:]) == [(OBD_REQUEST, True, 0), (OBD_ANSWER, True, 0)]

    tester.queue += [OBD_REQUEST]
    while tester.queue:
        await until(now() + 1000)
    tester.ack = False                                         # whoever loses has to receive: the chip's is the only acknowledge
    urgent = can.Frame(0x001, b"\x55")
    noise.queue += [urgent]                                    # starts together with the answer, and wins
    await until(now() + 700_000)
    assert fields(tester.received[3:5]) == [(OBD_REQUEST, True, 0), (urgent, True, 0)]
    assert tester.received[5][0] == OBD_ANSWER and not tester.received[5][2]
    end = await h.read(R.SRAM_BASE + 7)
    assert parse_log(await h.read(R.SRAM_BASE + LOG, end - LOG))[-1] == urgent
