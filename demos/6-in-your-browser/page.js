const $ = id => document.getElementById(id);
const text = (el, s) => { el.textContent = s; };
const ink = who => getComputedStyle(document.querySelector(who)).color;                     // of .dev, .chip or .bad, in today's theme
const ns = t => t < 995 ? `${t.toFixed(0)} ns` : `${(t / 1000).toFixed(t < 9950 ? 2 : 1)} us`;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

// ------------------------------------------------------------------------------------------- drawing
function svg(el, height, draw) {                        // draws now, and again when the width changes
  const go = () => {
    const w = el.clientWidth;
    if (!w) return;
    el.setAttribute("height", height); el.setAttribute("viewBox", `0 0 ${w} ${height}`);
    el.replaceChildren();
    draw(w, (tag, a, s) => {
      const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(a)) n.setAttribute(k, v);
      if (s !== undefined) n.textContent = s;
      el.append(n);
    });
  };
  el.redraw = go;
  go();
}
const resized = new ResizeObserver(l => l.forEach(e => { if (e.target.wide !== e.contentRect.width) { e.target.wide = e.contentRect.width; e.target.redraw?.(); } }));

// A level over time: [[t, 0 or 1 or null]], from t0 to t1, as a path. null: nobody drives the wire
function trace(wave, t0, t1, x0, x1, y, h) {
  let level = null, d = "", pen = false;
  const X = t => (x0 + (t - t0) * (x1 - x0) / (t1 - t0)).toFixed(1);
  for (const [t, v] of wave) { if (t > t0) break; level = v; }
  if (level !== null) { d = `M${x0} ${y - h * level}`; pen = true; }
  for (const [t, v] of wave) {
    if (t <= t0 || v === level) continue;
    if (t >= t1) break;
    if (pen) d += `H${X(t)}`;
    if (v !== null) d += pen ? `V${y - h * v}` : `M${X(t)} ${y - h * v}`;
    pen = v !== null; level = v;
  }
  return pen ? d + `H${x1}` : d;
}

// ------------------------------------------------------------------------------------------- 1. a protocol that somebody invents
const KINDS = ["start and stop bit", "a start bit, then levels", "Manchester code", "length of a pulse", "length of a gap", "data beside a clock", "two data wires beside a clock", "a question and an answer"];
let seed = "demo", nth = 0, socket = null, shown = null;
const pulseOf = x => 40 * 100 ** (x / 100), number_ = () => +$("kind").value + 8 * (($("kind").value === "7" ? 0 : +$("way").value) + 2 * nth);

function draft(chosen = {}) { return new Protocol(seed, number_(), [40, 4000], chosen); }
function show(p) {                                      // the drawn protocol's numbers go into the controls
  $("pulse").value = Math.round(100 * Math.log(p.pulse / 40) / Math.log(100));
  $("width").replaceChildren(...range(5, p.framed ? 14 : 17).filter(w => p.lanes < 3 || p.count % 2 === 0 || w % 2 === 0).map(w => new Option(w, w)));
  $("width").value = p.width; $("count").value = p.count; $("idle").value = p.idle;
  for (const o of $("count").options) o.disabled = p.family === "reply" ? o.value > 1 : p.family === "manch" && o.value * p.width > 32;
  $("wayBox").hidden = p.family === "reply";
  text($("pulseOut"), ns(pulseOf($("pulse").value)));
}
const chosen = () => ({ pulse: pulseOf($("pulse").value), width: +$("width").value, count: +$("count").value, idle: +$("idle").value });

function plugIn(p) {
  const r = new Random(`messages ${p.name}`), trick = $("trick").value;
  let v, lesson;
  try { lesson = new Lesson(p); } catch (e) {
    if (!(e instanceof RangeError || e instanceof AsmError)) throw e;
    shown = null;
    $("learned").className = "verdict bad";
    return text($("learned"), `The maker's tool finds no program for this protocol: ${e.message}`);
  }
  socket?.drop();
  socket = new Socket(FIRMWARE.teach);
  if (trick === "stranger") {
    let k = number_() + 16;
    const other = new Protocol(seed, k);
    visit(socket, other, r, 1);
    v = visit(socket, p, r, 3, { teach: false, lesson });
  } else {
    const words = [...lesson.words];
    if (trick === "damaged") words[r.below(words.length)] ^= 1 << r.below(16);
    v = visit(socket, p, r, 3, { lesson, words });
  }
  shown = { p, v, trick, at: 0 };
  const right = v.talks.filter(t => !t.bad).length, el = $("learned");
  el.className = "verdict" + (right === 3 ? "" : " bad");
  text(el, trick === "damaged" && !v.understood ? "The chip refuses the damaged program and stays as it was"
    : trick === "stranger" ? `Without the lesson, ${right} of 3 messages are right`
    : !v.understood ? "The chip did not understand the lesson" : `The chip speaks it: ${right} of 3 messages right`);
  drawLesson(); drawTalk(0);
  text($("progTitle"), `What the device sent: ${plural(lesson.program.words.length, "instruction")} for one of the chip's four engines`);
  text($("prog"), lesson.lines.flatMap((l, i) => {
    const word = lesson.program.lines.indexOf(i + 1), [, label, rest] = /^(\w+:)?\s*(.*)$/.exec(l);
    return l.startsWith(".") ? [] : [`${word < 0 ? "    " : lesson.program.words[word].toString(16).padStart(4, "0")}  ${(label ?? "").padEnd(4)}${rest}`];
  }).join("\n"));
}

