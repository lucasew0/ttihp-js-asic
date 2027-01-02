# Sources, decisions, and what is left out

## Used

Read on the web on 2027-01-02, through a fetching tool that answers with quotations and short summaries of a page, not with the page itself:

- **US patent 5,297,181** (Alesis), https://patents.google.com/patent/US5297181A/en, the official source: 256 channel bits for each sample period, 12.288 MHz at 48 kHz; "The frame begins with a 10-bit sync word consisting of 10 consecutive zeros", a terminating 1, "4 user bits followed by 8*24 digital audio sample bits (192 bits)"; ones are transitions, zeros are none (NRZI). On jitter: at most half a clock period for data and clock together.
- **Wikipedia, ADAT Lightpipe**, https://en.wikipedia.org/wiki/ADAT_Lightpipe: the same frame, a 1 after each group of four bits, and the names of the user bits (0 timecode, 1 MIDI, 2 S/MUX, 3 reserved and 0).
- **NTi Audio, ADAT Format Interface**, https://caltron.sg/wp-content/uploads/2025/12/NTI-TN-ADAT-Format-Interface.pdf: timecode and MIDI use "the first two user bits"; the samples of the eight channels follow one another.
- **Alesis AL1401A** and **Coolaudio V1402** data sheets, https://dtsheet.com/doc/470758/etc-al1401 and https://www.coolaudio.com/docs/COOLAUDIO_V1402_DATASHEET.pdf: USER0 timecode, USER1 MIDI; a receiver takes 30 to 55 kHz. No jitter limits for the optical signal.
- **XMOS lib_adat**, https://www.xmos.com/documentation/XM-015136-UG/html/doc/rst/lib_adat.html (and its PDF): eight samples and four user bits per frame. Nothing on the order of bits.
- `entry.json`: the scope, and the order "most significant first". The source code below confirms it.

Added by the later check (2027-01-02), read as source code from GitHub:

- **Order of the user bits: U3 first, U0 last**, most significant bit first like the samples. First this page had U0 first, which was wrong. XMOS lib_adat, `adat_tx_port.xc` and `adat_tx.xc`: the S/MUX flag, user bit 2, goes out as the second of the four (0, 1, 0, 0). hansfbaier/adat-core, `transmitter.py`: the same order. AkiyukiOkayasu/gndless-adat-veryl, `ADAT-SPEC.md` and `CHANGELOG.md`: "U3 first, U0 last", and a logic analyser on an RME Babyface Pro at 96 kHz showed 0, 1, 0, 0.
- The same three also send the samples most significant bit first and the channels in rising order.

The patent's text was quoted in extracts only. No figure of the patent was seen.

## Decided where the sources are silent

- **Rate +-1000 ppm.** No source gives a number for a sender. It is the figure of IEC 60958 for ordinary (level II) equipment, which I know from memory and did not look up. Receivers take far more.
- **Edges within 12 ns of an even grid** (0.15 of a cell). The patent's half a cell is the limit for sender, fibre and receiver together; this leaves most of it to the others. A sender that puts each edge on the nearest or next step of a 60 MHz clock stays within +-8.4 ns.
- **Rest low**, and the stream only after `start`, within 200 us, beginning with a whole frame and row 0. The protocol knows no rest: a real sender sends from power-up. The test needs a beginning that it can recognise.
- **Table of 1 to 4 rows**, the same number for all channels; the same user bits in all frames (the scope speaks of a table for the samples only); contents can be replaced before `start` but not in a running stream; no `stop`. Each command takes 5 ms at most.
- **Any value in the user bits**, also U3 = 1, although U3 is reserved in real equipment: here they are only contents.

## Left out

- 44.1 kHz and other rates, varispeed, a sender that follows an external word clock.
- S/MUX (96 and 192 kHz) and the meaning of timecode and MIDI in the user bits.
- New contents, other user bits or a stop while the stream runs; a second `start`.
- Optical power, rise and fall times, pulse distortion of the transmitter.
- Streams longer than 600 frames (12.5 ms).
- The partner of a sender only listens, so there is no speed or pause of a partner to vary. What varies is the contents, the number of rows, the order and pauses of the commands, and the length of listening.

## The test's own margins

- The judge looks for the best even grid itself, for all edges of a run together, so neither the phase nor the rate has to be known to it. It allows 0.05 ns more than the 12 ns, for rounding.
- `reference.py` draws its clock anew for each run: steps of 8.33 ns, or edges up to 11.8 ns off at up to +-950 ppm, or an even but wrong rate up to +-950 ppm.
- `check.py` runs everything; the files in `wrong/` are copies of `reference.py` with one mistake each, named in their first line.
