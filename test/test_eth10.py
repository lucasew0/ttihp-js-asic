# SPDX-License-Identifier: Apache-2.0
"""10 Mbit/s Ethernet (10BASE-T) on BRAAVOS: listen to frames, send frames, answer ARP.

The chip talks to a line driver and receiver: ui[0] is the sign of the received pair, uo[0] the
level to send. uo[1] loops a one-clock-late copy of ui[0] back to the receiver. The other end of
the cable is the line model in protocols/eth10.py.

At 60 MHz a bit is 6 clocks and half a bit is 3, so there is little room for anything."""

import random

import cocotb
from cocotb.triggers import ClockCycles

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import eth10 as eth
from protocols.line import from_lsb_first, lsb_first
from wire import Recorder, now, play, until

RX, COPY, TX = 0, 1, 2                # engines

# The first rise after idle is the middle of the first preamble bit. `resync` starts the 3-clock
# ticks from the late copy (lane 1), so the samples of the line itself fall on the middle clock of
# the three in each half bit. From there on the receiver runs free: it does not follow the sender.
ETH_RX = """
        wait rise l1 resync
.wrap_target
        in l0 dec
.wrap
"""
ETH_COPY = """
.wrap_target
        wait high l0 side 1
        wait low l0 side 0
.wrap
"""
# Sends half bits: 2 + 1 clocks each. Software makes them, because the Manchester coder needs a
# loop of a single instruction, and that cannot end a frame.
ETH_TX = """
.wrap_target
        wait txavail
half:   out l0 tsr [1]
        jmp txavail half
        set l0=0
.wrap
"""


def rx_shift(bits):
    return R.shift_cfg(rx_bits=bits, autopush=True, autopull=False)


async def setup_rx(h, first_word=16):
    await h.setup_engine(RX, assemble(ETH_RX), div=3, shift=rx_shift(first_word),
                         code=R.code_cfg(rx="manchester"), lanein0=R.lane_in(R.ui(0), R.LOOP_UO(1)))
    await h.setup_engine(COPY, assemble(ETH_COPY), div=1, lanecfg=R.lane_cfg({0: {"oe"}}),
                         lanein0=R.lane_in(R.ui(0)))
    await h.write(R.eng(COPY, R.E_PC), 0)                  # lanes low
    await h.write(R.glob(R.G_PINSEL) + R.uo(1), R.pinsel(COPY, 0))


async def setup_tx(h):
    await h.setup_engine(TX, assemble(ETH_TX), div=1, shift=R.shift_cfg(tx_bits=16, autopush=False),
                         lanecfg=R.lane_cfg({0: {"oe"}}))
    await h.write(R.eng(TX, R.E_PC), 0)
    await h.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(TX, 0))


# ---------------------------------------------------------------------------------------------
# Listen
# ---------------------------------------------------------------------------------------------

SNIFFER = """
RX_CTRL = 0x00
RX_STAT = 0x0B
RX_FIFO = 0x0D
RX_FLAG = 0x0E
HOST_IRQ = 0xB2
        li   r4, LOG
frame:  ldi  r1, 3
        out  r1, RX_CTRL
word:   waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        addi r4, r4, 1
        in   r1, RX_STAT            ; the idle pulse is a Manchester error
        andi r1, 0x04
        beq  word
        ldi  r3, 3                  ; words that were under way
tail:   waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        addi r4, r4, 1
        addi r3, r3, -1
        bne  tail
        ldi  r1, 0
        out  r1, RX_CTRL
        ldi  r3, 4
drain:  in   r1, RX_FIFO
        addi r3, r3, -1
        bne  drain
        ldi  r1, 4
        out  r1, RX_FLAG
        st   r4, [r0+30]            ; where the log ends
        b    frame
"""
LOG = 32


async def sniff(dut, frame, **kw):
    """Send one frame to the chip; returns the MAC frame that its log holds."""
    h = await reset(dut)
    h.set_input(0, 0)
    await setup_rx(h)
    words, _ = basm(SNIFFER, consts={"LOG": LOG})
    assert len(words) <= 30
    await h.write(R.SRAM_BASE, words + [0] * (31 - len(words)))
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << RX) | (1 << COPY))
    await play(eth.waveform(frame, start_ns=now() + 1000, **kw), lambda v: h.set_input(0, v))
    await ClockCycles(dut.clk, 700)
    end = await h.read(R.SRAM_BASE + 30)
    assert end > LOG, "no frame seen"
    log = await h.read(R.SRAM_BASE + LOG, end - LOG)
    bits = [(w >> i) & 1 for w in log for i in range(16)]
    body = eth.align(bits)
    assert body is not None, "no SFD"
    raw = from_lsb_first(body)
    # The log has no length: the frame ends where its FCS fits
    assert len(raw) >= len(frame), f"log holds only {len(raw)} bytes"
    return raw[:len(frame)]


