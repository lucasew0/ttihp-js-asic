import os
import random
import zipfile

import pytest

from real import spikes, wires
from real.recording import DUMPS, Recording
from protocols import sigrok

recordings = pytest.mark.skipif(not os.path.isdir(DUMPS) or not sigrok.available(), reason="git clone https://github.com/sigrokproject/sigrok-dumps, SIGROK_DUMPS, apt install sigrok-cli")

# One of each kind, and those in which something was found
CHOSEN = ["uart/hello_world/8n1/hello_world_8n1_115200", "uart/errors/ampel64_4800_8n2_ok", "uart/nfc/pn532/mifare_3d99c723_8n1_106000", "i2c/eeprom_24xx/siemens_sla24c02-s-3/sla24c02-s-3_powerup",
          "i2c/eeprom_24xx/st_m24c02/st_m24c02_powerup_and_reset", "i2c/rding_temper/rding_temper_i2c_eeprom_and_sensor", "spi/allmodes/spi_0x5a6b7c8d9e_cpol0_cpha1_trigger_cs_falling_lsbfirst_ok",
          "spi/allmodes/spi_0x5a_cpol1_cpha0_trigger_none_csactivehigh_ok", "spi/x2444m/x2444m", "can/microchip_mcp2515dm-bm/mcp2515dm-bm-125kbits_bus_load_25percent",
          "ps2/keyboard/ps2_keyboard_asdfgh.", "swd/stlink_openocd/wait_retry", "jtag/keil_mcb2140/keil_mcb2140_reset", "usb/hid/keyboard_mouse_combo/riitek_rt-mwk01/rt-mwk01_snippet"]


def write(path, wires_, rate, unit=1):
    """`wires_`: {name: levels}, a sample each"""
    names = list(wires_)
    raw = bytearray()
    for level in zip(*wires_.values()):
        raw += sum(v << i for i, v in enumerate(level)).to_bytes(unit, "little")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("version", "2")
        z.writestr("metadata", f"[global]\nsigrok version=0.5.0\n\n[device 1]\ncapturefile=logic-1\ntotal probes={len(names)}\nsamplerate={rate}\n"
                   + "".join(f"probe{i + 1}={n}\n" for i, n in enumerate(names)) + f"unitsize={unit}\n")
        half = len(raw) // unit // 2 * unit
        z.writestr("logic-1-1", bytes(raw[:half]))
        z.writestr("logic-1-2", bytes(raw[half:]))


def drawn(rng, n):
    return [v for _ in range(n) for v in [rng.getrandbits(1)] * rng.randint(1, 5)][:n]


@pytest.mark.parametrize("unit", (1, 2))
def test_reading_a_recording(tmp_path, unit):
    rng = random.Random(unit)
    have = {n: drawn(rng, 500) for n in "abcdefgh"}
    write(tmp_path / "x.sr", have, "2 MHz", unit)
    r = Recording(str(tmp_path / "x.sr"), ("c", "", "~h"))
    assert (r.rate, r.samples, r.turn) == (2e6, 500, 4)
    ends = [s for s, _ in r.runs[1:]] + [500]
    levels = [v for (s, v), e in zip(r.runs, ends) for _ in range(e - s)]
    assert levels == [c | h << 2 for c, h in zip(have["c"], have["h"])]
    assert all(a[1] != b[1] for a, b in zip(r.runs, r.runs[1:]))
    cut = Recording(str(tmp_path / "x.sr"), ("c",), edges=20)
    assert len(cut.runs) == 20 and [v for v in have["c"][:cut.samples]].count(1) == sum(e - s for (s, v), e in zip(cut.runs, [s for s, _ in cut.runs[1:]] + [cut.samples]) if v)


@pytest.mark.skipif(not sigrok.available(), reason="apt install sigrok-cli")
def test_made_up_recording(tmp_path):
    """Drawn bytes, a sender that is 1 % slow, 16 samples to a bit"""
    rng, line, said = random.Random(5), [1] * 200, [random.Random(5).randrange(256) for _ in range(40)]
    for v in said:
        for b in [0] + [v >> i & 1 for i in range(8)] + [1]:
            line += [b] * 16
        line += [1] * rng.choice((0, 3, 400))
    write(tmp_path / "x.sr", {"TX": line + [1] * 400}, f"{int(57600 * 16 * 0.99)} Hz")
    ours, theirs = wires.uart(Recording(str(tmp_path / "x.sr"), ("TX",)), "57600 8n1")
    assert ours == theirs == said


