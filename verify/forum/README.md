# Protocols that strangers worked out

Ten devices whose wires have no public data sheet: an e-bike, washing machines, three makes of air conditioner, a printer's buttons, a tool
battery, a car's seat fan, a treadmill and one that its owner does not name. People took them apart, wrote what they saw in forums and READMEs, and
posted recordings. `recordings.py` holds those messages as posted, with their sources.

- **The checksum is the witness.** If one formula fits every recorded message, the text was read rightly. All 66 messages of the five devices with a checksum fit.
- **The recordings know more than the text.** See the table.
- **The chip plays both ends.** It hears each recording from a device whose clock is up to 1.5 % off and whose edges move by up to 3 % of a bit, and says whether
  the message is whole; then it sends the same message and an independent reader has to find it on the wire.
- **Two real parts.** As a washing machine's board it acknowledges what is meant for it, repeats up to three times what nobody acknowledges, and stays silent for the rest.
  As the e-bike's display and as its motor it answers questions; the recorded answer has to come out byte for byte.
- **Control.** `--spoil` damages one or two bits of every message.

| What the text leaves open or gets wrong | What the recordings say |
|---|---|
| E-bike: "the last byte is a CRC" | x^8+x^7+x^2+1, low bit first, register 07 before the leading 10: the only CRC of 8 bits that fits all 31 |
| E-bike: 10 is doubled inside a message. The checksum too? | the one recorded checksum of 10 stands there once, but the README does not say whether its messages are shown raw. The program takes both, and waits a byte before it answers such a message |
| Washing machine: a second site (industrialmonitordirect.com) leaves the first bytes out of the CRC and sends the low byte first | the CRC covers everything, high byte first; that site's own example says so too |
| Air conditioner XYE: "255 - sum(data) % 256 + 1", of which bytes? | all but the first, AA, and the last, 55 |
| Air conditioner LG: is the sum cut to 8 bits before the XOR? | yes |
| Air conditioner S1S2: what does the length count? | one byte less than what follows it, without the CRC |
| Treadmill: one poster says the pause is constant, one the whole bit is | no recording; the receiver takes both |

    python forum/recordings.py --find       # the checksums, and the search for the e-bike's
    python forum/play.py                    # all ten, two minutes; or names, --seeds N, --spoil
    python -m pytest forum

What this does not show: the levels (12 or 24 V on some), the real devices' timing beyond what was posted, or that the devices would accept the chip: nobody here owns one.
LG's 104 bits a second are played 20 times too fast. Fan and treadmill have no complete recorded message, so theirs are made up; so are most bytes of the printer.
Where the silence between two messages is not in the text, the chip expects two byte times.
