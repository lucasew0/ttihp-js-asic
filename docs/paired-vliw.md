# BRAAVOS paired VLIW experiment

This candidate adds a consumer at Kaenyne’s VLIW receive commit port. Two programs can emit comparable observations at different times. The monitor accepts one outstanding word from either thread, compares its peer on arrival, and freezes evidence of the first fault. Threads 2 and 3 retain their FIFO paths. Reset selects ordinary FIFO operation on all threads.

```mermaid
flowchart LR
  H[Host SPI] --> P[Program SRAMs ×2]
  H --> W[Issue wheel]
  P --> E[Four thread contexts / shared VLIW execute]
  W --> E
  E <--> IO[Pin crossbar / CLC / reflex rules]
  IO <--> PAD[Protocol pads]
  E --> RX[Committed receive word]
  RX --> F[Ordinary receive FIFOs]
  RX -->|T0 or T1 in paired mode| C[Pending word / owner / skew counter]
  C --> R[Match count / sticky fault / two operands]
  R --> H
  F --> B[Byte CPU / data SRAM]
  PAD --> LA[Trace recorder / capture SRAM]
```

## Host contract

Stop both producers before configuring or rearming. A write to PAIR_CTRL clears prior evidence, sets enable from bit 0 and sets the skew allowance to bits 15..8 plus one system clock. The clock starts at the first committed push. Either thread may arrive first. The deadline is inclusive. Equal 16-bit words increment a saturating 16-bit pair count. A repeated producer, unequal pair, or expired window freezes the first record until rearmed. While enabled all subsequent pushes on threads 0 and 1 bypass their receive FIFOs, including after a fault. Other threads and pins continue to run. Software must check the expected count after stimulus completion to detect a run where neither peer emitted a word.

Read PAIR_STATUS through PAIR_SECOND as a four-word burst after a fault or quiescence. Status bits 1..0 encode clear, mismatch, repeated producer and timeout as 0..3. Bit 2 reports enable, bit 3 pending, bit 4 the first thread, and bits 15..8 the elapsed empty clocks. PAIR_COUNT gives preceding successes up to 65,535. FIRST and SECOND use arrival order. Pairing uses program order, so firmware must emit corresponding checkpoints. A protocol can encode an application tag within the word if needed.

## Reproducing the comparison

Run `make` from `v02/test` for top-level cocotb and `python check_pair_oracle.py` there with Icarus installed. The integration test loads the same programs into threads 0 and 1 and runs the same schedule twice. The control reads four words from each FIFO. Paired mode reads status and count in one burst. The readback goes from 48 to 8 SPI bytes. Including the 5-byte arm command, the paired path costs 13 bytes. Program loading, launch, and diagnostic test-only probes are excluded from both totals. Payloads in this microbenchmark are zero. The differing-peer case changes the second program’s sampled value and checks captured evidence.

The transaction oracle predicts verdict cycles using absolute event timestamps. It sweeps both producer orders, minimum and maximum windows, on-time and late arrivals, equal and unequal values, repeated producers and missing peers. Re-running with a different payload does not change the timing oracle.

## Design trade-offs

