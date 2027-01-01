# BRAAVOS

**Load two short programs, and this chip speaks a protocol it was not designed for: by itself, without a host, with edges placed to 8.3 ns.**

A protocol emulator for the Jane Street x Tiny Tapeout contest. IHP SG13CMOS5L, 8x4 tiles, 60 MHz, 19 protocol pins.

> **The chip is on the branch [`combined-undo-twins`](https://github.com/lucasew0/ttihp-js-asic/tree/combined-undo-twins).** This branch still holds the empty Tiny Tapeout template. Start with [the README over there](https://github.com/lucasew0/ttihp-js-asic/tree/combined-undo-twins#readme).

![One wire: a request, and the answer that the chip gives by itself 10 us later](https://raw.githubusercontent.com/lucasew0/ttihp-js-asic/combined-undo-twins/demos/1-spec-to-wire/wave.svg)

*A bus invented after the chip's logic was finished. [One page of rules](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/demos/1-spec-to-wire/SPEC.md) became 29 + 51 words of program. A peer written from the same page asks 4,000 times and
measures every answer.*

**[Try the chip in your browser](https://lucasew0.github.io/ttihp-js-asic/try/)**: one page that runs its Verilog. Or on Debian and Ubuntu:

```sh
git clone -b combined-undo-twins https://github.com/lucasew0/ttihp-js-asic && cd ttihp-js-asic
sudo apt install verilator
pip install -r demos/requirements.txt
python demos/1-spec-to-wire/run.py          # 35 s: 4,000 checked exchanges on a bus that the chip was not designed for
```

| Read | For |
|---|---|
| [README](https://github.com/lucasew0/ttihp-js-asic/tree/combined-undo-twins#readme) | what we claim, with the command that checks each claim |
| [Ten-minute write-up](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/docs/writeup.md) | how it works, what is new and what is not, what went wrong |
| [From a page of rules to a program](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/docs/first-program.md) | writing your own protocol, in six steps |
| [Architecture](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/docs/architecture.md), [registers and instructions](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/docs/registers.md) | the details |
| [Demos](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/demos/README.md), [examples](https://github.com/lucasew0/ttihp-js-asic/tree/combined-undo-twins/examples) | six demos; 22 programs for 9 protocols |
| [Every protocol](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/docs/protocols.md), [every test](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/verify/README.md) | 45 real protocols that we did not choose, proofs, other people's circuits |
| [How we used AI](https://github.com/lucasew0/ttihp-js-asic/blob/combined-undo-twins/docs/ai.md) | and what that means for what you can trust |

Everything so far is simulation and layout. Nothing has run on hardware yet.

Team: Piyush, Aryan, Aanandii, Ayush, Manish, Lucas. Licence: [Apache 2.0](LICENSE).
