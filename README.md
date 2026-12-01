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
until his file has them), run daily at about 08:00 Madrid by
`.github/workflows/update-data.yml`, which then runs `build_pages.py` and commits.
The rule and the stat definitions are documented at the top of `update_data.py`.

## Deploying on GitHub Pages

Settings → Pages → Source: Deploy from a branch, branch `main`, folder `/ (root)`.
