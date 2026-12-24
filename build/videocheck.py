#!/usr/bin/env python3
"""
Shared check: will this YouTube video play inside another site (the Name That Play page)?

check_video(video_id) returns (status, detail):
    "ok"         plays embedded
    "removed"    deleted, private or the id is wrong
    "embed_off"  the owner turned off playing on other sites
    "age"        age-restricted (YouTube won't play these embedded)
    "region"     not available in the country we check from (US by default)
    "unplayable" won't play embedded, and YouTube didn't say why
    "unverified" not reported blocked, but not confirmed to play either
    "unknown"    YouTube didn't give a clear answer (busy, asked for a sign-in, network)

The trusted signal is a real embedded player in a browser (build/player_check.js,
needs node and playwright): it plays the video the way the game does. It checks
from wherever it runs, so the country setting doesn't change its answer.

If the browser isn't there, or YouTube gives it no clear answer, two lighter looks
are the fallback. They can't confirm that a video plays, only that it's public. The
player lookup now gets "This video is unavailable" for every video, so when oEmbed
says the video is public, a bare "unavailable" never counts as removed.
  1. oEmbed (https://www.youtube.com/oembed): 404 = removed/private, 401/403 = embedding off.
  2. The embedded player's own playability answer (the same call the YouTube
     player makes inside an iframe). It also catches age limits and region blocks.

The Python side uses only the standard library. Run it on GitHub (YouTube is reachable
there), not from a network that blocks youtube.com.
"""

import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

YT_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
EMBED_CLIENT = {"clientName": "WEB_EMBEDDED_PLAYER", "clientVersion": "1.20241201.00.00",
                "hl": "en"}
EMBED_CLIENT_ID = "56"
# The page the videos are embedded on. Some owners only allow certain sites.
EMBED_URL = "https://zachzc3.github.io/namethatplay/"

REASONS = {
    "ok": "plays on the page",
    "removed": "removed, private or wrong id",
    "embed_off": "owner turned off playing on other sites",
    "age": "age-restricted",
    "region": "blocked in this country",
    "unplayable": "won't play on the page (YouTube gave no clearer reason)",
    "unverified": "not reported blocked, but not confirmed to play",
    "unknown": "YouTube gave no clear answer (try again later)",
}


def _oembed(video_id):
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
        "https://www.youtube.com/watch?v=" + video_id, safe="")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def _player(video_id, country):
    body = {
        "context": {"client": dict(EMBED_CLIENT, gl=country),
                    "thirdParty": {"embedUrl": EMBED_URL}},
        "videoId": video_id,
        "contentCheckOk": False,
        "racyCheckOk": False,
    }
    req = urllib.request.Request(
        "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA,
                 "X-YouTube-Client-Name": EMBED_CLIENT_ID,
                 "X-YouTube-Client-Version": EMBED_CLIENT["clientVersion"],
                 "Origin": "https://www.youtube.com", "Referer": EMBED_URL})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def _text(obj):
    """All the human-readable strings in a playability answer, lower-cased."""
    out = []
    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("simpleText", "text", "reason") and isinstance(v, str):
                    out.append(v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            pass
    walk(obj)
    return " ".join(out).lower()


def classify(oembed_status, player, country="US"):
    """Turn the two answers into (status, detail). Kept separate so it can be tested offline."""
    if oembed_status in (400, 404):
        return "removed", f"oEmbed {oembed_status}"
    if oembed_status in (401, 403):
        return "embed_off", f"oEmbed {oembed_status}"
    if not player:
        if oembed_status == 200:
            return "unverified", "player check failed"
        return "unknown", f"oEmbed {oembed_status}, player check failed"
    ps = player.get("playabilityStatus") or {}
    status = (ps.get("status") or "").upper()
    words = _text(ps)
    detail = (ps.get("reason") or words[:120] or status).strip()
    if "not a bot" in words or "confirm you’re not" in words or "confirm you're not" in words:
        return "unknown", "YouTube asked for a sign-in (bot check)"
    public = oembed_status == 200
    if status == "OK":
        if ps.get("playableInEmbed") is False:
            return "embed_off", "playableInEmbed false"
        mf = ((player.get("microformat") or {}).get("playerMicroformatRenderer") or {})
        countries = mf.get("availableCountries")
        if isinstance(countries, list) and countries and country not in countries:
            return "region", f"not in {country}"
        return "ok", ""
    if "age" in words or "inappropriate" in words or "mature" in words:
        return "age", detail
    if "country" in words or "region" in words:
        return "region", detail
    if "other websites" in words or "embed" in words or "watch on youtube" in words:
        return "embed_off", detail
    if public and not any(w in words for w in ("private", "removed", "terminated", "no longer available")):
        # oEmbed just said it's public; a generic error here is the checker being blocked
        return "unverified", detail or status or "no status"
    if "private" in words or "removed" in words or "terminated" in words or "no longer available" in words \
            or "does not exist" in words or status == "ERROR":
        return "removed", detail
    if status in ("CONTENT_CHECK_REQUIRED", "AGE_CHECK_REQUIRED"):
        return "age", detail
    if status == "UNPLAYABLE":
        return "unplayable", detail
    return "unknown", detail or "no status"


# YouTube often shows GitHub's servers a sign-in wall. It still names blocked clips
# there, so the wall means "not blocked as far as we can tell", never "plays".
WALL = "not reported blocked; YouTube wanted a sign-in before playing it"

PLAYER_JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "player_check.js")


