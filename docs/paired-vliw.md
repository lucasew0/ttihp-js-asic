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
