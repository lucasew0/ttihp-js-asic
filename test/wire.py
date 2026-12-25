"""cocotb side of the line models: play a waveform into the chip, record what it drives.

Edges are placed in absolute simulation time, not on the chip's clock, so a sender can be off
frequency and can jitter. Pin choices live in the tests."""

import cocotb
from cocotb.simtime import get_sim_time
from cocotb.triggers import Timer, ValueChange


def now():
    return get_sim_time("ns")


async def until(t_ns):
    """Wait for an absolute simulation time (returns at once if it has passed)."""
    ps = round(t_ns * 1000) - round(get_sim_time("ps"))
    if ps > 0:
        await Timer(ps, unit="ps")


async def play(wave, drive):
    """Call drive(level) at every edge of a waveform given in absolute time."""
    for t, level in wave:
        await until(t)
        drive(level)


class Recorder:
    """Records (time_ns, level) edges of level = pick(int value of a signal)."""

    def __init__(self, signal, pick):
        self.signal, self.pick, self.wave = signal, pick, []
        self._sample()
        self.task = cocotb.start_soon(self._run())

    def _sample(self):
        # An unknown bit (a pin that no test looks at, before its first clock) reads as 0
        bits = "".join(c if c in "01" else "0" for c in str(self.signal.value))
        level = self.pick(int(bits, 2))
        if not self.wave or self.wave[-1][1] != level:
            self.wave.append((now(), level))

    async def _run(self):
        while True:
            await ValueChange(self.signal)
            self._sample()


class Net:
    """A resolved line: drivers call set(name, level); `resolve` turns them into one level.

    Every change is recorded in `wave` and passed to the listeners."""

    def __init__(self, resolve):
        self.resolve, self.drivers, self.listeners = resolve, {}, []
        self.level = resolve({})
        self.wave = [(now(), self.level)]
        self.changed = cocotb.triggers.Event()

    def set(self, name, level):
        self.drivers[name] = level
        level = self.resolve(self.drivers)
        if level != self.level:
            self.level = level
            self.wave.append((now(), level))
            for f in self.listeners:
                f(level)
            self.changed.set()

    def since(self, t_ns):
        """The recording from t_ns on, starting with the level at that time."""
        before = [v for t, v in self.wave if t <= t_ns]
        return [(t_ns, before[-1])] + [(t, v) for t, v in self.wave if t > t_ns]


class OpenDrain:
    """Outside pull-downs on the bidirectional pins, one bit per pin, shared by several drivers."""

    def __init__(self, dut):
        self.dut, self.low = dut, {}

    def drive(self, name, pin, level):
        """level 0 pulls the pin low, 1 (or None) lets it go."""
        self.low[name, pin] = level == 0
        mask = 0
        for (_, p), low in self.low.items():
            mask |= low << p
        self.dut.uio_ext_low.value = mask

    def read(self, pin):
        return (int(self.dut.uio_in.value) >> pin) & 1