def play_all(video_ids):
    """Try videos in a real embedded player. Returns {id: answer}; ids with no answer are left out."""
    ids = list(dict.fromkeys(v for v in video_ids if YT_RE.match(v or "")))
    if not ids:
        return {}
    try:
        r = subprocess.run(["node", PLAYER_JS], input=json.dumps(ids), capture_output=True,
                           text=True, encoding="utf-8", timeout=90 + 5 * len(ids))
        if r.returncode == 0:
            return json.loads(r.stdout)
        why = r.stderr.strip()[:300]
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        why = e.__class__.__name__
    print(f"The browser player check didn't run ({why}); using the lighter checks.", file=sys.stderr)
    return {}


def classify_play(answer):
    """Turn a real player's answer into (status, detail), or None if it isn't clear."""
    if not answer:
        return None
    ps = answer.get("playability") or {}
    err = answer.get("error")
    if err is None:
        return ("ok", "") if ps.get("status") == "OK" else None
    words = _text(ps)
    detail = f"player error {err}" + (f": {ps['reason']}" if ps.get("reason") else "")
    if "not a bot" in words:
        return "unverified", WALL
    if ps.get("status") == "OK":
        return None
    if err == 100:
        return "removed", detail
    if err in (101, 150):
        if "age-restricted" in words or "confirm your age" in words:
            return "age", detail
        if "country" in words or "region" in words:
            return "region", detail
        if "private" in words or "removed" in words or "terminated" in words:
            return "removed", detail
        return "embed_off", detail
    return None   # 2, 5, 153: a problem with the player, not the video


def check_video(video_id, country="US", tries=3, played=None):
    """played: this video's answer from play_all(), if already looked up ({} = no answer)."""
    if not YT_RE.match(video_id or ""):
        return "removed", "not a valid video id"
    if played is None:
        played = play_all([video_id]).get(video_id)
    clear = classify_play(played)
    if clear:
        if clear[0] in ("embed_off", "unverified") and _oembed(video_id) in (400, 404):
            return "removed", clear[1] if clear[0] == "embed_off" else "oEmbed says it's gone"
        return clear
    result = ("unknown", "")
    for attempt in range(tries):
        oe = _oembed(video_id)
        pl = None if oe in (400, 401, 403, 404) else _player(video_id, country)
        result = classify(oe, pl, country)
        if result[0] != "unknown":
            return result
        time.sleep(2 + attempt * 4 + random.random() * 2)   # back off and look again
    return result
