// What verify/teach/made_up.py, verify/teach/lesson.py and sw/braavos/{bitasm,byteasm}.py do, once more in JavaScript, name for name and
// draw for draw: protocol 7 of seed "demo" is the same here and in demos/3-own-driver. run.py compares the two.
const CLOCK = 1e3 / 60;                                 // ns

// ---------------------------------------------------------------------------------------------------- chance, as Python has it
function sha512(bytes) {
  const M = (1n << 64n) - 1n, primes = [];
  for (let n = 2; primes.length < 80; n++) if (primes.every(p => n % p)) primes.push(n);
  const root = (n, k) => {                              // the first 64 bits behind the point of the k-th root of n
    const big = BigInt(n) << BigInt(64 * k);
    let lo = 0n, hi = 1n << 72n;
    while (hi - lo > 1n) { const m = (lo + hi) >> 1n; if (m ** BigInt(k) <= big) lo = m; else hi = m; }
    return lo & M;
  };
  const K = primes.map(p => root(p, 3)), H = primes.slice(0, 8).map(p => root(p, 2));
  const m = [...bytes, 128];
  while (m.length % 128 !== 112) m.push(0);
  const bits = BigInt(bytes.length * 8);
  for (let i = 15; i >= 0; i--) m.push(Number(bits >> BigInt(8 * i) & 255n));
  const rot = (x, n) => (x >> BigInt(n) | x << BigInt(64 - n)) & M;
  for (let at = 0; at < m.length; at += 128) {
    const w = [];
    for (let i = 0; i < 16; i++) w.push(m.slice(at + 8 * i, at + 8 * i + 8).reduce((a, b) => a << 8n | BigInt(b), 0n));
    for (let i = 16; i < 80; i++) {
      const a = w[i - 15], b = w[i - 2];
      w.push(w[i - 16] + (rot(a, 1) ^ rot(a, 8) ^ a >> 7n) + w[i - 7] + (rot(b, 19) ^ rot(b, 61) ^ b >> 6n) & M);
    }
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 80; i++) {
      const t = h + (rot(e, 14) ^ rot(e, 18) ^ rot(e, 41)) + (e & f ^ (M ^ e) & g) + K[i] + w[i];
      const u = (rot(a, 28) ^ rot(a, 34) ^ rot(a, 39)) + (a & b ^ a & c ^ b & c);
      [a, b, c, d, e, f, g, h] = [t + u & M, a, b, c, d + t & M, e, f, g];
    }
    [a, b, c, d, e, f, g, h].forEach((v, i) => { H[i] = H[i] + v & M; });
  }
  return H.flatMap(v => [...Array(8).keys()].map(i => Number(v >> BigInt(56 - 8 * i) & 255n)));
}

class Random {                                          // random.Random(number or text): the Mersenne Twister
  constructor(seed) {
    let key;
    if (typeof seed === "string") {
      const b = [...new TextEncoder().encode(seed)], all = [...b, ...sha512(b)].reverse();
      key = [];
      for (let i = 0; i < all.length; i += 4) key.push(((all[i + 3] ?? 0) << 24 | (all[i + 2] ?? 0) << 16 | (all[i + 1] ?? 0) << 8 | all[i]) >>> 0);
      while (key.length > 1 && !key[key.length - 1]) key.pop();
    } else key = [seed];
    const s = this.s = new Uint32Array(624);
    s[0] = 19650218;
    for (let i = 1; i < 624; i++) s[i] = Math.imul(1812433253, s[i - 1] ^ s[i - 1] >>> 30) + i;
    let i = 1, j = 0;
    for (let k = Math.max(624, key.length); k; k--) {
      s[i] = (s[i] ^ Math.imul(s[i - 1] ^ s[i - 1] >>> 30, 1664525)) + key[j] + j;
      if (++i >= 624) { s[0] = s[623]; i = 1; }
      if (++j >= key.length) j = 0;
    }
    for (let k = 623; k; k--) {
      s[i] = (s[i] ^ Math.imul(s[i - 1] ^ s[i - 1] >>> 30, 1566083941)) - i;
      if (++i >= 624) { s[0] = s[623]; i = 1; }
    }
    s[0] = 0x80000000;
    this.i = 624;
  }
  next() {
    const s = this.s;
    if (this.i >= 624) {
      for (let k = 0; k < 624; k++) {
        const y = s[k] & 0x80000000 | s[(k + 1) % 624] & 0x7fffffff;
        s[k] = s[(k + 397) % 624] ^ y >>> 1 ^ (y & 1 ? 0x9908b0df : 0);
      }
      this.i = 0;
    }
    let y = s[this.i++];
    y ^= y >>> 11; y ^= y << 7 & 0x9d2c5680; y ^= y << 15 & 0xefc60000; y ^= y >>> 18;
    return y >>> 0;
  }
  random() { const a = this.next() >>> 5, b = this.next() >>> 6; return (a * 67108864 + b) / 9007199254740992; }
  bits(k) { return this.next() >>> 32 - k; }
  below(n) { const k = 32 - Math.clz32(n); let r = this.bits(k); while (r >= n) r = this.bits(k); return r; }
  int(a, b) { return a + this.below(b - a + 1); }
  choice(l) { return l[this.below(l.length)]; }
  uniform(a, b) { return a + (b - a) * this.random(); }
}

