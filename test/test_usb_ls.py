# SPDX-License-Identifier: Apache-2.0
"""Low-speed USB on BRAAVOS: listen to a bus, send packets, act as a device.

The chip talks to a USB transceiver: ui[0] / ui[1] are the received D- / D+, uo[0] / uo[1] the
transmitted D- / D+ and uo[2] turns the transmitter on. The other side of the bus is the line
model in protocols/usb_ls.py."""

import random

import cocotb
from cocotb.triggers import ClockCycles

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import usb_ls as usb
from protocols import sigrok
from wire import Net, Recorder, now, play, until

BIT = usb.BIT_NS
RX, EOP, TX = 0, 1, 2                 # engines

# ---------------------------------------------------------------------------------------------
# Bit-engine programs
# ---------------------------------------------------------------------------------------------

# One instruction per bit, for ever, so that the stuff bit's replay lasts exactly one bit time.
# The byte-engine restarts it after each packet.
USB_RX = """
        wait fall l0 resync         ; D- falls: first K of SYNC
.wrap_target
        in l0 dec crc               ; NRZI, destuff
.wrap
"""
# One tick per bit. Clock recovery in half mode puts the sample half a bit after every edge.
BIT_CLOCKS = RX_DIV = 40

# The same with a jump in the loop, four ticks per bit and no clock recovery
USB_RX_JUMP = """
        wait fall l0 resync
        nop
bit:    in l0 dec crc [2]
        jmp bit
"""

# Reports SE0 as a word in this engine's RX FIFO.
USB_EOP = """
.wrap_target
low:    wait low l0
        jmp pin l1 low              ; D+ high: K
        jmp pin l0 low              ; D- high again: J
        nop [3]                     ; between J and K both may be low for 210 ns, at the end of a packet it is 670 ns or more:
        jmp pin l1 low              ; look again after 250 ns or more
        jmp pin l0 low
        push
        wait high l0
.wrap
"""
EOP_DIV = 3

# Sends FIFO bits (already stuffed) as NRZI, then EOP. Four ticks of 10 clocks per bit.
USB_TX = """
.wrap_target
        wait txavail
        wait high l3                ; bus back in J
        set l0=1 l1=0 l2=1 [1]      ; transmitter on, drive J
bit:    out l0 tsr [2]
        jmp txavail bit
        set l0=0 l1=0 [7]           ; SE0 for two bit times
        set l0=1 l1=0 [3]           ; J for one
        set l2=0
.wrap
"""
TX_DIV = 10


class UsbBus:
    """D+ / D- between the chip's transceiver and the model. Idle is J (device pull-up on D-)."""

    def __init__(self, dut, host):
        self.net = Net(self._resolve)
        self.net.listeners.append(lambda v: (host.set_input(1, v[0]), host.set_input(0, v[1])))
        host.set_input(0, 1)
        host.set_input(1, 0)
        self.contention = []

        def chip(uo):
            level = ((uo >> 1) & 1, uo & 1) if (uo >> 2) & 1 else None
            self.net.set("chip", level)
            return level
        self.recorder = Recorder(dut.uo_out, chip)

    def _resolve(self, drivers):
        on = [v for v in drivers.values() if v is not None]
        if len(on) > 1:
            self.contention.append(now())
        return on[0] if on else usb.J

    async def send(self, packet, gap_bits=3, **kw):
        """Send one packet from the model; returns the time of SE0 to J."""
        wave = usb.waveform(packet, start_ns=now() + gap_bits * BIT, **kw)
        await play(wave, lambda v: self.net.set("model", v))
        await until(now() + BIT)
        self.net.set("model", None)
        return wave[-1][0]

    async def reply(self, since, timeout_bits=20):
        """The packet that starts within timeout_bits of `since`, or None."""
        limit = since + timeout_bits * BIT
        while now() < limit:
            await until(now() + BIT)
            wave = [e for e in self.net.wave if e[0] > since]
            if any(v == usb.K for _, v in wave):
                break
        else:
            return None
        while not (wave[-1][1] == usb.J and len(wave) > 1 and wave[-2][1] == usb.SE0):
            assert now() < limit + 200 * BIT, "endless reply"
            await until(now() + BIT)
            wave = [e for e in self.net.wave if e[0] > since]
        await until(now() + BIT)
        return usb.decode([(since, usb.J)] + wave)[0]


