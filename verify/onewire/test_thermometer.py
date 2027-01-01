"""The chip finds all thermometers on one wire and writes their degrees, with sensors that use all the freedom the data sheet
leaves them, and with a judge that knows every limit of the master. The judge and the sensors notice planted mistakes."""

import importlib.util
import os
import random

import pytest
import sensors as S
import thermometer as T

MS = 60000
HERE = os.path.dirname(os.path.abspath(__file__))


def until(text, bus, n, limit=400):
    """Go on until `n` more lines have come, or for `limit` ms."""
    n += len(lines(text))
    end = bus.b.n + limit * MS
    while bus.b.n < end and len(lines(text)) < n:
        bus.run(2 * MS)


def room(sensors, n, rise=60, limit=400, **k):
    """The chip with these sensors until `n` lines have come: the text, the wire"""
    b = T.start(**k)
    text, bus = T.Reader(b), S.Bus(b, sensors, rise=rise)
    until(text, bus, n, limit)
    return text, bus


def lines(reader):
    return reader.text().split("\r\n")[:-1]


def degrees(r):
    return r.choice((r.randint(-880, 2000), r.randint(-16, 16), -880, 2000, 0, -1))


def some(r, n):
    """n sensors with random numbers, half of the time numbers that differ in one or two bits only"""
    first, out = r.getrandbits(48), {}
    near = r.random() < 0.5
    while len(out) < n:
        k = first ^ 1 << r.randrange(48) ^ (1 << r.randrange(48) if r.random() < 0.5 else 0) if near and out else r.getrandbits(48)
        out[k] = S.Sensor(k, degrees(r), r)
    return list(out.values())


@pytest.mark.parametrize("seed", range(12))
def test_every_sensor_is_found_and_read(seed):
    r = random.Random(f"room {seed}")
    sensors = some(r, seed % 8 + 1)
    text, bus = room(sensors, len(sensors), rise=r.randint(0, 120))
    got, want = lines(text), sorted(T.expected(x) for x in sensors)
    assert sorted(got[:len(want)]) == want
    assert not bus.bad


# the table of the data sheet
TABLE = {0x07D0: "+125.0000", 0x0550: "+85.0000", 0x0191: "+25.0625", 0x00A2: "+10.1250", 0x0008: "+0.5000", 0: "+0.0000",
         0xFFF8: "-0.5000", 0xFF5E: "-10.1250", 0xFE6F: "-25.0625", 0xFC90: "-55.0000"}


@pytest.mark.parametrize("raw", TABLE)
def test_the_table_of_the_data_sheet(raw):
    text, _ = room([S.Sensor(0x0000055ABCDE, raw - 65536 if raw > 32767 else raw)], 1)
    assert lines(text)[0] == f"28-0000055ABCDE {TABLE[raw]}"


def test_the_number_of_the_application_note():
    assert S.rom_of(0x1B81C, family=2) == [0x02, 0x1C, 0xB8, 0x01, 0, 0, 0, 0xA2]


def test_the_degrees_follow_and_sensors_come_and_go():
    a, c = S.Sensor(1, 320), S.Sensor(2, 400)
    c.here = False
    b = T.start()
    text, bus = T.Reader(b), S.Bus(b, [a, c], rise=60)
    until(text, bus, 1)
    a.degrees, c.here = 321, True
    until(text, bus, 3)
    a.here = False
    until(text, bus, 3)
    a.here = c.here = False
    until(text, bus, 4)
    got = lines(text)
    assert got[0] == "28-000000000001 +20.0000"
    for x in ("28-000000000001 +20.0625", "28-000000000002 +25.0000"):
        assert x in got
    assert got[-1] == "nobody" and got.index("nobody") > got.index("28-000000000002 +25.0000")
    assert not bus.bad


def test_it_waits_as_long_as_the_slowest_sensor():
    sensors = [S.Sensor(1, 320, conversion=5000), S.Sensor(2, 400, conversion=750000)]
    text, _ = room(sensors, 2, limit=900)
    assert sorted(lines(text)[:2]) == ["28-000000000001 +20.0000", "28-000000000002 +25.0000"]


@pytest.mark.parametrize("wrong", (1, 0x80))
def test_a_wrong_checksum_is_no_temperature(wrong):
    good, broken = S.Sensor(3, 320), S.Sensor(4, 400)
    broken.wrong = wrong
    text, _ = room([good, broken], 2)
    assert sorted(lines(text)[:2]) == ["28-000000000003 +20.0000", "28-000000000004 ?"]


@pytest.mark.parametrize("when", (0, 9, 20, 25, 30))
def test_a_wire_held_down_is_no_temperature(when):
    """A short circuit, from the beginning or in the middle of the work: never a temperature, and afterwards all is well again."""
    a = S.Sensor(5, 320)
    b = T.start()
    text, bus = T.Reader(b), S.Bus(b, [a], rise=60)
    bus.run(when * MS)
    a.low = (b.n, b.n + 200 * MS)
    a.edge = lambda t, level: None
    bus.run(200 * MS)
    del a.edge
    bus.run(100 * MS)
    got = lines(text)
    assert got[-1] == "28-000000000005 +20.0000" and (when or "nobody" in got)      # while it measures, the chip waits for 0.9 s
    assert set(got) <= {"nobody", "28-000000000005 ?", "28-000000000005 +20.0000"}


