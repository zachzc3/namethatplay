#!/usr/bin/env python3
"""
For every play whose clip won't play on the page (per build/video-report.json),
or that plays.json marks "embed": false, look for another upload of the same
moment that does play, and write it down as a proposal.

Nothing in plays.json changes here. Proposals go to build/video-swaps.csv:

    id, year, sport, title, problem, old_yt, new_yt, new_video_title,
    new_channel, new_length, new_start, apply

Look them over (open the new_yt link and make sure it's the right play), set
new_start to the second the play happens if the video is long, then put "yes"
in the apply column and run "Apply video swaps" (or build/apply_swaps.py).
A swap changes only the video, its start second and its embed flag. The card
id, year, date and title stay the same, so the card guard is unaffected.

Rows already in the CSV keep your apply choices and starts. Plays with no good
match get a row with an empty new_yt so you can paste one in by hand.

Usage:
    python -m pip install yt-dlp
    python build/suggest_swaps.py               # every blocked clip in the report
    python build/suggest_swaps.py --limit 5     # first 5 only
    python build/suggest_swaps.py --max-minutes 35
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from videocheck import check_video, classify_play, play_all, REASONS  # noqa: E402

REPORT_JSON = os.path.join(HERE, "video-report.json")
SWAPS_CSV = os.path.join(HERE, "video-swaps.csv")
FIELDS = ["id", "year", "sport", "title", "problem", "old_yt", "new_yt", "new_video_title",
          "new_channel", "new_length", "new_start", "apply"]
BLOCKED = {"removed", "embed_off", "age", "region", "unplayable"}
STOP = set("a an the of in on at to for vs vs. and or with by his her their its from into over off "
           "game final finals series cup world championship win wins beats".split())
BAD_WORDS = ("reaction", "reacts", "top 10", "top 20", "top 25", "top 50", "top 100", "ranking", "ranked",
             "compilation", "every ", "all time", "best of", "worst", "madden", "2k", "fifa", "nba 2k",
             "simulation", "remake", "recreat", "tribute", "podcast", "interview", "explained", "breakdown")


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def key_words(title):
    words = [w for w in norm(title).split() if w not in STOP and len(w) > 1]
    return list(dict.fromkeys(words))


def queries_for(p):
    t = re.sub(r"[\"“”]", "", p["title"])
    short = re.sub(r"\(.*?\)", "", t).strip()
    return [f"ytsearch10:{short} {p['year']}",
            f"ytsearch10:{t}",
            f"ytsearch10:{short} highlights"]


def score(entry, p):
    """How likely a search result is the same play. Negative means skip."""
    vt = norm(entry.get("title"))
    words = key_words(p["title"])
    if not words:
        return 0
    hits = sum(1 for w in words if w in vt.split() or (len(w) > 4 and w in vt))
    s = hits / len(words)
    if str(p["year"]) in vt:
        s += 0.15
    low = (entry.get("title") or "").lower()
    if any(b in low for b in BAD_WORDS):
        s -= 0.6
    dur = entry.get("duration") or 0
    if dur:
        if dur < 10:
            s -= 0.5
        elif dur > 20 * 60:
            s -= 0.3          # long full-game uploads need a hand-picked start
        elif dur <= 6 * 60:
            s += 0.1
    ch = (entry.get("channel") or entry.get("uploader") or "").lower()
    if any(x in ch for x in ("nfl", "mlb", "nba", "nhl", "espn", "fifa", "olympic", "ncaa", "pga", "wimbledon",
                             "us open", "premier league", "uefa", "nbc sports", "cbs sports", "fox sports")):
        s += 0.15
    return s if s >= 0.35 else -1


def mmss(sec):
    if not sec:
        return ""
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def load_existing():
    if not os.path.exists(SWAPS_CSV):
        return {}
    with open(SWAPS_CSV, encoding="utf-8", newline="") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def save(rows):
    with open(SWAPS_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["id"]))


def find_replacement(ydl, p, country):
    seen = {p["yt"]}
    for q in queries_for(p):
        try:
            info = ydl.extract_info(q, download=False)
        except Exception as e:
            print(f"    search failed: {e.__class__.__name__}")
            continue
        entries = [e for e in (info.get("entries") or []) if e and e.get("id") and e["id"] not in seen]
        entries.sort(key=lambda e: score(e, p), reverse=True)
        for e in entries:
            seen.add(e["id"])
            if score(e, p) < 0:
                break
            if e.get("playable_in_embed") is False or (e.get("age_limit") or 0) >= 18:
                continue
            status, _ = check_video(e["id"], country)
            if status in ("ok", "unverified"):   # public and embeddable per oEmbed
                return e
            time.sleep(0.5)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-minutes", type=float, default=0,
                    help="stop after this long and save what's found (run again to continue)")
    ap.add_argument("--include-unknown", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(REPORT_JSON):
        sys.exit("No build/video-report.json yet. Run build/check_videos.py first.")
    report = json.load(open(REPORT_JSON, encoding="utf-8"))
    country = report.get("country", "US")
    want = BLOCKED | ({"unknown"} if args.include_unknown else set())

    def needs_swap(r):
        return r["status"] in want or (not r.get("embed", True) and r["status"] not in ("ok",))

    todo = [r for r in report["results"] if needs_swap(r)]
    existing = load_existing()

    # proposals already in the file that turn out not to play get looked up again
    waiting = [r for r in existing.values() if r.get("new_yt") and (r.get("apply") or "").lower() != "done"]
    played = play_all([r["new_yt"] for r in waiting])
    for r in waiting:
        clear = classify_play(played.get(r["new_yt"]))
        if clear and clear[0] in BLOCKED:
            print(f"  {r['id']}: proposed video {r['new_yt']} doesn't play on the page ({clear[1]}), dropped")
            r.update(new_yt="", new_video_title="", new_channel="", new_length="", new_start="", apply="")

    try:
        import yt_dlp
    except ImportError:
        sys.exit("yt-dlp isn't installed. Run: python -m pip install yt-dlp")

    rows = dict(existing)
    done = found = 0
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": "in_playlist",
            "socket_timeout": 20}
    deadline = time.time() + args.max_minutes * 60 if args.max_minutes else None
    stopped_early = False
    # plays never looked up come first, then retries of ones with no pick yet
    todo.sort(key=lambda r: bool(existing.get(r["id"]) and existing[r["id"]].get("old_yt") == r["yt"]))
    with yt_dlp.YoutubeDL(opts) as ydl:
        for r in todo:
            old = existing.get(r["id"])
            if old and old.get("old_yt") == r["yt"] and old.get("new_yt"):
                continue
            if args.limit and done >= args.limit:
                break
            if deadline and time.time() > deadline:
                stopped_early = True
                break
            done += 1
            problem = REASONS.get(r["status"], r["status"]) if r["status"] in BLOCKED | {"unknown"} \
                else "marked embed: false in plays.json"
            print(f"  {r['id']} {r['title']} ({problem})")
            hit = find_replacement(ydl, r, country)
            keep = old if old and old.get("old_yt") == r["yt"] else {}
            row = {"id": r["id"], "year": r["year"], "sport": r["sport"], "title": r["title"],
                   "problem": problem, "old_yt": r["yt"], "new_yt": "", "new_video_title": "",
                   "new_channel": "", "new_length": "", "new_start": keep.get("new_start", ""),
                   "apply": keep.get("apply", "")}
            if hit:
                found += 1
                row.update(new_yt=hit["id"], new_video_title=hit.get("title", ""),
                           new_channel=hit.get("channel") or hit.get("uploader") or "",
                           new_length=mmss(hit.get("duration")))
                print(f"    -> {hit['id']} {hit.get('title', '')}")
            else:
                print("    -> no playable upload found; left blank for a hand pick")
            rows[r["id"]] = row
            if done % 10 == 0:
                save(list(rows.values()))

    still_bad = {r["id"] for r in report["results"] if needs_swap(r) or r["status"] == "unknown"}
    if not report.get("partial") and not stopped_early:
        rows = {k: v for k, v in rows.items() if k in still_bad or (v.get("apply") or "").lower() == "done"}
    save(list(rows.values()))
    print(f"\nLooked for {done} swaps, found {found}. Proposals are in build/video-swaps.csv.")
    if stopped_early:
        left = sum(1 for r in todo if not (rows.get(r["id"]) or {}).get("old_yt") == r["yt"])
        print(f"Stopped at the time limit; {left} still to look up. Run it again to continue.")


if __name__ == "__main__":
    main()