async def setup_rx(h):
    await h.setup_engine(RX, assemble(USB_RX), div=RX_DIV,
                         shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False),
                         code=R.code_cfg(rx="nrzi", stuff_n=6, ones_only=True, rx_destuff=True, dpll=True),
                         lanein0=R.lane_in(R.ui(0), R.ui(1)), sscfg=R.SS_DPLL_HALF)
    await h.setup_engine(EOP, assemble(USB_EOP), div=EOP_DIV,
                         shift=R.shift_cfg(autopush=False, autopull=False),
                         lanein0=R.lane_in(R.ui(0), R.ui(1)))


async def setup_tx(h):
    await h.setup_engine(TX, assemble(USB_TX), div=TX_DIV,
                         shift=R.shift_cfg(tx_bits=16, autopull=True, autopush=False),
                         code=R.code_cfg(tx="nrzi"),
                         lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 2: {"oe"}}),
                         lanein1=R.lane_in(0, R.ui(0)), sscfg=R.SS_DIFF)
    await h.write(R.eng(TX, R.E_PC), 0b0001)                              # lanes: J, transmitter off
    for pin in range(3):
        await h.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(TX, pin))


# ---------------------------------------------------------------------------------------------
# Listen
# ---------------------------------------------------------------------------------------------

SNIFFER = """
RX_FIFO = 0x0D
RX_CTRL = 0x00
RX_STAT = 0x0B
EOP_FIFO = 0x2D
        li   r1, LOG
        ldi  r6, 3
        li   r5, 0x8000             ; end-of-packet mark
loop:   waitev 0x03
        in   r2, RX_STAT
        andi r2, 0x20
        beq  eop
        in   r3, RX_FIFO
        st   r3, [r1]
        addi r1, r1, 1
        b    loop
eop:    in   r3, EOP_FIFO
        out  r6, RX_CTRL            ; restart the receiver for the next packet
        st   r5, [r1]
        addi r1, r1, 1
        b    loop
"""
LOG = 64


async def sniff(dut, packets, jump=False, **kw):
    """Play packets on the bus and return what the sniffer wrote to its SRAM."""
    h = await reset(dut)
    bus = UsbBus(dut, h)
    await setup_rx(h)
    if jump:
        await h.setup_engine(RX, assemble(USB_RX_JUMP), div=BIT_CLOCKS // 4,
                             shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False),
                             code=R.code_cfg(rx="nrzi", stuff_n=6, ones_only=True, rx_destuff=True),
                             lanein0=R.lane_in(R.ui(0), R.ui(1)))
    words, _ = basm(SNIFFER, consts={"LOG": LOG})
    size = sum(len(p) + 2 for p in packets)               # SYNC, packet, mark
    await h.write(R.SRAM_BASE + LOG, [0xDEAD] * size)
    await h.write(R.SRAM_BASE, words)
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << RX) | (1 << EOP))
    for i, p in enumerate(packets):
        await bus.send(p, seed=i, **kw)
    await ClockCycles(dut.clk, 400)
    log = await h.read(R.SRAM_BASE + LOG, size)
    got, cur = [], []
    for w in log:
        if w == 0x8000:
            got.append(bytes(cur))
            cur = []
        else:
            cur.append(w & 0xFF)
    return got


def traffic(seed, n=6):
    rng = random.Random(seed)
    out = [usb.token("SETUP", 0, 0), usb.data("DATA0", bytes.fromhex("8006000100004000")), usb.handshake("ACK"),
           usb.token("IN", 0x55, 0xA), usb.data("DATA1", b"\xff" * 8), usb.data("DATA1", b"")]
    return out + [usb.data("DATA0", rng.randbytes(rng.randrange(1, 9))) for _ in range(n)]


def check_sniffed(got, sent):
    # The first SYNC bit has no edge before it for the decoder, so SYNC reads 0x81 instead of 0x80
    assert [g[:1] for g in got] == [b"\x81"] * len(sent), [g.hex() for g in got]
    assert [g[1:] for g in got] == sent, [g.hex() for g in got]
    assert all(usb.check_bytes(g[1:]) == [] for g in got)