function drawLesson() {
  const { v, trick } = shown, words = v.lesson.words.length, [edges, end] = pulses(v.lesson.words);
  const w0 = socket.seen.map(([t, l]) => [t, l[0]]), from = v.from, to = v.from + end - 25 * UNIT * CLOCK;
  svg($("lessonWave"), 86, (w, add) => {
    add("text", { x: 0, y: 14 }, trick === "stranger" ? "The device's first message is left out" : w < 480 ? `1. It sends a program: ${words} words in ${ns(edges.at(-1)[0])}` : `1. The device's first message is a program: ${words} words in ${ns(edges.at(-1)[0])}`);
    if (trick !== "stranger") add("path", { d: trace(w0, from, to, 0, w, 76, 44), fill: "none", stroke: "currentColor", "stroke-width": .8 });
  });
}

function drawTalk(i) {
  const { p, v } = shown, t = v.talks[i];
  shown.at = i;
  $("which").replaceChildren(...v.talks.map((t, k) => {
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", k === i); b.textContent = `Message ${k + 1}: ${t.bad ? "wrong" : "right"}`;
    b.addEventListener("click", () => drawTalk(k));
    return b;
  }));
  if (!t) { svg($("talkWave"), 30, (w, add) => add("text", { x: 0, y: 14 }, "2. No program, so no talk")); $("bits").replaceChildren(); text($("who"), ""); return; }
  const rows = [], names = p.lanes > 1 ? ["data", "clock", "data 2"] : ["", "", ""], inside = ([x]) => x > t.from && x < (t.done ?? t.to);
  if (p.dir !== "tx") for (let k = 0; k < p.lanes; k++) rows.push(["device " + names[k], "dev", socket.seen.map(([x, l]) => [x, l[k]])]);
  if (p.dir !== "rx") for (let k = 0; k < p.lanes; k++) rows.push(["chip " + names[k], "chip", socket.sent.map(([x, l]) => [x, l[k]])]);
  const moves = rows.flatMap(([, , w]) => w.filter(inside).map(([x]) => x)).sort((a, b) => a - b);
  const t0 = (moves[0] ?? t.from) - 1.5 * p.period, t1 = (moves.at(-1) ?? t.to) + 1.5 * p.period;
  svg($("talkWave"), 36 + rows.length * 48, (w, add) => {
    const x0 = Math.min(104, w * .22);
    add("text", { x: 0, y: 14 }, p.dir === "both" ? `2. The device asks, the chip answers (${ns(t1 - t0)})` : p.dir === "rx" ? `2. The device talks, the chip understands (${ns(t1 - t0)})` : `2. The chip talks to the device (${ns(t1 - t0)})`);
    rows.forEach(([name, who, wave], k) => {
      const y = 68 + 48 * k;
      add("text", { x: 0, y: y - 9 }, name);
      add("path", { d: trace(wave, t0, t1, x0, w - 1, y, 28), fill: "none", stroke: `var(--${who === "chip" ? "chip" : "ink"})`, "stroke-width": 1.8, "stroke-linejoin": "round" });
    });
  });
  const group = bits => range(0, bits.length, p.width).map(j => bits.slice(j, j + p.width).join("")).join(" ");
  const line = (label, bits, want) => {
    const d = document.createElement("div");
    d.append(label + " ");
    bits.forEach((b, k) => { if (k && k % p.width === 0) d.append(" "); if (want && want[k] !== b) { const e = document.createElement("b"); e.textContent = b; d.append(e); } else d.append(b); });
    return d;
  };
  const out = [];
  if (p.dir !== "tx") out.push(line("sent by the device:", t.bits), line("read by the chip's host:", t.got ?? [], t.bits));
  if (p.dir !== "rx") out.push(line("the chip has to send:", p.dir === "both" ? t.answer : t.bits), line("the device's judge:", []));
  if (p.dir !== "rx") out.at(-1).append(t.bad ? `refused, ${t.bad}` : "every edge in its place");
  $("bits").replaceChildren(...out);
  text($("who"), `Protocol ${p.name.replace("/", " number ")}. ${p.width} bits a word, ${ns(p.period)} a bit${p.family === "ppm" ? " at least" : ""}, device ${Math.abs(100 * p.off).toFixed(1)} % ${p.off > 0 ? "fast" : "slow"}, its edges shake by up to ${ns(p.jitter)}. The judge allows a fifth of the shortest pulse.`);
}