The programmable issue wheel follows the deterministic scheduling principle in Groq’s TSP. The register-resident consumer applies the local-state and event-triggered execution ideas in the d-Matrix, MemryX and Cerebras notes. Bounding storage and rejecting a second outstanding observation takes inspiration from line-rate packet transactions. The monitor adds no SRAM or external pins. This design exchanges full successful traces for a compact verdict. Applications needing every word should use FIFO mode. [Groq ISCA paper](https://groq.humain.ai/wp-content/uploads/2024/02/2020-Isca.pdf) · [MIT Domino](https://web.mit.edu/domino/)

Original v0.1 provides four independent engines. Kaenyne’s hybrid trades these for a shared VLIW pipeline and larger per-thread programs. The earlier review branch checks wheel spacing in software. This branch additionally checks data, order and skew during execution. The measured advantage is host traffic on the bounded comparison workload. Loom already demonstrates barrel threading and compiler timing checks. A separate entry demonstrates fault capture and receiver fingerprinting. Neither project has been run through this identical benchmark. [Loom](https://github.com/thomasgilbert481/tt_um_loom) · [Receiver fingerprinting](https://github.com/dishishshawn/protocol-emulator-asic)

## Physical qualification

The paired-layout workflow stages the candidate top and four IHP SRAM instances in an 8×4 CMOS5L layout at a 16.667 ns clock target. The ordinary root GDS job builds the corrected v0.1. Use the candidate workflow for physical conclusions. Generic mapped cell counts measure incremental logic only. Qualification additionally needs routed timing across corners, connected power rails, DRC/LVS, precheck, candidate gate simulation and workload-specific switching power. The 60 MHz simulations assume ideal digital inputs. The principal remaining application test is two independently clocked external protocol peers running nontrivial transactions, with held-out firmware loaded after RTL freeze. [Competition rules](https://blog.janestreet.com/protocol-emulator-asic-competition/)

## Matched synthesis and test runs

At revision 4a19b58, the same flattened NAND mapping produced 34,141 cells for the control and 34,720 for paired VLIW, an increase of 579 (1.70%). Both retained four SRAM macros. The four-pair comparison reduces result-transfer traffic by 83.3%, or 72.9% including the arm write. Neither figure measures energy. [Matched synthesis](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51848296518) · [RTL and oracle](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51848296445) · [Experimental layout](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51848165902)

The pin-level paired test clocks two separate serial peers and samples eight bits from each through the normal pin fabric. Matching 0x96 replies pass. A 0x97 reply on the second peer latches both operands. The independent oracle catches three compiled behavioral mutants targeting equality, ownership and the timeout boundary. [Two-peer RTL, mutation and baseline regressions](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51848611049)

## Pin-level qualification on the routed paired design

The host loaded programs through SPI into the four-SRAM design from layout run 51848165902. The updated RTL suite passed 16 tests and the routed suite passed all ten selected pad-level tests. The peer-overrun test exercises both arrival orders. Two consecutive pushes from one producer latch the first fault even if the other producer subsequently catches up. When both peers stay silent, the hardware reports zero pairs and no fault. The host rejects the run because it expected two pairs. [RTL results](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51890487166) · [Routed tests and precheck](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51890487201)

| Downloaded program | Digital transaction checked at the pads |
| --- | --- |
| UART | Dual 8N1 receivers, approximately 115.2 kbaud. Equal and different received bytes, and rejection of a low stop bit. |
| SPI | Mode 0 full-duplex eight-bit exchange at 2.5 MHz, including chip select. |
| I²C | Open-drain write to address 0x50 with ACK and NACK sampled from a target. |
| USB | Low-speed 1.5 Mbit/s IN token, CRC5, stuffing, end of packet, bus release and a NAK response. |
| CAN | Classical 500 kbit/s frame, 11-bit ID, two data bytes, stuffing, CRC15 and a peer-driven ACK. |
| Ethernet | Digital 10BASE-T transmit with preamble, SFD, complete 64-byte MAC frame and FCS. Byte CPU feeds the transmit FIFO. |

These are specific firmware roles with digital peer models. The host prepares some transmitted fields. Enumeration, CAN arbitration and retries, Ethernet receive and external transceivers are outside this six-test result.

### Equal bandwidth, different deadlines

At 60 MHz, thread 0 in each of two eight-slot wheels receives 15 million issue opportunities per second. Both wheels meet the three-clock circular minimum separation. For `0 1 2 3 0 1 2 3`, a pin-toggle program produced sixteen consecutive four-clock gaps. For `0 1 2 0 3 1 2 3`, it produced alternating three- and five-clock gaps. A four-clock maximum edge interval distinguishes the two at identical average utilization. A compiler predicting support for a timing-sensitive protocol needs to check the largest circular gap and the instruction path between required edges, including waits and peer response windows. [Routed pin traces](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51890487201/job/160430528218)

### Area, timing and power

| Same 8×4 outline, 60 MHz | Original v0.1 | Paired VLIW |
| --- | ---: | ---: |
| Standard cell and SRAM area | 644,674 µm² | 697,093 µm² |
| Core utilization | 53.36% | 57.70% |
| Worst setup slack | +3.426 ns | +1.954 ns |
| Worst hold slack | +0.086 ns | +0.176 ns |
| Routed flow power estimate | 14.54 mW | 17.43 mW |

The distinct 40 MHz comparison uses a common OpenSTA build, typical libraries and vectorless input activity on two published netlists. It estimated 10.4 mW for BRAAVOS and 11.6 mW for Loom. Activity propagation reached the 50-pass limit on both designs. This estimate omits extracted wire parasitics and workload traces. A claim about energy per frame would require a common transaction, independent decoding of the same payload, and switching activity for the duration of each run. Both projects demonstrate 10 Mbit/s Ethernet. [60 MHz flow metrics](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51890419438) · [40 MHz comparison and warnings](https://github.com/lucasew0/ttihp-js-asic/actions/runs/51890763178) · [Loom hardening reports](https://github.com/thomasgilbert481/tt_um_loom/tree/d85d1b910dcb76a913155538a31eb9ebe440727e/hardening)