@cocotb.test()
async def test_usb_listen(dut):
    """The chip logs every packet on the bus: NRZI and bit stuffing removed, one mark per EOP."""
    sent = traffic(1)
    check_sniffed(await sniff(dut, sent), sent)


@cocotb.test()
@cocotb.parametrize(ppm=[3000, -3000])
async def test_usb_listen_off_frequency(dut, ppm):
    """A crystal-grade sender: 0.3 % fast or slow with 10 ns of edge jitter."""
    sent = traffic(2)
    check_sniffed(await sniff(dut, sent, ppm=ppm, jitter_ns=10), sent)


@cocotb.test()
@cocotb.parametrize(ppm=[15000, -15000])
async def test_usb_listen_at_the_limits(dut, ppm):
    """1.5 % off frequency (the most low speed allows) with 50 ns of edge jitter."""
    sent = traffic(2)
    check_sniffed(await sniff(dut, sent, ppm=ppm, jitter_ns=50), sent)


@cocotb.test()
@cocotb.parametrize((("skew_ns", "eop_ns"), [(210, None), (100, None), (0, 670)]))
async def test_usb_listen_to_slow_edges(dut, skew_ns, eop_ns):
    """Both wires low for a moment in every change is no end of a packet, the shortest end is one."""
    sent = traffic(5)
    check_sniffed(await sniff(dut, sent, skew_ns=skew_ns, eop_ns=eop_ns), sent)


@cocotb.test()
async def test_usb_listen_with_a_jump(dut):
    """Destuffing in a loop with a jump: a stuffed bit lasts as long as the whole loop."""
    sent = traffic(4)
    check_sniffed(await sniff(dut, sent, jump=True), sent)


# ---------------------------------------------------------------------------------------------
# Send
# ---------------------------------------------------------------------------------------------

def nrzi_words(packet):
    """Stuffed bits as 16-bit FIFO words. 1s in front keep the line in J: extra idle time."""
    bits = usb.stuffed_bits(packet)
    bits = [1] * (-len(bits) % 16) + bits
    return [sum(b << i for i, b in enumerate(bits[n:n + 16])) for n in range(0, len(bits), 16)]


@cocotb.test()
async def test_usb_send(dut):
    """Packets leave with correct bits, EOP length and edge timing; sigrok reads them too."""
    h = await reset(dut)
    bus = UsbBus(dut, h)
    await setup_tx(h)
    await h.write(R.glob(R.G_CTRL), 1 << TX)
    sent = traffic(3, n=3)
    for p in sent:
        t = now()
        for w in nrzi_words(p):
            await h.write(R.eng(TX, R.E_TXFIFO), w)
        r = await bus.reply(t, timeout_bits=200)
        assert r is not None and (r.raw, r.errors) == (p, []), r
        assert r.jitter_ns < 25, r
        if sigrok.available():
            wave = [e for e in bus.net.wave if t < e[0] <= r.end_ns]
            text = " ".join(sigrok.usb_packets(wave))
            assert r.name in text and "ERR" not in text.upper(), text


# ---------------------------------------------------------------------------------------------
# The stuffer itself
# ---------------------------------------------------------------------------------------------

STUFF_CODE = dict(tx="nrzi", stuff_n=6, ones_only=True, tx_stuff=True)
STUFF_STREAM = """
        wait txavail
.wrap_target
        out l0 tsr [3]
.wrap
"""
STUFF_LOOP = """
        wait txavail
bit:    out l0 tsr [2]
        jmp txavail bit
        halt
"""


async def stuffed_line(dut, program, packet, **code):
    """Send a packet with the hardware stuffer; returns (wanted bits, seen bits, widths error in ns)."""
    h = await reset(dut)
    await h.setup_engine(TX, assemble(program), div=TX_DIV, shift=R.shift_cfg(tx_bits=16),
                         code=R.code_cfg(**STUFF_CODE, **code), lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(TX, 0))
    rec = Recorder(dut.uo_out, lambda v: v & 1)
    raw = b"\x80" + packet
    words = [raw[i] | (raw[i + 1] << 8) for i in range(0, len(raw), 2)]
    await h.write(R.eng(TX, R.E_TXFIFO), words[0])
    for w in words[1:4]:
        await h.write(R.eng(TX, R.E_TXFIFO), w)
    await h.write(R.glob(R.G_CTRL), 1 << TX)
    for w in words[4:]:                                    # one write is quicker than 16 bits on the wire
        await until(now() + 5 * BIT)
        await h.write(R.eng(TX, R.E_TXFIFO), w)
    await until(now() + 90 * BIT)
    wave = rec.wave[1:]                                    # from the first K on
    want = usb.stuffed_bits(packet)
    bits, worst = [], 0.0
    for (t0, _), (t1, _) in zip(wave, wave[1:]):
        n = round((t1 - t0) / BIT)
        worst = max(worst, abs(t1 - t0 - n * BIT))
        bits += [0] + [1] * (n - 1)
    return want[:len(bits)], bits, worst


