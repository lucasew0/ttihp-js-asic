# Independent checks of the chip

The tests in `test/` were written by the same hand as the chip. This directory looks at it from other sides.

| Directory | What it does | Run (from `verify/`) | Time |
|---|---|---|---|
| `model/` | The whole chip as plain Python, block by block: a readable, executable specification | | |
| `prove/` | Proves the Verilog equal to that model, for every state and every input | `python -m prove` | 2 min |
| `steal/` | Takes the byte-engine's turns on the bus away until the programs of `test/` break: how much room each has, and which instructions are tight | `make` in `test/`, then `python steal/slack.py` or `--host` | 15 min |
| `fuzz/` | Hypothesis runs the same model beside the Verilog on random programs, configurations and traffic, and shrinks a failure to the smallest one | `python -m pytest fuzz` | 2.5 min |
| `relations/` | Random programs run twice, in another engine, on other pins, later, slower, upside down: the signals must match. No model and no expected answer | `python -m pytest relations` | 1.5 min |
| `cores/` | The chip talks to protocol cores that other people wrote, while sigrok decodes the wires | `cores/fetch.sh`, then `python -m pytest cores` | 1 min |
| `firmware/` | One small mistake at a time in the programs of `test/`: which ones do the tests not notice, and the tests that were added because of it | `python -m pytest firmware`, `python firmware/breakit.py uart` | 5 min, 5 min |
| `isolate/` | Proves that no other block can disturb a bit-engine or its pins, except through the named channels (bus access, start and stop, wires inside the chip, pads it listens to) | `python -m isolate` | 20 s |
| `learn/` | Draws the JTAG target's state machine from its answers and asks the chip every question that could tell it from the standard | `python -m pytest learn` | 5 min |
| `heldout/` | Protocols the chip was not designed for, drawn at random from sigrok's list; sigrok judges | `python -m pytest heldout` | 2 min |
| `forum/` | Ten devices without a data sheet (an e-bike, washing machines, air conditioners, ...), from what strangers wrote and recorded: the chip hears the recordings, sends them, and plays two of the devices | `python -m pytest forum`, `python forum/play.py` | 3 min |
| `timing/` | Every time that can pass between two edges of a program, whatever the data, the other end and the host do, against the rules of its protocol | `python timing/rules.py -v`, `python -m pytest timing` | 1 min |
| `margin/` | How bad may the clock of a UART sender be before another person's receiver misreads it? | `python margin/shaky.py` | 5 min |
| `fastspi/` | An SPI target that looks at the data after the edge that changes it: twice the time | `cd test; PYTHONPATH=../verify/fastspi COCOTB_TEST_MODULES=fast_spi make` | 1 min |
| `events/` | Every order in which the lines of a bus can change, from every situation of a target program, against the rules of the bus | `python -m pytest events`, `python events/mistakes.py` | 1 min, 5 min |
| `bet/` | An SPI register device that looks up all answers still possible before the last address bits arrive | `python -m pytest bet` | 5 s |
| `errata/` | Faults that ST, NXP, Nordic and Microchip published about their own UART, SPI, I2C and CAN blocks, tried on this chip | `python -m pytest errata` | 2 min |
| `under/` | A second message in the length of the clock's pulses, which ordinary SPI and I2C devices do not notice | `python -m pytest under` | 10 s |
| `opponent/` | The receive programs of `test/` against an opponent who draws the line: every bit, every edge, frames of any length | `python -m pytest opponent` | 1 min |
| `spikes/` | Noise pulses of up to 50 ns at every moment of an I2C message, without and with a spike filter made of a spare bit-engine | `python -m pytest spikes`, `python spikes/bus.py --filter` | 25 s, 30 s |
| `silicon/` | Checks for a chip that comes back from the factory, through its SPI port alone; `faults.py` counts how many stuck gates they notice | `python -m pytest silicon`, `python silicon/checks.py FILE` | 1 min |
| `hurt/` | A chip with one broken gate: which of its parts are still good, asked through its SPI port alone, and programs moved to the engines that are | `python -m pytest hurt`, `python hurt/ask.py FILE` | 2 min, 1 min |
| `flips/` | Every register and memory of the running chip gets a random value: does the host bring it back without the reset pin? | in `flips/README.md` | 5 min |
| `clockprint/` | Not a check but a use: the chip knows the nodes of a CAN bus by their clocks and notices an impostor | `python -m pytest clockprint`, `python clockprint/study.py 0 66 --cars` | 1.5 min, 5 min |
| `census/` | How much of the bit-engine have random tests not seen? The sum ecologists use for unseen species, checked against the truth that `unseen/` proved | `python -m pytest census`, `python census/species.py` | 40 s, 5 min |
| `judges/` | Who checks the judges? Small mistakes planted in the protocol models of `test/protocols`, one at a time: does anything notice? And: every complaint of a judge must have been heard once | `python -m pytest judges`, `python -m judges` | 30 s, 15 min |
| `bridge/` | Learns two devices that nobody described, works out the translator between them (or proves that there is none) and runs it on the chip | `python -m pytest bridge` | 20 s |
| `crowd/` | A whole bus of up to 112 I2C devices played by one program, on random buses at 400 kHz and 1 MHz; sigrok reads along | `python -m pytest crowd` | 1 min |
| `kind/` | What a standard allows the other end of the wire, how far our tests go, and how far the chip can go | `python -m pytest kind` | 10 s |
| `touch/` | Listens to an I2C bus in use and notices a swapped device or something clipped to the wires, by times alone; random buses, and recordings of real ones if you have them | `python -m pytest touch` | 1 min |
| `real/` | Recordings of real devices (sigrok's collection, not in this repo) played into the receive programs, sigrok reads the same; also a serial receiver that outvotes spikes | `python -m pytest real`, `python real/wires.py` | 2 min, 15 min |
| `never/` | Two chips with a shared key that make up a new wire format for every message; a strict reader that doesn't share their code, and somebody in the middle; every bit of the program turned over once while a stranger changes messages (`accident.py`) | `python -m pytest never`, `python never/attacks.py` | 2 min, 1 min |
| `home/` | Puts a receive program into any inner state, or disturbs the wires once: after how many messages does it read right again? | `python -m pytest home`, `python home/home.py` | 1 min, 10 min |
| `cable/` | Two chips on four wires plugged in any order, some broken, touching or slow, or pulled while they talk: nothing may be lost | `python -m pytest cable`, `python cable/study.py` | 1.5 min, 2 min |
| `paths/` | The rules of the link in `cable/` as a small model: every path it allows, and the model walking beside the two chips | `python -m pytest paths`, `python paths/rules.py`, `python paths/speeds.py`, `python paths/study.py` | 1.5 min, 5 s, 1 s, 2 min |
| `radio/` | LoRa messages from an ordinary output pin, read by an independent LoRa receiver (gr-lora_sdr, see `radio/judge.py`) | `python -m pytest radio`, `python radio/study.py` | 1.5 min, 30 s |
| `bruise/` | one stored bit of a working chip turns over: what becomes of the running program, alone and with a nurse beside it that writes everything again? | `python -m pytest bruise`, `python bruise/study.py cable --nurse` | 1.5 min, 10 min |
| `teach/` | A device that brings its own driver: its first message is the program with which the chip reads all the others; random made-up protocols, harmful and damaged lessons | `python -m pytest teach`, `python teach/study.py formats` | 0.5 min, 3 min |
| `harmless/` | Is there any message, with any spikes, that leads a program astray? A walk over every path, checked by Z3, for the bus of many devices, for the lessons, for the two programs that talk to a phone, for the NFC tag and for two chips on wires that can't be trusted; and the spike it found | `python -m pytest harmless`, `python harmless/crowd_rules.py`, `python harmless/song_rules.py`, `python harmless/spike.py` | 1 min, 2 s, 40 s, 1 min |
| `kin/` | Chips that load the next chip with themselves and, in a ring, heal each other: a chain, blank chips put into a running ring, any stored bit turned over, and why nobody may hand on what he has not checked | `python -m pytest kin`, `python kin/heal.py d 0 20`, `python kin/walk.py`, `python kin/mutant.py` (every bit of the program) | 4 min, 1 min, 1 s, 5 min |
| `hear/` | Does a listening program hear every message that a device may send, with any bits, any phase, shaking edges and a wrong speed? Proved, or the message that is heard wrongly | `python -m pytest hear`, `python hear/survey.py a 0 100 40 150` | 15 s, 1 min |
| `sing/` | The chip says by sound what it hears, and ggwave on any phone reads it: against a perfect sender with noise, and from made-up devices to the phone's text | `python -m pytest sing` (ggwave as judge: `sing/ggdec.cpp`), `python sing/room.py noise 0 40`, `python sing/device.py whole a 0 1` | 2 min, 10 s, 1 min |
| `exam/` | An exam whose questions come from weather reports that did not exist when programs, rules and predictions were published: see `exam/PLAN.md` and `exam/RESULTS.md` | `python exam/exam.py` | 15 min |
| `phone/` | Somebody types on a phone, its sound comes in through one bit, and the chip says it to the device: against ggwave's own decoder in noise and echoes, and from the phone to made-up devices | `python -m pytest phone` (ggwave as the phone: `phone/ggtell.cpp`), `python phone/air.py noise normal 0 40`, `python phone/typed.py whole a 0 1` | 2 min, 1 min, 1 min |
| `span/` | The chip measures its own cable by the echoes of its ordinary messages: made-up devices at the end of 2 to 100 m, somebody cuts it, noise, a short | `python -m pytest span`, `python span/cut.py a 0 40` | 20 s, 1 min |
| `signed/` | A device brings its own driver, and only a maker with the key is believed: made-up devices, strangers, forged lessons, the pause after a wrong signature, the proof that no lesson breaks the program | `python -m pytest signed`, `python signed/maker.py forge a 0 20` | 1 min, 1 min |
| `lock/` | Does one accident in the chip (a bit turned over, an instruction left out, a wrong register) let a stranger's driver in? Every accident at every moment; a simple lock that opens and a stronger one that doesn't | `python -m pytest lock`, `python lock/glitch.py old a 0 1` | 1 min, 2 min |
| `both/` | Two chips send two different made-up protocols over the same single wire at the same moment, one each way; the wire and the resistors as a model, what happens when they are off, and the program with which each end finds the middle of its input | `python -m pytest both`, `python both/pairs.py a 0 10` | 4 min, 30 s |
| `lamp/` | Any phone screen programs the chip: a web page (`lamp.html`) flashes a driver, two ordinary LEDs at two pins read it; the light, the diodes and the pins as a model, the page in a real browser | `python -m pytest lamp`, `python lamp/devices.py a 40`, `python lamp/real_time.py` | 2 min, 1 min, 10 min |
| `whisper/` | Does the signed-driver lock take longer to refuse a forgery when half the signature is right, giving the halves away one at a time? The simple lock, the strong one as it was, and repaired | `python -m pytest whisper`, `python whisper/whisper.py` | 1 min, 1 min |
| `pass/` | One chip teaches another: a chip that learned a device's driver (58) hands it to a blank chip over one wire, which then speaks the device; the waveform it emits compared cell for cell with the lesson, the blank chip end to end, and a control with no wire | `python -m pytest pass`, `python pass/reference.py` | 10 s, 5 s |
| `wayback/` | Does the chip find its way back after a lost or doubled pulse on the wire while it learns its driver (58)? Recovery over thirty made-up drivers, a damaged lesson never taken for a different driver, and a control that looks for the opening mark only once | `python -m pytest wayback` | 15 s |
| `serdes/` | 8b/10b SerDes by program alone: the byte-engine encodes a byte stream with running disparity, a bit-engine streams it comma-framed on uio5; the wire is checked bit for bit against a Python codec, is DC-balanced and never runs longer than five, with a control chip that ignores disparity. `listen.py` is the receiver: it finds the clock and the symbols itself and comes back after a lost bit | `python -m pytest serdes` | 10 s |
| `order/` | Host, byte-engine and bit-engines at the same registers at once: is there an order, one operation after the other, that explains every answer? Random and slid meetings, planted faults, and the halt that a start can meet: the fault, its repair and the proof that the repair changes nothing else | `python -m pytest order` | 35 s |
| `moment/` | Two chips with different crystals agree on the exact moment over a cable of unknown length: random pairs, noise, spikes, the cable pulled, another master, and a control that ignores the cable | `python -m pytest moment`, `python moment/moment.py both 0 24` | 1.5 min, 1 min |
| `atonce/` | Two things on the same clock do what they do one after the other: proved for every state of the bit-engine, the queues, the checksum units and the byte-engine; finds the two halt faults by itself | `python -m pytest atonce` | 1.5 min |
| `onward/` | Proves the byte-engine always goes on: one-step liveness lemmas and a `no_silent_stall` sanity theorem (onward.py), then the real guarantee — within.py closes the engine with the true arbiter (host first, a read answer two clocks after a grant) and proves a running engine retires an instruction at least every 9 clocks, 9 tight; six planted stalls all caught | `python -m pytest onward` | 9 s |
| `astir/` | Proves the bit-engine always keeps stepping. astir.py: 8 one-step safety lemmas (PC never wild, divider and delay run down) — true but not enough, 13 of 15 planted stops pass them. finishes.py: the real proof by a ranking — every clock is done, a named rest, or (passes, delay, divider) strictly smaller, so an instruction finishes in ≤4 passes of ≤32 ticks plus rests; all 15 stops caught, holds on the combined chip too | `python -m pytest astir` | 21 s |
| `dshot/` | The chip flies a quadcopter's four motors: four bit-engines send DShot frames (11-bit throttle + telemetry + 4-bit CRC, branchless 8-tick bit, cycle-exact 150–1200 kbit/s) on one wire each and read the ESCs' bidirectional-DShot answers on the same wires (inverted line, GCR, clock recovery). Judged by an independent strict ESC model (motor.py, 6%-of-a-bit windows, no bus contention); 7 planted faults caught; a dead ESC stalls nobody. The earlier byte-engine sender (esc.py) is an off-spec control the judge refuses | `python -m pytest dshot` | 42 s |
| `intact/` | The engine queue (braavos_fifo) is a faithful FIFO, said in one SMT claim (whole.py): on every clock it becomes exactly what a plain list would — reset, idle clocks, and a push+pop together while empty or full all included — and the flags/level/read-head tell the truth. The model-equivalence proof (`python -m prove --only FIFO`) already checks the same thing; this states it independently and plants 9 faults (overflow, underflow, a skipped/misplaced pointer, a wrong head/level, and a word lost/overwritten on an idle clock or a simultaneous push+pop) — all caught. (intact.py's case-by-case lemmas miss 7, on the clocks they never name.) | `python -m pytest intact` | 2 s |
| `onewire/` | The chip is a 1-Wire master (DS18B20) by program alone — our first open-drain, half-duplex, single-wire bus. The faithful version (thermometer.py) finds up to 8 sensors by the full 1-Wire ROM search, measures all at once, waits for the slowest, reads each with a CRC check, and writes `28-… +23.4375` over a serial line — no computer (engine 0 the slots, engine 1 the text, the byte-engine the search/CRC/formatting, 416/512 words). Judged by a strict per-sensor model (each sensor its own data-sheet timing, a slow-rising wire) plus a waveform judge; 16 planted faults (10 slot, 6 program) caught, a held wire or bad CRC gives `?` not a false 0 °C. The simple one-engine wire.py (READ ROM) works with a typical sensor only. 50 tests (23 also on 26efc2d) | `python -m pytest onewire` | 6 min |
| `nfc/` | The chip as an NFC tag that says what an unknown device has said: made-up protocols, a strict reader with its own crystal, silence where a tag must be silent, noise, a device that never stops, a phone pulled away in the middle, rubbish on the field | `python -m pytest nfc`, `python nfc/phone.py final 0 20`, `python nfc/pulled.py new 0 10 late`, `python nfc/rubbish.py new 0 10` | 4 min, 1.5 min, 1 min, 1.5 min |
| `shout/` | Eight devices on one wire that can't hear each other: is every message certain to arrive? The proof, the meanest starting moments, two controls, nine chips together | `python -m pytest shout`, `python shout/periods.py`, `python shout/party.py worst new 0 10`, `python shout/party.py whole new 0 1` | 2 min, 1 min, 1 min, 3 min |
| `broken/` | A device pulled out in the middle of a message: is it understood when it comes back, by the NFC tag, the shouting and the singing chip? And does the watcher for silence leave good messages alone? Controls without the repair and with its questions in the wrong order | `python -m pytest broken`, `python broken/broken.py cut nfc new 0 15`, `python broken/broken.py cut sing new 0 7 song 0.1`, `python broken/broken.py whole shout new 0 7` | 6 min, 1 min each |
| `screen/` | A VGA monitor shows what an unknown device says: made-up protocols against a strict monitor that checks every pulse and a reader that checks every point, devices that never stop, are unplugged or noisy, four planted mistakes | `python -m pytest screen`, `python screen/show.py calm new 0 4` (or torrent, pulled, rubbish), `python screen/show.py photo new 0 1 out.png` | 4 min, 1 min, 0.5 min |
| `soon/` | How soon may a device speak again? The longest time of each listening program worked out from its machine code, and the Verilog tried from every moment of its busiest time | `python -m pytest soon`, `python soon/pause.py nfc new 0 4 20 x1` (or sing, shout, screen) | 1.5 min, 2 min |
| `scope/` | Ordinary pins as an oscilloscope: the chip draws the voltage on a device's wire, and the diagnosis names what is wrong with the wiring, checked on made-up devices with a physical model of the wire | `python -m pytest scope`, `python scope/patient.py new 0 7`, `python scope/draw.py new` | 4 min, 1 min, 1 min |
| `still/` | Goes along with any test: does the world outside the chip stand still while the host talks, and does an answer hang on how fast the host is? | `python -m pytest still`, `PYTHONPATH=. python -m pytest -p still.watch crowd`, `HOST=23 ...` | 2 s, 2 min |
| `beam/` | An oscilloscope on a VGA monitor without a computer: the chip draws the shape of a live signal, and a reader that sees nothing but the screen names what is wrong with the wire | `python -m pytest beam`, `python beam/show.py new 0 7`, `python beam/slack.py`, `python beam/draw.py new` | 8 min, 3 min, 1 s, 1 min |
| `again/` | One of two chips that work together loses its power and comes back: the rules by which both notice it, over every path, and the programs of `moment/` and `never/` (`cable/` has this in its own study) | `python -m pytest again`, `python again/meet.py`, `python again/back.py moment 1`, `python cable/study.py --what back` | 1.5 min, 5 s, 1 min, 5 min |
| `typist/` | The chip as a USB keyboard that types what an unknown device says: a new small USB program, a strict computer, every moment at which the device may speak, and a real Linux kernel (needs `linux/fetch.sh`) | `python -m pytest typist`, `python typist/computer.py calm S 0 8`, `python typist/moment.py S 0 4`, `python typist/linux.py S 0 2` | 5 min, 2 min, 2 min, 1 min |
| `arrivals/` | What was the program busy with when something happened outside, and what never? A plugin for all benches, and movements and keys handed over at any moment of a busy bus | `PYTHONPATH=. python -m pytest -p arrivals.watch DIR`, `python -m pytest arrivals`, `python arrivals/moves.py S 0 4`, `python arrivals/keys.py S 0 4` | as long as the tests, 3 min, 1 min, 1 min |
| `adapter/` | The chip as a USB adapter for any protocol: the computer sends the driver over the same cable, then talks with an unknown device both ways. Made-up devices, every moment, a real Linux kernel, a web page in Chromium | `python -m pytest adapter`, `python adapter/desk.py S 0 8`, `python adapter/trials.py moment S 0 1`, `python adapter/kernel.py S 0 1`, `python adapter/browser.py S 0 1` | 7 min, 20 s, 1.5 min, 1 min, 20 s |
| `full/` | A USB device at full speed, 12 Mbit/s, by program alone: a USB-to-serial adapter, against a model of the computer that checks every bit, and an unchanged Linux kernel | `python -m pytest full`, `python full/kernel.py` | 3 min, 30 s |
| `lcd/` | The chip drives an HD44780 character LCD over a 4-bit strobed parallel bus by itself (two bit-engines in lockstep); an independent golden model reads the bytes back from the pins; display.py adds the full timed, byte-engine-driven version that shows a serial stream as on-screen text (strict.py judges it by the data sheet) | `python -m pytest lcd` | 5 s |
| `spin/` | The chip reads a quadrature encoder by itself: the bit-engine follows the two phased wires A/B and keeps a signed position in its own registers at 4 clocks a step, both ways, any start, through wire spikes (turn.py); the byte-engine only widens it to 16 bits in memory. A simpler forward counter and a first mailbox decoder too, with controls; matched to a golden model over random motion | `python -m pytest spin` | 3 s |
| `sum/` | An engine sees whether a checksum is right (a chip change, the tests build the changed chip themselves): proofs, made-up protocols whose answer hangs on the sum, and the USB device of `full/` with it | `python -m pytest sum`, `python sum/reply.py`, `python sum/proofs.py` | 2 min, 10 s, 10 s |
| `fine/` | One pin in steps of 0.4 ns (a chip change, the tests build the changed chip themselves): a cable measured to a few centimetres, 60 Mbit/s into memory, the delay against cells that take their time, proofs | `python -m pytest fine`, `python fine/ruler.py 3`, `python fine/double.py 0 1`, `python fine/proofs.py` | 5 min, 1 min, 1 min, 10 s |
| `steady/` | A per-lane input spike filter (a chip change, the tests build the changed chip themselves): a short pulse is ignored, a lasting change passes, a model matched clock for clock, a control | `python -m pytest steady` | 1 min |
| `habits/` | What does a program always do in our tests, what does a fresh run do for the first time, and how many clocks did it have to spare at each wait? For any bench | `python -m pytest habits`, `python habits/run.py FILE.json SCRIPT ARGUMENTS`, `python habits/watch.py OLD.json NEW.json`, `python habits/late.py S 0 4`, `python habits/faults.py S 0 4` | 2 min, as long as the script, 1 s, 2 min, 2 min |
| `aside/` | A second byte-engine that can't disturb the first one (a chip change, the tests build the changed chip themselves): proof, a new device beside finished programs, the USB adapter in two halves, random programs | `python -m pytest aside`, `python aside/apart.py`, `python aside/beside.py S 0 1`, `python aside/split.py short S 0 1`, `python aside/chaos.py S 0 4` | 6 min, 100 s, 1 min, 1 min, 1 min |
| `granted/` | Plays the assumptions of our proofs along on every instruction of any bench, proves those about the chip's own registers, and measures the clocks of every instruction | `python -m pytest granted`, `GRANTED=lesson PYTHONPATH=. python -m pytest -p granted.along teach` (or crowd, phone, song, tag, signed, lock, span with its own tests) | 1 min, 1 min |
| `landing/` | A wait that lands at the right place and brings the word along (a chip change, the tests build the changed chip themselves): proofs, random programs, two devices at once, finished programs made shorter | `python -m pytest landing`, `python landing/proofs.py`, `python landing/two.py S 0 4`, `python landing/tumble.py S 0 4` | 2 min, 10 s, 30 s, 30 s |
| `needless/` | Does every instruction of a byte-engine program do something? From the machine code, for every input, without a test; a plugin for all benches, planted mistakes, and a check of the check against the golden model | `python -m pytest needless`, `PYTHONPATH=. python -m pytest -p needless.look crowd`, `python needless/against_model.py S 0 2000` | 30 s, 1 min, 30 s |
| `shorter/` | Is there a shorter way to do the same? Tries all of them for every few instructions of a byte-engine program and proves the ones it finds; a plugin for all benches | `python -m pytest shorter`, `PYTHONPATH=. python -m pytest -p shorter.along full` | 2.5 min, 10 min |
| `yielding/` | An engine that lets go of the line by itself when it has lost against another sender (a chip change, the tests build the changed chip themselves): proofs, random programs, several senders at once on one wire | `python -m pytest yielding`, `python yielding/proofs.py`, `python yielding/race.py S 0 4`, `python yielding/tumble.py S 0 4` | 3 min, 2 min, 40 s, 20 s |
| `powerup/` | Memory that holds random bits when the power comes on, as in a real chip, for all benches, and a watcher that names every word that is used but was never written | `python -m pytest powerup`, `PYTHONPATH=. POWERUP=1 python -m pytest -p powerup.watch teach` | 20 s, 30 s |
| `ontime/` | Bit-engines that wait for a moment from their queue and note the moment of an edge (a chip change, the tests build the changed chip themselves): proofs, random programs, an echo of any wire | `python -m pytest ontime`, `python ontime/proofs.py`, `python ontime/echo.py S 0 6`, `python ontime/tumble.py S 0 4` | 4 min, 4 min, 20 s, 10 s |
| `washing/` | One engine gets another program while the others go on, without the reset pin: the host's washing, the proof that it leaves an engine as good as new, live exchanges, and a plug-in that gives every chip of a bench an earlier life | `python -m pytest washing`, `python washing/proofs.py`, `python washing/swap.py 100`, `EARLIER=random WASH=1 PYTHONPATH=. python -m pytest -p washing.earlier kind` | 1 min, 40 s, 50 s, 1 min |
| `guard/` | A fence around the program and a watchdog for the byte-engine (a chip change, the tests build the changed chip themselves): proofs for every program, accidents, messages that overwrote a program, random programs | `python -m pytest guard`, `python guard/proofs.py`, `python guard/accidents.py crowd 60`, `python guard/spiked.py`, `python guard/tumble.py S 0 10` | 3 min, 30 s, 30 s, 90 s, 30 s |
| `manual/` | Is every sentence of `docs/architecture.md` and `docs/info.md` true? Each one belongs to a test that takes its numbers from the text; `by_one.py` changes every number by one and counts what is noticed | `python -m pytest manual`, `PYTHONPATH=manual python manual/by_one.py`, `python -m mutate --layers manual` | 30 s, 1 min, 30 min |
| `fields/` | Is every row of the register manual true on the chip? Reads docs/registers.md back and holds the chip to each reset and access kind | `python -m pytest fields`, `python fields/check.py` | 1 min, 10 s |
| `meaning/` | Is every row's Meaning column true on the chip, not only its access? Turns each field's description into behaviour on the chip, every field; a review planted 69 RTL faults to test the tests | `python -m pytest meaning`, `python meaning/check.py` | 20 s, 5 s |
| `spec/` | Registers and instructions in one file (`sw/braavos/spec.toml`), checked against the Verilog, `regs.py` and both assemblers | `python -m pytest spec` | 5 s |
| `unseen/` | Every pair of situations a bit-engine can be in, three times each, in 202 short runs that a solver wrote; proof that the other pairs cannot happen | `python -m pytest unseen`; `python -m unseen` writes the runs again | 2 s, 7 min |
| `mutate/` | Breaks the chip in small ways and counts which checks notice | `python -m mutate --count 200` | 1 h or more |
| `asleep/` | Clocks only where something changes (a chip change, the tests build the changed chip themselves), and what a layout draws while it runs a test | `python -m pytest asleep`, `asleep/power.sh RUN TEST` | 4 min, 30 s |
| `samechip/` | Is a netlist, also that of a finished layout, the chip of a source? Every register and every pin, whatever the registers hold; `plant.py` puts mistakes into the netlist; GitHub's own builds are checked by `.github/workflows/same-chip.yaml` | `python -m pytest samechip`, `python samechip/chip.py ../src NETLIST.nl.v`, `python samechip/plant.py ../src NETLIST.nl.v 0 5` | 4 min, 2 min, 10 min |
| `alone/` | The chip starts by itself from an ordinary flash (a chip change, the tests build the changed chip themselves): image maker, strict flash, proofs, and a program that recognises a device and fetches its driver. `-p alone.along` runs the tests of any program with the chip loaded from a flash | `python -m pytest alone`, `python alone/finder.py find 16`, `PYTHONPATH=. python -m pytest -p alone.along crowd` | 3 min, 1 min, 2 min |
| `computer/` | Can a real computer talk to the chip, and how fast? Every timing of its three wires, delays in the pads, the ways an RP2350 talks SPI, messages that break off | `python -m pytest computer` (one test needs `pip install rp2040-pio-emulator adafruit-circuitpython-pioasm`), `python computer/window.py`, `python computer/talk.py` | 1 min, 5 min, 2 min |
| `early/` | A second read command for fast computers (a chip change, the tests build the changed chip themselves): proofs, and all speeds and delays of `computer/`. `-p early.along` runs the tests of any program with it | `python -m pytest early`, `python early/proofs.py`, `PYTHONPATH=. python -m pytest -p early.along crowd` | 1 min, 10 s, 1 min |
| `stranger/` | Does everything run that these texts tell others to run? Types every command in a fresh copy, without other people's programs | `python -m pytest stranger`, `python stranger/stranger.py list`, `python stranger/stranger.py run early` | 1 min, 1 s, 5 min |
| `greet/` | Every message begins with how full the queues are, and one message empties or fills a queue (a chip change, the tests build the changed chip themselves): proofs, and the fastest rates without a lost word. `-p greet.along` runs the tests of any program with it | `python -m pytest greet`, `python greet/stream.py`, `python greet/proofs.py`, `PYTHONPATH=. python -m pytest -p greet.along teach` | 10 s, 1 min, 3 s, 1 min |
| `swift/` | `early/` and `greet/` in one (a chip change, the tests build the changed chip themselves): proofs, and the fastest rates of an ordinary SPI host on a real board. `-p swift.along` runs the tests of any program with it | `python -m pytest swift`, `python swift/rate.py`, `python swift/proofs.py`, `PYTHONPATH=. python -m pytest -p swift.along teach` | 15 s, 10 min, 3 s, 1 min |

Needs `apt install verilator sigrok-cli` and `pip install z3-solver python-sat yowasp-yosys hypothesis pytest cocotb aalpy`.
For another version of the chip: `python -m prove --src DIR` or `VERIFY_SRC=DIR python -m pytest ...`; add `--v01` or
`VERIFY_V01=1` for the chip as it was at a477263.

## How the proofs work

`lib/rtl.py` lets Yosys turn a Verilog module into two functions: (inputs, state) to outputs, and (inputs, state) to next
state. `lib/sym.py` runs the Python model with symbols in place of numbers, once along every path, and Z3 must find no
state and no input for which the two differ after one clock. Together with equal reset states this covers any number of
clocks. The model is ordinary Python: the fuzzer runs the very same code with ordinary numbers.

Proved so far: every bit-engine instruction, register and pin; the FIFO; the CRC unit; the host port; every byte-engine
instruction and phase; the top-level wiring; reset; that an open-drain pin is never driven high; and that what the coder
sends (raw, NRZI, Manchester, with and without stuffed bits) the decoder of a second engine gives back, for streams of any
length. Not covered: the latches of the program store (fuzzed instead), and whether the model is what a protocol needs. For
that last question `cores/` and sigrok are the witnesses, because nobody here wrote them.

## What is independent and what is not

The model was written with the Verilog in view, and both by the same AI, so model and chip could share a
misunderstanding. The cores (Alex Forencich's UART and I2C, Jan Schiefer's SPI, WangXuan95's CAN, nand2mario's
USB host, the OpenCores JTAG TAP and PS/2 interface, Luke Wren's OpenDAP) and sigrok's decoders could not.

They have faults too, which the tests go around:

- nandland's SPI_Slave moves MISO at the edge on which the controller reads it, so it is not used.
- verilog-i2c's target lets go of SCL and moves SDA on the same clock after stretching; when SDA rises it takes that for a
  STOP and drops out.
- The OpenCores TAP forgets its place in the ID code when a scan pauses.

## How good the checks are

`mutate/` breaks the Verilog in one small random place at a time (a wrong number, a swapped condition, a missing
assignment) and runs every check on the broken chip. On the chip with all v0.1 fixes, 60 random breaks out of 1256 possible:

| Checks | Caught | Score |
|---|---|---|
| The chip's first 8 tests | 29 of 59 | 49 % |
| Fuzzing against the golden model | 46 of 59 | 78 % |
| Cores written by others | 18 of 30 | 60 % |
| Proofs | 58 of 58 | 100 % |

One break was proved to change nothing and is left out. The proofs do not cover the program store, where one break fell;
fuzzing and the first tests caught it. No test ever refused a chip that the proofs had accepted. The cores were tried on
the first 30 only, because they are slow. With 58 of 58, the true rate of the proofs is about 95 % or better, with 95 % confidence.

Read the 100 % with care. The proofs compare every register with the model, so they also refuse a changed reset value that
nobody could see from outside; at least five of the 13 breaks that fuzzing missed are of that kind. Others it missed are real, such as a
wrong subtraction in the byte-engine or a counter that steps by two. And a mistake that is in the model as well is
invisible to both. The fuzz test was strengthened twice during this work after breaks that it missed, and the missed ones
were then tried again, which flatters its score a little.

`firmware/breakit.py` breaks the protocol programs instead of the chip, one instruction at a time, and `firmware/demand.py` holds the tests that were
added because of it (`python -m pytest firmware`). Numbers and the two CAN faults that came out are in IDEAS.md.

`sensor/` makes the chip a whole SPI sensor (an ADXL345 at 5 MHz) and tests it against another person's controller (`python -m pytest sensor`).

`partner/` puts a difficult computer at the other end of the USB mouse and the PS/2 keyboard: bus resets, odd lengths, stopped clocks, damaged bytes
(`python -m pytest partner`, 90 s).

`mend/` lets the chip repair a damaged message with the message's own checksum (`python -m pytest mend`, 20 s; `python mend/race.py SEED N` for made-up formats, with `search` at the end for the search in the checksum unit).

`openocd/` lets OpenOCD debug the simulated chip, also through a debug port onto the chip itself (`openocd/fetch.sh` once, then `python -m pytest openocd`, 2 min); `glitch.py` and `test_glitch.py` need no OpenOCD and ask whether the SWD port finds its way back after a lost or doubled clock edge (idea 76). `tapglitch.py` and `test_tapglitch.py` ask the same of the JTAG port (idea 78).

`linux/` boots a real Linux kernel in QEMU and plugs the simulated chip in as a USB mouse (`linux/fetch.sh` once, then `python linux/run.py -v`, 30 s).

## Using this for another chip

`lib/` knows nothing about BRAAVOS. `Rtl(files, top)` gives a module as functions, `check_paths` compares it with a Python
model, `Sim(files, top)` runs it as a Python object (about 700,000 clocks per second). `lib/board.py` and `cores/bench.v` fit any
chip with BRAAVOS's pins and host port. For mutation testing write a small file like `mutate/braavos.toml`, which names
the Verilog files and the commands that check them.
