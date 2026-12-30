// The browser half of browser.py: opens page.html in Chromium and plays the part of navigator.hid. What the page sends goes out as a line, what the chip
// has to say comes in as one.
const { chromium } = require("playwright")
const lines = require("readline").createInterface({ input: process.stdin })[Symbol.asyncIterator]()
let turn = Promise.resolve()
const ask = x => turn = turn.then(async () => { console.log(JSON.stringify(x)); return JSON.parse((await lines.next()).value) })

;(async () => {
  const { driver, say, want } = await ask({ what: "job" })
  const browser = await chromium.launch()
  const page = await browser.newPage()
  page.on("pageerror", e => { console.error(e.message); process.exit(1) })
  await page.exposeFunction("chip", ask)
  await page.addInitScript(() => {
    const device = {
      opened: false, oninputreport: null, async open() { this.opened = true; loop() },
      async sendReport(id, data, now) { if (id !== 0 || data.length !== 8) throw new Error("a wrong report"); await window.chip({ what: "write", now: !!now, data: [...data] }) },
      async receiveFeatureReport(id) { return new DataView(new Uint8Array(await window.chip({ what: "peek" })).buffer) },
      sendFeatureReport(id, data) { return this.sendReport(id, data, true) },
    }
    async function loop() {                 // the port asks the chip all the time
      for (;;) {
        for (const r of await window.chip({ what: "ask" })) device.oninputreport?.({ reportId: 0, data: new DataView(new Uint8Array(r).buffer) })
        await new Promise(r => setTimeout(r, 1))
      }
    }
    const hid = { async requestDevice(o) { return o.filters[0].vendorId === 0x1209 && o.filters[0].productId === 2 ? [device] : [] } }
    Object.defineProperty(navigator, "hid", { value: hid })
  })
  await page.goto("file://" + __dirname + "/page.html")
  await page.fill("#driver", driver)
  await page.click("#connect")
  await page.waitForFunction(() => /^(Connected,|Failed)/.test(document.querySelector("#state").textContent))
  await ask({ what: "loaded" })
  for (const words of say) {
    await page.fill("#words", words)
    await page.click("#say")
    await page.waitForFunction(() => /^(Sent|Failed)/.test(document.querySelector("#state").textContent))
    await ask({ what: "said" })
  }
  await page.waitForFunction(n => document.querySelector("#heard").textContent.split("\n").length > n, want, { timeout: 30000 }).catch(() => 0)
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT })
  const end = { what: "end", state: await page.textContent("#state"), heard: await page.textContent("#heard") }
  await browser.close()
  await ask(end)
  process.exit(0)
})()