STUFF_HEAVY = usb.data("DATA0", b"\xff\xff\xfe\x7f\xff\x3f\x00\x00")


@cocotb.test()
async def test_usb_hardware_stuffing(dut):
    """A one-instruction loop: the stuffer inserts whole bits in the right places."""
    want, bits, worst = await stuffed_line(dut, STUFF_STREAM, STUFF_HEAVY)
    assert len(bits) > 80 and bits == want
    assert worst < 5, worst


@cocotb.test()
async def test_usb_hardware_stuffing_with_a_jump(dut):
    """The replay repeats the OUT but not the JMP, yet the stuffed bit lasts as long as the others."""
    want, bits, worst = await stuffed_line(dut, STUFF_LOOP, STUFF_HEAVY)
    assert len(bits) > 80 and bits == want and worst < 5, f"an interval is {worst:.0f} ns off"


# ---------------------------------------------------------------------------------------------
# Act as a device
# ---------------------------------------------------------------------------------------------

DEVICE = """
RX_FIFO  = 0x0D
RX_CTRL  = 0x00
RX_STAT  = 0x0B
EOP_FIFO = 0x2D
TX_SHIFT = 0x45
TX_STAT  = 0x4B
TX_FIFO  = 0x4C
CRC16    = 0x95                     ; CRC unit 0: data packets
CRC5     = 0xA5                     ; CRC unit 1: tokens
; r3 = what the last token to us was: 0 none, 1 IN, 2 OUT, 3 SETUP    r4 = receive buffer pointer
        ldi  r3, 0
packet: call getb                   ; SYNC
        cmpi r2, 0
        beq  packet
        ld   r6, [r0+ONES]
        ldi  r5, 0x1F
        waitev 0x01                 ; PID
        out  r6, CRC16              ; both CRCs start after the PID, before the next bit
        out  r5, CRC5
        in   r1, RX_FIFO
        cmpi r1, 0x69
        beq  t_in
        cmpi r1, 0xE1
        beq  t_out
        cmpi r1, 0x2D
        beq  t_setup
        cmpi r1, 0xC3
        beq  data
        cmpi r1, 0x4B
        beq  data
        cmpi r1, 0xD2
        beq  acked
skip:   call getb                   ; ignore the rest, up to EOP
        cmpi r2, 0
        bne  skip
        b    packet

; ---- tokens: check CRC5, address and endpoint 0
t_in:   ldi  r3, 1
        b    token
t_out:  ldi  r3, 2
        b    token
t_setup: ldi r3, 3
token:  call getb
        cmpi r2, 0
        beq  other
        mov  r5, r1
        waitev 0x03                 ; second byte: take the CRC before a bit of the EOP spoils it
        in   r4, CRC5
        in   r2, RX_STAT
        andi r2, 0x20
        beq  other
        in   r1, RX_FIFO
        andi r1, 0x07
        shli r1, 8
        or   r5, r1
        call getb                   ; must be EOP
        cmpi r2, 0
        bne  long
        cmpi r4, CRC5_OK
        bne  other
        li   r1, VARS
        ld   r2, [r1+ADDR]
        sub  r2, r5
        bne  other
        cmpi r3, 1
        bne  packet                 ; OUT and SETUP: data follows
        ld   r5, [r1+LIST]          ; IN: send the packet the list points to
        ld   r5, [r5]
        cmpi r5, 0
        bne  answer
        li   r5, NAK
answer: li   r6, skip               ; our own packet comes back through the receiver: ignore it
        b    send
other:  ldi  r3, 0                  ; damaged or for another device
        b    packet
long:   ldi  r3, 0
        b    skip

; ---- the host has our data: move on
acked:  cmpi r3, 1
        bne  skip
        ldi  r3, 0
        li   r1, VARS
        ld   r5, [r1+LIST]
        ld   r2, [r5]
        cmpi r2, 0
        beq  skip
        addi r5, r5, 1
        st   r5, [r1+LIST]
        ld   r2, [r1+NEWADDR]       ; SET_ADDRESS takes effect after its status stage
        cmpi r2, 0
        beq  skip
        st   r2, [r1+ADDR]
        st   r0, [r1+NEWADDR]
        b    skip

; ---- data packets
data:   cmpi r3, 2
        bmi  skip                   ; no OUT or SETUP to us before it
        li   r4, BUF
d1:     call getb
        cmpi r2, 0
        beq  d2
        mov  r5, r6                 ; CRC up to this byte
        st   r1, [r4]
        li   r2, BUF_LAST
        sub  r2, r4
        beq  d1                     ; full: keep overwriting the last word
        addi r4, r4, 1
        b    d1
d2:     ld   r2, [r0+CRC16_OK]
        sub  r5, r2
        bne  packet                 ; damaged: no answer
        li   r5, ACK
        li   r6, request
        b    send

request: cmpi r3, 3
        ldi  r3, 0
        bne  skip                   ; OUT data is acknowledged and dropped
        li   r4, BUF                ; look the request up: bRequest, wValue high, wLength low
        ld   r1, [r4+1]
        ld   r2, [r4+3]
        shli r2, 8
        or   r1, r2
        ld   r2, [r4+6]
        li   r5, TABLE
find:   ld   r6, [r5]
        cmpi r6, 0
        beq  found                  ; end of the table: its last list is STALL
        sub  r6, r1
        bne  next
        ld   r6, [r5+1]
        sub  r6, r2
        beq  found
next:   addi r5, r5, 3
        b    find
found:  ld   r6, [r5+2]
        li   r5, VARS
        st   r6, [r5+LIST]
        cmpi r1, 5                  ; SET_ADDRESS
        bne  skip
        ld   r2, [r4+2]
        st   r2, [r5+NEWADDR]
        b    skip

; ---- send the packet at r5 (word count, first SHIFT value, words), then jump to r6
send:   ld   r2, [r5]
        ld   r1, [r5+1]
        out  r1, TX_SHIFT
        ld   r1, [r5+2]
        out  r1, TX_FIFO
        addi r5, r5, 3
s1:     in   r1, TX_STAT            ; the first word may be short: wait until it is loaded
        shri r1, 8
        andi r1, 7
        bne  s1
        ld   r1, [r0+SHIFT16]
        out  r1, TX_SHIFT
s2:     addi r2, r2, -1
        beq  s4
        ld   r1, [r5]
        out  r1, TX_FIFO
        addi r5, r5, 1
s3:     in   r1, TX_STAT            ; room for another word?
        andi r1, 0x40
        bne  s3
        b    s2
s4:     jr   r6

; ---- next byte in r1, CRC16 up to it in r6 and r2 != 0; or r2 = 0 at the end of the packet
getb:   waitev 0x03
        in   r6, CRC16
        in   r2, RX_STAT
        andi r2, 0x20
        beq  g1
        in   r1, RX_FIFO
        ret
g1:     in   r1, EOP_FIFO
        ldi  r1, 3
        out  r1, RX_CTRL            ; receiver ready for the next packet
        ret
"""


