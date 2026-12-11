// Opens the beta in a real Chrome on GitHub, starts a game, draws a play and
// reports what the YouTube player did. Run by .github/workflows/test-beta.yml.
const { chromium } = require("playwright");
const url = process.argv[2] || "https://zachzc3.github.io/namethatplay/";
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true, args: ["--autoplay-policy=no-user-gesture-required"] });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const log = [];
  page.on("console", m => log.push("console " + m.type() + ": " + m.text()));
  page.on("pageerror", e => log.push("pageerror: " + e.message));
  page.on("requestfailed", r => log.push("requestfailed: " + r.url().slice(0, 120) + " " + (r.failure() || {}).errorText));
  await page.goto(url + "?t=" + Date.now(), { waitUntil: "load" });
  page.setDefaultTimeout(15000);
  await page.waitForTimeout(3000);
  log.push("after load: " + JSON.stringify(await page.evaluate(() => window.ntpDebug && ntpDebug())));
  await page.click("button[data-newmode=timeline]");
  await page.click("button[data-a=go]");
  await page.click("button[data-a=draw]");
  for (const wait of [2000, 4000, 6000]) {
    await page.waitForTimeout(wait);
    log.push("after draw +" + wait + "ms: " + JSON.stringify(await page.evaluate(() => ntpDebug())));
  }
  await page.screenshot({ path: "beta-test.png" });
  const frame = page.frames().find(f => f.url().includes("youtube"));
  if (frame) {
    try { log.push("player text: " + (await frame.evaluate(() => document.body.innerText)).replace(/\s+/g, " ").slice(0, 300)); }
    catch (e) { log.push("player text: " + e.message); }
  }
  console.log(log.join("\n"));
  await browser.close();
})();
