# Name that Play

Watch a famous sports moment, guess when it happened, flip the card.

- **Shuffle deck** of plays, each with a YouTube clip. The clip plays first; flip the card to see the year, the full date, the sport and a one-line explanation of the play.
- Filter by sport, decade or fame. Works offline except for the clips themselves.
- Open a specific card with `?p=p042`.

`plays.json` is generated from `Name that Play - Master List.xlsx` with `Build Tools/build_plays_json.py`.
Edit the spreadsheet, run the script, commit `plays.json`. Card ids are tied to the YouTube video id and never renumber.

## Beta: game mode and a new look

`index.html` is the live page. **The beta doesn't touch it.** Try the beta at
`https://zachzc3.github.io/namethatplay/beta.html`.

- **Title:** NAME THAT over PLAY, with the A drawn as a triangle that turns into
  a play button while a clip runs, and a timeline of years under it (all CSS).
  Big on home, medium on setup and the winner screen, small in the top bar with a β.
- **Home page:** game modes (add more in `MODES` in beta.html), Resume game, Free play.
  The house button goes home from any screen without losing the game.
- **Timeline game:** add up to 8 players (name, color, icon), pick the deck
  (sport, decade, fame) and points to win. Each turn: Draw a play, watch,
  Flip card, then tap what they got: placed it right on the timeline (+1 point),
  exact year (+1 chip), named the play, meaning who or which game (+1 chip), or
  Stolen? if another player pays 3 chips to take the point. 7 chips turn into a
  point. No play repeats in a game until the deck runs out. Tap a player on the
  scoreboard to fix points or chips. The game survives a reload (`ntp_game`).
- **Only clips that play here** is on by default, so a draw skips the plays
  marked `"embed": false`. A clip that refuses to play shows Open on YouTube and
  a Different play button, and that phone skips it from then on (`ntp_dead`).
- **Free play** is the old one-screen deck with the same filters, Back / Next,
  and the keyboard (space flips then deals, arrows move).
- **Light or dark** follows the phone until you tap the sun / moon (`ntp_theme`).
- `?p=p042` (or `?p=42`) opens that play in free play, as on the live page.

The beta doesn't register the service worker, so the live page and its offline
cache stay exactly as they are.

## Card ids are locked

`build/card-lock.json` holds every card id with its year and title, plus the
ids of removed cards. `build/check_deck.py` runs on every push
(`.github/workflows/check-deck.yml`) and fails if an id starts meaning a
different play (its year or title changed) or a removed id comes back. That
keeps `?p=` links, the host screen, and any cards you print later pointing at
the right play. A changed video only warns. New cards only warn; add them to
the lock with `python build/check_deck.py --update-lock`. If you fix a year or
title on purpose: `python build/check_deck.py --accept p123`.

## Checking that every clip plays on the page

1. **Check:** Actions tab > **Check play videos** > Run workflow. It tests every
   play's video and shows the blocked ones on the run's summary page. The full list
   is saved to `build/video-report.md`. It also runs every Thursday.
2. **Suggestions:** with "suggest" ticked (the default) it searches YouTube for
   another upload of each blocked play (and each one marked `"embed": false`)
   that does play, and writes them to `build/video-swaps.csv`. Nothing changes yet.
3. **Approve:** open `build/video-swaps.csv` on GitHub, watch the new videos, and
   put `yes` in the apply column for the right ones. If the play happens deep in
   the video, put the second (or m:ss) in `new_start`.
4. **Apply:** Actions tab > **Apply video swaps** > Run workflow. Each new video is
   re-checked, only the video, its start and the embed flag change, and the card
   guard runs before it commits.
5. **Your spreadsheet:** put the new video ids in `Name that Play - Master List.xlsx`
   too, or the next rebuild of plays.json brings the old videos back (the guard
   warns when a card goes back to a replaced video).

The check loads each clip in a real YouTube player in a browser
(`build/player_check.js`), the way the game does, so "plays on the page" means it
did. YouTube often wants a sign-in from GitHub's servers. It still names blocked
clips there, but the rest show as *unverified*; run the check on your own computer
to confirm those. If the answers can't be trusted, the run fails and the old report
is kept. NFL clips are most of
the problem: 75 of 95 don't play here.

Locally (needs node and `npm install --no-save playwright && npx playwright install chromium`):
`python build/check_videos.py`, `python build/suggest_swaps.py` (needs
`pip install yt-dlp`), `python build/apply_swaps.py`.

## Fair play (live page)

- **Swaps:** each player can swap a play for another twice a game (`SWAPS` in
  index.html). A clip that won't play on the page is swapped for free.
- **Starting plays** come from the middle half of the picked deck by year.
- **Equal turns:** the winner is decided when the round ends. Players level at the
  top play tiebreaker rounds until one is ahead.

## Live page

Since Dec 11, 2026 the redesign is the live page (`index.html`). The old page
is kept at `classic.html`, linked from the footer, and `beta.html` stays as a
place to try changes before copying them to `index.html`. When you change
`index.html`, bump `CACHE` in `sw.js` so phones pick up the new page.
Shared `?p=` links work on the live page as before.