def random_frame(seed, payload):
    rng = random.Random(seed)
    return eth.frame(rng.randbytes(6), rng.randbytes(6), 0x0800, rng.randbytes(payload))


# The simulated clock period is 16.668 ns, so a perfect 10 Mbit/s sender is this much faster than the chip
CHIP_CLOCK_PPM = -80


@cocotb.test()
@cocotb.parametrize(payload=[46, 850])
async def test_eth_listen(dut, payload):
    """The chip logs whole frames at full speed, up to what its memory holds, if the clocks agree."""
    f = random_frame(payload, payload)
    got = await sniff(dut, f, ppm=CHIP_CLOCK_PPM)
    assert got == f and eth.check(got) == []


@cocotb.test()
@cocotb.parametrize(ppm=[100, -100])
async def test_eth_listen_off_frequency(dut, ppm):
    """A minimum-size frame from a sender 100 ppm off (the most Ethernet allows), 3 ns of edge jitter."""
    f = random_frame(ppm, 46)
    assert await sniff(dut, f, ppm=ppm, jitter_ns=3) == f


@cocotb.test(expect_fail=True)
async def test_eth_listen_long_frame_off_frequency(dut):
    """KNOWN CHIP LIMIT: the receiver runs free after the first edge, and it has one clock (17 ns) to spare.

    That is used up after 17 ns / (difference between the two clocks): about 100 bytes at 200 ppm.
    The chip's clock recovery cannot help, since 3 clocks per half bit leave it no margin."""
    f = random_frame(1, 400)
    assert await sniff(dut, f, ppm=100) == f


# ---------------------------------------------------------------------------------------------
# Send
# ---------------------------------------------------------------------------------------------

SENDER = """
TX_STAT = 0x4B
TX_FIFO = 0x4C
        li   r4, DATA
        li   r2, PAIRS
pair:   in   r1, TX_STAT            ; room for two words?
        shri r1, 8
        andi r1, 7
        cmpi r1, 3
        bpl  pair
        ld   r1, [r4]
        out  r1, TX_FIFO
        ld   r1, [r4+1]
        out  r1, TX_FIFO
        addi r4, r4, 2
        addi r2, r2, -1
        bne  pair
        halt
"""


def to_words(bits):
    return [sum(b << i for i, b in enumerate(bits[n:n + 16])) for n in range(0, len(bits), 16)]


def pair_up(bits):
    """Pad in front (idle, or longer preamble) to a whole number of word pairs."""
    return [0] * (-len(bits) % 32) + bits


async def run_sender(dut, h, bits, bit_ns=eth.HALF_NS):
    words = to_words(bits)
    code, _ = basm(SENDER, consts={"DATA": LOG, "PAIRS": len(words) // 2})
    await h.write(R.SRAM_BASE, code)
    await h.write(R.SRAM_BASE + LOG, words)
    rec = Recorder(dut.uo_out, lambda v: v & 1)
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << TX))
    await until(now() + len(bits) * bit_ns + 3000)
    return rec.wave


@cocotb.test()
@cocotb.parametrize(payload=[0, 380])
async def test_eth_send(dut, payload):
    """Frames leave with exact half bits, a correct FCS and a proper idle pulse at the end."""
    h = await reset(dut)
    await setup_tx(h)
    f = random_frame(7, payload)
    (r,) = eth.decode(await run_sender(dut, h, pair_up(eth.halves(f))))
    assert (r.raw, r.errors) == (f, [])
    assert r.jitter_ns < 1, r.jitter_ns


@cocotb.test()
async def test_eth_hardware_manchester(dut):
    """The Manchester coder keeps up with an 800-byte frame, one FIFO word per 16 bits."""
    h = await reset(dut)
    await setup_tx(h)
    await h.setup_engine(TX, assemble("wait txavail\n.wrap_target\nout l0 tsr\n.wrap"), div=3,
                         shift=R.shift_cfg(tx_bits=16, autopush=False), code=R.code_cfg(tx="manchester"),
                         lanecfg=R.lane_cfg({0: {"oe"}}))
    f = random_frame(8, 782)
    bits = lsb_first(eth.PREAMBLE + f)
    # The coder cannot make the idle pulse: the line stays at the last bit's second half
    assert len(bits) % 32 == 0
    wave = await run_sender(dut, h, bits, eth.BIT_NS)
    (r,) = eth.decode(wave + [(wave[-1][0] + 500, 1), (wave[-1][0] + 1000, 0)])
    assert r.raw == f and r.jitter_ns < 1, r.errors


# ---------------------------------------------------------------------------------------------
# Act as a station
# ---------------------------------------------------------------------------------------------