def tx_shift(bits):
    return R.shift_cfg(tx_bits=bits, autopull=True, autopush=False)


def packet_image(packet):
    """A packet as the firmware's send routine wants it.

    The first word holds the odd bits. A single bit would leave no time to queue the next word, so
    it gets a 1 (J, more idle time) in front."""
    bits = usb.stuffed_bits(packet)
    first = len(bits) % 16 or 16
    if first == 1:
        bits, first = [1] + bits, 2
    chunks = [bits[:first]] + [bits[n:n + 16] for n in range(first, len(bits), 16)]
    return [len(chunks), tx_shift(first)] + [sum(b << i for i, b in enumerate(c)) for c in chunks]


def device_image(requests):
    """SRAM image of a device. requests: {(bRequest, wValue high, wLength): response bytes, or None}.

    The response is cut into DATA1, DATA0, ... packets of 8 bytes. None is a request without a data
    stage, answered by an empty DATA1."""
    # Words 1 to 3 are constants, where [r0+n] reaches them. Word 0 jumps over them.
    # The CRCs of an undamaged packet with its own CRC end in a fixed value (USB 2.0, 8.3.5).
    consts = dict(ONES=1, SHIFT16=2, CRC16_OK=3, ADDR=0, LIST=1, NEWADDR=2,
                  CRC5_OK=int(f"{0b01100:05b}"[::-1], 2))
    addresses = ("VARS", "BUF", "BUF_LAST", "TABLE", "NAK", "ACK")
    base = 4
    n_code = len(basm(DEVICE, origin=base, consts={**consts, **dict.fromkeys(addresses, 0)})[0])
    mem = {}
    at = base + n_code

    def put(words):
        nonlocal at
        here = at
        for w in words:
            mem[at] = w
            at += 1
        return here
    packets = {}

    def packet(p):
        if p not in packets:
            packets[p] = put(packet_image(p))
        return packets[p]
    nak, ack = packet(usb.handshake("NAK")), packet(usb.handshake("ACK"))
    stall = put([packet(usb.handshake("STALL"))] * 2)
    table = []
    for (req, value_hi, length), response in requests.items():
        parts = [b""] if response is None else \
            [response[i:i + 8] for i in range(0, len(response), 8)]
        # A short transfer ends with a short packet
        if response is not None and len(response) % 8 == 0 and len(response) < length:
            parts.append(b"")
        ptrs = [packet(usb.data("DATA0" if i % 2 else "DATA1", p)) for i, p in enumerate(parts)]
        table += [req | (value_hi << 8), length & 0xFF, put(ptrs + [0])]
    table = put(table + [0, 0, stall])
    buf = put([0] * 12)
    empty = put([0])
    variables = put([0, empty, 0])
    consts.update(VARS=variables, BUF=buf, BUF_LAST=buf + 11, TABLE=table, NAK=nak, ACK=ack)
    code, _ = basm(DEVICE, origin=base, consts=consts)
    assert len(code) == n_code and at <= 512, at
    residue16 = int(f"{0x800D:016b}"[::-1], 2)
    image = [0x8000 | (base - 1), 0xFFFF, tx_shift(16), residue16] + code
    return image + [mem[a] for a in range(base + n_code, at)]


