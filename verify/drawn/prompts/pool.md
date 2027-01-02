Write the pool of protocols for a public test of a chip: a **protocol emulator**, which can be programmed to take part in protocols on digital wires. Protocols will be drawn from your pool by a public random number. For each one drawn
a programmer who has never seen the chip gets a description of the protocol and has to make the chip speak it. You don't know the chip, and that is intended: the pool must not favour it. Do not try to find out more about it.

Make **48 two-way** protocols (both ends send, or one has to answer, acknowledge or wait for the other) and **16 one-way** ones (one sends, one listens). Use real protocols of all sorts of fields: sensors, displays, memories, debug and
programming ports, games, cars, aircraft, railways, factories, buildings, audio, meters, radio remotes, old computers, telecoms, smart cards. Don't choose easy ones and don't choose hard ones: go for what engineers really meet, and a spread.
No two entries may be near copies of each other (at most three that are mainly "bytes over a UART with a checksum", at most three that are mainly "SPI to one particular part").

Every entry must meet these conditions. They come from the test bench and the size of the chip, and will be published:

1. It is a real protocol with a public description that gives its timing and its bits (standard, data sheet, application note, well-known reverse-engineered documentation).
2. Digital levels. If it normally has a transceiver, a carrier or a differential pair, take the logic side of it.
3. At most 8 wires that both ends drive, and besides them at most 6 that only the chip drives and 5 that only the other end drives, whichever end the chip plays.
4. At the speed you name, no two edges on a wire are meant to come closer than 50 ns. Name a speed that the protocol is really used at, the usual one, not its slowest.
5. A complete, useful exchange takes at most 300 ms, and no message is longer than 256 bytes.
6. It is none of these, which the chip has spoken before, nor a near copy or a variant of one:
{EXCLUDED}

Check facts that you are not sure of on the web.

For each entry write one JSON object:

- `id`: short, lowercase, unique
- `name`
- `kind`: `"two-way"` or `"one-way"`
- `what`: one sentence, what it is and where it is used
- `source`: the public description (title, number, publisher; a URL if you know one that works)
- `wires`: names and who drives each
- `speed`: the speed or the times to be tested
- `roles`: an object with two entries. Two-way: `controller` and `device`. One-way: `sender` and `receiver`. For each role one or two sentences that say what the chip has to do in that role, as the **smallest thing that an engineer would call
  "it speaks this protocol"**, including what the protocol demands for errors and for messages that are meant for somebody else. Be definite (which commands, which frame types, which check bits), because the test's author will have to keep to it.

Write `{DIR}/pool.json` (a list, sorted by id) and check with a script of your own that it has 48 and 16 entries, unique ids and all fields. Your answer: one line on the counts, and the entries you are least sure about.
