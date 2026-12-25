# BRAAVOS architecture decision

Adopt the line-coding fixes on the four-engine baseline. Keep the three-slot hybrid as a competing prototype until it runs the team's UART, SPI and I²C examples through its own host interface and closes physical timing. The root Tiny Tapeout configuration currently builds the baseline. The two instruction sets require separate firmware.

| Evidence | What the team can conclude |
| --- | --- |
| Track 1 implements full-width stuff-bit replay, Manchester phase handling and half-period reload. Its six focused RTL regressions and the eight existing top-level tests passed on the integration branch. | Keep the fixes and their regression suite together. The original tests passed even with the timing defects. |
| Track 2 exercises the SPI loader, simultaneous Manchester streams, pin turnaround, match/action logic, capture and single-thread turbo operation in six RTL tests. | The fast path works for the supplied stimuli. The Ethernet-style test transfers two 16-bit words per direction against a phase-aligned partner and checks TX CRC. A complete Ethernet frame and independently clocked receiver remain stronger demonstrations. |
| Independent rerun of the lab's second Python batch reproduced 8/8 workloads for the barrel design, 3/8 for the strict 16-tile array, and 7/8 for the 16-rule match/action design. | Prefer the shared programmable pipeline for the next comparison. The model's cost estimates and printed peak rates are insufficient for ranking fabricated chips. |
| The checker suite passes 213 cases, including malformed traces. Its standalone I²C ACK/NACK demonstration decodes zero transactions and correctly reports missing bus framing. | Use a complete START-to-STOP capture and an expected address/data scoreboard when qualifying a new RTL implementation. Passing checker tests alone does not qualify the bus. |

Sources and reproduction details are in the [architecture lab](https://github.com/Kaenyne/braavos-v0.2-lab), its [hybrid RTL report](https://github.com/Kaenyne/braavos-v0.2-lab/tree/9900261/v02), and the [integrated RTL run](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51846107383).

## Applying the research notes

Keep shift state near each thread and leave short response rules resident in the pin front end. These choices apply the locality and event-triggered ideas in the research notes to the specific path from a sampled pin to a response. The hybrid already provides both mechanisms. Extra routing tiles and replicated byte engines need a measured bottleneck to justify their cost.

Apply static scheduling in software first. At 60 MHz, a 10 Mbit/s Manchester stream has three clocks per half-bit. The upload helper can now require a three-clock interval for both TX and RX and reject a wheel that misses either constraint, including at wraparound. This validates issue opportunities. Instruction stalls, branch effects, input synchronization and pad timing still need independent measurement.

## Competition and differentiation

The submission needs runtime programmability, open source, an assembler, example programs, architecture and verification documentation, and Tiny Tapeout implementation within 8×4 CMOS5L tiles. January 18, 2027 at 11:59 pm AoE is the deadline. BRAAVOS has an SPI loader and toolchain. For the hybrid, the reported 55% utilization extrapolates generic gate counts and four SRAM footprints. Qualifying that design requires its own macro placement, connected power grid, routed timing, precheck and gate-level tests. The root baseline GDS cannot qualify the hybrid. [Jane Street rules](https://blog.janestreet.com/protocol-emulator-asic-competition/)

Barrel threading, static timing checks and fault capture already have public precedents. Loom describes four threads with assembler timing checks. Another entry applies timed faults and uses captured responses to fingerprint UART receivers. Neither throughput leadership nor field-wide uniqueness follows from the current benchmarks. [Loom](https://github.com/thomasgilbert481/tt_um_loom) · [Timed fault and receiver-fingerprinting design](https://github.com/dishishshawn/protocol-emulator-asic)

**Differentiating experiment.** Run identical commands against two independently timed endpoints. Have firmware emit tagged checkpoints for address accepted, payload delivered and response complete. Compare data and allowed skew per tag, then replay the first divergent stimulus. Start with both endpoints using SPI and deliberately delay one response. A correct comparator accepts an in-window delay, flags an out-of-window delay and distinguishes either from a wrong byte. This extends the team's existing differential-emulator proposal and can be prototyped on the host before allocating silicon.

Compare the fixed baseline and hybrid using the same system clock, pin assignments, firmware semantics, independent peer and host traffic. Publish sustained full-duplex goodput, worst pin-response delay, lost checkpoints and host bytes per reproduced mismatch. Keep the hybrid if it meets the same protocol and physical gates and improves a named metric under those conditions. A held-out protocol loaded after RTL freeze will demonstrate the flexibility the judges prioritize.