class UsbHost:
    """Host side of control transfers (USB 2.0 section 8.5.3). Checks every answer's timing."""

    def __init__(self, bus, **wave):
        self.bus, self.wave, self.addr, self.turnaround = bus, wave, 0, []

    async def send(self, packet):
        return await self.bus.send(packet, **self.wave)

    async def answer(self, end):
        r = await self.bus.reply(end)
        if r is None:
            return None
        assert r.errors == [], r
        bits = (r.start_ns - end) / BIT
        assert usb.TURNAROUND_BITS[0] <= bits <= usb.TURNAROUND_BITS[1], f"answer after {bits:.2f} bit times"
        self.turnaround.append(bits)
        return r

    async def out(self, kind, toggle, payload):
        await self.send(usb.token(kind, self.addr, 0))
        r = await self.answer(await self.send(usb.data(toggle, payload)))
        return r and r.name

    async def in_(self, ack=True):
        r = await self.answer(await self.send(usb.token("IN", self.addr, 0)))
        if r and r.name in usb.DATAS and ack:
            await self.send(usb.handshake("ACK"))
        return r

    async def control_in(self, setup):
        """SETUP, data stage, status stage. Returns the data, or None after STALL."""
        assert await self.out("SETUP", "DATA0", setup) == "ACK"
        want, got, toggle = setup[6] | (setup[7] << 8), b"", 1
        while len(got) < want:
            r = await self.in_()
            if r.name == "STALL":
                return None
            assert r.name == f"DATA{toggle}", r
            got += r.payload
            toggle ^= 1
            if len(r.payload) < 8:
                break
        assert await self.out("OUT", "DATA1", b"") == "ACK"
        return got

    async def control_no_data(self, setup):
        assert await self.out("SETUP", "DATA0", setup) == "ACK"
        r = await self.in_()
        assert (r.name, r.payload) == ("DATA1", b""), r


