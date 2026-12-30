// The chip and what stands around it: the host's SPI port, a device on its pins (verify/teach/plug.py), a cable to a second chip
// (verify/cable/link.py). `wasm` is the chip's Verilog. Nothing in here knows what the chip will do.
let wasm;
const CSN = 1 << 6, SCK = 1 << 7, MOSI = 1 << 5;
const eng = (e, off) => 0x8000 + 0x20 * e + off;
const E = { START: 1, DIV: 3, SHIFT: 5, LANEIN0: 8, STATUS: 11, PC: 15 };
const G = { CTRL: 0x8080, PINSEL: 0x8082, CRC0: 0x8090, CRC1: 0x80a0, MBOX: 0x80b0, MBOX_STAT: 0x80b1, HOST_IRQ: 0x80b2 };
const pinsel = (e, lane) => 0x10 | e << 2 | lane;

class SpiHost {                                         // needs clocks(n, ui) and `miso`; five clocks are half a period
  half = 5;
  transfer(data) {
    const h = this.half, out = [];
    this.clocks(h, 0);
    for (const byte of data) {
      let v = 0;
      for (let i = 7; i >= 0; i--) {
        const bit = byte >> i & 1 ? MOSI : 0;
        this.clocks(h, bit);
        v = v << 1 | this.miso;
        this.clocks(h, bit | SCK);
      }
      out.push(v);
    }
    this.clocks(h, 0);
    this.clocks(h, CSN);
    return out;
  }
  write(addr, words) { this.transfer([2, addr >> 8, addr & 255, ...[words].flat().flatMap(w => [w >> 8 & 255, w & 255])]); }
  read(addr) { const d = this.transfer([3, addr >> 8, addr & 255, 0, 0, 0]); return d[4] << 8 | d[5]; }
  setup(e, prog, { div = 1, frac = 0, shift = 0, code = 0, lanecfg = 0, lanein0 = 0 }) {
    this.write(0x4000 + 32 * e, prog.words);
    this.write(eng(e, E.START), [0, prog.target << 8 | prog.wrap, div, frac, shift, code, lanecfg, lanein0, 0, 0]);
  }
}

class Board extends SpiHost {                           // one chip. Wires are looked at, and changed, on both edges of the clock
  constructor() {
    super();
    this.p = wasm._one_make();
    this.n = 0; this.ui = CSN; this.uio = 0xff; this.rst = 0; this.out = 0;
    this.clocks(10, CSN);
    this.rst = 1;
    this.clocks(5, CSN);
  }
  get ns() { return this.n * CLOCK; }
  get miso() { return this.out >> 7 & 1; }
  device() {}
  look() {}
  clock(n) { this.clocks(n, CSN); }
  clocks(n, ui) {
    for (; n > 0; n--) {
      const t = this.n * CLOCK;
      this.device(t);
      this.look(t, this.out = wasm._one_edge(this.p, ui, this.uio, this.rst, 1));
      this.device(t + CLOCK / 2);
      this.look(t + CLOCK / 2, this.out = wasm._one_edge(this.p, ui, this.uio, this.rst, 0));
      this.n++;
    }
  }
  drop() { wasm._one_drop(this.p); }
}

