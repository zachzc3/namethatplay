#!/usr/bin/env python3
"""
Check every play's clip (plays.json) for whether it plays on the page, and write
a report of the ones that don't.

Writes:
    build/video-report.json   full results (used by suggest_swaps.py)
    build/video-report.md     the same, as a readable list

Usage:
    python build/check_videos.py               # every play
    python build/check_videos.py --limit 20    # first 20 only (quick test)
    python build/check_videos.py --only p042,p500
    python build/check_videos.py --country GB  # check as if from another country

It only reads YouTube; it never changes plays.json. Needs youtube.com to be
reachable, so it's meant to run on GitHub (Actions tab, "Check play videos").
"""

import argparse
import concurrent.futures as cf
import datetime
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from videocheck import check_video, classify_play, play_all, REASONS, WALL  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_JSON = os.path.join(ROOT, "build", "video-report.json")
REPORT_MD = os.path.join(ROOT, "build", "video-report.md")
ORDER = ["removed", "embed_off", "age", "region", "unplayable", "unknown"]
BLOCKED = {"removed", "embed_off", "age", "region", "unplayable"}


def cap(s):
    return s[0].upper() + s[1:]


def row(r):
    t = r["title"].replace("|", "/")
    d = (r.get("detail") or "").replace("|", "/")[:70]
    return (f"| {r['id']} | {r['year']} | {r['sport']} | {t} | "
            f"[{r['yt']}](https://www.youtube.com/watch?v={r['yt']}) | {d} |")


def write_md(report):
    c = report["counts"]
    res = report["results"]
    lines = [
        "# Play clips that won't play on the page",
        "",
        f"Checked {report['checked']} from {report['country']}: {report['total']} plays.",
        "",
        f"- Plays on the page: **{c.get('ok', 0)}**",
        f"- Not reported blocked, but not confirmed to play: **{c.get('unverified', 0)}**",
    ]
    for k in ORDER:
        if c.get(k):
            lines.append(f"- {cap(REASONS[k])}: **{c[k]}**")
    off = [r for r in res if not r["embed"]]
    lines.append(f"- Marked \"embed: false\" in plays.json (the page sends them to YouTube): **{len(off)}**")
    lines.append("")
    if c.get("unverified"):
        lines += ["*Not confirmed* usually means YouTube wanted a sign-in from GitHub's servers. It still names "
                  "blocked clips there. To confirm the rest, run build/check_videos.py on your own computer.", ""]

    bad = [r for r in res if r["status"] in BLOCKED or r["status"] == "unknown"]
    for k in ORDER:
        rows = [r for r in bad if r["status"] == k]
        if not rows:
            continue
        lines += ["", f"## {cap(REASONS[k])} ({len(rows)})", "",
                  "| Play | Year | Sport | Title | Video | Detail |", "|---|---|---|---|---|---|"]
        lines += [row(r) for r in rows]

    # marked off in plays.json but YouTube now says public and embeddable
    maybe = [r for r in off if r["status"] == "ok"]
    if maybe:
        lines += ["", f"## Marked embed: false, but it plays now ({len(maybe)})", "",
                  "Set \"embed\" to true for these in plays.json (and the spreadsheet) to put them back in the deck.", "",
                  "| Play | Year | Sport | Title | Video | Detail |", "|---|---|---|---|---|---|"]
        lines += [row(r) for r in maybe]
    if not bad and not off:
        lines.append("No clip was found blocked.")
    lines += ["", "Next step: the replacement search writes build/video-swaps.csv. "
              "Put yes in the apply column for the swaps you like, then run Apply video swaps."]
    with open(REPORT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="comma-separated play ids")
    ap.add_argument("--country", default="US")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    plays = json.load(open(os.path.join(ROOT, "plays.json"), encoding="utf-8"))["plays"]
    items = list(plays.items())
    if args.only:
        want = {x.strip().lower() for x in args.only.split(",") if x.strip()}
        items = [i for i in items if i[0] in want]
    if args.limit:
        items = items[:args.limit]

    t0 = time.time()
    played = play_all([p.get("yt") for _, p in items])
    print(f"The browser player answered for {len(played)} of {len(items)} clips.")
    unusable = {}
    for a in played.values():
        if classify_play(a) is None:
            ps = a.get("playability") or {}
            k = f"error {a.get('error')}, {ps.get('status')}: {ps.get('reason') or ps.get('errorCode') or 'no reason'}"
            unusable[k] = unusable.get(k, 0) + 1
    for k, n in sorted(unusable.items(), key=lambda x: -x[1]):
        print(f"  no clear answer for {n}: {k}")

    def one(item):
        pid, p = item
        yt = p.get("yt") or ""
        if yt not in played:
            time.sleep(random.random() * 0.4)   # spread requests out a little
        status, detail = check_video(yt, args.country, played=played.get(yt, {}))
        return {"id": pid, "year": p.get("year"), "sport": p.get("sport", ""), "title": p.get("title", ""),
                "yt": p.get("yt") or "", "start": p.get("start", 0), "embed": p.get("embed", True) is not False,
                "status": status, "detail": detail}

    results = []
    with cf.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for n, r in enumerate(ex.map(one, items), 1):
            results.append(r)
            if r["status"] not in ("ok", "unverified"):
                print(f"  {r['id']} {r['title']}: {r['status']} {r['detail']}")
            if n % 100 == 0:
                print(f"... {n}/{len(items)} checked")

    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    report = {
        "checked": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "country": args.country,
        "total": len(results),
        "counts": counts,
        "partial": bool(args.limit or args.only),
        "results": results,
    }
    with open(REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
        f.write("\n")
    write_md(report)
    print(f"\nChecked {len(results)} clips in {time.time() - t0:.0f}s: " +
          ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    wall = sum(r["detail"] == WALL for r in results)
    unclear = counts.get("unknown", 0) + counts.get("unverified", 0) - wall
    # a sign-in wall is fine while YouTube still names blocked clips; if it names none of
    # the ones we know are off, the wall is hiding them and the report can't be trusted
    off = [r for r in results if not r["embed"]]
    hidden = sum(r["detail"] == WALL for r in off) > 0.5 * len(off) if off else False
    if results and (unclear > 0.5 * len(results) or hidden):
        print("::error::Most clips got no clear answer from YouTube, so this report isn't reliable and wasn't saved.")
        sys.exit(2)


if __name__ == "__main__":
    main()