ARP_STATION = """
RX_CTRL  = 0x00
RX_SHIFT = 0x05
RX_STAT  = 0x0B
RX_FIFO  = 0x0D
RX_FLAG  = 0x0E
TX_STAT  = 0x4B
TX_FIFO  = 0x4C
CRC_LO   = 0x95
CRC_HI   = 0x96
CRC_FEED = 0x97
arm:    li   r1, SHIFT15            ; the first word is one bit short, for the bit that starts the receiver
        out  r1, RX_SHIFT
        ldi  r1, 3
        out  r1, RX_CTRL
        li   r4, RXBUF
        li   r3, RXLAST
        waitev 0x01
        in   r1, RX_FIFO
        li   r1, SHIFT16
        out  r1, RX_SHIFT
word:   waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        sub  r4, r3                 ; stay on the last word when the buffer is full
        beq  full
        addi r4, r4, 1
full:   add  r4, r3
        in   r1, RX_STAT
        andi r1, 0x04
        beq  word
        ldi  r2, 2
tail:   waitev 0x01
        in   r1, RX_FIFO
        st   r1, [r4]
        addi r4, r4, 1
        addi r2, r2, -1
        bne  tail
        ldi  r1, 0
        out  r1, RX_CTRL
        ldi  r2, 4
drain:  in   r1, RX_FIFO
        addi r2, r2, -1
        bne  drain
        ldi  r1, 4
        out  r1, RX_FLAG
; ---- FCS of the 64 bytes, then the words that make it an ARP request for us
        li   r5, FRAME
        ldi  r3, 32
        call crc
        in   r1, CRC_LO
        li   r2, 0x20E3
        sub  r1, r2
        bne  arm
        in   r1, CRC_HI
        li   r2, 0xDEBB
        sub  r1, r2
        bne  arm
        li   r4, MATCH
m1:     ld   r5, [r4]               ; address, value
        cmpi r5, 0
        beq  reply
        ld   r1, [r5]
        ld   r2, [r4+1]
        sub  r1, r2
        bne  arm
        addi r4, r4, 2
        b    m1
; ---- fill in the asker's addresses
reply:  li   r4, COPIES
c1:     ld   r5, [r4]               ; from, to
        cmpi r5, 0
        beq  fcs
        ld   r1, [r5]
        ld   r5, [r4+1]
        st   r1, [r5]
        addi r4, r4, 2
        b    c1
fcs:    li   r5, REPLY
        ldi  r3, 30
        call crc
        li   r2, 0xFFFF
        in   r1, CRC_LO
        xor  r1, r2
        st   r1, [r5]
        in   r1, CRC_HI
        xor  r1, r2
        st   r1, [r5+1]
; ---- turn preamble and frame into half bits, eight per nibble
        li   r5, PREAMBLE
        li   r4, HALVES
        ldi  r3, 36
e1:     ld   r1, [r5]
        call twobyte
        call twobyte
        addi r5, r5, 1
        addi r3, r3, -1
        bne  e1
; ---- send
        li   r4, HALVES
        ldi  r2, PAIRS
pair:   in   r1, TX_STAT
        shri r1, 8
        andi r1, 7
        cmpi r1, 3
        bpl  pair
        ld   r1, [r4]
        out  r1, TX_FIFO
        ld   r1, [r4+1]
        out  r1, TX_FIFO
        addi r4, r4, 2
        addi r2, r2, -1
        bne  pair
        b    arm

; CRC-32 over r3 words at r5
crc:    li   r1, 0xFFFF
        out  r1, CRC_LO
        out  r1, CRC_HI
crc1:   ld   r1, [r5]
        out  r1, CRC_FEED
        shri r1, 8
        addi r5, r5, 1
        out  r1, CRC_FEED
        addi r3, r3, -1
        bne  crc1
        ret
; low byte of r1 to one word of half bits at r4; r1 moves on by a byte
twobyte: mov r2, r1
        andi r2, 15
        ldi  r6, NIBBLES
        add  r2, r6
        ld   r2, [r2]
        st   r2, [r4]
        shri r1, 4
        mov  r2, r1
        andi r2, 15
        add  r2, r6
        ld   r2, [r2]
        shli r2, 8
        ld   r6, [r4]
        or   r2, r6
        st   r2, [r4]
        addi r4, r4, 1
        shri r1, 4
        ret
"""

OUR_MAC, OUR_IP = bytes.fromhex("0200c4010001"), bytes([192, 168, 1, 42])
HOST_MAC, HOST_IP = bytes.fromhex("3c22fb91e07d"), bytes([192, 168, 1, 7])
BROADCAST = b"\xff" * 6


def arp(op, sha, spa, tha, tpa):
    return bytes.fromhex("000108000604") + op.to_bytes(2, "big") + sha + spa + tha + tpa


