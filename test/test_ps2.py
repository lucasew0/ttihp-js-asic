# SPDX-License-Identifier: Apache-2.0
"""PS/2 on BRAAVOS: listen to keyboard and host, act as the keyboard, act as the host.

uio[0] is CLK and uio[1] is DATA, both open-drain with pull-ups. The other side is a model on
top of protocols/ps2.py."""

import cocotb
from cocotb.triggers import ClockCycles

from braavos_host import reset, R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm
from protocols import ps2
from wire import OpenDrain, Recorder, now, until

CLK, DATA = 0, 1
ENGINE = 0
PERIOD = 62_000                       # the models' clock period, near the fast end to keep runs short

# Eleven bits at the falling edges, whichever side sends. Edges with DATA high before a start bit
# are the host stopping the clock. A clock that stays high or low for more than 66 us ends the byte: without that, one lost edge would
# shift every byte after it for ever (verify/home).
LISTEN = """
.wrap_target
start:  clr rx
        wait fall l0
        jmp pin l1 start
        in l1
        ld x 9
bit:    ld y 32
low:    jmp pin l0 up
        jmp y-- low
        jmp start
up:     ld y 32
high:   jmp !pin l0 down
        jmp y-- high
        jmp start
down:   in l1
        jmp x-- bit
.wrap
"""
LISTEN_DIV = 60                         # an instruction is 1 us

# Ticks of 4 us: CLK is low for eight and high for eight, 64 us in all. A byte starts only after the clock was free for 50 us, as the
# computer may have stopped it. A byte from the computer throws away the one that waits to be sent. A word of zeros: sent, or stopped (irq).
DEVICE_BITS = """
.wrap_target
idle:   clr rx
        ld x 4
free:   jmp !pin l0 idle            ; the host stops the clock
        jmp !pin l1 recv            ; clock free, data low: the host wants to send
        jmp x-- free
        jmp !txavail idle
        pull
        ld x 10
sbit:   out l1 tsr [1]
        jmp !pin l0 abort
        set l0=0 [7]
        set l0=1 [3]
        jmp x-- sbit
sent:   push
        jmp idle
abort:  set l1=1
        irq
        jmp sent
recv:   ld x 9
rbit:   set l0=0 [7]
        set l0=1 [3]
        in l1 [1]
        jmp !pin l0 idle            ; the host has given up
        jmp x-- rbit
        in l0                       ; a one, so that the word is never zero
        set l1=0 [1]                ; acknowledge
        set l0=0 [7]
        set l0=1 [1]
        set l1=1
        pull
        push
.wrap
"""
DEVICE_DIV = 240

# Ticks of 5 us. The device makes the clock, so the edges are waited for.
HOST_BITS = """
idle:   jmp txavail tx
        jmp pin l0 idle
        ld x 10
rbit:   in l1
        wait high l0
        jmp !x-- done
        wait low l0
        jmp rbit
tx:     set l0=0 [7]                ; stop the clock for 125 us
        nop [7]
        nop [7]
        pull
        set l1=0 [1]                ; start bit
        set l0=1 [1]
        ld x 9
tbit:   wait low l0
        out l1 tsr
        wait high l0
        jmp x-- tbit
        wait low l0
        in l1                       ; 0: acknowledged
        wait high l0
done:   push
        jmp idle
"""
HOST_DIV = 300


async def setup(dut, program, div, tx_bits=11, rx_bits=16, autopush=False):
    h = await reset(dut)
    pins = OpenDrain(dut)
    await h.setup_engine(ENGINE, assemble(program), div=div,
                         shift=R.shift_cfg(tx_bits=tx_bits, rx_bits=rx_bits, autopull=False, autopush=autopush),
                         lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(CLK), R.uio(DATA)))
    if program is not LISTEN:
        for pin in (CLK, DATA):
            await h.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(ENGINE, pin))
    rec = Recorder(dut.uio_in, lambda v: ((v >> CLK) & 1, (v >> DATA) & 1))
    return h, pins, rec