// ------------------------------------------------------------------------------------------- a device that brings its own driver
class Socket extends Board {
  constructor(firmware) {
    super();
    this.level = [0, 0, 0]; this.plan = []; this.sent = [[0, [null, null, null]]]; this.seen = []; this.last = -1; this.foul = 0; this.allowed = 0;
    this.uio = 0xf0;
    this.good = firmware.good;
    this.write(0, firmware.ram);
    this.setup(0, { words: firmware.ear, target: 0, wrap: firmware.ear.length - 1 }, { div: UNIT / 2, shift: 3 << 10 });
    this.write(G.CRC0, [31 | 1 << 6 | 1 << 9, 0x1db7, 0x04c1, 0xffff, 0xffff]);
    this.write(G.CTRL, 0xd01);
  }
  device(now) {
    if (!this.plan?.length || this.plan[0][0] > now) return;
    while (this.plan.length && this.plan[0][0] <= now) this.level = this.plan.shift()[1];
    this.uio = 0xf0 | this.level[0] | this.level[1] << 1 | this.level[2] << 2;
    this.seen.push([now, this.level]);
  }
  look(now, out) {
    out >>= 8;
    if (out === this.last || !this.sent) return;
    this.last = out;
    const oe = out >> 8 & 255;
    if (oe & ~this.allowed) this.foul++;
    const levels = [1, 2, 3].map(i => oe >> i & 1 ? out >> i & 1 : null);
    if ("" + this.sent.at(-1)[1] !== "" + levels) this.sent.push([now, levels]);
  }
  play(events, after = 0) {
    const t = this.ns + after;
    this.plan = events.map(([x, v]) => [t + x, v]);
    this.clock(Math.trunc((after + (events.length ? events.at(-1)[0] : 0)) / CLOCK) + 2);
  }
  teach(words, rest) {
    const [edges, end] = pulses(words);
    this.play([...edges.map(([t, v]) => [t, [v, rest[1], rest[2]]]), [end, rest]]);
    this.clock(Math.trunc(40000 / CLOCK));
  }
  learned() { return this.read(this.good); }
  heard(most = 64) { const out = []; while (out.length < most && this.read(G.MBOX_STAT) & 0x80) out.push(this.read(G.MBOX)); return out; }
  say(words) {                                          // a chip that knows nothing takes nothing, so there is an end to the waiting
    for (const w of words) { for (let i = 0; i < 400 && (this.read(G.MBOX_STAT) & 7) > 3; i++); this.write(G.MBOX, w); }
  }
  since(t0) {                                           // edges of W1 to W3 from then on, and the levels before
    const before = this.sent.filter(([t]) => t <= t0).at(-1)[1];
    return [before, [0, 1, 2].map(i => {
      const wave = [];
      let last = before[i];
      for (const [t, now] of this.sent) if (t > t0 && now[i] !== last) wave.push([t, last = now[i]]);
      return wave;
    })];
  }
}

// One message, as plug.talk does it. {bad: null or what is wrong, bits, answer, got, from, to}
function talk(b, p, lesson, r) {
  const bits = p.message(r), answer = p.message(r), from = b.ns, one = { bits, answer: p.dir === "both" ? answer : null, from };
  const end = (bad, got) => ({ ...one, bad, got, to: b.ns });
  const same = (x, y) => x.length === y.length && x.every((v, i) => v === y[i]);
  if (p.dir === "rx") {
    b.play(p.wave(bits, r), 3 * p.period);
    b.clock(Math.trunc(3 * p.period / CLOCK) + 300);
    one.done = b.ns;
    const got = lesson.got(b.heard());
    return end(same(got, bits) ? null : got.length !== bits.length ? `${got.length} bits` : "wrong bits", got);
  }
  const long = 1.6 * (p.wave(bits, r).length && p.wave(bits, r).at(-1)[0]) + 12 * p.period;
  let want = bits, got = null;
  if (p.dir === "tx") {
    b.say(lesson.send(bits));
    b.clock(Math.trunc(long / CLOCK) + 600);
  } else {
    b.say(lesson.send(answer));
    b.clock(400);
    b.play(p.wave(bits, r), 3 * p.period);
    b.clock(Math.trunc((p.width + 8) * p.period / CLOCK) + 600);
    one.done = b.ns;
    got = lesson.got(b.heard());
    if (!same(got, bits)) return end(got.length !== bits.length ? `question: ${got.length} bits` : "question: wrong bits", got);
    want = answer;
  }
  one.done ??= b.ns;
  const [before, waves] = b.since(from), wire = p.lanes > 1 ? 1 : 0;
  if (before[wire] !== p.rest[wire]) return end(`at rest ${before[wire] ?? "nobody holds the wire"}`, got);
  if (wire) { waves[0].unshift([0, before[0]]); waves[2].unshift([0, before[2]]); }
  return end(p.judge(want, ...waves), got);
}

function visit(b, p, r, messages = 3, { teach = true, lesson = new Lesson(p), words = lesson.words } = {}) {
  b.allowed = 0xe;
  const known = b.learned(), from = b.ns;
  if (teach) b.teach(words, p.rest); else b.play([[0, p.rest]]);
  const out = { lesson, from, taught: b.ns, understood: teach && b.learned() === (known + 1 & 0xffff), talks: [] };
  b.heard();
  if (teach && !out.understood) return out;
  for (let i = 0; i < messages; i++) out.talks.push(talk(b, p, lesson, r));
  return out;
}

// ------------------------------------------------------------------------------------------- the Loft bus of demo 1, with anybody's program
const LOFT = { address: 5, tick: 15 };
const loftCheck = (word, first) => {                    // the remainder by x^7 + x^3 + 1
  let c = first;
  for (let i = 15; i >= 0; i--) c = (c << 1 ^ ((c >> 6 ^ word >> i) & 1 ? 0x09 : 0)) & 0x7f;
  return c;
};

