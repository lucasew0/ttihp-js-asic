// Runs what is inside index.html without the page around it. run.py sends the jobs and compares the answers.
const fs = require("fs"), path = require("path"), vm = require("vm");
const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const script = html.slice(html.lastIndexOf("<script>\n{") + 10, html.indexOf("\nconst $ = id"));
const jobs = JSON.parse(fs.readFileSync(0, "utf8")), out = {};
globalThis.require = require; globalThis.module = {}; globalThis.exports = {}; globalThis.__dirname = __dirname; globalThis.__filename = __filename; globalThis.jobs = jobs; globalThis.out = out;
globalThis.done = () => fs.writeFileSync(1, JSON.stringify(out));
const attempt = f => { try { return f(); } catch (e) { return null; } };
globalThis.attempt = attempt;
vm.runInThisContext(`(async () => {${script}
wasm = await BraavosChip({ wasmBinary: Uint8Array.from(atob(CHIP_WASM), c => c.charCodeAt(0)) });
out.firmware = FIRMWARE;
out.bit = jobs.texts.map(([t]) => attempt(() => { const p = bitasm(t); return [p.words, p.target, p.wrap]; }));
out.byte = jobs.texts.map(([t, names]) => attempt(() => byteasm(t, names).words));
out.protocols = jobs.protocols.map(([seed, i]) => {
  const p = new Protocol(seed, i), r = new Random("m" + i), bits = p.message(r);
  return [p.pulse, p.period, p.width, p.count, p.idle, p.jitter, p.off, bits, p.wave(bits, r), attempt(() => new Lesson(p).words)];
});
out.visits = jobs.visits.map(([seed, i]) => {
  const p = new Protocol(seed, i), b = new Socket(FIRMWARE.teach), v = visit(b, p, new Random(\`messages \${seed}/\${i}\`));
  b.drop();
  return [v.talks.map(t => t.bad), b.sent, b.n];
});
const TEXTS = FIRMWARE.loft, make = ([bit, byte]) => new Loft(bitasm(bit), byteasm(byte, { ADDRESS: LOFT.address }));
out.loft = jobs.loft.map(([programs, requests]) => {
  const l = make(programs), answers = requests.map(([word, flips, bits]) => { const a = l.ask(word, flips, bits); return a.silent ? null : [a.answer ?? -1, a.bad]; });
  l.drop();
  return answers;
});
out.cable = jobs.cable.map(([turns, plugs, pulls]) => {
  const l = new Link(FIRMWARE.cable);
  l.waves = [0, 1, 2, 3].map(() => []);
  const from = l.n, edges = [];
  for (const [k, [netA, netB, rate, stuck]] of plugs.entries()) { Object.assign(l, { netA, netB, rate, stuck }); l.plug(); if (pulls[k] >= 0) l.pull(pulls[k]); for (let i = 0; i < turns; i++) l.step(); }
  Object.assign(l, { netA: [0, 1, 2, 3], netB: [0, 1, 2, 3], rate: [255, 255, 255, 255], stuck: 0 }); l.plug();
  for (let i = 0; i < 4000 && (!l.told || l.fallen >= 0 || l.sent.some((s, k) => s.at(-1) !== l.got[k].at(-1))); i++) l.step(false);
  const answer = [l.judge(), l.gone, l.got, l.n - from, l.waves.map(w => w.map(([t]) => t - from))];
  l.drop();
  return answer;
});
done();
})()`);
