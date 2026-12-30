# Every idea tried on Braavos, on one page

State: December 28, 2026. The number is the one of the section in [../verify/IDEAS.md](../verify/IDEAS.md), where the details and numbers are.

This branch is v0.1-merged with every idea that needs only programs or tests, and two small chip repairs (22 and 33). The other chip changes are not
applied; they are in `optional/`, made for v0.1-merged and the ideas with lower numbers that they name. `git apply --exclude='verify/IDEAS.md' --exclude='verify/README.md' FILE`
works on this branch for 8, 11, 14, 17, 38 and 42, and for 40 after 38 (19 and 23 are contained in 38; 6 became branch v0.1-half-clock). None of them has been chosen for the submission.

## Chip changes that work (none chosen yet)

| No. | Idea | What it gives | Cost |
|---|---|---|---|
| 6 | Pin edges on half clocks | finer timing; became the half-clock chip | see branch v0.1-half-clock |
| 8 | An outside clock sets the pace | SPI target receive 15 to 29.9 MHz; patch 24 makes it hardly needed | laid out locally |
| 11 | The chip says when it was late | every stretched frame flagged, none falsely | 0.8 % of an engine |
| 14 | The byte-engine fetches ahead | computed streams about 3 times as fast | 18 % of the byte-engine |
| 19, 23 | Feeder: words move without the byte-engine | memory jobs at 12, now 2 clocks a bit | about 3 % of the chip |
| 22 | Queues that repair themselves without reset | 14, now 72 of 72 tests after random power-up state | chip 0.5 % smaller |
| 33 | The checksum unit finds the flipped bit | a damaged message mended in at most 8 us | 0.8 % |
| 38 | Lookup: a received word is an address | a processor runs its program out of our chip | 1.1 % on top of 19 |
| 40 | Undo: a message counts only if its checksum is right | bad messages leave no trace, refused ones go again by themselves | 2.1 % on top of 38 |
| 42 | Twins: two engines do the same job and the chip compares them on every clock | every harmful flip in an engine noticed, wires let go in 2 clocks, the message sent again by itself | 1.0 %, and one engine per job |

## New abilities by program alone (they run on merged v0.1)

