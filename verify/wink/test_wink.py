"""The NEC oracle: frames round-trip through the gated carrier and back, the timing judge passes a clean
frame, and three out-of-spec waveforms (wrong carrier, a gap that is neither a 0 nor a 1, a short leader)
are each refused -- so the judge and the receiver can fail."""

import pytest

import nec


FRAMES = [(0x00, 0xAD), (0x04, 0x05), (0xFF, 0x00), (0x1C, 0xE7), (0x55, 0xAA)]


@pytest.mark.parametrize("addr,cmd", FRAMES)
def test_bits_round_trip(addr, cmd):
    assert nec.decode(nec.build_frame(addr, cmd)) == (addr, cmd)


def test_decode_rejects_a_broken_complement():
    bits = nec.build_frame(0x12, 0x34)
    bits[8] ^= 1                                  # corrupt one bit of ~address
    assert nec.decode(bits) is None


@pytest.mark.parametrize("addr,cmd", FRAMES)
def test_full_chain_transmit_then_receive(addr, cmd):
    samples = nec.modulate(nec.segments(nec.build_frame(addr, cmd)))
    assert nec.Receiver().receive(samples) == (addr, cmd)


@pytest.mark.parametrize("addr,cmd", FRAMES)
def test_judge_passes_a_clean_frame(addr, cmd):
    samples = nec.modulate(nec.segments(nec.build_frame(addr, cmd)))
    assert nec.judge(samples) == []


def test_control_wrong_carrier_frequency():
    # drive the carrier at 30 kHz instead of 38 kHz -> the judge must object
    samples = nec.modulate(nec.segments(nec.build_frame(0x04, 0x05)), fc=30000.0)
    assert any("carrier" in c for c in nec.judge(samples))


def test_control_a_gap_that_is_neither_zero_nor_one():
    segs = nec.segments(nec.build_frame(0x04, 0x05))
    # segs[3] is the first bit's space; make it 1125 us, between a 0 (562) and a 1 (1687)
    assert segs[3][0] is False
    segs[3] = (False, 1125.0)
    samples = nec.modulate(segs)
    assert nec.Receiver().receive(samples) is None
    assert any("neither a 0 nor a 1" in c for c in nec.judge(samples))


def test_control_a_short_leader():
    segs = nec.segments(nec.build_frame(0x04, 0x05))
    segs[0] = (True, 5000.0)                       # 5 ms leader, not 9 ms
    samples = nec.modulate(segs)
    assert nec.Receiver().receive(samples) is None
    assert any("leader" in c for c in nec.judge(samples))


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