def test_three_looks_outvote_a_spike(tmp_path):
    """A spike of a 16th of a bit in every bit"""
    rng, said = random.Random(9), [random.Random(9).randrange(256) for _ in range(30)]
    line = [1] * 200
    for v in said:
        line += [0] * 16
        for b in [v >> i & 1 for i in range(8)]:
            at = rng.randrange(4, 13)
            line += [b] * at + [1 - b] + [b] * (15 - at)
        line += [1] * rng.choice((16, 400))
    write(tmp_path / "x.sr", {"TX": line + [1] * 400}, f"{57600 * 16} Hz")
    path = str(tmp_path / "x.sr")
    assert spikes.vote(Recording(path, ("TX",)), 57600) == said
    assert wires.uart(Recording(path, ("TX",)), "57600 8n1")[0] != said


@recordings
def test_recorded_spikes():
    r = spikes.results()
    assert len(r) == 16 and all(x[4] == x[1] for x in r)


class Wires:
    """An I2C bus, 10 samples to a quarter of a clock"""

    def __init__(self):
        self.scl, self.sda = [1] * 40, [1] * 40

    def put(self, scl, sda, n=10):
        self.scl += [scl] * n
        self.sda += [sda] * n

    def start(self):
        self.put(self.scl[-1], 1)
        self.put(1, 1, 20)
        self.put(1, 0)
        self.put(0, 0)

    def bit(self, v, then=()):
        """`then`: levels of the data line in the same clock"""
        for n in (0, 1, 1):
            self.put(n, v)
        for u in then:
            self.put(1, u)
        if not then or not then[-1]:
            self.put(0, then[-1] if then else v)

    def byte(self, v, ack, then=()):
        for i in range(7, -1, -1):
            self.bit(v >> i & 1)
        self.bit(ack, then)


@pytest.mark.skipif(not sigrok.available(), reason="apt install sigrok-cli")
def test_message_ends_in_the_acknowledges_clock(tmp_path):
    """As in the recordings of an ST and a Siemens memory and of a USB thermometer"""
    w = Wires()
    w.start()
    w.byte(0xA1, 0)
    w.byte(0x5C, 0, (1,))                       # STOP
    w.start()
    w.byte(0xA0, 1, (0, 1))                     # START, STOP; with the next START that is one S, for sigrok as well
    w.start()
    w.byte(0x44, 1, (0,))                       # START
    w.byte(0xA1, 0)
    w.byte(0x81, 1, (0,))
    w.byte(0xA0, 0)
    w.byte(0x12, 0)
    w.put(0, 0)
    w.put(1, 0)
    w.put(1, 1, 400)
    write(tmp_path / "x.sr", {"SCL": w.scl, "SDA": w.sda}, "16 MHz")
    ours, theirs = wires.i2c(Recording(str(tmp_path / "x.sr"), ("SCL", "SDA")), None)
    assert ours == theirs == ["S", "50R+", "5C+", "S", "50W-", "S", "22W-", "S", "50R+", "81-", "S", "50W+", "12+"]


@recordings
@pytest.mark.parametrize("name", CHOSEN)
def test_recording(name):
    jobs = [j for _, jobs in wires.KINDS.values() for j in jobs() if j.path.startswith(name)]
    assert jobs
    for job in jobs:
        _, ours, theirs, _ = wires.one(job)
        assert ours is not None and len(theirs) >= 1, theirs
        d = wires.differences(ours, theirs)
        assert not d or len(d) == 1 and d[0][3] >= len(theirs) - 2, (job, d[:3])


@recordings
def test_damage_is_noticed():
    jobs = [j for _, jobs in wires.KINDS.values() for j in jobs() if any(j.path.startswith(n) for n in CHOSEN)]
    assert sum(bool(wires.differences(*wires.damaged(j)[1:3])) for j in jobs) >= len(jobs) * 3 // 4