// ------------------------------------------------------------------------------------------- 2. somebody's own program
const MISTAKES = [["none", "none"], ["byte", "the answer comes too early", "ldi  r1, 25", "ldi  r1, 5"], ["bit", "a 0 is low for too long", "tsr crc [2]", "tsr crc [3]"], ["bit", "one check bit is missing", "ld y 6", "ld y 5"],
  ["byte", "it does not look at the address", "bne  quiet                  ; for somebody else", "nop                         ; for somebody else"], ["byte", "it does not look at the check bits", "bne  quiet                  ; damaged", "nop                         ; damaged"],
  ["byte", "it forgets to count the writes", "addi r2, r2, 1", "nop"]];
let sources = {}, tab = "bit", loft = null, asked = [], state = Array(8).fill(0);

function openTab(t) { tab = t; $("code").value = sources[t]; $("tabBit").setAttribute("aria-selected", t === "bit"); $("tabByte").setAttribute("aria-selected", t === "byte"); }
function restore() { sources = { ...FIRMWARE.loft }; loft?.drop(); loft = null; }
function say(what, bad) { $("reply").className = "verdict" + (bad ? " bad" : ""); text($("reply"), what); }

function ask() {
  if (!loft) {
    let which = "The wire", bit, byte;
    try { bit = bitasm(sources.bit); which = "The sensor"; byte = byteasm(sources.byte, { ADDRESS: LOFT.address }); }
    catch (e) { if (!(e instanceof AsmError)) throw e; say(`${which}, ${e.message}`, true); return; }
    loft = new Loft(bit, byte);
    state = Array(8).fill(0);
  }
  const addr = +$("addr").value, write = +$("op").value, reg = +$("regi").value, value = Number($("value").value), harm = $("harm").value;
  if (!Number.isInteger(value) || value < 0 || value > 255) return say("The value is a number from 0 to 255", true);
  const word = addr << 12 | write << 11 | reg << 8 | (write ? value : 0), a = loft.ask(word, harm === "flip" ? 1 << 9 : 0, harm === "short" ? 14 : 23);
  const due = harm === "ok" && addr === LOFT.address, hex = v => "0x" + v.toString(16).padStart(4, "0");
  if (due && write) state[reg] = ((state[reg] >> 8) + 1 & 255) << 8 | value;
  let what, bad = false;
  if (!due) [what, bad] = a.silent ? [`Silence, as it should be: ${harm === "ok" ? "the request is for somebody else" : harm === "flip" ? "a bit is wrong" : "the request is not complete"}`, false] : ["It answers, but this request asks for silence", true];
  else if (a.silent) [what, bad] = ["No answer", true];
  else if (a.bad.length) [what, bad] = [`Refused: ${a.bad[0]}`, true];
  else if (a.answer !== state[reg]) [what, bad] = [`Refused: it says ${hex(a.answer)}, the rules want ${hex(state[reg])}`, true];
  else what = `It answers ${hex(a.answer)} after ${a.wait.toFixed(1)} us`;
  say(what, bad);
  asked.unshift([`${write ? `write 0x${value.toString(16).padStart(2, "0")} to` : "read"} register ${reg} at address ${addr}${harm === "ok" ? "" : harm === "flip" ? ", a bit flipped" : ", cut short"}`, what, bad]);
  $("log").replaceChildren(...asked.slice(0, 6).map(([q, s, bad]) => { const tr = document.createElement("tr"); for (const c of [q, s]) tr.insertCell().textContent = c; if (bad) tr.cells[1].className = "bad"; return tr; }));
  drawLoft(a);
}