const range = (a, b, step = 1) => { const out = []; for (let i = a; i < b; i += step) out.push(i); return out; };
const round = x => Math.abs(x % 1) === 0.5 ? 2 * Math.round(x / 2) : Math.round(x);                                    // a half goes to the even number
const mod = (a, b) => (a % b + b) % b;

function pySet(values) {                                // the order in which Python goes through a small set of numbers: it decides between equals
  const P = (1n << 61n) - 1n, table = Array(8).fill(null);
  for (const v of values) {
    let e = 0, m = v;
    while (m % 1) { m *= 2; e++; }
    const hash = (BigInt(m) << BigInt((61 - e % 61) % 61)) % P;
    let i = Number(hash & 7n), perturb = hash;
    while (table[i] !== null && table[i] !== v) { perturb >>= 5n; i = Number(BigInt(i) * 5n + 1n + perturb & 7n); }
    table[i] = v;
  }
  return table.filter(v => v !== null);
}

// ---------------------------------------------------------------------------------------------------- the assemblers
class AsmError extends Error {}
const number = t => {
  if (!/^[+-]?(0x[0-9a-f]+|0b[01]+|\d+)$/i.test(t ?? "")) throw new AsmError(`"${t ?? ""}" is not a number or a name that is known`);
  return t[0] === "-" ? -Number(t.slice(1)) : Number(t.replace("+", ""));
};

function lines(text, comment) {                         // [what stands there, its line in the text], labels taken off by `each`
  return text.split("\n").map((raw, i) => [raw.split(comment)[0].trim(), i + 1]).filter(([l]) => l);
}

