#!/usr/bin/env python3
"""
Guard for the Name That Play card ids.

Every card id (p001, p042 ...) always means the same play. Links like
?p=p042, the TV host screen, and any card you print later point at plays.json
by id, so an id must never start answering with a different play.
build/card-lock.json is the snapshot. This script runs on every push
(.github/workflows/check-deck.yml) and compares plays.json with it.

Run it yourself:   python build/check_deck.py

What fails:
  - a locked card's year or title changed (the id now means something else)
  - a retired id (a card you removed) comes back
  - an id that isn't "p" plus digits, a year that isn't a whole number,
    a date that doesn't match the year, or a yt id that isn't 11 characters
  - plays.json meta.count doesn't match the number of plays
What only warns:
  - a card was removed (it becomes retired; its id is never reused)
  - a new card that isn't in the lock yet (fine; add it with --update-lock)
  - a card's YouTube video changed (swapping a dead video is fine)
  - a card went back to a video that a swap already replaced
  - two cards with the same title

Changing the lock on purpose:
  python build/check_deck.py --update-lock      add new cards, retire removed ones
  python build/check_deck.py --accept p123      you fixed p123's year or title on purpose
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = os.path.join(ROOT, "build", "card-lock.json")
SWAPS = os.path.join(ROOT, "build", "video-swaps.csv")
ID_RE = re.compile(r"^p\d{3,}$")
YT_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_lock(lock):
    with open(LOCK, "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=1, ensure_ascii=False)
        f.write("\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update-lock", action="store_true", help="add new cards to the lock and retire removed ones")
    ap.add_argument("--accept", default="", help="comma-separated ids whose year/title you changed on purpose")
    args = ap.parse_args()

    deck = load(os.path.join(ROOT, "plays.json"))
    plays = deck.get("plays", {})
    lock = load(LOCK)
    cards, retired = lock.setdefault("cards", {}), lock.setdefault("retired", [])
    errors, warnings = [], []

    count = (deck.get("meta") or {}).get("count")
    if count is not None and count != len(plays):
        errors.append(f"plays.json meta.count is {count} but it holds {len(plays)} plays")

    for pid, p in plays.items():
        if not ID_RE.match(pid):
            errors.append(f"id {pid!r} must be p plus digits (p042)")
        y = p.get("year")
        if not isinstance(y, int) or isinstance(y, bool):
            errors.append(f"{pid} year {y!r} isn't a whole number")
        elif not str(p.get("date", "")).startswith(str(y)):
            errors.append(f"{pid} date {p.get('date')!r} doesn't match year {y}")
        if not YT_RE.match(str(p.get("yt", ""))):
            errors.append(f"{pid} yt id {p.get('yt')!r} isn't 11 characters")
        if not str(p.get("title", "")).strip():
            errors.append(f"{pid} has no title")

    accept = {x.strip().lower() for x in args.accept.split(",") if x.strip()}
    for pid, want in cards.items():
        have = plays.get(pid)
        if not have:
            warnings.append(f"{pid} was removed; it stays retired and its id is never reused ({want['title']})")
            continue
        for field in ("year", "title"):
            if have.get(field) != want[field]:
                if pid in accept:
                    want[field] = have.get(field)
                else:
                    errors.append(f"{pid} {field} changed: {want[field]!r} -> {have.get(field)!r}"
                                  f" (if that's a fix, run: python build/check_deck.py --accept {pid})")

    for pid in sorted(set(plays) - set(cards)):
        if pid in retired:
            errors.append(f"{pid} was retired and can't come back as a play; give it a new id")
        else:
            warnings.append(f"{pid} is a new card, not in the lock yet: {plays[pid].get('title')}")

    seen = {}
    for pid, p in sorted(plays.items()):
        t = re.sub(r"\W+", " ", str(p.get("title", "")).lower()).strip()
        if t in seen:
            warnings.append(f"{pid} has the same title as {seen[t]}")
        seen.setdefault(t, pid)

    # video swaps: a changed yt is fine; going back to a replaced video is worth a look
    try:
        prev = subprocess.run(["git", "show", "HEAD~1:plays.json"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout
        prev_plays = json.loads(prev).get("plays", {})
        for pid, p in plays.items():
            q = prev_plays.get(pid)
            if q and q.get("yt") != p.get("yt"):
                warnings.append(f"{pid} video changed: {q.get('yt')} -> {p.get('yt')}")
    except Exception:
        pass
    if os.path.exists(SWAPS):
        with open(SWAPS, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("apply") or "").strip().lower() == "done":
                    p = plays.get(r["id"])
                    if p and p.get("yt") == r.get("old_yt"):
                        warnings.append(f"{r['id']} is back on video {r['old_yt']}, which a swap replaced "
                                        f"with {r.get('new_yt')}. Was the spreadsheet updated too?")

    if args.update_lock or accept:
        if args.update_lock:
            for pid in sorted(set(cards) - set(plays)):
                if pid not in retired:
                    retired.append(pid)
                del cards[pid]
            for pid in sorted(set(plays) - set(cards)):
                if pid not in retired:
                    cards[pid] = {"year": plays[pid].get("year"), "title": plays[pid].get("title")}
            retired.sort()
            lock["cards"] = dict(sorted(cards.items()))
        if not errors:
            save_lock(lock)
            print("card-lock.json updated.")

    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("ERROR:", e)
    if errors:
        print(f"\nCard check FAILED with {len(errors)} problem(s). See build/card-lock.json.")
        sys.exit(1)
    print(f"Card check passed: {len(plays)} plays, {len(cards)} locked, {len(retired)} retired ids.")


if __name__ == "__main__":
    main()