FAULTS = {
    "too little time after the reset": ("        jmp y-- quiet  ", "        nop            "),
    "a reset of 325 us": ("        ld y 7\ndown", "        ld y 4\ndown"),
    "the wire not let go for a 1": ("out l0 tsr [7]", "out l0 0 [7]"),
    "pulled for 17 us before a 1": ("set l0=0 [2]  ", "set l0=0 [7]\n        nop [7]"),
    "a 0 of 44 us": ("        ld x 50\n", "        ld x 28\n"),
    "a 0 of 141 us": ("        ld x 50\n", "        ld x 63\n        nop [7]\nmore:   jmp x-- more\n        ld x 51\n"),
    "no rest behind a slot": ("set l0=1 [5]            ; 65", "nop                     ; 65"),
    "looks at the bit too late": ("        nop [1]\n        in l0                   ; 13", "        nop [7]\n        nop [7]\n        in l0                   ; 13"),
    "looks for sensors too early": ("        ld x 64\nthere", "        ld x 20\nthere"),
    "looks for sensors too late": ("        ld x 64\nthere", "        ld y 3\nmore:   ld x 63\nm:      jmp x-- m\n        jmp y-- more\nthere"),
}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_mistake_in_the_slots_is_noticed(fault):
    old, new = FAULTS[fault]
    assert T.SLOTS.count(old) == 1
    for seed in range(4):
        r = random.Random(f"fault {seed}")
        x = S.Sensor(r.getrandbits(48), 375, r)
        text, bus = room([x], 1, limit=60, slots=T.SLOTS.replace(old, new))
        if bus.bad or lines(text)[:1] != [T.expected(x)]:
            return
    raise AssertionError("not noticed")


THOUGHTS = {
    "the search never turns at the last fork": ("        beq one                 ; here", "        beq zero                ; here"),
    "the search forgets the forks before": ("        bne one\nzero", "        nop\nzero"),
    "the checksum is not looked at": ("        cmpi r5, 0\n        beq good\n", "        b good\n"),
    "the sign is forgotten": ("        bpl plus\n", "        b plus\n"),
    "all sensors answer at once": ("        ldi r3, 0x55\n", "        ldi r3, 0xCC\n"),
    "it doesn't wait for the measuring": ("        li r4, WAIT\n", "        li r4, 5\n"),
}


@pytest.mark.parametrize("fault", list(THOUGHTS))
def test_a_mistake_in_the_program_is_noticed(fault):
    old, new = THOUGHTS[fault]
    assert T.PROGRAM.count(old) == 1
    r = random.Random("thoughts")
    sensors = [S.Sensor(k, d, r, conversion=40000) for k, d in ((8, 320), (9, -162), (13, -1), (1 << 47, 400))]
    sensors[1].wrong = 1
    text, _ = room(sensors, 4, limit=200, text=T.PROGRAM.replace(old, new))
    want = sorted([T.expected(x) for x in sensors if not x.wrong] + ["28-000000000009 ?"])
    assert sorted(lines(text)[:4]) != want


def test_the_same_room_without_a_mistake():
    r = random.Random("thoughts")
    sensors = [S.Sensor(k, d, r, conversion=40000) for k, d in ((8, 320), (9, -162), (13, -1), (1 << 47, 400))]
    sensors[1].wrong = 1
    text, bus = room(sensors, 4)
    assert sorted(lines(text)[:4]) == sorted([T.expected(x) for x in sensors if not x.wrong] + ["28-000000000009 ?"]) and not bus.bad


def read_rom(sensor, program):
    """wire.py's one engine with a strict sensor: the eight bytes, and the judge's complaints"""
    b = T.Board(T.CHIP, T.TOP, uio_in=0xFF, ena=1)
    b.setup_engine(0, T.basm(program), 60, T.R.shift_cfg(autopull=False), 0, T.R.lane_cfg({0: {"od", "oe"}}), lanein0=T.R.lane_in(0))
    b.write(T.R.glob(T.R.G_PINSEL), [T.R.pinsel(0, 0)])
    b.write(T.R.eng(0, T.R.E_TXFIFO), [0x33])
    bus, got = S.Bus(b, [sensor], rise=60), []
    b.write(T.R.glob(T.R.G_CTRL), [1])
    for _ in range(40):
        bus.run(10000)
        while b.read(T.R.eng(0, T.R.E_STATUS)) >> 5 & 1:
            got.append(b.read(T.R.eng(0, T.R.E_RXFIFO)) & 255)
    return got[1:9], bus.bad


def test_wire_py_begins_too_early_for_some_sensors():
    """It starts its first slot 202 us after the reset. The data sheet gives the sensors 480."""
    spec = importlib.util.spec_from_file_location("onewire_wire", os.path.join(HERE, "wire.py"))
    spec.loader.exec_module(wire := importlib.util.module_from_spec(spec))
    got = [read_rom(x, wire.PHY) == (x.rom, []) for x in (S.Sensor(7, 0, random.Random(k)) for k in range(6))]
    assert not any(got)