def words_of(data):
    return [data[i] | (data[i + 1] << 8) for i in range(0, len(data), 2)]


def station_image():
    """SRAM image: nibble table first (one-byte address), then code and buffers."""
    nibbles = [sum(((1 - ((n >> i) & 1)) | (((n >> i) & 1) << 1)) << (2 * i) for i in range(4)) for n in range(16)]
    base = 17
    template = eth.frame(b"\0" * 6, OUR_MAC, 0x0806, arp(2, OUR_MAC, OUR_IP, b"\0" * 6, b"\0" * 4))[:-4]
    request = words_of(eth.frame(BROADCAST, b"\0" * 6, 0x0806, arp(1, b"\0" * 6, b"\0" * 4, b"\0" * 6, OUR_IP)))
    names = ("RXBUF", "RXLAST", "FRAME", "MATCH", "COPIES", "PREAMBLE", "REPLY", "HALVES")
    fixed = dict(SHIFT15=rx_shift(15), SHIFT16=rx_shift(16), NIBBLES=1, PAIRS=37)
    at = base + len(basm(ARP_STATION, origin=base, consts={**fixed, **dict.fromkeys(names, 0)})[0])
    a = {}
    a["PREAMBLE"], a["REPLY"] = at, at + 4
    data = words_of(eth.PREAMBLE + template) + [0, 0]
    # RXBUF: 3 words of preamble (the first 16 bits are not stored), then the frame
    a["RXBUF"] = at + len(data)
    a["RXLAST"], a["FRAME"] = a["RXBUF"] + 37, a["RXBUF"] + 3
    data += [0] * 40
    a["MATCH"] = at + len(data)
    # Broadcast, ARP over Ethernet and IPv4, request, our IP address
    for i in (0, 1, 2, 6, 7, 8, 9, 10, 19, 20):
        data += [a["FRAME"] + i, request[i]]
    data += [0]
    a["COPIES"] = at + len(data)
    for src, dst in ((3, 0), (4, 1), (5, 2), (11, 16), (12, 17), (13, 18), (14, 19), (15, 20)):
        data += [a["FRAME"] + src, a["REPLY"] + dst]
    data += [0]
    a["HALVES"] = at + len(data)
    data += [0] * 72 + [0x003F, 0]                         # idle pulse: six half bits high
    code, _ = basm(ARP_STATION, origin=base, consts={**fixed, **a})
    assert at + len(data) <= 512, at + len(data)
    return [0x8000 | (base - 1)] + nibbles + code + data


@cocotb.test()
async def test_eth_arp_station(dut):
    """The chip answers ARP requests for its address, and only good ones; link pulses don't upset it."""
    h = await reset(dut)
    h.set_input(0, 0)
    await setup_rx(h, first_word=15)
    await setup_tx(h)
    await h.write(R.glob(R.CRC0), [31 | (1 << 5) | (1 << 10), 0x8320, 0xEDB8, 0, 0])
    await h.write(R.SRAM_BASE, station_image())
    rec = Recorder(dut.uo_out, lambda v: v & 1)
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << COPY) | (1 << TX))
    await ClockCycles(dut.clk, 200)

    async def ask(frame, wait_ns=350_000):
        rec.wave.clear()
        wave = eth.waveform(frame, start_ns=now() + 200, jitter_ns=3)
        await play(wave, lambda v: h.set_input(0, v))
        end = now()
        await until(end + wait_ns)
        return end, eth.decode(rec.wave)

    good = eth.frame(BROADCAST, HOST_MAC, 0x0806, arp(1, HOST_MAC, HOST_IP, b"\0" * 6, OUR_IP))
    want = eth.frame(HOST_MAC, OUR_MAC, 0x0806, arp(2, OUR_MAC, OUR_IP, HOST_MAC, HOST_IP))
    end, replies = await ask(good)
    assert [(r.raw, r.errors) for r in replies] == [(want, [])], replies
    assert replies[0].start_ns - end >= eth.IFG_NS
    dut._log.info(f"ARP reply starts {(replies[0].start_ns - end) / 1000:.1f} us after the request")

    damaged = bytearray(good)
    damaged[25] ^= 0x40
    assert (await ask(bytes(damaged), 250_000))[1] == [], "answered a frame with a bad FCS"
    other = eth.frame(BROADCAST, HOST_MAC, 0x0806, arp(1, HOST_MAC, HOST_IP, b"\0" * 6, bytes([192, 168, 1, 43])))
    assert (await ask(other, 250_000))[1] == [], "answered for another address"

    start = now() + 100                                    # a 100 ns link pulse
    await play([(start, 1), (start + 100, 0)], lambda v: h.set_input(0, v))
    await until(now() + 100_000)
    _, replies = await ask(good)
    assert [r.raw for r in replies] == [want], "deaf after a link pulse"