class Device:
    """Model of a keyboard's side of the wires."""

    def __init__(self, pins, name="device", period=PERIOD):
        self.pins, self.name, self.quarter = pins, name, period / 4

    def _set(self, pin, level):
        self.pins.drive(self.name, pin, level)

    async def _wait(self, quarters):
        await until(now() + quarters * self.quarter)

    async def send(self, byte):
        for b in ps2.frame(byte):
            self._set(DATA, b)
            await self._wait(1)
            self._set(CLK, 0)
            await self._wait(2)
            self._set(CLK, 1)
            await self._wait(1)
        self._set(DATA, 1)
        await self._wait(4)

    async def receive(self, timeout_ns=2_000_000):
        """Clock in one frame when the host asks for it; returns (byte, errors)."""
        t = now()
        while not (self.pins.read(CLK) and not self.pins.read(DATA)):
            await self._wait(0.25)
            assert now() - t < timeout_ns, "the host does not send"
        await self._wait(2)
        got = [0]
        for _ in range(10):
            self._set(CLK, 0)
            await self._wait(2)
            self._set(CLK, 1)
            await self._wait(1)
            got.append(self.pins.read(DATA))
            await self._wait(1)
        self._set(DATA, 0)
        await self._wait(1)
        self._set(CLK, 0)
        await self._wait(2)
        self._set(CLK, 1)
        await self._wait(0.2)
        self._set(DATA, 1)
        await self._wait(2)
        byte, no_stop, errors = ps2.unpack(got)
        return byte, errors + (["no stop bit"] if no_stop else [])


class HostModel:
    """Model of a computer's side of the wires."""

    def __init__(self, pins, rec):
        self.pins, self.rec = pins, rec

    async def _clk(self, level):
        t = now()
        while self.pins.read(CLK) != level:
            await until(now() + 1000)
            assert now() - t < 15e6, "no clock from the device"

    async def send(self, byte, bad_parity=False):
        """Returns True if the device acknowledged."""
        bits = ps2.frame(byte)[1:]
        bits[8] ^= bad_parity
        self.pins.drive("host", CLK, 0)
        await until(now() + ps2.INHIBIT_NS)
        self.pins.drive("host", DATA, 0)
        await until(now() + 5000)
        self.pins.drive("host", CLK, 1)
        await until(now() + 2000)
        for b in bits:
            await self._clk(0)
            await until(now() + 3000)
            self.pins.drive("host", DATA, b)
            await self._clk(1)
        await self._clk(0)
        ack = self.pins.read(DATA) == 0
        await self._clk(1)
        return ack

    async def frames(self, since, n, timeout_ns=3_000_000):
        """The next n complete frames on the wires after `since`."""
        t = now()
        while True:
            wave = [(since, (1, 1))] + [e for e in self.rec.wave if e[0] > since]
            got = ps2.decode(wave)
            done = [r for r in got if r.byte is not None]
            if len(done) >= n:
                await until(now() + 60_000)                   # the last clock's high half
                return done
            assert now() - t < timeout_ns, f"only {got}"
            await until(now() + 50_000)


# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_ps2_listen(dut):
    """The chip reads both directions and can tell them apart by the last bit."""
    h, pins, rec = await setup(dut, LISTEN, div=LISTEN_DIV, rx_bits=11, autopush=True)
    await h.write(R.glob(R.G_CTRL), 1 << ENGINE)
    device, host = Device(pins), HostModel(pins, rec)
    await device.send(0x1C)
    listening = cocotb.start_soon(device.receive())
    assert await host.send(0xED)
    assert await listening == (0xED, [])
    await device.send(0xFA)
    words = [await h.read(R.eng(ENGINE, R.E_RXFIFO)) for _ in range(3)]
    got = [ps2.unpack([(w >> i) & 1 for i in range(11)]) for w in words]
    assert got == [(0x1C, False, []), (0xED, True, []), (0xFA, False, [])]
    assert all(r.errors == [] for r in ps2.decode(rec.wave)), "the models break their own timing rules"


# ---------------------------------------------------------------------------------------------
# Act as a keyboard
# ---------------------------------------------------------------------------------------------

