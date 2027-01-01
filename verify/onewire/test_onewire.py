"""The 1-Wire oracle: the DS18B20 slave, the Dallas CRC-8 and the timing judge agree with a reference
master, and each control fails. The chip's bit-engine PHY, built next, will replace the reference master
and be judged by exactly these pieces. (This fire builds and proves the oracle; no chip yet.)"""

import ow

ROM = [0x28, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66]
ROM.append(ow.crc8(ROM))
SCRATCH = [0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10]
SCRATCH.append(ow.crc8(SCRATCH))


def read_rom(**mk):
    s = ow.Slave(ROM)
    m = ow.Master(**mk)
    m.reset()
    m.write_byte(0x33)
    for _ in range(8):
        m.read_byte()
    out, pres = m.run(s)
    return out, pres, m


# --- the CRC-8 is the real Dallas/Maxim one ------------------------------------------------------------

def test_crc8_of_a_whole_valid_rom_is_zero():
    assert ow.crc8(ROM) == 0 and ow.crc8(SCRATCH) == 0

def test_crc8_matches_a_known_vector():
    # the classic DS18B20 data-sheet example: CRC-8 of 0x02,0x1C,0xB8,0x01,0x00,0x00,0x00 is 0xA2
    assert ow.crc8([0x02, 0x1C, 0xB8, 0x01, 0x00, 0x00, 0x00]) == 0xA2


# --- a good master reads the ROM back, with a valid CRC and a presence pulse ---------------------------

def test_read_rom_round_trip():
    out, pres, _ = read_rom()
    assert pres is True
    assert out == ROM
    assert ow.crc8(out) == 0

def test_skip_rom_then_read_scratchpad():
    s = ow.Slave(ROM, scratchpad=SCRATCH)
    m = ow.Master()
    m.reset(); m.write_byte(0xCC); m.write_byte(0xBE)
    for _ in range(9):
        m.read_byte()
    out, pres = m.run(s)
    assert pres is True and out == SCRATCH and ow.crc8(out) == 0


# --- controls: each breaks the read ---------------------------------------------------------------------

def test_absent_device_gives_no_presence():
    s = ow.Slave(ROM, present=False)
    m = ow.Master(); m.reset()
    _, pres = m.run(s)
    assert pres is False

def test_a_too_short_reset_misses_the_presence_pulse():
    # below the 480 us minimum the slave does not treat it as a reset, so no presence and no command
    out, pres, _ = read_rom(reset_low=420)
    assert pres is False
    assert out != ROM

def test_sampling_a_read_bit_too_late_reads_wrong():
    # a slave sending a 0 releases ~30 us in; sampling at 40 us reads every bit as 1
    out, pres, _ = read_rom(read_sample=40)
    assert pres is True               # the reset still worked
    assert out != ROM and ow.crc8(out) != 0


# --- the timing judge holds the fixed standard-speed windows -------------------------------------------

def test_the_judge_accepts_a_good_master():
    _, _, m = read_rom()
    assert ow.judge(m.trace) == []

def test_the_judge_rejects_an_out_of_window_low():
    # a 30 us low is neither a reset, a write-0 (>=60) nor a write-1/read (<=15)
    trace = [(t, 100 <= t < 130) for t in range(260)]
    bad = ow.judge(trace)
    assert bad and "30 us" in bad[0]

def test_the_judge_accepts_a_reset_and_a_write_zero():
    # a 480 us reset low then a 65 us write-0 low: both legal
    trace = [(t, t < 480 or 500 <= t < 565) for t in range(600)]
    assert ow.judge(trace) == []