class Loft extends Board {
  constructor(bit, byte) {                              // two assembled programs
    super();
    this.pull = 0; this.line = [[0, 1]]; this.who = [[0, 0]]; this.plan = [];
    this.write(0, byte.words);
    this.write(0x4000, bit.words);
    this.write(eng(0, E.START), [0, bit.target << 8 | bit.wrap, LOFT.tick, 0, 3 << 10, 0, 9, 0]);
    this.write(G.CRC0, [6 | 1 << 6 | 1 << 9, 0x09, 0, 0x7f, 0]);
    this.write(G.CRC1, [6 | 1 << 6, 0x09, 0, 0x2a, 0]);
    this.write(G.PINSEL, [pinsel(0, 0)]);
    this.write(G.CTRL, 0x101);
    this.clock(600);
  }
  device(now) {
    if (!this.plan) return;
    while (this.plan.length && this.plan[0][0] <= now) this.pull = this.plan.shift()[1];
    const chip = this.out >> 16 & ~(this.out >> 8) & 1, v = this.pull || chip ? 0 : 1;
    if ((this.out >> 16 & this.out >> 8 & 1) && this.line) this.pushes = true;
    if (v !== this.line.at(-1)[1]) { this.line.push([now, v]); this.who.push([now, this.pull ? 1 : chip ? 2 : this.who.at(-1)[1]]); }
    this.uio = 0xfe | v;
  }
  // A request of 23 bits (or fewer) and what the chip makes of it. Times in us from the first fall
  ask(word, flips = 0, bits = 23) {
    const all = (word << 7 | loftCheck(word, 0x7f)) ^ flips, start = this.ns + 1000, plan = [[0, 1], [2500, 0]];
    for (let i = 0; i < bits; i++) plan.push([3500 + 2000 * i, 1], [3500 + 2000 * i + (all >> 22 - i & 1 ? 500 : 1250), 0]);
    this.plan = plan.map(([t, v]) => [start + t, v]);
    this.pushes = false;
    this.clock(Math.trunc((3500 + 2000 * bits + 72000) / CLOCK));
    const line = this.line.filter(([t]) => t >= start).map(([t, v]) => [(t - start) / 1000, v]);
    return { word, bits, all, line, asked: line.filter(([t]) => t < 3.4 + 2 * bits - 0.6), ...this.judge(line, 3.5 + 2 * (bits - 1)) };
  }
  judge(line, last) {                                   // the page's rules 2, 3, 4, 7 and 9 for whatever follows the request's last fall
    const reply = line.filter(([t]) => t > last + 1.6);
    if (!reply.length) return { silent: true };
    const falls = reply.filter(([, v]) => !v).map(([t]) => t), rises = reply.filter(([, v]) => v).map(([t]) => t), wait = falls[0] - last;
    const bad = [], off = (t, want, what) => { if (Math.abs(t - want) > 0.1 + 0.03 * want) bad.push(what); };
    if (this.pushes) bad.push("the pin pushes the wire high instead of letting go");
    if (wait < 8 || wait > 12) bad.push(`it comes after ${wait.toFixed(1)} us, the rules want 8 to 12`);
    if (falls.length !== 24 || rises.length !== 24) { bad.push(`${falls.length - 1} bits, the rules want 23`); return { wait, bad, reply }; }
    off(rises[0] - falls[0], 2.5, "the mark's length");
    off(falls[1] - falls[0], 3.5, "the pause behind the mark");
    let value = 0;
    for (let i = 1; i < 24; i++) {
      const low = rises[i] - falls[i], one = low < 0.875;
      value = value * 2 + one;
      off(low, one ? 0.5 : 1.25, `the length of bit ${i}`);
      if (i < 23) off(falls[i + 1] - falls[i], 2, `the distance from bit ${i} to the next`);
    }
    const word = value >> 7;
    if ((value & 0x7f) !== loftCheck(word, 0x2a)) bad.push("the check bits are wrong");
    return { wait, bad, reply, answer: word, start: falls[0], falls };
  }
}

// ------------------------------------------------------------------------------------------- two chips on a cable
class End extends SpiHost {
  constructor(link, i) { super(); this.link = link; this.i = i; }
  clocks(n, ui) { this.link.ui[this.i] = ui; this.link.run(n); }
  get miso() { return wasm._two_out(this.link.p) >> (this.i ? 15 : 7) & 1; }
  load(f) {
    this.write(0, f.ram[this.i]);
    for (let e = 0; e < 4; e++) {
      this.write(0x4000 + 32 * e, f.bits);
      this.write(eng(e, E.DIV), [f.slowest, 0, 3 << 10]);
      this.write(eng(e, E.LANEIN0), e);
      this.write(eng(e, E.PC), 15);
      this.write(eng(e, E.START), 0);
      this.write(G.PINSEL + e, pinsel(e, 0));
    }
    this.write(G.CRC0, [15, 0x1021, 0, 0xffff, 0]);
    this.write(G.CTRL, 0x90f);
  }
  ticks() { return [0, 1, 2, 3].map(e => this.read(eng(e, E.DIV))); }                // clocks an eighth of a bit takes, wire by wire
}

