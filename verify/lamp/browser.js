// node lamp/browser.js WORDS MILLISECONDS SHOWINGS     plays lamp.html in Chromium and prints what the two squares showed: [[ms, light of a, light of b], ...]
const { chromium } = require("playwright"), path = require("path");
(async () => {
  const [words, time, showings] = process.argv.slice(2);
  const browser = await chromium.launch(), page = await browser.newPage({ viewport: { width: 390, height: 800 } });
  await page.goto("file://" + path.join(__dirname, "lamp.html"));
  await page.fill("#words", words);
  await page.selectOption("#time", time);
  await page.evaluate(() => {
    window.seen = [];
    const light = id => {
      const v = +getComputedStyle(document.getElementById(id)).backgroundColor.match(/\d+/)[0] / 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    const look = now => {
      const s = [now, light("a"), light("b")], last = window.seen.at(-1);
      if (!last || last[1] !== s[1] || last[2] !== s[2]) window.seen.push(s);
      window.end = now;
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  await page.click("#go");
  const bits = words.split(" ").length * 16 * showings;
  await page.waitForFunction(n => window.seen.length > n, bits, { timeout: 180000 });
  await page.waitForTimeout(300);
  const wrong = await page.textContent("#wrong");
  console.log(JSON.stringify({ wrong, end: await page.evaluate(() => window.end), seen: await page.evaluate(() => window.seen) }));
  await browser.close();
})();
