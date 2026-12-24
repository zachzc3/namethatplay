// Loads YouTube videos in a real embedded player, the way the game does, and
// prints what the player said. Used by build/videocheck.py.
//
//   echo '["qe4TWiHMHK0"]' | node build/player_check.js
//   -> {"qe4TWiHMHK0": {"error": null, "playing": true, "playability": {"status": "OK", ...}}}
//
// The test page is served to the browser at the game's own address, because
// YouTube refuses players that don't say which site they're on.
// Needs playwright. A video with no answer in time is left out.
const { chromium } = require("playwright");
const PAGE = "https://zachzc3.github.io/namethatplay/player-check";
const WORKERS = 8, WAIT = 12000;
const HTML = `<!doctype html><meta name="referrer" content="strict-origin-when-cross-origin"><div id="yt"></div>
<script>
var state = {};
function onYouTubeIframeAPIReady(){
  window.player = new YT.Player("yt", { playerVars:{ origin:location.origin, mute:1 }, events:{
    onReady:function(){ window.ready = true; },
    onStateChange:function(e){ if(e.data === 1) state.playing = true; },
    onError:function(e){ state.error = e.data; } } });
}
</script><script src="https://www.youtube.com/iframe_api"></script>`;

async function openPage(browser) {
  const page = await browser.newPage();
  await page.route(PAGE, (r) => r.fulfill({ contentType: "text/html", body: HTML }));
  await page.goto(PAGE);
  await page.waitForFunction(() => window.ready, null, { timeout: 30000 });
  return page;
}

async function look(page, id) {
  await page.evaluate((v) => { state = { error: null, playing: false }; player.loadVideoById(v); }, id);
  const end = Date.now() + WAIT;
  while (Date.now() < end) {
    await page.waitForTimeout(150);
    const s = await page.evaluate(() => state);
    const frame = page.frames().find((f) => f.url().includes("/embed"));
    // the answer must name this video: a late "playing" from the one before it
    // can still arrive, so that event alone is never proof
    const playability = frame && await frame.evaluate((v) => {
      const m = document.querySelector("#movie_player");
      const r = m && m.getPlayerResponse && m.getPlayerResponse();
      if (!r || !r.playabilityStatus) return null;
      const named = r.videoDetails && r.videoDetails.videoId;
      if (named ? named !== v : r.playabilityStatus.status === "OK" || m.getVideoData().video_id !== v) return null;
      return r.playabilityStatus;
    }, id).catch(() => null);
    const ok = playability && playability.status === "OK";
    if (ok || s.error !== null) {
      // an error can land just after an OK, so give it a moment
      if (ok && s.error === null) await page.waitForTimeout(700);
      const last = await page.evaluate(() => state);
      return { error: last.error, playing: last.playing, playability };
    }
  }
  return null;
}

(async () => {
  const ids = JSON.parse(require("fs").readFileSync(0, "utf8"));
  const out = {}, queue = ids.slice(), retried = new Set();
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
  await Promise.all(Array.from({ length: Math.min(WORKERS, ids.length) }, async () => {
    let page = null;
    while (queue.length) {
      const id = queue.shift();
      try {
        page = page || await openPage(browser);
        const r = await look(page, id);
        if (r) out[id] = r;
        else if (!retried.has(id)) { retried.add(id); queue.push(id); }
      } catch (e) {
        console.error(id + ": " + e.message.split("\n")[0]);
        if (page) await page.close().catch(() => {});
        page = null;
      }
    }
  }));
  await browser.close();
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e.message); process.exit(1); });
