# HoopsMatic — NBA Garbage Time

Live on HoopsMatic: https://hoopsmatic.com/garbage-time/

A single-page site that splits NBA box-score production into **official**, **real**, and
**garbage-time** buckets, so you can see who pads their numbers in blowouts.

- **Player search** with type-ahead → per-season + career drilldown (official vs real vs garbage, Δ highlighted), switchable across PTS/REB/AST/STL/BLK/TOV/3PM/eFG%/FG%.
- **Three leaderboards:** Stat-Padders (most garbage-time points), Biggest Droppers (largest Δ PPG), Star Stat-Padders (filtered by official PPG, 15/20/25 toggle).
- **Totals vs Per-Game** toggle, **season selector**, **min-games filter**.
- Round headshots from nba-headshots (face-fill), with the player's initials when there is no photo. Dark theme, no frameworks, no build step.

## Running locally

    python3 -m http.server 8000
    # open http://localhost:8000

## Data

Reads `data/garbage_time_for_web.json`. Every stat (except `gp`) is a
`[official, real, garbage]` triple where `official = real + garbage`.

Seasons through 2025-26 came from an external pipeline and are never recomputed.
The current season is added game by game by `update_data.py` (same source: Ramiro
Bentes' public play-by-play files; NBA.com's play-by-play bridges last night's games
until his file has them), run once a day from about 08:00 Madrid (first cron slot
GitHub actually fires, up to midnight Madrid) by `.github/workflows/update-data.yml`,
which then runs `build_pages.py` and commits. A failed download fails the run (red X).
The rule and the stat definitions are documented at the top of `update_data.py`.

## Index keep rule (December 2026)

A player page stays in Google if ANY of: (a) 1+ visit in the HoopsMatic traffic file
(`data/keep_visits.json`, a snapshot made by hand with `python3 keep_visits.py
<hoopsmatic-seo-audit>/data/traffic/daily.json`); (b) an All-Star, i.e. on the Stars in
Garbage Time board; (c) on an NBA roster this season (NBA.com's player index in
`data/nba_rosters.json`, or any game this season). Every other player page gets
`<meta name="robots" content="noindex, follow">`, leaves the sitemap and stays live and
linked. `build_pages.py` writes the decision per URL to `data/index_keep.json`; new
players follow (b) and (c) automatically. Kept pages carry a two-sentence summary
(eight phrasings, fixed per player) and a Team column; team names link to the
HoopsMatic lineups page of that team and season (`data/player_teams.json`, written by
`update_teams.py` from the play-by-play lineups). `python3 -m unittest discover tests`
checks the built pages.

## Deploying on GitHub Pages

Settings → Pages → Source: Deploy from a branch, branch `main`, folder `/ (root)`.
