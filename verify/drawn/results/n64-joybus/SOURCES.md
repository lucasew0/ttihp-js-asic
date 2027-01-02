# Sources

The pages were read on 2027-01-02 through a web tool that gives back extracts, in part from stored copies, and not the pages themselves. Pictures could not be seen.

| Source | Used for |
|---|---|
| `entry.json` of this folder | the scope; 0 = 3 us low and 1 us high, 1 = 1 us low and 3 us high; answers to 00h, FFh, 01h; silence for 55h and incomplete bytes; ready after 100 us high |
| [N64brew wiki, Joybus Protocol](https://n64brew.dev/wiki/Joybus_Protocol) (also [revision 4327](https://n64brew.dev/wiki/Joybus_Protocol?oldid=4327)), the source named in the entry; reverse engineered, there is no public official one | bits and controller's stop bit 4 us, console's stop bit 3 us; 05 00 02 without a pak; FFh = reset and info; stick in two's complement, buttons 1 when pressed; about 62.5 us as the limit for the answer to pak commands. Its pictures (shape of the stop bits, order of the buttons) could not be seen |
| [joybus-pio, n64_definitions.h](https://raw.githubusercontent.com/JonnyHaystack/joybus-pio/master/include/n64_definitions.h), [joybus.pio](https://raw.githubusercontent.com/JonnyHaystack/joybus-pio/master/src/joybus.pio), [N64Console.cpp](https://raw.githubusercontent.com/JonnyHaystack/joybus-pio/master/src/N64Console.cpp) | the order of the buttons; command values; an independent device that waits for the stop bit, and for a while after a wrong command. It sends its own stop bit only 1 us low |
| [Cornell ECE 4760 project, 2002](https://people.ece.cornell.edu/land/courses/ece4760/FinalProjects/s2002/jew17/lld.html) | the order of the buttons once more; the answer comes about 2 us after the command, with much jitter |
| [BitBuilt, GameCube controller timing](https://bitbuilt.net/forums/threads/gamecube-controller-protocol-timing-information-detailed.4672/latest) | measured on the sister protocol: the controller's stop bit is 2.08 us low, its bits 1.08 to 1.13 and 3.08 to 3.13 us low. The console's figures there are for the GameCube (200 kHz) and were not used |
| [OpenGCC wiki](https://github-wiki-see.page/m/ZadenRB/OpenGCC_Firmware/wiki/The-Joybus-Protocol), [consoleprotocols](https://www.sites.google.com/site/consoleprotocols/home/nintendo-joy-bus-documentation), [N64 library for Arduino](https://code.moparisthebest.com/mirror/arduino-n64-controller-library/src/tag/0.1.1/src/N64Interface.cpp) | comparison of the bit times |

# Decided here

- **Controller's stop bit: 2 us low.** The N64brew text says only that it is 4 us long. The 2 us come from the GameCube measurement and from memory of the N64brew picture. Sources disagree: OpenGCC gives a third of 4 us, and joybus-pio sends 1 us.
- **Tolerances: 0.25 us** on every low time and on the bit period, for both ends. No source gives any.
- **Start of the answer: 1.5 to 10 us** after the rising edge of the console's stop bit. The entry says "within a few microseconds". The nominal stop bit ends 2 us after that edge, and that is also about what was measured; 0.5 us less is allowed. The wiki's 62.5 us are for pak commands.
- **Complete means nine low pulses.** On the wire, seven bits and a stop bit are the same as eight bits without one, so only the ninth pulse tells. Hence eight bits without a stop bit get no answer either.
- **Every command but 00h, 01h and FFh is unknown**, as in the entry. The entry names 55h as the test; the judge sends 55h in every run of that scenario, and two others, often a known command with one wrong bit. 02h and 03h are never sent, because a real controller knows them.
- **FFh changes nothing in the state.** In a real controller it makes the stick's present position the centre; here the host gives the position after any such correction.
- **L + R + Start** sets the reset bit in a real controller and clears Start. That is left to the host; the bit is always 0 here.
- **All zeros before the first `set_state`**; the host gives commands only while the line is at rest.
- **The console's pause is 100.2 us at least**, so that a chip that sees the wire 40 ns late still finds its 100 us.

# Left out by the test

- Pak commands 02h and 03h, EEPROM and clock commands, a pak being put in or taken out (05 00 01), and all CRCs: outside the role.
- Messages longer than one byte, a console that talks during an answer, a line held low for long, glitches, and bits outside the limits.
- `set_state` while a message is under way.
- Voltages, and the slow rising edge of a real pull-up.
- What the chip does if a message comes less than 100.2 us after the last edge.