function drawLoft(a) {
  const last = 3.5 + 2 * (a.bits - 1), split = last + 1.6, end = a.silent ? 0 : a.line.at(-1)[0];
  svg($("loftWave"), 208, (w, add) => {
    const row = (from, to, y, color, name, falls, value) => {
      const X = t => (t - from) * w / (to - from);
      add("text", { x: 0, y: y - 42 }, name);
      add("path", { d: trace(a.line, from, to, 0, w, y, 28), fill: "none", stroke: `var(${color})`, "stroke-width": 1.8, "stroke-linejoin": "round" });
      falls.forEach((t, i) => add("text", { x: X(t + 1), y: y + 18, "text-anchor": "middle", class: "v" }, value(i)));
    };
    row(-1, 50, 72, "--ink", w < 480 ? "the request" : "the request: address, write or read, register, value, check bits", range(0, a.bits).map(i => 3.5 + 2 * i), i => a.all >> 22 - i & 1);
    if (a.silent) add("text", { x: 0, y: 132 }, "then nothing for 70 us");
    else {
      const f = a.reply.filter(([, v]) => !v).map(([t]) => t), up = a.reply.filter(([, v]) => v).map(([t]) => t);
      row(f[0] - 1, f[0] + 50, 174, "--chip", w < 480 ? `the answer, ${a.wait.toFixed(1)} us later` : `the answer, ${a.wait.toFixed(1)} us after the request's last bit began`, f.slice(1).filter(t => t < f[0] + 49), i => +(up[i + 1] - f[i + 1] < 0.875));
    }
  });
}

// ------------------------------------------------------------------------------------------- 3. two chips on a cable
const STATES = { good: "good", long: "long and slow", cut: "cut", ground: "touches ground" };
let link = null, running = false, wireState = ["good", "good", "good", "good"], order = [0, 1, 2, 3], ticks = [32, 32, 32, 32], frame = 0, began = 0, clocks0 = 0, victim = 0;

function applyWires() {
  if (!link) return;
  link.netA = wireState.map((s, i) => s === "cut" ? OPEN : i);
  link.netB = order.map(i => wireState[i] === "cut" ? OPEN : i);
  link.rate = wireState.map(s => s === "long" ? 9 : 255);
  link.stuck = wireState.reduce((a, s, i) => a | (s === "ground") << 2 * i, 0);
  link.plug();
}
function buildWires() {
  $("wires").replaceChildren(...range(0, 4).map(i => {
    const row = document.createElement("div"), name = document.createElement("span"), c = document.createElement("canvas"), o = document.createElement("output"), l = document.createElement("label"), s = document.createElement("select");
    row.className = "wire"; name.id = "plug" + i; c.id = "wave" + i; o.id = "speed" + i; s.id = "state" + i; s.setAttribute("aria-label", `State of wire ${i + 1}`);
    s.append(...Object.entries(STATES).map(([v, t]) => new Option(t, v)));
    s.addEventListener("change", () => { wireState[i] = s.value; applyWires(); drawWires(); });
    l.append(s); row.append(name, c, o, l);
    return row;
  }));
}
function drawWires() {
  const to = link ? link.n : 2400, from = to - 2400, live = ink(".chip"), dead = ink(".bad"), k = devicePixelRatio || 1;
  for (let i = 0; i < 4; i++) {
    const c = $("wave" + i), w = c.clientWidth, h = 44, s = wireState[i], ok = s === "good" || s === "long";
    if (c.width !== Math.round(w * k)) { c.width = Math.round(w * k); c.height = h * k; }
    const g = c.getContext("2d");
    g.setTransform(k, 0, 0, k, 0, 0); g.clearRect(0, 0, w, h);
    g.strokeStyle = ok ? live : dead; g.lineWidth = 1.5;
    g.stroke(new Path2D(trace(link ? link.waves[i] : [[0, 1]], from, to, 0, w, 38, 32)));
    $("state" + i).value = s;
    text($("plug" + i), `pin ${i + 1} to ${order.indexOf(i) + 1}`);
    text($("speed" + i), !link || !ok ? "" : `${(60 / 8 / ticks[i]).toFixed(ticks[i] > 7 ? 2 : 1)} Mbit/s`);
  }
  if (!link) return;
  const arrived = link.got[0].length + link.got[1].length >> 1;
  text($("arrived"), arrived.toLocaleString("en")); const right = link.judge();
  text($("lost"), right ? "0" : "yes"); $("lost").className = right ? "" : "bad"; text($("gone"), link.gone.toLocaleString("en"));
  $("power").disabled = !running || !link.told;
  text($("power"), link.fallen >= 0 ? "Without power" : link.told ? "Pull one chip's power" : "Finding each other again");
  text($("working"), wireState.filter(s => s === "good" || s === "long").length + " of 4");
  text($("time"), `${(link.n / 60000).toFixed(1)} ms`);
}
function turn() {
  if (!running) return;
  const t = performance.now();
  do link.step(); while (performance.now() - t < 22);
  if (++frame % 12 === 0) { ticks = link.ends[0].ticks(); for (const w of link.waves) if (w.length > 4000) w.splice(0, w.length - 2000); }
  if (frame % 40 === 0) text($("slow"), `The picture shows the last 40 us. The page runs about ${Math.round((performance.now() - began) / 1000 / ((link.n - clocks0) / 6e7))} times slower than the chip would.`);
  drawWires();
  requestAnimationFrame(turn);
}
function toggle(on) {
  running = on;
  text($("run"), on ? "Pause" : "Go on");
  if (!on) return drawWires();
  if (!link) { link = new Link(FIRMWARE.cable); applyWires(); }
  began = performance.now(); clocks0 = link.n;
  requestAnimationFrame(turn);
}