KEYBOARD = """
STATUS = 0x0B
TX    = 0x0C
RX    = 0x0D
FLAGS = 0x0E
MBOX  = 0xB0
MSTAT = 0xB1
begin:  st   r0, [r0+FIRST]
        st   r0, [r0+OFF]
        st   r0, [r0+KEY]
empty:  in   r1, MSTAT              ; keys from before a reset are gone, all of them: the second half of "A is up" alone would be "A is down"
        andi r1, 0x40
        beq  passed
        in   r1, MBOX
        b    empty
passed: ldi  r1, 0xAA               ; self test passed
        call send
main:   waitev 0x21                 ; a command from the computer, or a key from our own host port
        in   r1, STATUS
        andi r1, 0x20
        bne  cmd
        in   r1, MSTAT
        andi r1, 0x40
        beq  main
        in   r1, MBOX
        ld   r2, [r0+OFF]
        cmpi r2, 0
        bne  main
        ldi  r2, 1
        shli r2, 8
        or   r1, r2
        st   r1, [r0+KEY]
keys:   ld   r1, [r0+KEY]           ; a key that a command has held up goes after the answer
        cmpi r1, 0
        beq  main
        andi r1, 0xFF
        call send
        st   r0, [r0+KEY]
        b    main
cmd:    in   r1, RX                 ; bits 0-7 data, 8 parity, 9 stop, 10 always 1
work:   cmpi r1, 0
        beq  keys
        mov  r3, r1
        shri r3, 8
        andi r1, 0xFF
        jal  r6, parity
        ldi  r6, 6
        or   r2, r6
        sub  r3, r2                 ; stop bit 1 and the right parity?
        bne  again
        cmpi r1, 0xFE
        beq  resend
        ld   r5, [r0+FIRST]         ; set while a two-byte command waits for its second byte
        st   r0, [r0+FIRST]
        cmpi r5, 0
        beq  fresh
        mov  r2, r1
        andi r2, 0x80
        beq  second                 ; else the computer has changed its mind
fresh:  cmpi r1, 0xEE
        beq  answer                 ; echo
        cmpi r1, 0xF2
        beq  ident
        cmpi r1, 0xFF
        beq  restart
        cmpi r1, 0xED               ; lamps, code set and repeat rate take a second byte
        beq  first
        cmpi r1, 0xF0
        beq  first
        cmpi r1, 0xF3
        beq  first
        bmi  again                  ; there is no such command
        cmpi r1, 0xF4
        beq  on
        cmpi r1, 0xF5
        bne  ok
        st   r1, [r0+OFF]           ; no keys until the computer allows them again
        st   r0, [r0+KEY]
        b    ok
on:     st   r0, [r0+OFF]
        b    ok
first:  st   r1, [r0+FIRST]
        b    ok
second: mov  r2, r5
        shli r2, 8
        or   r2, r1
        out  r2, MBOX               ; tell our host port what the computer set
        cmpi r5, 0xF0
        bne  ok
        cmpi r1, 0
        bne  ok
        ldi  r1, 0xFA               ; which code set?
        call send
        ldi  r1, 2
        b    answer
ok:     ldi  r1, 0xFA
answer: call send
        b    keys
again:  ldi  r1, 0xFE               ; damaged or unknown: ask for it again
        b    answer
resend: ld   r1, [r0+LAST]
        b    answer
ident:  ldi  r1, 0xFA
        call send
        ldi  r1, 0xAB
        call send
        ldi  r1, 0x83
        b    answer
restart: ldi r1, 0xFA
        call send
        b    begin

; send r1; again if the computer stopped the clock in the middle. A command that comes first is done instead
send:   st   r1, [r0+BYTE]
        jal  r6, parity
        shli r2, 9
        shli r1, 1
        or   r1, r2
        li   r2, 0x0400             ; stop bit
        or   r1, r2
        mov  r3, r1
s1:     ldi  r2, 8
        out  r2, FLAGS
        in   r1, STATUS
        andi r1, 0x20
        bne  cmd
        out  r3, TX
        waitev 0x01
        in   r1, RX
        cmpi r1, 0
        bne  s2                     ; not an empty word: a command came first
        in   r2, FLAGS
        andi r2, 8
        bne  s1
        ld   r1, [r0+BYTE]
        cmpi r1, 0xFE               ; the computer never wants to hear our own "again" once more
        beq  s3
        st   r1, [r0+LAST]
s3:     ret
s2:     in   r2, STATUS             ; the engine has thrown our byte away
        shri r2, 8
        andi r2, 7
        beq  work
        waitev 0x01                 ; unless we queued it at the very end of the command: let it go out first
        in   r2, RX
        b    work

; odd parity of the byte r1 in r2
parity: mov  r2, r1
        shri r2, 4
        xor  r2, r1
        st   r2, [r0+TEMP]
        shri r2, 2
        st   r3, [r0+SAVE]
        ld   r3, [r0+TEMP]
        xor  r2, r3
        mov  r3, r2
        shri r3, 1
        xor  r2, r3
        ldi  r3, 1
        xor  r2, r3
        andi r2, 1
        ld   r3, [r0+SAVE]
        jr   r6
"""


