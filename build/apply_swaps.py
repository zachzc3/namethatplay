#!/usr/bin/env python3
"""
Apply the video swaps you approved in build/video-swaps.csv.

Only rows with "yes" in the apply column are used (or every row with a new_yt
when you pass --all). For each one it re-checks that the new video plays on the
page, then changes ONLY that play's video id, its start second (new_start, or 0)
and sets "embed": true. The card id, year, date and title never change, so the
card guard still passes. Applied rows are marked "done".

Your spreadsheet: plays.json is built from "Name that Play - Master List.xlsx".
Put the new video ids in the spreadsheet too, or the next rebuild brings the old
videos back (the card guard warns if that happens).

Usage:
    python build/apply_swaps.py            # rows marked yes
    python build/apply_swaps.py --all      # every proposal that has a new_yt
    python build/apply_swaps.py --no-check # skip the re-check (offline)
"""

import argparse
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from videocheck import check_video, YT_RE  # noqa: E402

ROOT = os.path.dirname(HERE)
SWAPS_CSV = os.path.join(HERE, "video-swaps.csv")
PLAYS = os.path.join(ROOT, "plays.json")


def parse_start(v):
    """'95', '1:35' or '' -> seconds."""
    v = (v or "").strip()
    if not v:
        return 0
    try:
        if ":" in v:
            m, s = v.split(":", 1)
            return int(m) * 60 + int(float(s))
        return int(float(v))
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="apply every proposal with a new_yt")
    ap.add_argument("--no-check", action="store_true", help="don't re-check the new videos")
    args = ap.parse_args()

    if not os.path.exists(SWAPS_CSV):
        sys.exit("No build/video-swaps.csv yet. Run build/suggest_swaps.py first.")
    with open(SWAPS_CSV, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    with open(PLAYS, encoding="utf-8") as f:
        deck = json.load(f)
    plays = deck["plays"]

    applied = skipped = 0
    for r in rows:
        mark = (r.get("apply") or "").strip().lower()
        if mark == "done":
            continue
        if not (mark in ("yes", "y", "1", "true") or (args.all and r.get("new_yt"))):
            continue
        pid, new = r["id"], (r.get("new_yt") or "").strip()
        if not YT_RE.match(new):
            print(f"  {pid}: no valid new_yt, skipped")
            skipped += 1
            continue
        p = plays.get(pid)
        if p is None:
            print(f"  {pid}: not in plays.json, skipped")
            skipped += 1
            continue
        if (p.get("yt") or "") != r.get("old_yt"):
            print(f"  {pid}: its video changed since the proposal ({p.get('yt')}), skipped")
            skipped += 1
            continue
        start = parse_start(r.get("new_start"))
        if start is None:
            print(f"  {pid}: new_start {r.get('new_start')!r} isn't seconds or m:ss, skipped")
            skipped += 1
            continue
        if not args.no_check:
            status, detail = check_video(new)
            if status not in ("ok", "unverified"):
                print(f"  {pid}: new video {new} doesn't play on the page ({status} {detail}), skipped")
                skipped += 1
                continue
        p["yt"], p["start"], p["embed"] = new, start, True
        r["apply"] = "done"
        applied += 1
        print(f"  {pid} {r['title']}: {r['old_yt']} -> {new} from {start}s")

    if applied:
        with open(PLAYS, "w", encoding="utf-8") as f:
            json.dump(deck, f, indent=1, ensure_ascii=False)   # same layout as the spreadsheet build
        with open(SWAPS_CSV, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    print(f"\nApplied {applied} swaps, skipped {skipped}. Run build/check_deck.py before pushing.")


if __name__ == "__main__":
    main()