DEVICE_DESC = bytes.fromhex("12011001000000085e0439000001010200 01".replace(" ", ""))
CONFIG_DESC = bytes.fromhex("0902220001010 0a032".replace(" ", "") + "090400000103010200" + "092111010001223400" + "0705810304000a")
GET_DEVICE_8 = bytes.fromhex("8006000100000800")
GET_DEVICE = bytes.fromhex("8006000100001200")
GET_CONFIG = bytes.fromhex("8006000200002200")
SET_ADDRESS_5 = bytes.fromhex("0005050000000000")
SET_CONFIG_1 = bytes.fromhex("0009010000000000")
GET_STRING = bytes.fromhex("800601030904ff00")
MOUSE = {(6, 1, 8): DEVICE_DESC[:8], (6, 1, 18): DEVICE_DESC, (6, 2, 34): CONFIG_DESC, (5, 0, 0): None, (9, 0, 0): None}


async def start_device(dut, **wave):
    h = await reset(dut)
    bus = UsbBus(dut, h)
    await setup_rx(h)
    await setup_tx(h)
    tap = (1 << 5) | (1 << 6) | (RX << 7) | (1 << 9)       # reflected, on the receiver's data bits
    await h.write(R.glob(R.CRC0), [15 | tap, 0xA001, 0, 0, 0])
    await h.write(R.glob(R.CRC1), [4 | tap, 0x14, 0, 0, 0])
    await h.write(R.SRAM_BASE, device_image(MOUSE))
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << RX) | (1 << EOP) | (1 << TX))
    await ClockCycles(dut.clk, 100)
    return bus, UsbHost(bus, **wave)


@cocotb.test()
async def test_usb_device_enumerates(dut):
    """The chip plays a mouse: a host reads its descriptors, gives it an address and configures it."""
    assert len(DEVICE_DESC) == 18 and len(CONFIG_DESC) == 34
    bus, host = await start_device(dut)
    assert await host.control_in(GET_DEVICE_8) == DEVICE_DESC[:8]
    await host.control_no_data(SET_ADDRESS_5)
    host.addr = 5
    assert await host.control_in(GET_DEVICE) == DEVICE_DESC
    assert await host.control_in(GET_CONFIG) == CONFIG_DESC
    assert await host.control_in(GET_STRING) is None                      # not supported: STALL
    await host.control_no_data(SET_CONFIG_1)
    assert bus.contention == [], "two transmitters on the bus"
    dut._log.info(f"answers after {min(host.turnaround):.2f} to {max(host.turnaround):.2f} bit times")
    if sigrok.available():
        text = " ".join(sigrok.usb_packets(bus.net.wave[1:]))
        assert "ERR" not in text.upper(), text


@cocotb.test()
async def test_usb_device_error_handling(dut):
    """No answer to damaged or foreign packets, NAK when there is nothing to send, resend without ACK."""
    bus, host = await start_device(dut)
    assert (await host.in_()).name == "NAK"

    async def silent(*packets):
        end = None
        for p in packets:
            end = await host.send(p)
        return await bus.reply(end) is None

    setup = usb.data("DATA0", GET_DEVICE_8)
    bad = bytearray(setup)
    bad[3] ^= 0x10
    assert await silent(usb.token("SETUP", 0, 0), bytes(bad)), "answered a bad CRC16"
    bad = bytearray(usb.token("IN", 0, 0))
    bad[2] ^= 0x80
    assert await silent(bytes(bad)), "answered a bad CRC5"
    assert await silent(usb.token("IN", 1, 0)), "answered another address"
    assert await silent(usb.token("IN", 0, 1)), "answered another endpoint"
    assert await silent(usb.token("SETUP", 9, 0), setup), "took another device's data"
    assert (await host.in_()).name == "NAK"

    assert await host.out("SETUP", "DATA0", GET_DEVICE) == "ACK"
    first = await host.in_(ack=False)
    again = await host.in_()
    assert first.raw == again.raw == usb.data("DATA1", DEVICE_DESC[:8])
    assert (await host.in_()).raw == usb.data("DATA0", DEVICE_DESC[8:16])