function bitasm(text) {
  const labels = {}, code = [];
  let target = 0, wrap = null;
  for (let [line, at] of lines(text, /[;#]/)) {
    for (let m; (m = /^([A-Za-z_]\w*):\s*(.*)$/.exec(line));) { labels[m[1]] = code.length; line = m[2].trim(); }
    if (!line) continue;
    if (line === ".wrap_target") target = code.length;
    else if (line === ".wrap") wrap = code.length - 1;
    else code.push([line, at]);
  }
  if (!code.length) throw new AsmError("empty program");
  if (code.length > 32) throw new AsmError(`${code.length} words, but a store holds 32`);
  const words = code.map(([line, at]) => {
    try { return bitword(line, labels); } catch (e) { e.message = `line ${at}: ${e.message}`; throw e; }
  });
  return { words, labels, target, wrap: wrap ?? code.length - 1, lines: code.map(c => c[1]) };
}

function bitword(line, labels) {
  const CONDS = ["always", "x--", "y--", "pin", "reflex", "coll", "txavail", "rxspace", "err", "txempty", "doorbell", "late", "badsum"];
  const CTL = ["pull", "push", "irq", "clr", "crcinit", "mode", "halt", "nop", "keep", "undo"];
  const pick = (table, t) => { if (!Object.hasOwn(table, t ?? "")) throw new AsmError(`"${t ?? ""}" does not belong here`); return table[t]; };
  const lane = t => { const m = /^l([0-3])$/.exec(t ?? ""); if (!m) throw new AsmError(`a lane l0 to l3 belongs here, not "${t ?? ""}"`); return +m[1]; };
  const flags = (table, l) => l.reduce((a, t) => a | pick(table, t), 0);
  const toks = line.replace(/,/g, " ").split(/\s+/), rest = [];
  let side = 0, delay = 0;
  for (let i = 0; i < toks.length; i++) {
    const m = /^\[(\d+)\]$/.exec(toks[i]);
    if (m) { delay = +m[1]; if (delay > 7) throw new AsmError("a delay is at most [7]"); }
    else if (toks[i] === "side") side = pick({ 0: 1, 1: 2, "~": 3 }, toks[++i]);
    else rest.push(toks[i]);
  }
  const op = (rest[0] ?? "").toLowerCase(), a = rest.slice(1), more = side << 11 | delay << 8;
  if (op === "jmp") {
    if (more) throw new AsmError("jmp takes no side-set or delay");
    const inv = (a[0] ?? "").startsWith("!"), cond = CONDS.indexOf((a[0] ?? "").replace(/^!+/, ""));
    let to = a.slice(1), l = 0;
    if (/^l[0-3]$/.test(to[0] ?? "")) l = lane(to.shift());
    const t = cond < 0 ? a[0].replace(/^!+/, "") : to[0];
    return inv << 12 | Math.max(cond, 0) << 8 | l << 6 | (Object.hasOwn(labels, t ?? "") ? labels[t] : number(t)) & 0x3f;
  }
  if (op === "wait") {
    if (["high", "low", "rise", "fall"].includes(a[0]))
      return 1 << 13 | more | ["high", "rise"].includes(a[0]) << 7 | a.slice(2).includes("resync") << 6 | lane(a[1]) << 4 | ["rise", "fall"].includes(a[0]);
    return 1 << 13 | more | !(a[0] ?? "").startsWith("!") << 7 | pick({ txavail: 2, doorbell: 3, reflex: 4 }, (a[0] ?? "").replace(/^!+/, ""));
  }
  if (op === "out") return 2 << 13 | more | lane(a[0]) << 6 | pick({ tsr: 0, sum: 0, 0: 1, 1: 2, reflex: 3 }, a[1]) << 4 | a.slice(2).includes("crc") << 3 | (a[1] === "sum");
  if (op === "in") return 3 << 13 | more | lane(a[0]) << 6 | a.includes("dec") << 5 | a.includes("crc") << 4 | a.includes("sum");
  if (op === "set") {
    let v = 0;
    for (const x of a) { const [l, b] = x.split("="); v |= 1 << lane(l) + 4 | (number(b) & 1) << lane(l); }
    return 4 << 13 | more | v;
  }
  if (op === "ld") {
    if (delay) throw new AsmError("ld takes no delay");
    const src = { rx: 1, rxcnt: 2 }[a[1]] ?? 0;
    return 5 << 13 | pick({ x: 0, y: 1 }, a[0]) << 12 | src << 10 | (src ? 0 : number(a[1]) & 0xff);
  }
  const c = CTL.indexOf(op);
  if (c < 0) throw new AsmError(`there is no instruction "${op}"`);
  const arg = op === "pull" || op === "push" ? +a.includes("block") : op === "clr" ? flags({ reflex: 1, coll: 2, err: 4, rx: 8 }, a)
    : ["crcinit", "keep", "undo"].includes(op) ? flags({ tx: 1, rx: 2 }, a) : op === "mode" ? flags({ txstuff: 1, rxdestuff: 2 }, a) : 0;
  return 6 << 13 | more | c << 4 | arg;
}

function byteasm(text, given = {}) {
  const ALU = ["add", "sub", "and", "or", "xor", "shl", "shr", "mov"], BR = ["b", "beq", "bne", "bcs", "bcc", "bmi", "bpl"];
  const names = { ...given }, labels = {}, items = [], words = [];
  let pc = 0;
  for (let [line, at] of lines(text, /[;#]/)) {
    const c = /^([A-Za-z_]\w*)\s*=\s*(.+)$/.exec(line);
    if (c) { names[c[1]] = number(c[2].trim()); continue; }
    for (let m; (m = /^([A-Za-z_]\w*):\s*(.*)$/.exec(line));) { labels[m[1]] = pc; line = m[2].trim(); }
    if (!line) continue;
    items.push([pc, line, at]);
    pc += line.split(/\s+/)[0].toLowerCase() === "li" ? 2 : 1;
  }
  if (pc > 512) throw new AsmError(`${pc} words, but the memory holds 512`);
  const val = t => labels[t] ?? names[t] ?? number(t);
  const reg = t => { const m = /^r([0-7])$/i.exec(t ?? ""); if (!m) throw new AsmError(`a register r0 to r7 belongs here, not "${t ?? ""}"`); return +m[1]; };
  for (const [pc, line, at] of items) try {
    const [, op0, tail] = /^(\S+)\s*(.*)$/.exec(line), op = op0.toLowerCase(), a = tail ? tail.split(",").map(x => x.trim()) : [];
    const imm8 = { ldi: 2, lui: 3, cmpi: 12, andi: 13 }[op];
    if (ALU.includes(op)) words.push(reg(a[0]) << 9 | reg(a[1]) << 6 | ALU.indexOf(op));
    else if (op === "addi") words.push(1 << 12 | reg(a[0]) << 9 | reg(a[1]) << 6 | val(a[2]) & 0x3f);
    else if (imm8) words.push(imm8 << 12 | reg(a[0]) << 9 | val(a[1]) & 0xff);
    else if (op === "li") { const v = val(a[1]) & 0xffff; words.push(2 << 12 | reg(a[0]) << 9 | v & 0xff, 3 << 12 | reg(a[0]) << 9 | v >> 8); }
    else if (op === "ld" || op === "st") {
      const m = /^\[\s*(r[0-7])\s*(?:([+-])\s*(\w+))?\s*\]$/.exec(a[1] ?? "");
      if (!m) throw new AsmError(`bad address "${a[1] ?? ""}"`);
      words.push((op === "ld" ? 4 : 5) << 12 | reg(a[0]) << 9 | reg(m[1]) << 6 | (m[3] ? val(m[3]) * (m[2] === "-" ? -1 : 1) : 0) & 0x3f);
    } else if (op === "in" || op === "out") words.push((op === "in" ? 6 : 7) << 12 | reg(a[0]) << 9 | val(a[1]) & 0xff);
    else if (BR.includes(op)) {
      const off = val(a[0]) - (pc + 1);
      if (off < -128 || off > 127) throw new AsmError("branch out of range");
      words.push(8 << 12 | BR.indexOf(op) << 8 | off & 0xff);
    } else if (op === "jal" || op === "call") words.push(9 << 12 | (op === "jal" ? reg(a[0]) : 7) << 9 | val(a[op === "jal" ? 1 : 0]) & 0x1ff);
    else if (op === "jr" || op === "ret") words.push(10 << 12 | (op === "jr" ? reg(a[0]) : 7) << 6);
    else if (op === "waitev") words.push(11 << 12 | val(a[0]) & 0xff);
    else if (op === "shli" || op === "shri") words.push(14 << 12 | reg(a[0]) << 9 | (op === "shri") << 4 | val(a[1]) & 15);
    else if (op === "halt") words.push(0xf001);
    else if (op === "nop") words.push(0xf000);
    else if (op === ".word") words.push(val(a[0]) & 0xffff);
    else throw new AsmError(`there is no instruction "${op}"`);
  } catch (e) { e.message = `line ${at}: ${e.message}`; throw e; }
  return { words, labels };
}

// ---------------------------------------------------------------------------------------------------- made-up protocols (made_up.py)
const FAMILIES = ["async", "nrz", "manch", "pwm", "ppm", "sync", "sync2", "reply"];

class Protocol {
  // `want`: things that somebody chose instead of chance: pulse (ns), idle, width, count
  constructor(seed, i, shortest = [40, 4000], want = {}) {
    const r = new Random(`${seed}/${i}`);
    this.name = `${seed}/${i}`;
    this.family = FAMILIES[i % 8];
    this.dir = this.family === "reply" ? "both" : ["rx", "tx"][Math.floor(i / 8) % 2];
    const drawn = Math.exp(r.uniform(Math.log(shortest[0]), Math.log(shortest[1]))), f = this.pulse = want.pulse ?? drawn;
    const idle = r.bits(1);
    this.idle = want.idle ?? idle;
    this.active = 1 - this.idle;
    this.width = r.int(5, 16); this.count = r.int(1, 4);
    this.jitter = r.uniform(0, 0.05) * f;
    this.off = r.uniform(-1.5, 1.5) * (this.family === "pwm" || this.family === "ppm" ? 2 : 1) / 100;
    this.period = f;
    if (this.framed) this.width = r.int(5, 13);
    if (this.family === "nrz") this.run = r.int(3, 7);
    if (this.family === "manch") {
      const all = range(5, 17).flatMap(w => range(1, 5).filter(m => w * m <= 32).map(m => [w, m]));
      [this.width, this.count] = r.choice(all);
      this.period = 2 * f; this.polarity = r.bits(1);
    }
    if (want.width) this.width = this.framed ? Math.min(13, want.width) : want.width;
    if (want.count) this.count = this.family === "manch" ? Math.min(want.count, Math.floor(32 / this.width)) : want.count;
    if (this.family === "reply") this.count = 1;
    if (this.family === "pwm") {
      const high = f * r.uniform(1.6, 4), low = f * r.uniform(1, 3);
      this.long1 = r.bits(1);
      [this.zero, this.one] = this.long1 ? [f, high] : [high, f];
      this.period = high + low;
    }
    if (this.family === "ppm") {
      this.mark = f * r.uniform(1, 2);
      const gap = f * r.uniform(1, 2);
      this.long1 = r.bits(1);
      const wide = gap + Math.max(1.5 * f, gap * r.uniform(0.8, 2));
      [this.zero, this.one] = this.long1 ? [gap, wide] : [wide, gap];
    }
    if (this.lanes > 1) {
      this.period = 2 * f; this.take = r.bits(1);
      this.first = (this.take === 1) === (this.idle === 0);
      this.delay = r.uniform(0, 0.15) * f;
      if (this.lanes === 3 && this.width * this.count % 2) this.width += this.width < 16 ? 1 : -1;
    }
    this.size = this.width * this.count;
  }
  get framed() { return this.family === "async" || this.family === "reply"; }
  get lanes() { return { sync: 2, sync2: 3 }[this.family] ?? 1; }
  get rest() { return this.lanes > 1 ? [0, this.idle, 0] : [this.idle, 0, 0]; }

  message(r) {
    const bits = range(0, this.size).map(() => r.bits(1));
    if (this.family === "manch") bits[0] = 1;
    if (this.family === "nrz") {
      let run = 1, last = this.active;
      bits.forEach((b, j) => {
        if (b === last && run === this.run) b = 1 - b;
        run = b === last ? run + 1 : 1; last = b; bits[j] = b;
      });
    }
    return bits;
  }
  frames(bits) { return range(0, bits.length, this.width).map(j => [this.active, ...bits.slice(j, j + this.width), this.idle]); }
  halves(bits) { return bits.flatMap(b => [1 - (b ^ this.polarity), b ^ this.polarity]); }
  steps(levels, unit, t = 0) {
    const out = [];
    let last = this.idle;
    for (const v of levels) { if (v !== last) { out.push([t, v]); last = v; } t += unit; }
    return last !== this.idle ? [...out, [t, this.idle]] : out;
  }
  edges(bits) {
    if (this.family === "nrz") return this.steps([this.active, ...bits], this.period);
    if (this.family === "manch") return this.steps(this.halves(bits), this.pulse);
    const out = [];
    let t = 0;
    for (const b of bits) {
      out.push([t, this.active], [t + (this.family === "ppm" ? this.mark : b ? this.one : this.zero), this.idle]);
      t += this.family === "ppm" ? this.mark + (b ? this.one : this.zero) : this.period;
    }
    return this.family === "pwm" ? out : [...out, [t, this.active], [t + this.mark, this.idle]];
  }
  wave(bits, r) {
    const real = t => t / (1 + this.off) + r.uniform(-this.jitter, this.jitter);
    if (this.lanes === 1) {
      let out = [], t = 0;
      if (this.framed) for (const f of this.frames(bits)) { out.push(...this.steps(f, this.period, t)); t += (f.length + r.uniform(0, 3)) * this.period; }
      else out = this.edges(bits);
      return out.map(([t, v]) => [real(t), [v, 0, 0]]);
    }
    const events = [], w = this.lanes - 1, half = this.pulse;
    let t = 0;
    for (let j = 0; j < bits.length; j += w) {
      events.push([t + (this.first ? 0 : half) + this.delay, "data", [bits[j], w === 2 ? bits[j + w - 1] : 0]], [t + half, "clock", this.active], [t + 2 * half, "clock", this.idle]);
      t += this.period;
    }
    let d = [0, 0], c = this.idle;
    return events.sort((a, b) => a[0] - b[0]).map(([t, what, v]) => { if (what === "data") d = v; else c = v; return [real(t), [d[0], c, d[1]]]; });
  }

  fits(got, ideal) {
    const tol = 0.2 * this.pulse;
    if (got.length !== ideal.length) return `${got.length} edges, want ${ideal.length}`;
    if (got.some((g, i) => g[1] !== ideal[i][1])) return "levels";
    for (let off = -15; off < 16; off++) {
      let low = Infinity, high = -Infinity;
      got.forEach((g, i) => { const d = g[0] - got[0][0] - ideal[i][0] * (1 + off / 1000); low = Math.min(low, d); high = Math.max(high, d); });
      if (high - low <= 2 * tol) return null;
    }
    return "timing";
  }
  judge(bits, data, clock, second) {
    if (this.framed) {
      let before = null;
      for (const f of this.frames(bits)) {
        const ideal = this.steps(f, this.period), bad = this.fits(data.slice(0, ideal.length), ideal);
        if (bad) return bad;
        if (before !== null && data[0][0] - before < (this.width + 2) * this.period * 0.985 - 0.4 * this.pulse) return "stop bit short";
        before = data[0][0]; data = data.slice(ideal.length);
      }
      return data.length ? "extra edges" : null;
    }
    if (this.lanes === 1) return this.fits(data, this.edges(bits));
    const taken = clock.filter(([, v]) => v === this.take).map(([t]) => t), w = this.lanes - 1;
    if (taken.length !== Math.floor(bits.length / w)) return `${taken.length} clocks, want ${Math.floor(bits.length / w)}`;
    const gaps = taken.slice(1).map((t, i) => t - taken[i]);
    if (gaps.length && (Math.min(...gaps) < this.period * 0.985 - 1 || gaps.reduce((a, b) => a + b, 0) / gaps.length > this.period * 1.4)) return "clock period";
    if (clock.slice(1).some((e, i) => e[0] - clock[i][0] < 0.6 * this.pulse)) return "clock pulse short";
    for (const [i, t] of taken.entries())
      for (const [lane, wire] of [data, second].slice(0, w).entries())
        for (const x of [-0.4, 0, 0.4]) if (wire.filter(([s]) => s <= t + x * this.pulse).at(-1)?.[1] !== bits[i * w + lane]) return `data at clock ${i}`;
    return null;
  }
}

// ---------------------------------------------------------------------------------------------------- the maker's work (lesson.py)
const MAGIC = 0xb7, UNIT = 12, SS_DPLL_HALF = 8, HALF_IN = 1 << 13, HALF_OUT = 1 << 8;
const PHASES = [0.02, 0.25, 0.48, 0.52, 0.75, 0.98];

function change(u, k) { const a = (k - 1) * round(u * 256); return 1 + (a >> 8) + 0.5 * ((a & 255) >= 128); }
const nops = n => range(0, n, 8).map(i => `nop [${Math.min(8, n - i) - 1}]`);
const hold = (op, n) => { const k = Math.min(n, 8); return [`${op} [${k - 1}]`, ...nops(n - k)]; };

function error(steps, ideal, u) {
  const first = change(u, 1), at = [[0, 0]];
  let k = 1, t = 0, best = 1e9;
  steps.forEach((s, i) => { k += s; t += ideal[i]; at.push([(change(u, k) - first) * CLOCK, t]); });
  for (let off = -14; off < 15; off += 2) {
    let low = Infinity, high = -Infinity;
    for (const [a, b] of at) { const d = a - b * (1 + off / 1000); if (d < low) low = d; if (d > high) high = d; }
    best = Math.min(best, (high - low) / 2);
  }
  return best;
}

function pattern(period, marks, least, symbol, n) {
  const r = new Random(5), bits = range(0, n).map(() => r.bits(1));
  let best = null;
  for (let whole = least.reduce((a, b) => a + b); whole < 49; whole++) {
    const near = marks.map(m => round(m / period * whole)), exact = period / whole / CLOCK;
    for (const s0 of [-1, 0, 1]) for (const s1 of [-1, 0, 1]) {
      const at = [0, near[0] + s0, near[1] + s1, whole], pieces = [at[1], at[2] - at[1], at[3] - at[2]];
      if (pieces.some((a, i) => a < least[i])) continue;
      for (const u of pySet([exact, Math.trunc(exact), Math.trunc(exact) + 1])) {
        if (u < 1 || Math.abs(u / exact - 1) > 0.08) continue;
        const parts = bits.map(b => symbol(b, pieces)), e = error(parts.flatMap(p => p[0]), parts.flatMap(p => p[1]), u);
        if (best === null || e < best[0] - 0.01) best = [e, u, pieces];
      }
    }
  }
  if (!best) throw new RangeError("no tick setting in range");
  return best.slice(1);
}

const restart = (q, late) => q + (late ? 256 : 128);
const sample = a => (a >> 8) - 1 + 0.5 * ((a & 255) >= 128);

function centre(period, width) {
  const c = period / CLOCK;
  let best = [99, Math.max(1, period / CLOCK / 2), 0];
  for (const way of c <= 12 ? [0, 1] : [0]) {
    const t = way ? c : c / 2;
    for (let q = Math.max(256, Math.trunc(t * 256 * 0.93)); q < Math.trunc(t * 256 * 1.05) + 2; q += c < 8 ? 1 : c < 60 ? 2 : 8) {
      let worst = 0;
      for (const phase of PHASES) {
        const a = restart(q >> way, phase <= 0.5);
        for (const i of [0, width >> 1, width - 1]) {
          const at = phase + sample(a + q * (way ? 1 + i : 2 + 2 * i));
          for (const k of [0.985, 1.015]) worst = Math.max(worst, Math.abs(at - (1.5 + i) * c * k));
        }
      }
      if (worst < best[0] - (way !== best[2] ? 0.02 : 0)) best = [worst, q / 256, way];
    }
  }
  return best.slice(1);
}

function between(low, high, after) {
  [low, high, after] = [low / CLOCK, high / CLOCK, after / CLOCK];
  let best = null;
  for (let q = 256; q < Math.trunc(high * 256) + 257; q += 32) {
    let room = 1e9;
    for (const phase of PHASES) {
      const a = restart(q, phase <= 0.5), at = phase + sample(a);
      room = Math.min(room, at - low, high - at, after - phase - (a >> 8));
    }
    if (!best || room > best[0]) best = [room, q / 256];
  }
  return best[1];
}

function follow(p) {
  const u = p.pulse / CLOCK, r = new Random(1), tries = [];
  if (u > 9) return u;
  for (let j = 0; j < 60; j++) {
    const k = u * (1 + (j % 5 - 2) / 2 * 0.015), one = p.message(r), bits = [...one, ...p.message(r)].slice(0, p.family === "manch" ? 33 : 66);
    if (p.family === "nrz")
      for (let i = p.run + 1; i < bits.length; i++) if (new Set(bits.slice(i - p.run, i + 1)).size === 1) bits[i] ^= 1;
    let levels = p.family === "manch" ? p.halves(bits) : [p.active, ...bits];
    if (levels[0] === p.idle) levels = levels.slice(1);
    const begin = 1 + r.random(), edges = [], line = [];
    levels.forEach((v, i) => { if (i === 0 || v !== levels[i - 1]) edges.push(Math.ceil(2 * (begin + (i + r.uniform(-1, 1) * 0.05) * k))); });
    let now = p.idle, e = 0;
    for (let c = 0; c < 2 * Math.trunc(begin + levels.length * k); c++) {
      while (e < edges.length && edges[e] <= c) { now ^= 1; e++; }
      line.push(now);
    }
    tries.push([levels, line]);
  }
  let best = null;
  const near = range(Math.max(256, Math.trunc(u * 0.85 * 256)), Math.trunc(u * 1.2 * 256), u > 3 ? 16 : 8).sort((a, b) => Math.abs(a - u * 256) - Math.abs(b - u * 256));
  for (const q of [...near, ...[Math.trunc(u), Math.trunc(u) + 1].filter(x => x).map(x => 256 * x)]) {
    let wrong = 0;
    for (const [levels, line] of tries) {
      let count = null, part = 0, last = p.idle;
      const got = [], set = v => { count = v >> 8; part = v & 255; };
      for (let i = 1; i + 1 < line.length; i += 2) {
        const half = line[i], v = line[i + 1], edge = v !== last, was = last;
        last = v;
        if (count === null) { if (edge) set(restart(q >> 1, half !== v)); continue; }
        const tick = count <= 1;
        if (tick) got.push(part & 128 ? half : was);
        if (edge) set(restart(q >> 1, half !== v) + (tick && half === v && part & 128 ? q : 0));
        else if (tick) set(part + q);
        else count--;
      }
      const m = Math.min(got.length, levels.length - 2);
      wrong += m < levels.length - 2 || got.slice(0, m).some((g, i) => g !== levels[i]);
      if (best && wrong >= best[0]) break;
    }
    if (!best || wrong < best[0]) best = [wrong, q / 256];
    if (!wrong) break;
  }
  return best[1];
}

const toWords = (bits, width) => range(0, bits.length, width).map(j => bits.slice(j, j + width).reduce((a, b, i) => a | b << i, 0));

class Lesson {
  constructor(p) {
    Object.assign(this, { p, width: p.width, flip: 0, talk: 0, listen: 0, ends: false, code: 0x40, side: 0, halves: p.dir !== "tx" && p.lanes === 1, see: [0, 1, 2, 3], drive: {} });
    [this.lines, this.tick] = this[p.dir + "_" + p.family.replace("sync2", "sync")]();
    if (this.tick < 1) throw new RangeError("a tick shorter than a clock");
    this.words = this.pack();
  }
  get edge() { return this.p.active ? "rise" : "fall"; }
  take(way) { return way ? Array(this.p.width).fill("in l0") : [`ld x ${this.p.width - 1}`, "b: in l0", "jmp x-- b"]; }

  // the device talks
  rx_async() {
    const [u, way] = centre(this.p.period, this.p.width);
    this.side = SS_DPLL_HALF * way;
    return [[".wrap_target", `wait ${this.edge} l0 resync`, "nop", ...this.take(way), ".wrap"], u];
  }
  rx_nrz() {
    [this.code, this.side, this.listen] = [1 << 11 | 0x40, SS_DPLL_HALF, this.p.count];
    return [[`wait ${this.edge} l0 resync`, "nop", ".wrap_target", "in l0", ".wrap"], follow(this.p)];
  }
  rx_manch() {
    const p = this.p;
    [this.code, this.side, this.flip] = [1 << 11 | 0x40, SS_DPLL_HALF, p.polarity];
    return [[".wrap_target", `ld x ${p.size - 1}`, `wait ${this.edge} l0 resync`, ...(p.halves([1])[0] === p.idle ? [] : ["nop"]), "b: in l0", "jmp x-- b", ".wrap"], follow(p)];
  }
  rx_pwm() {
    const p = this.p;
    this.flip = 1 - (p.long1 ^ p.idle);
    return [[".wrap_target", `wait ${this.edge} l0 resync`, "in l0", ".wrap"], between(Math.min(p.zero, p.one), Math.max(p.zero, p.one), p.period)];
  }
  rx_ppm() {
    const p = this.p, short = Math.min(p.zero, p.one), long = Math.max(p.zero, p.one);
    this.flip = +(p.long1 !== p.idle);
    const look = (short + Math.min(long - short, p.mark) / 2) / CLOCK - 0.5, edge = `wait ${p.idle ? "rise" : "fall"} l0`;
    if (look < 12) {
      this.listen = p.count;
      return [[".wrap_target", `${edge} resync`, "in l0", ".wrap"], between(short, Math.min(long, short + p.mark), short + p.mark)];
    }
    return [[".wrap_target", `ld x ${p.size - 1}`, `b: ${edge} resync`, "nop [7]", "nop", "in l0", "jmp x-- b", edge, ".wrap"], look / 10];
  }
  rx_sync() { return [[".wrap_target", `wait ${this.p.take ? "rise" : "fall"} l1`, "in l0", ...(this.p.lanes === 3 ? ["in l2"] : []), ".wrap"], 1]; }

  // the device listens
  stream() { return [`set l0=${this.p.idle} [7]`, "nop [7]", ".wrap_target", "out l0 tsr", ".wrap"]; }
  tx_async() { const p = this.p; [this.width, this.talk, this.drive] = [p.width + 2, p.count, { 1: 0 }]; return [this.stream(), p.period / CLOCK]; }
  tx_manch() { [this.width, this.drive, this.talk] = [16, { 1: 0 }, Math.ceil((2 * this.p.size + 1) / 16)]; return [this.stream(), this.p.pulse / CLOCK]; }
  tx_nrz() {
    const p = this.p, u = p.period / CLOCK;
    [this.width, this.drive, this.talk] = [16, { 1: 0 }, Math.ceil((p.size + 2 * (u < 2)) / 16)];
    if (u < 2) return [this.stream(), u];
    this.ends = true;
    return [[`set l0=${p.idle} [7]`, `ld x ${p.size - 1}`, `set l0=${p.active} [1]`, "k: out l0 tsr", "jmp x-- k", `set l0=${p.idle}`, "halt"], u / 2];
  }
  tx_pwm() {
    const p = this.p, a = Math.min(p.zero, p.one), b = Math.max(p.zero, p.one);
    [this.drive, this.ends, this.talk] = [{ 1: 0 }, true, p.count];
    const [u, [x, y, z]] = pattern(p.period, [a, b], [1, 1, 2], (v, q) => v ? [[q[0] + q[1], q[2]], [b, p.period - b]] : [[q[0], q[1] + q[2]], [a, p.period - a]], p.size);
    this.flip = 1 - (p.long1 ^ p.idle);
    return [[`set l0=${p.idle} [7]`, `ld x ${p.size - 1}`, "k:", ...hold(`set l0=${p.active}`, x), ...hold("out l0 tsr", y), ...hold(`set l0=${p.idle}`, z - 1), "jmp x-- k", "halt"], u];
  }
  tx_ppm() {
    const p = this.p, a = Math.min(p.zero, p.one), b = Math.max(p.zero, p.one);
    [this.drive, this.ends, this.talk, this.see] = [{ 1: 0, own: 1 }, true, p.count, [0, 1, 4, 3]];
    const [u, [m, x, y]] = pattern(p.mark + b, [p.mark, p.mark + a], [2, 3, 1], (v, q) => v ? [[q[0], q[1] + q[2]], [p.mark, b]] : [[q[0], q[1]], [p.mark, a]], p.size);
    this.flip = 1 - p.long1;
    return [[`set l0=${p.idle} [7]`, `ld x ${p.size - 1}`, "k:", `set l0=${p.active}`, ...hold("out l1 tsr", m - 1), ...hold(`set l0=${p.idle}`, x - 2),
      "jmp !pin l2 q", ...nops(y), "q: jmp x-- k", ...hold(`set l0=${p.active}`, m), `set l0=${p.idle}`, "halt"], u];
  }
  tx_sync() {
    const p = this.p, two = p.lanes === 3;
    [this.side, this.drive, this.ends, this.talk] = [1, { 1: 0, 2: 1, 3: 2 }, true, p.count];
    let best = null;
    for (let h = two || !p.first ? 2 : 1; h < 7; h++) for (let u = 1; u < 300; u++) {
      const t = u * 2 * h;
      if (!(p.period <= t * CLOCK && t * CLOCK <= 1.38 * p.period) || two && (h - 1) * u * CLOCK < 0.45 * p.pulse) continue;
      if (!best || t < best[0] || t === best[0] && (u > best[1] || u === best[1] && h < best[2])) best = [t, u, h];
    }
    if (!best) throw new RangeError("no clock setting in range");
    const [, u, h] = best, clocks = Math.floor(p.size / (two ? 2 : 1)), second = two ? [`out l2 tsr [${h - 2}]`] : [];
    if (p.first && h === 1) {
      this.ends = false;
      return [[`set l0=0 l1=${p.idle} [7]`, ".wrap_target", `out l0 tsr side ${p.idle}`, `nop side ${p.active}`, ".wrap"], u];
    }
    const lead = [`set l0=0 l1=${p.idle} [7]`, `ld x ${clocks - 1}`], d = two ? 0 : h - 1;
    if (p.first) return [[...lead, `k: out l0 tsr side ${p.idle} [${d}]`, ...second, `nop side ${p.active} [${h - 2}]`, "jmp x-- k", `set l1=${p.idle}`, "halt"], u];
    return [[...lead, `k: out l0 tsr side ${p.active} [${d}]`, ...second, `nop side ${p.idle} [${h - 2}]`, "jmp x-- k", "halt"], u];
  }

  // both talk
  both_reply() {
    const p = this.p;
    [this.talk, this.ends, this.drive] = [1, true, { 1: 0 }];
    const [u, way] = centre(p.period, p.width);
    this.side = SS_DPLL_HALF * way;
    const out = way ? ["nop [2]", ...Array(p.width + 2).fill("out l0 tsr")] : ["nop [5]", `ld x ${p.width + 1}`, "r: out l0 tsr", "jmp x-- r"];
    return [[`set l0=${p.idle}`, `wait ${this.edge} l0 resync`, "nop", ...this.take(way), ...out, "halt"], u];
  }

  send(bits) {
    const p = this.p;
    if (p.framed) return toWords(p.frames(bits).flat(), p.width + 2);
    if (p.family === "manch") bits = [...p.halves(bits), p.idle];
    if (p.family === "nrz" && !this.ends) bits = [p.active, ...bits, p.idle];
    bits = bits.map(b => b ^ this.flip);
    return toWords([...bits, ...Array(mod(-bits.length, this.width)).fill(p.idle)], this.width);
  }
  got(words) { return words.flatMap(w => range(0, this.p.width).map(i => (w >> i & 1) ^ this.flip)); }

  pack() {
    const p = this.p, prog = this.program = bitasm(this.lines.join("\n")), f = round(this.tick * 256), sends = p.dir !== "rx";
    const shift = (p.family === "reply" ? p.width + 2 : this.width) & 15 | (p.width & 15) << 4 | 3 << 8 | sends << 10 | (p.dir !== "tx") << 11;
    const levels = !sends ? 15 : p.lanes > 1 ? p.rest[0] | p.rest[1] << 1 | 8 : p.idle | 14;
    const seen = this.see.reduce((a, w, i) => a | w << 4 * i, 0);
    const drive = Object.entries(this.drive).reduce((a, [w, lane]) => a | (4 | lane) << 4 * (w === "own" ? 3 : w - 1), 0);
    return seal([MAGIC << 8 | prog.words.length, prog.target << 8 | prog.wrap, f >> 8, f & 255 | HALF_OUT * sends | HALF_IN * this.halves, shift, this.code, sends ? 0x888 : 0,
      levels | this.side << 4 | this.talk << 8 | this.ends << 11 | this.listen << 12, seen, drive, ...prog.words]);
  }
}

function seal(words) {
  let c = 0xffffffff;
  for (const w of words) for (let i = 15; i >= 0; i--) c = (c << 1 ^ (c >>> 31 ^ w >> i & 1 ? 0x04c11db7 : 0)) >>> 0;
  return [...words, c >>> 16, c & 0xffff];
}

function pulses(words, unit = UNIT * CLOCK) {
  let t = 6 * unit;
  const out = [[0, 0], [t, 1], [t + 4 * unit, 0]];
  t += 6 * unit;
  for (const w of words) for (let i = 15; i >= 0; i--) { out.push([t, 1], [t + (w >> i & 1 ? 2 : 1) * unit, 0]); t += 3 * unit; }
  return [out, t + 30 * unit];
}
