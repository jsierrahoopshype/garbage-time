#!/usr/bin/env python3
"""Team per player per season, and this season's NBA rosters (December 2026).

Writes two committed files that build_pages.py reads:

  data/player_teams.json  {"seasons": {"2018-19": {player_id: ["TOR", ...]}}}
      The team(s) a player appeared for that season, in the order he first
      played for them (a traded player has two or more). Read from the same
      Ramiro Bentes play-by-play files update_data.py uses (team of every play
      a player is credited with). Finished seasons are read once and never
      again; the current season is re-read every run.

  data/nba_rosters.json   {"season": "2026-27", "players": {player_id: "MIL"}}
      NBA.com's current player index (cdn.nba.com, no key): every player on an
      NBA roster right now. Used by the index keep rule in build_pages.py.

Run daily by .github/workflows/update-data.yml after update_data.py. A source
that can't be reached leaves the committed file as it is (never fails the run).
"""

import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_data as ud  # noqa: E402  (download_ramiro, cdn_json, season_of)

DATA_PATH = os.path.join(HERE, "data", "garbage_time_for_web.json")
TEAMS_PATH = os.path.join(HERE, "data", "player_teams.json")
ROSTERS_PATH = os.path.join(HERE, "data", "nba_rosters.json")
PLAYER_INDEX = ud.CDN + "/staticData/playerIndex.json"


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")


def teams_of_season(season):
    """{pid: [abbr, ...]} for one season, or None if no file could be read."""
    end_year = int(season[:4]) + 1
    first = {}  # (pid, team) -> first (date, game_id)
    got = False
    for part in ("regular", "playoffs"):
        df = ud.download_ramiro(part, end_year)
        if df is None or not len(df):
            continue
        got = True
        # The on-court lineups name every player with his team on every play,
        # so a trade shows up exactly on the first game for the new team.
        for side in ("home", "away"):
            sub = df[["game_date", "game_id", "team_" + side, "lineup_" + side]].dropna()
            sub = sub.drop_duplicates(["game_id", "lineup_" + side])
            for gdate, gid, team, lineup in sub.itertuples(index=False):
                when = (str(gdate)[:10], str(gid))
                for entry in str(lineup).split(", "):
                    pid = ud._pid(entry.strip() + " ")
                    if not pid or pid.startswith(ud.TEAM_ID_PREFIX):
                        continue
                    key = (pid, str(team))
                    if key not in first or when < first[key]:
                        first[key] = when
    if not got:
        return None
    out = {}
    for (pid, team), when in sorted(first.items(), key=lambda kv: kv[1]):
        out.setdefault(pid, []).append(team)
    return out


def update_teams(seasons, current):
    store = load(TEAMS_PATH, {"seasons": {}})
    have = store.setdefault("seasons", {})
    for s in seasons:
        if s in have and s != current:
            continue  # finished season: read once, never again
        try:
            t = teams_of_season(s)
        except Exception as e:  # source down: keep what is committed
            print("teams %s: %s (kept committed copy)" % (s, e))
            continue
        if t:
            have[s] = t
            print("teams %s: %d players" % (s, len(t)))
    store["_about"] = ("Team(s) per player per season, in the order he first played for "
                       "them. Written by update_teams.py from Ramiro Bentes' play-by-play.")
    dump(TEAMS_PATH, store)


def update_rosters(current):
    try:
        doc = ud.cdn_json(PLAYER_INDEX)
        rs = doc["resultSets"][0]
        h = rs["headers"]
        rows = [dict(zip(h, r)) for r in rs["rowSet"]]
        players = {str(r["PERSON_ID"]): r["TEAM_ABBREVIATION"]
                   for r in rows if r.get("ROSTER_STATUS") and r.get("TEAM_ABBREVIATION")}
    except Exception as e:
        print("rosters: %s (kept committed copy)" % e)
        return
    if len(players) < 300:  # a broken feed must not empty the keep rule
        print("rosters: only %d players, kept committed copy" % len(players))
        return
    old = load(ROSTERS_PATH, {})
    if old.get("players") == players and old.get("season") == current:
        print("rosters: unchanged (%d players)" % len(players))
        return
    dump(ROSTERS_PATH, {
        "_about": "Players on an NBA roster now (NBA.com player index). Written by "
                  "update_teams.py; read by build_pages.py's index keep rule.",
        "season": current, "fetched": dt.datetime.now(dt.timezone.utc).date().isoformat(),
        "players": players})
    print("rosters: %d players" % len(players))


def main():
    with open(DATA_PATH, encoding="utf-8") as f:
        seasons = sorted(json.load(f).get("seasons", []))
    current = ud.season_of(dt.datetime.now(dt.timezone.utc).date())
    update_rosters(current)
    update_teams(seasons, current)


if __name__ == "__main__":
    main()
