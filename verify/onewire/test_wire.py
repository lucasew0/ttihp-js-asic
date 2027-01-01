"""The chip is a 1-Wire master: one bit-engine, driven against the reactive DS18B20 slave over a shared
open-drain wire, resets the bus, sees the presence pulse, writes READ ROM and reads the 8 ROM bytes back
with a valid CRC-8; its waveform keeps the data-sheet slot windows. Each control fails."""

import ow
import pytest
import wire

ROMS = [
    [0x28, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66],
    [0x28, 0xAB, 0xCD, 0xEF, 0x01, 0x02, 0x03],
    [0x28, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],
]
ROMS = [r + [ow.crc8(r)] for r in ROMS]


@pytest.mark.parametrize("rom", ROMS)
def test_the_chip_reads_the_rom_with_a_good_crc(rom):
    presence, got, _ = wire.read_rom(ow.Slave(rom))
    assert presence == 0x00          # a device answered the reset
    assert got == rom
    assert ow.crc8(got) == 0


def test_the_master_waveform_keeps_the_datasheet_windows():
    _, got, wave = wire.read_rom(ow.Slave(ROMS[0]), trace=True)
    assert got == ROMS[0]
    assert ow.judge(wave) == []      # every low is a reset, a write-0, or a write-1/read


# --- controls ------------------------------------------------------------------------------------------

def test_an_absent_device_gives_no_presence():
    presence, got, _ = wire.read_rom(ow.Slave(ROMS[0], present=False))
    assert presence != 0x00          # nobody pulled the bus low after the reset
    assert got != ROMS[0]


# a too-short reset: the slave never treats it as a reset, so no presence and no command
SHORT_RESET = wire.PHY.replace(
    "set l0=0                ; pull the bus low for the reset\n        ld   y, 8",
    "set l0=0                ; pull the bus low for the reset\n        ld   y, 1")

def test_a_too_short_reset_is_caught():
    presence, got, _ = wire.read_rom(ow.Slave(ROMS[0]), program=SHORT_RESET)
    assert presence != 0x00
    assert got != ROMS[0]


# sampling a read bit too late: after the slave sending a 0 has released (~30 us), every bit reads 1
LATE_SAMPLE = wire.PHY.replace(
    "        set  l0=1 [3]           ; release, then sample at ~9 us\n        in   l0\n        ld   x, 50\nrh:     jmp  x-- rh             ; hold the slot to ~60 us",
    "        set  l0=1 [3]           ; release\n        ld   x, 50\nrh:     jmp  x-- rh             ; hold, THEN sample far too late (control)\n        in   l0")

def test_sampling_a_read_bit_too_late_is_caught():
    presence, got, _ = wire.read_rom(ow.Slave(ROMS[0]), program=LATE_SAMPLE)
    assert presence == 0x00          # the reset still worked
    assert got != ROMS[0]
    assert ow.crc8(got) != 0