// ------------------------------------------------------------------------------------------- beginning
function start() {
  $("kind").append(...KINDS.map((k, i) => new Option(k, i)));
  $("kind").value = 7;
  const drawn = () => { const p = draft(); show(p); plugIn(p); }, again = () => { const p = draft(chosen()); show(p); plugIn(p); };
  drawn();
  for (const id of ["kind", "way"]) $(id).addEventListener("change", drawn);
  for (const id of ["pulse", "width", "count", "idle", "trick"]) $(id).addEventListener("change", again);
  $("pulse").addEventListener("input", () => text($("pulseOut"), ns(pulseOf($("pulse").value))));
  $("invent").addEventListener("submit", e => { e.preventDefault(); again(); });
  $("chance").addEventListener("click", () => {
    nth++;
    const r = new Random(`${performance.now()} ${nth}`);
    $("kind").value = r.below(8); $("way").value = r.below(2); $("trick").value = "right";
    drawn();
  });

  restore(); openTab("bit");
  $("addr").append(...range(0, 16).map(i => new Option(i === LOFT.address ? `${i}, the chip` : i, i))); $("addr").value = LOFT.address;
  $("regi").append(...range(0, 8).map(i => new Option(i, i))); $("regi").value = 3;
  $("mistake").append(...MISTAKES.map(([, t], i) => new Option(t, i)));
  $("tabBit").addEventListener("click", () => openTab("bit"));
  $("tabByte").addEventListener("click", () => openTab("byte"));
  $("code").addEventListener("input", () => { sources[tab] = $("code").value; loft?.drop(); loft = null; });
  $("mistake").addEventListener("change", () => {
    const [where, , old, now] = MISTAKES[$("mistake").value];
    restore();
    if (where !== "none") { sources[where] = sources[where].replace(old, now); openTab(where); const at = sources[where].indexOf(now); $("code").setSelectionRange(at, at + now.length); $("code").scrollTop = 21 * (sources[where].slice(0, at).split("\n").length - 8); } else openTab(tab);
    const what = MISTAKES[$("mistake").value][1];                       // two of them show only when the chip has to keep quiet
    $("addr").value = what.includes("address") ? 4 : LOFT.address; $("harm").value = what.includes("look at the check") ? "flip" : "ok";
    ask();
  });
  $("restore").addEventListener("click", () => { $("mistake").value = 0; $("addr").value = LOFT.address; $("harm").value = "ok"; restore(); openTab(tab); ask(); });
  $("ask").addEventListener("submit", e => { e.preventDefault(); ask(); });
  ask();

  buildWires(); drawWires();
  $("run").addEventListener("click", () => toggle(!running));
  $("swap").addEventListener("click", () => { const r = new Random(`${performance.now()}`); for (let i = 3; i; i--) { const j = r.below(i + 1); [order[i], order[j]] = [order[j], order[i]]; } applyWires(); drawWires(); });
  $("power").addEventListener("click", () => { link.pull(victim ^= 1); drawWires(); });
  $("mend").addEventListener("click", () => { wireState = wireState.map(() => "good"); applyWires(); drawWires(); });
  new IntersectionObserver(l => { if (running && !l.at(-1).isIntersecting) toggle(false); }).observe($("cable"));
  for (const id of ["lessonWave", "talkWave", "loftWave"]) resized.observe($(id));
  new MutationObserver(() => { for (const id of ["lessonWave", "talkWave", "loftWave"]) $(id).redraw?.(); drawWires(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { for (const id of ["lessonWave", "talkWave", "loftWave"]) $(id).redraw?.(); drawWires(); });
}
BraavosChip({ wasmBinary: Uint8Array.from(atob(CHIP_WASM), c => c.charCodeAt(0)) }).then(m => { wasm = m; start(); })
  .catch(e => { $("learned").className = "verdict bad"; text($("learned"), `The chip could not start in this browser: ${e.message}`); });
