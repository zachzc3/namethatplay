// Checks that a browser which had the old page (and its old service worker)
// moves to the new page on a normal reload. Serves an old commit, then the
// current files, from localhost. Run by .github/workflows/test-beta.yml.
const http = require("http"), fs = require("fs"), path = require("path");
const { chromium } = require("playwright");
const [oldDir, newDir] = process.argv.slice(2);
let root = oldDir;
const types = { ".html": "text/html", ".js": "text/javascript", ".json": "application/json", ".png": "image/png", ".webmanifest": "application/manifest+json" };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, "http://x").pathname).replace(/^\/namethatplay/, "");
  if (p.endsWith("/")) p += "index.html";
  const f = path.join(root, p);
  if (!fs.existsSync(f)) { res.writeHead(404); return res.end(); }
  // GitHub Pages sends max-age=600
  res.writeHead(200, { "Content-Type": types[path.extname(f)] || "application/octet-stream", "Cache-Control": "max-age=600" });
  fs.createReadStream(f).pipe(res);
}).listen(8123);
const isNew = (page) => page.evaluate(() => typeof window.ntpDebug === "function");
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const url = "http://localhost:8123/namethatplay/";
  await page.goto(url); await page.waitForTimeout(3000);
  await page.goto(url); await page.waitForTimeout(2000);
  console.log("old site: new page?", await isNew(page), "controlled?", await page.evaluate(() => !!navigator.serviceWorker.controller));
  root = newDir;   // publish the new version
  for (let i = 1; i <= 3; i++) {
    await page.goto(url, { timeout: 20000 }).catch((e) => console.log("  load: " + e.message.split("\n")[0]));
    await page.waitForTimeout(4000);
    console.log("normal reload " + i + ": new page?", await isNew(page).catch(e => "err " + e.message));
  }
  const p2 = await ctx.newPage(); await p2.goto(url, { timeout: 20000 }).catch(() => {}); await p2.waitForTimeout(2000);
  console.log("fresh tab: new page?", await isNew(p2));
  await browser.close(); server.close();
})();