def keyboard_image():
    base = 8                                                  # word 0 jumps over the variables
    code, _ = basm(KEYBOARD, origin=base, consts=dict(TEMP=1, SAVE=2, KEY=3, LAST=4, FIRST=5, OFF=6, BYTE=7))
    return [0x8000 | (base - 1)] + [0] * 7 + code


async def start_keyboard(dut):
    h, pins, rec = await setup(dut, DEVICE_BITS, DEVICE_DIV)
    host = HostModel(pins, rec)
    await h.write(R.SRAM_BASE, keyboard_image())
    t = now()
    await h.write(R.glob(R.G_CTRL), 0x100 | (1 << ENGINE))
    (r,) = await host.frames(t, 1)
    assert (r.byte, r.errors) == (0xAA, []), r                # power-on self test
    return h, pins, host


async def command(host, byte, answers, **kw):
    assert await host.send(byte, **kw), f"{byte:#x} not acknowledged"
    got = await host.frames(now() + 20_000, len(answers))
    assert [(r.byte, r.from_host, r.errors) for r in got] == [(a, False, []) for a in answers], got


@cocotb.test()
async def test_ps2_keyboard(dut):
    """The chip plays a keyboard: self test, identify, lamps, a damaged command, resend."""
    h, pins, host = await start_keyboard(dut)
    await command(host, 0xF2, [0xFA, 0xAB, 0x83])
    await command(host, 0xED, [0xFA])
    await command(host, 0x02, [0xFA])
    assert await h.read(R.glob(R.MBOX)) == 0xED02              # our side learns: Num Lock on
    await command(host, 0xF4, [0xFE], bad_parity=True)
    await command(host, 0xEE, [0xEE])
    await command(host, 0xFE, [0xEE])


@cocotb.test()
async def test_ps2_keyboard_keys(dut):
    """Keys typed through the host port, one of them cut off by the computer and sent again."""
    h, pins, host = await start_keyboard(dut)
    t = now()
    for code in (0x1C, 0xF0, 0x1C):                            # A pressed, A released
        await h.write(R.glob(R.MBOX), code)
    assert [r.byte for r in await host.frames(t, 3)] == [0x1C, 0xF0, 0x1C]
    await until(now() + 100_000)
    await h.write(R.glob(R.MBOX), 0x32)
    await until(now() + 300_000)
    pins.drive("host", CLK, 0)                                 # in the middle of the frame
    await until(now() + 120_000)
    pins.drive("host", CLK, 1)
    (r,) = await host.frames(now(), 1)
    assert (r.byte, r.errors) == (0x32, [])
    await h.write(R.glob(R.MBOX), 0x21)                        # key and command at the same moment
    t = now()
    assert await host.send(0xEE)
    got = [r.byte for r in await host.frames(t, 3) if not r.from_host]
    assert sorted(got) == [0x21, 0xEE], [hex(b) for b in got]


# ---------------------------------------------------------------------------------------------
# Act as the host
# ---------------------------------------------------------------------------------------------

@cocotb.test()
async def test_ps2_host(dut):
    """The chip plays the computer: takes scan codes, sends a command, sees whether it was acknowledged."""
    h, pins, rec = await setup(dut, HOST_BITS, HOST_DIV, tx_bits=10)
    await h.write(R.glob(R.G_CTRL), 1 << ENGINE)
    device = Device(pins)

    async def received():
        w = await h.read(R.eng(ENGINE, R.E_RXFIFO))
        return ps2.unpack([(w >> i) & 1 for i in range(11)])

    for code in (0x1C, 0xE0):
        await device.send(code)
        assert await received() == (code, False, [])
    for cmd in (0xED, 0x01):
        t = now()
        await h.write(R.eng(ENGINE, R.E_TXFIFO), cmd | (ps2.parity(cmd) << 8) | 0x200)
        assert await device.receive() == (cmd, [])
        await ClockCycles(dut.clk, 700)
        assert await h.read(R.eng(ENGINE, R.E_STATUS)) & 0x20, "no result"
        assert await h.read(R.eng(ENGINE, R.E_RXFIFO)) == 0, "the acknowledge was missed"
        stop = [e[0] for e in rec.wave if e[0] > t and e[1][0] == 0][0]
        request = [e[0] for e in rec.wave if e[0] > stop and e[1][0] == 1][0]
        assert request - stop >= ps2.INHIBIT_NS
        await device.send(0xFA)
        assert await received() == (0xFA, False, [])