const OPEN = 4, LOG = 1 << 16, DARK = 12000;                                          // a loss of power takes 0.2 ms
class Link {
  constructor(firmware) {
    this.p = wasm._two_make();
    this.log = wasm._malloc(4 * LOG);
    this.n = 0; this.ui = [CSN, CSN]; this.level = 15; this.waves = [0, 1, 2, 3].map(() => [[0, 1]]);
    this.netA = [0, 1, 2, 3]; this.netB = [0, 1, 2, 3]; this.stuck = 0; this.rate = [255, 255, 255, 255]; this.rst = 0;
    this.plug();
    this.run(10);
    this.rst = 1;
    this.run(5);
    this.ends = [new End(this, 0), new End(this, 1)];
    this.ends[1].load(firmware);
    this.ends[0].load(firmware);
    this.sent = [[], []]; this.got = [[], []]; this.count = [0, 0]; this.firmware = firmware;
    this.next = [0, 0]; this.seen = [0, 0]; this.gone = 0; this.right = true;                   // the judge's
    this.said = [-1, -1];                       // messages up to this number may go down with a chip's power
    this.fallen = -1; this.until = 0; this.told = true;
  }
  plug() {
    const pack = (l, n) => l.reduce((a, v, i) => (a | v << n * i) >>> 0, 0);
    wasm._two_wires(this.p, pack(this.netA, 3), pack(this.netB, 3), pack(this.rate, 8), this.stuck);
  }
  run(n) {
    const k = wasm._two_run(this.p, n, this.rst, this.ui[0], this.ui[1], this.log, LOG), at = this.log >> 2;
    for (let i = 0; i < k; i++) {
      const v = wasm.HEAPU32[at + i], levels = v & 15;
      for (let w = 0; w < 4; w++) if ((levels ^ this.level) >> w & 1) this.waves[w].push([this.n + (v >>> 4), levels >> w & 1]);
      this.level = levels;
    }
    this.n += n;
  }
  // Both hosts: put a message of two words in if there is room, take out what has come. A message is its number, so every loss shows
  step(talking = true) {
    if (this.fallen >= 0 && this.n >= this.until) {                                             // the power is back: its host loads it again
      wasm._two_power(this.p, 0); this.run(5);
      this.ends[this.fallen].load(this.firmware);
      this.fallen = -1;
    }
    if (!this.told && this.fallen < 0 && this.ends[this.other].read(G.HOST_IRQ)) { this.told = true; this.said[this.other] = this.count[this.other]; }
    this.ends.forEach((end, i) => {
      if (i === this.fallen) return;
      const stat = end.read(G.MBOX_STAT);
      if (talking && (stat & 7) <= 2) {
        const m = this.count[i]++, w = [m >> 16 & 0xffff, m & 0xffff];
        end.write(G.MBOX, w[0]); end.write(G.MBOX, w[1]);
        this.sent[i].push(...w);
      }
      for (let k = 0; k < 16 && end.read(G.MBOX_STAT) & 0x80; k++) this.got[1 - i].push(end.read(G.MBOX));
    });
  }
  // One chip loses its power. What it has said and what is on its way to it may be lost, but nothing that the other host says after it was told
  pull(i) {
    this.other = 1 - i;
    this.ends[this.other].write(G.HOST_IRQ, 0);
    if (this.got[this.other].length % 2) this.got[this.other].pop();                            // half a message is none
    this.judge();
    wasm._two_power(this.p, 1 << i); this.ui[i] = CSN;
    this.fallen = i; this.until = this.n + DARK; this.told = false; this.said[i] = this.count[i];
  }
  // got[i]: what end i has said and the other one received. The numbers must follow each other
  judge() {
    this.got.forEach((g, i) => {
      for (; this.seen[i] + 1 < g.length; this.seen[i] += 2) {
        const m = g[this.seen[i]] * 65536 + g[this.seen[i] + 1];
        if (m > this.next[i] && m <= this.said[i]) this.gone += m - this.next[i]; else if (m !== this.next[i]) this.right = false;
        this.next[i] = m + 1;
      }
    });
    return this.right;
  }
  drop() { wasm._two_drop(this.p); wasm._free?.(this.log); }
}
