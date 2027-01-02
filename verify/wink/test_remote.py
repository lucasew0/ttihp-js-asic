"""The chip as an NEC IR remote: frames it drives decode correctly through the independent receiver and
pass the timing judge; and three faults each break it -- a carrier off 38 kHz, a 1 sent with a 0's short
gap, and a cut-short leader."""

import pytest

import nec
import remote

FRAMES = [(0x04, 0x05), (0x00, 0xAD), (0xFF, 0x00), (0x55, 0xAA), (0x1C, 0xE7), (0x12, 0x34), (0x80, 0x7F)]


@pytest.mark.parametrize("addr,cmd", FRAMES)
def test_the_chip_sends_a_decodable_nec_frame(addr, cmd):
    got, wave = remote.receive(addr, cmd)
    assert got == (addr, cmd)                       # the independent receiver reads back exactly what we sent


@pytest.mark.parametrize("addr,cmd", FRAMES)
def test_the_waveform_passes_the_timing_judge(addr, cmd):
    _, wave = remote.receive(addr, cmd)
    assert nec.judge(wave, remote.US_TICK) == []


def test_the_address_and_command_complements_are_really_sent():
    # prove the frame carries the inverted bytes, not just any 32 bits the receiver happens to accept
    _, wave = remote.receive(0xAB, 0xCD)
    bits = nec.Receiver(remote.US_TICK).to_bits(nec.Receiver(remote.US_TICK).demod(wave))
    assert bits == nec.build_frame(0xAB, 0xCD)


def test_control_a_carrier_off_38_khz():
    # a shorter half period -> the carrier is too fast; the judge must object even though the bits may still decode
    _, wave = remote.receive(0x04, 0x05, half_delay=3)
    assert any("carrier" in c for c in nec.judge(wave, remote.US_TICK))


def test_control_a_one_sent_as_a_zero_gap():
    # if a 1's gap is no longer than a 0's, the bits can't be told apart -> the complement checks fail
    got, _ = remote.receive(0x04, 0x05, fault="flat_one")
    assert got != (0x04, 0x05)


def test_control_a_short_leader():
    got, wave = remote.receive(0x04, 0x05, fault="short_leader")
    assert got is None
    assert any("leader" in c for c in nec.judge(wave, remote.US_TICK))


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