| No. | Idea |
|---|---|
| 24 and tuned-programs | SPI target receive at 26 MHz; fast made-up protocols 308, now 330 of 400 |
| 25 | A second, hidden message on wires already in use |
| 27 | Answering before the question is complete |
| 29 | A complete motion sensor at its full speed |
| 31 | Mending a damaged message with its own checksum |
| 32 | A real Linux takes the chip for a mouse |
| 34 | An ordinary debugger looks into the chip over two wires |
| 39 | A spare engine filters noise off the I2C wires |
| 41 | Ten devices without a data sheet, among them a stranger's e-bike |
| 44 | The chip knows the nodes of a car's CAN bus by their clocks and names an impostor (64 of 66 with clocks measured in real cars) |
| 47 | The translator that nobody wrote: a program learns two unknown devices, works out the go-between, and the chip plays it: no byte lost or doubled, also on a bad line, or a proof that it can't be done |
| 48 | One program plays a whole bus of up to 112 I2C devices at 1 MHz without holding the clock: it loads the device while its address is still arriving (without that: 600 kHz) |
| 50 | The chip feels what hangs on an I2C bus while others use it: it knows each device by how fast it answers, and notices a swapped one or a probe on the wires. Real recordings: no false alarm |
| 52 | Two chips that never speak the same protocol twice: a shared key draws a new wire format for every message (960 of them), next to a false message. Somebody on the wires can listen, but what he sends doesn't arrive (97 to 99 %), and nothing of it was believed |
| 54 | Any cable will do: plug four wires between two chips in any order; one may be broken, two may touch, one may be slow. The chips find out, run each wire as fast as it can take, and lose nothing when one is pulled while they talk (300 of 300 random cables). One wire is enough |
| 56 | LoRa without a radio: the chip switches one ordinary pin so exactly that an overtone near 900 MHz is a LoRa message. An independent receiver reads it, also in noise, about as well as from a perfect sender (short and middle symbol lengths). Simulation only |
| 58 | A device that brings its own driver: nobody loads anything into the chip. The first message on the wire is a lesson, the program for the device's own protocol, and from then on the two speak it. 640 random made-up protocols, taught over the wire only: exactly as many right as when a host that knows them loads the program (319 of 320; at the highest speeds 238 of 320), without the lesson none. Lessons with random or harmful content reach nothing but their own engine and wires |
| 60 | Chips that load and heal each other: a computer loads one chip, that chip loads the next one over its host port with everything it is itself, and so on. Closed into a ring no chip needs a computer any more, and each repairs the program of the next while all of them work. Any stored bit turned over: 800 of 800 rings well again (some bits could copy themselves with the mistake; repaired in 60b, now about 1 flip in 1,600 of the program, at a bad moment), while a chip alone keeps the damage in 97 of 200. A blank chip put into the ring becomes one of them in 3 to 7 ms. Copies of copies speak made-up protocols as well as the first chip. Without the rule "hand on nothing that you have not checked" a mistake can go round for ever |
| 62 | The chip tells your phone what it hears: one pin and a small speaker, and a free app that exists already shows on any phone what an unknown device has just said. No computer, radio or cable. As good as a perfect sender in noise; simulation only |
| 64 | Your phone answers: what somebody types on a phone reaches the chip as sound, through a microphone that gives one bit, and the chip says it to a device in the device's own protocol. Almost as good as the app's own decoder with the full sound, also in noise much louder than the phone; simulation only |
| 65 | The proof of 59 for the two phone programs (62 and 64): nothing that a microphone or a device can produce leads them out of their own places. Found on the way and repaired: 62 lost words when a device said 16 in one go; and the weak recipe for slow pulse-distance listeners from 61 |
| 66 | The chip knows how long its cable is, and says at which metre it was cut, from the echoes of its ordinary messages: one resistor and one more pin, beside any protocol; 102 of 102 made-up devices with long enough pulses, to 2.5 m; simulation only |
| 67 | The proof of 59 for the two programs that protect a line between chips (54 any cable, 52 never twice): nothing on the wires can lead them astray or change the keys; no fault found |
| 68 | A device brings its own driver (58), and the chip only believes the maker it knows: every lesson is signed, wrong ones change nothing and cost a pause; 238 of 238 forged lessons refused, 159 of 160 made-up devices right as before; simulation only |
| 69 | Does one accident in the chip open the lock of 68? Yes: one left out instruction or one of five bits, on the Verilog too. A stronger lock (the lesson stays under a veil that only the right signature lifts) let nobody in at 18.8 million single accidents |
| 70 | Both ways at once over a single wire: one chip sends one protocol while the other sends another, and both arrive (720 of 720 messages of 120 pairs of made-up protocols). Three resistors at each end; from the chiplet world (Eliyan); simulation only, and it depends on the real pins' input level |
| 71 | One accident must not let a stranger in, for the two chips that never speak the same protocol twice (52): every bit of the program turned over and every instruction left out. 14 of 8,704 let him in, none after a second check; the repaired program replaces the one of 52 |
| 72 | Any phone screen programs the chip: a web page flashes two squares, two ordinary LEDs at two pins see it, and 11 to 22 seconds later the chip speaks an unknown device's protocol (317 of 320 drivers arrive, then as good as loaded by a computer). Firmware only, simulation; the current of a real LED has to be measured. Good live demo; warn of the flashing |
| 73 | Does the signed-driver lock leak its secret through how long it takes to refuse a forgery? Idea 69 did (716 clocks longer when half the signature was right, so the halves could be found one after the other); repaired to compare both halves in one step, constant 13,291 clocks. The two chips of 52/71 do not have the leak. Tests in verify/whisper/ |
| 74 | One chip teaches another over a single wire: a chip that learned an unknown device's driver (58) puts the lesson back out on a pin as the very waveform a device would send, and a blank chip learns it and speaks the device, no computer. A's waveform equals idea 58's lesson cell for cell (40 of 40 drivers); a blank chip then speaks the device (30 of 30, three messages each); a chip handed no wire stays silent. Firmware only, simulation; engine 1 is borrowed while teaching. verify/pass/ |
| 75 | Does the chip find its way back after an accident on the wire while it learns its driver (idea 58)? Idea 53's question for the lesson receiver. Lost and added pulses at eight random places in each of thirty made-up drivers: it recovers (480 of 480; two accidents 20 of 20; an idle glitch 20 of 20), and a damaged lesson is never taken for a different driver (0; the CRC refuses it or it is harmless and identical). Control (an EAR that looks for the mark only once) learns a clean lesson and then recovers 0 of 24; it replaces a first control that proved nothing. Tests in verify/wayback/ |
| 76 | A clock-edge accident on the SWD port: the debugger's clock glitches so the target misses one SWCLK edge or sees one too many, which shifts the whole bit-framing until a line reset. Idea 53's question for a clock accident (patch 34 cut transfers short and flipped bits, not edges). It always finds its way back (92 of 92 lost/doubled edges recover after a proper line reset; a 40-one reset recovers 0 of 23), and the chip is the golden model clock for clock through the accident. The honest catch is SWD's own: a one-edge shift of a fixed register read passes the single parity bit about a third of the time (18 of 46, 14 of 46) and would be taken as good — the same values on the golden model, so the protocol's framing, not this chip; only a second read by the probe would show it. Tests in verify/openocd/ (glitch.py, test_glitch.py) |
| 77 | 8b/10b SerDes by program alone: the chip runs a real DC-balanced self-clocking SerDes line code (8b/10b, the code of PCIe/SATA/Gigabit Ethernet) on an ordinary pin. The byte-engine encodes a byte stream with running disparity from small SRAM tables; a bit-engine streams the symbols, comma-framed, onto uio5. The wire equals a Python codec bit for bit (random streams), is DC-balanced and never runs longer than five. The chip's tables come from that codec, so somebody else's codec (encdec8b10b) was asked too: it agrees in all 512 cases and reads the chip's line. No real 8b/10b hardware tried. Control: the same program without the disparity bits is badly unbalanced. Firmware only, simulation, 7.5 Mbit/s; the sender only. Inspired by TT26 "PCS Lite 8b10b SerDes"; 8b/10b is Widmer-Franaszek 1983. verify/serdes/ |
| 78 | One wrong clock edge on the JTAG port (idea 76's question). Lost or doubled at each of the 21 steps of a write: the chip answers like the model of the standard at every clock and five ones bring it back, 42 of 42; control with four ones: 10 of 16 states. If the reset itself loses an edge, five ones are not enough and six are. The surprise is the standard's: the reset passes UPDATE-DR, so it writes a half-shifted value into the register; a probe should write again after any accident. Dropped: sending the value twice in one scan. No chip fault. Tests in verify/openocd/ (tapglitch.py) |
| 79 | The chip receives 8b/10b by program alone, the other half of 77: one wire, no clock, no sign of where a symbol begins. It follows the line's edges, finds the comma, cuts and decodes without end, at 5 Mbit/s in simulation. Word for word what a strict model says: clean lines 60 of 60, sender 2 or 3 % off 240 of 240, a bit lost or added 300 of 300, five wrong bits 300 of 300, and it reads 77's sender. Control that looks for the comma only once stays lost after one lost bit. Up to the next comma many symbols are wrong without a mark, so a message needs its own checksum. Firmware only. verify/serdes/ (listen.py) |
| 80 | Is there an order that makes sense when host, byte-engine and bit-engines use the same queues, flags and run bits at once? The way databases are tested (linearizability, Jepsen). FOUND A CHIP FAULT in every version: a host start on the exact clock of the byte-engine's halt leaves it dead while it says it runs, until a stop or reset. A second one beside it: a start with reset on the clock before is lost. Way around both: write stop, then start. Repair: six lines, one flip-flop fewer, not put into the chip. Otherwise 1,200 random and 1,296 slid runs explained; four planted faults all found. verify/order/ |
| 81 | Two chips at the ends of a cable agree on the exact moment, although their crystals differ and nobody measured the cable. Each beats, counts when the other's beat arrives, they tell each other the counts, and one steers until they are equal (two-way time transfer as in IEEE 1588 and White Rabbit, here by program alone on ordinary pins). Simulation: 29 ns at worst over 24 random pairs, 0 to 2 ns on average, 0 to 100 m; it goes on alone when the cable is pulled, bears spikes, and feels the cable's length within 3 m. Control that ignores the cable is wrong by the cable's delay. verify/moment/ |
| 82 | Two things on the same clock must do what they do one after the other: the promise that hardware written in Bluespec gives by construction, here proved for our Verilog, for every state, without a model or expected values. The bit-engine, its queues and the checksum units keep it always. The byte-engine breaks it in exactly the two halt faults of 80, found here by themselves; with the repair in none. New rule for programs: never write your own start or stop bit. Eight of eight planted faults found. verify/atonce/ |
| 83 | Hold a phone to the chip and it opens a page with what an unknown device has just said: the chip listens to the device and at the same time plays an NFC tag, with a coil and a few parts at two pins. No app, no computer. In simulation, against a strict reader written from the standard: 215 of 215 made-up protocols (5 more refused beforehand, too fast to be heard for certain), never half a message while the device goes on talking, answers within 94 to 249 ns of their moment. A small chip has played a tag in software before (SimpleNFC, 2013); a real coil and phone have not been tried here. verify/nfc/ |
| 84 | Can a phone, a noisy field or the device break the NFC tag of 83? Found by asking: a phone pulled away in the 80 µs between its question and the answer left the chip deaf, and the next phone was told an old message (26 of 38 such pulls). Repaired with 7 words, now 38 of 38. Proved for every path and every input: the program writes, reads and jumps only where it may, and the tag's number and header can't be changed from outside. After noise and broken commands a proper phone is served 59 of 59 times. verify/harmless/tag_rules.py, verify/nfc/ |
| 85 | Eight devices on one wire that can't hear each other: no address, no turns, nobody listens before talking, and still every message is guaranteed to arrive within 32 ms. Each is shouted eight times, with pauses chosen so that two senders spoil at most one of each other's shouts; proved, and at the meanest starting moments 28 of 28 arrive, with seven shouts 0 of 28. The devices may speak any protocol. Known for radio since Massey and Mathys (1985). Simulation. verify/shout/ |
| 86 | A device pulled out in the middle of a word: is it understood when it comes back? In three of our programs (62, 83, 85) about half of the made-up devices were misunderstood for ever after one such accident, because nobody looked whether a message was finished. Repaired: a spare engine notices silence, and what is unfinished then is forgotten. A second, rarer weakness in the listener that all of them share is repaired too. Afterwards 60 of 60 fresh devices right from the first message on, and no good message is harmed. The chip is fine. verify/broken/ |
| 87 | Any old monitor with a VGA socket shows live what an unknown device says: the last seven messages, 60 pictures a second. No computer, no picture hardware, no picture memory; the chip draws while the beam runs and listens to the device meanwhile. A strict monitor in simulation checks every pulse and reads every letter: 112 trials with fresh made-up devices, all right, also with devices that never stop, that are unplugged in the middle of a word, and with noise. Fits the usual VGA board for Tiny Tapeout chips; no real monitor tried yet. verify/screen/ |

## Verification ideas we kept

| No. | Idea |
|---|---|
| 5 | Uncertain input timing; proof that no block disturbs a bit-engine; a sender with a shaky clock |
| 7 | The computer learns our JTAG target's state machine and compares it with the standard |
| 9, 10, 13, 16 | 45 real protocols drawn at random, all working |
| 12 | An opponent who draws every bad line there is |
| 15 | Taking bus turns away until a program breaks |
| 18 | Every time that can pass between two edges of a program |
| 20 | Every order in which things can happen on a bus |
| 21 | Every stored bit random: can the chip be repaired without reset? |
| 26 | The published faults of other makers' chips, tried on ours |
| 28 | One mistake at a time in every protocol program |
| 30 | A difficult computer at the other end |
| 36 | Rules between two runs, no right answer needed |
| 37 | Is this very chip good? Checks for the day it comes back from the factory |
| 43 | What did all our tests never see? A solver writes the runs that are missing, or proves them impossible |
| 45 | How much have random tests not seen? The ecologists' estimate, checked for the first time (as far as we found) against a proved truth: it finds a third to a half, and says "nothing" while 15 pairs are left |
| 46 | Who checks the judges? Small mistakes planted in our own protocol models: 507 of 2,002 went unnoticed at first, 106 now; two missing checks added |
| 49 | Are our test partners too kind? 21 limits that a standard gives the other end: two were never tried and hid something. Our USB program took slow edges for the end of a packet (repaired), and Ethernet receive needs edges within 8 ns, not 13.5 |
| 51 | Real wires instead of our own models: 583 recordings of real devices played into the chip. 574 read the same as sigrok, nine explained. Showed a fault in ideas 48 and 50 that none of our test partners could show (repaired), and one in sigrok's JTAG decoder |
| 53 | Does a program find its way back? Every receive program put into any inner state, and disturbed once on the wires (84,320 trials). Our PS/2 program read up to 25 bytes wrong after one lost clock pulse (repaired: one at most); SPI, CAN, USB and I2C always find back within a few messages |
| 55 | Every path at once: the rules of "any cable" as a small model that walks every possible order of losses and time-outs (nothing lost, doubled or stuck), and then walks beside the real chips and stops at the first step without a rule. Showed the whole way to a fault in the speed of a wire, repaired with one word |
| 57 | One stored bit turns over while the chip works: any of 13,205, at a random moment. Alone, some of these end a program for good; with a "nurse" beside the chip that quietly writes the program again, the bus of many devices came back in 900 of 900 cases, and "any cable" never went on telling lies (1,156 of 1,200 well again, the rest silent). Showed two weak programs, both repaired: one stuck engine stopped all four wires, one bit in a register took 12 devices off the bus |
| 59 | No message can break the program: not tried but proved, for every signal on the wires, by walking every path of the program in the chip's memory with a solver. Done for the bus of 112 devices (48) and for "a device brings its own driver" (58). At first the bus could not be proved, and rightly: a clock spike of 17 to 50 ns right after a START let the next message overwrite the program, and in 10 of 116 trials all devices were gone. Repaired at no cost, then proved in 2 seconds |
| 61 | Does a listener hear every message? A search through everything a device may do (any bits, any moment, every edge shaking, its clock off) that ends with "proved" or with a message that is heard wrongly. 68 of 350 of our own fast listeners were refused, and 54 of those had passed 20 random messages; the refused messages were heard wrongly on the chip's Verilog too, 20 of 20. For 14 it found a setting that is proved. It also says how fast the chip can listen for certain |
| 63 | An exam whose questions nobody could know: programs, rules and predictions published first, then the weather at large airports drew the questions. One try: all ten numbers as predicted, 1,498 of 1,550 questions right, and two mistakes found in our own judges |

## Tried or looked at, and dropped

| No. | Idea | Why |
|---|---|---|
| 17 | A counter loaded straight from the queue | almost no gain |
| 35 | A pin that follows its input until a program takes over | small gain |
| none | One program for both ends of a protocol | several entries have it |
| none | The chip measures the other device's timing margin | several entries have it |
| none | Writing programs from examples | several entries have it |
| none | Skipping instructions by a mask | no test ever ran out of program space |
| none | Standing in for a device that is pulled out | already shown by others |
