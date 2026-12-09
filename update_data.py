#!/usr/bin/env python3
"""Add the current NBA season to data/garbage_time_for_web.json, one game at a time.

Run daily by .github/workflows/update-data.yml (no PC needed), then build_pages.py.

SOURCE (the same one every earlier season was built from): Ramiro Bentes' public
play-by-play release files, https://github.com/ramirobentes/nba_data
(pbp/pbp_regular_<YYYY>.parquet and pbp/pbp_playoffs_<YYYY>.parquet, YYYY = the
year the season ends). His current-season file lands around 11:40 UTC, after our
08:00 Madrid run, so a final game it doesn't have yet is read from NBA.com's own
play-by-play (cdn.nba.com, the feed his files are built from), with the same rule.
The next run swaps in his version of that game as soon as his file has it.
A failed download (his file or NBA.com) exits with an error, so the Actions run
goes red instead of committing nothing. NBA.com games of the current ET day are
skipped until the next day's run.

GARBAGE-TIME RULE (reverse-engineered from the published JSON on 2026-12-01: this
code reproduces every 2025-26 garbage-time number, all 582 players x 10 stats):
a play is garbage time when it is in the 4th quarter and the score margin AFTER
the play is > 20, or > 15 with <= 3:00 left, or > 10 with <= 1:00 left.
Overtime never counts. Official = every play (overtime included); real = official
minus garbage. Regular season and playoffs (no play-in, no NBA Cup final).

Stats per play:
  pts   made field goals (shot points) + made free throws
  fga/fgm, fg3a/fg3m (3PT in the description / NBA.com actionType 3pt)
  ast   assister on a made field goal
  reb   rebounds credited to a player (team rebounds dropped)
  tov   turnovers credited to a player (team turnovers dropped)
  stl   steal rows
  blk   block rows that have a missed field goal at the same game second
  gp    games with any FGA, FTA, assist, rebound, turnover, steal or block

Finished seasons are never recomputed: only the current season's numbers change.
Per-game results are kept in data/season_games/<season>.json, so a game is never
lost if a later copy of the source has fewer games.
"""

import datetime as dt
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(HERE, "data", "garbage_time_for_web.json")
GAMES_DIR = os.path.join(HERE, "data", "season_games")

RELEASE = "https://github.com/ramirobentes/nba_data/releases/download/pbp/pbp_%s_%d.parquet"
UA = {"User-Agent": "Mozilla/5.0 (HoopsMatic garbage-time updater)"}

STATS = ["pts", "ast", "reb", "stl", "blk", "tov", "fga", "fgm", "fg3a", "fg3m"]
IDX = {s: i for i, s in enumerate(STATS)}
TEAM_ID_PREFIX = "16106127"  # NBA team ids, never players


def is_garbage(period, secs_left_in_period, margin):
    """The section's garbage-time rule, for one play (margin after the play)."""
    if period != 4:
        return False
    return (margin > 20 or (margin > 15 and secs_left_in_period <= 180)
            or (margin > 10 and secs_left_in_period <= 60))


def season_of(day):
    """'2026-27' for any date from August 2026 to July 2027."""
    y = day.year if day.month >= 8 else day.year - 1
    return "%d-%02d" % (y, (y + 1) % 100)


def slugify(name):
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ---------------------------------------------------------------- per-game tally

class Tally:
    """One game's per-player [official x10, garbage x10]."""

    def __init__(self):
        self.p = {}

    def add(self, pid, stat, garbage, n=1):
        if not pid or str(pid).startswith(TEAM_ID_PREFIX):
            return
        row = self.p.setdefault(str(pid), [0] * 20)
        row[IDX[stat]] += n
        if garbage:
            row[10 + IDX[stat]] += n

    def touch(self, pid):
        """Counts toward games played even with nothing in the 10 stats (a missed FT)."""
        if pid and not str(pid).startswith(TEAM_ID_PREFIX):
            self.p.setdefault(str(pid), [0] * 20)


# ---------------------------------------------------------------- Ramiro's files

def _pid(s):
    if isinstance(s, str):
        m = re.match(r"(\d+) ", s)
        if m:
            return m.group(1)
    return None


def download_ramiro(part, end_year):
    """DataFrame of the season part, or None when his release has no such file."""
    import pandas as pd
    url = RELEASE % (part, end_year)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
                return pd.read_parquet(io.BytesIO(r.read()))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:  # network hiccup
            err = e
        time.sleep(5 * (attempt + 1))
    raise RuntimeError("could not download %s: %s" % (url, err))


def games_from_ramiro(df, kind):
    """{game_id: {'d': date, 't': kind, 's': 'r', 'p': {pid: [20]}}} and {pid: name}."""
    out, names = {}, {}
    if df is None or not len(df):
        return out, names
    sort_cols = ["game_id", "order"] if "order" in df.columns else ["game_id", "event_num"]
    df = df.sort_values(sort_cols, kind="stable")
    for gid, g in df.groupby("game_id", sort=True):
        t = Tally()
        mts = g["msg_type"].fillna(0).astype(int).tolist()
        secs = g["secs_game"].tolist()
        missed_at = {secs[i] for i, m in enumerate(mts) if m == 2}
        has_stl_rows = 95 in mts
        has_blk_rows = 92 in mts
        for i, r in enumerate(g.itertuples(index=False)):
            mt = mts[i]
            per = int(r.period or 0)
            left = 720 - (float(r.secs_game) - 2160) if per == 4 else 999
            margin = abs(int(r.hs or 0) - int(r.vs or 0))
            gt = is_garbage(per, left, margin)
            p1, p2, p3 = _pid(r.player1_name), _pid(r.player2_name), _pid(r.player3_name)
            for raw in (r.player1_name, r.player2_name, r.player3_name):
                pid = _pid(raw)
                if pid:
                    names.setdefault(pid, raw.split(" ", 1)[1].strip())
            desc = r.description if isinstance(r.description, str) else ""
            sp = r.shot_pts if r.shot_pts == r.shot_pts and r.shot_pts is not None else 0
            if mt in (1, 2):
                three = "3PT" in desc
                t.add(p1, "fga", gt)
                if three:
                    t.add(p1, "fg3a", gt)
                if mt == 1:
                    t.add(p1, "fgm", gt)
                    t.add(p1, "pts", gt, int(sp))
                    if three:
                        t.add(p1, "fg3m", gt)
                    t.add(p2, "ast", gt)
                elif p3 and not has_blk_rows:
                    t.add(p3, "blk", gt)
            elif mt == 3:
                t.touch(p1)
                if sp >= 1:
                    t.add(p1, "pts", gt)
            elif mt == 4:
                t.add(p1, "reb", gt)
            elif mt == 5:
                t.add(p1, "tov", gt)
                if p2 and not has_stl_rows:
                    t.add(p2, "stl", gt)
            elif mt == 95:
                t.add(p1, "stl", gt)
            elif mt == 92 and secs[i] in missed_at:
                t.add(p1, "blk", gt)
        out[str(gid)] = {"d": str(g["game_date"].iloc[0])[:10], "t": kind, "s": "r", "p": t.p}
    return out, names


# ---------------------------------------------------------------- NBA.com fallback
# Transport copied from jsierrahoopshype/nba-editorial-bots lib/nba_cdn.py (same
# author): cdn.nba.com checks the TLS fingerprint, which curl_cffi's Chrome
# impersonation passes; plain clients get 403. No key or token.

CDN = "https://cdn.nba.com/static/json"
CDN_HEADERS = {"Referer": "https://www.nba.com/", "Origin": "https://www.nba.com",
               "Accept": "application/json"}


def cdn_json(url, allow_missing=False):
    from curl_cffi import requests as creq
    last = None
    for attempt in range(3):
        try:
            r = creq.get(url, headers=CDN_HEADERS, impersonate="chrome", timeout=60)
            if r.status_code in (403, 404) and allow_missing:
                return None
            if r.status_code != 200:
                raise RuntimeError("HTTP %d for %s" % (r.status_code, url))
            time.sleep(0.3)
            return r.json()
        except Exception as e:
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("cdn.nba.com failed: %s" % last)


def final_games(season):
    """[(game_id, date ET, kind)] of the season's final regular-season and playoff games."""
    doc = cdn_json(CDN + "/staticData/scheduleLeagueV2.json")
    ls = doc["leagueSchedule"]
    if ls.get("seasonYear") != season:
        return []
    out = []
    for day in ls["gameDates"]:
        for g in day["games"]:
            gid = g["gameId"]
            kind = {"2": "regular", "4": "playoffs"}.get(gid[2:3])
            if kind and g.get("gameStatus") == 3:
                out.append((gid, (g.get("gameDateEst") or "")[:10], kind))
    return out


def _clock_secs(clock):
    m = re.match(r"PT(\d+)M([\d.]+)S", clock or "")
    return int(m.group(1)) * 60 + float(m.group(2)) if m else 0.0


def game_from_nbacom(gid, day, kind):
    """Same tally as games_from_ramiro, from NBA.com's play-by-play. None if unavailable."""
    doc = cdn_json(CDN + "/liveData/playbyplay/playbyplay_%s.json" % gid, allow_missing=True)
    acts = ((doc or {}).get("game") or {}).get("actions")
    if not acts:
        return None, {}
    acts = sorted(acts, key=lambda a: a.get("orderNumber") or a["actionNumber"])
    names = {}
    box = cdn_json(CDN + "/liveData/boxscore/boxscore_%s.json" % gid, allow_missing=True)
    for side in ("homeTeam", "awayTeam"):
        for p in (((box or {}).get("game") or {}).get(side) or {}).get("players") or []:
            nm = ("%s %s" % (p.get("firstName") or "", p.get("familyName") or "")).strip()
            names[str(p["personId"])] = nm or p.get("name") or ""
    missed_at = {(a.get("period"), a.get("clock")) for a in acts
                 if a.get("actionType") in ("2pt", "3pt") and a.get("shotResult") == "Missed"}
    t = Tally()
    for a in acts:
        at = a.get("actionType")
        per = int(a.get("period") or 0)
        left = _clock_secs(a.get("clock"))
        margin = abs(int(a.get("scoreHome") or 0) - int(a.get("scoreAway") or 0))
        gt = is_garbage(per, left, margin)
        pid = str(a.get("personId") or "") if a.get("personId") else None
        if at in ("2pt", "3pt"):
            three = at == "3pt"
            t.add(pid, "fga", gt)
            if three:
                t.add(pid, "fg3a", gt)
            if a.get("shotResult") == "Made":
                t.add(pid, "fgm", gt)
                t.add(pid, "pts", gt, 3 if three else 2)
                if three:
                    t.add(pid, "fg3m", gt)
                if a.get("assistPersonId"):
                    t.add(str(a["assistPersonId"]), "ast", gt)
        elif at == "freethrow":
            t.touch(pid)
            if a.get("shotResult") == "Made":
                t.add(pid, "pts", gt)
        elif at == "rebound":
            t.add(pid, "reb", gt)
        elif at == "turnover":
            t.add(pid, "tov", gt)
        elif at == "steal":
            t.add(pid, "stl", gt)
        elif at == "block" and (a.get("period"), a.get("clock")) in missed_at:
            t.add(pid, "blk", gt)
    return {"d": day, "t": kind, "s": "n", "p": t.p}, names


# ---------------------------------------------------------------- merge

def load_games(season):
    path = os.path.join(GAMES_DIR, "%s.json" % season)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        return doc.get("games", {}), doc.get("names", {})
    except (OSError, ValueError):
        return {}, {}


def save_games(season, games, names):
    os.makedirs(GAMES_DIR, exist_ok=True)
    path = os.path.join(GAMES_DIR, "%s.json" % season)
    doc = {"_about": "Per-game garbage-time tally of %s, written by update_data.py. "
                     "p: player id -> [official %s, garbage (same order)]. s: r = Ramiro "
                     "Bentes' play-by-play, n = NBA.com play-by-play (until his file has the "
                     "game)." % (season, ", ".join(STATS)),
           "stats": STATS, "games": games, "names": names}
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    os.replace(path + ".tmp", path)


def season_totals(games):
    """{pid: {'gp': n, stat: [official, real, garbage]}}"""
    tot = {}
    for g in games.values():
        for pid, row in g["p"].items():
            t = tot.setdefault(pid, {"gp": 0, "row": [0] * 20})
            t["gp"] += 1
            for i in range(20):
                t["row"][i] += row[i]
    out = {}
    for pid, t in tot.items():
        o = {"gp": t["gp"]}
        for s in STATS:
            off, gar = t["row"][IDX[s]], t["row"][10 + IDX[s]]
            o[s] = [off, off - gar, gar]
        out[pid] = o
    return out


REGULAR_SEASON_GAMES = 1230  # 30 teams x 82 / 2


def merge_into_web(web, season, totals, names, newest, games_of_season):
    if season not in web["seasons"]:
        web["seasons"].append(season)
    by_id = {p["id"]: p for p in web["players"]}
    for p in web["players"]:          # a player dropped from the season loses it
        p["seasons"].pop(season, None)
    for pid, o in totals.items():
        p = by_id.get(pid)
        if p is None:
            nm = names.get(pid, "")
            p = {"id": pid, "name": nm, "slug": slugify(nm), "seasons": {}, "career": {}}
            web["players"].append(p)
            by_id[pid] = p
        p["seasons"][season] = o
    for p in web["players"]:
        car = {"gp": sum(s["gp"] for s in p["seasons"].values())}
        for st in STATS:
            car[st] = [sum(s[st][i] for s in p["seasons"].values()) for i in range(3)]
        p["career"] = car
        # newest season first, as the file always had it
        p["seasons"] = dict(sorted(p["seasons"].items(), reverse=True))
    if newest:
        web["updated"] = newest
    # Leaderboard minimum while the regular season is in progress: 30 games scaled
    # by the share of its 1,230 games played, rounded up (about 8 in early
    # December). Gone once the regular season is complete: every board then uses 30.
    reg = sum(1 for g in games_of_season.values() if g.get("t") == "regular")
    if reg < REGULAR_SEASON_GAMES:
        web["min_games"] = {season: max(1, min(30, -(-30 * reg // REGULAR_SEASON_GAMES)))}
    else:
        web.pop("min_games", None)


def main():
    today = dt.datetime.now(dt.timezone.utc).date()
    season = os.environ.get("GT_SEASON") or season_of(today)
    end_year = int(season[:4]) + 1

    with open(DATA_PATH, encoding="utf-8") as f:
        web = json.load(f)
    frozen = {s: json.dumps({p["id"]: p["seasons"].get(s) for p in web["players"]}, sort_keys=True)
              for s in web["seasons"] if s != season}

    games, names = load_games(season)
    before = len(games)

    # 1) Ramiro's files: his version replaces any stored game (ours from NBA.com included).
    ram = {}
    for part in ("regular", "playoffs"):
        g, n = games_from_ramiro(download_ramiro(part, end_year), part)
        ram.update(g)
        for k, v in n.items():
            names.setdefault(k, v)
    games.update(ram)
    print("Ramiro: %d games of %s" % (len(ram), season))

    # 2) NBA.com: final games his files don't have yet. A failed fetch stops the
    # run with an error (red X in Actions) instead of quietly publishing nothing
    # new; the workflow's next slot retries. Games of the current ET day are left
    # for tomorrow's run, so the site never shows a half-played day.
    finals = final_games(season)  # raises if cdn.nba.com is down
    today_et = dt.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    finals = [(gid, d, k) for gid, d, k in finals if d and d < today_et]
    # (early in a season his file may not exist yet and NBA.com carries it alone;
    # 100+ finals without it means the download is broken, not late)
    if not ram and sum(1 for _, _, k in finals if k == "regular") >= 100:
        sys.exit("refusing to write: Ramiro's %s regular-season file is missing, but NBA.com "
                 "has %d final games" % (season, len(finals)))
    missing = [(gid, d, k) for gid, d, k in finals if gid not in ram]
    added = 0
    failed = []
    for gid, d, k in missing:
        if gid in games and games[gid].get("s") == "n":
            continue  # already read from NBA.com on an earlier run
        try:
            g, n = game_from_nbacom(gid, d, k)
        except Exception as e:
            print("  %s: NBA.com failed (%s)" % (gid, e))
            failed.append(gid)
            continue
        if g:
            games[gid] = g
            added += 1
            for pid, nm in n.items():
                if nm:
                    names.setdefault(pid, nm)
    print("NBA.com: %d final games not in Ramiro's files, %d read now" % (len(missing), added))
    if failed:
        sys.exit("NBA.com play-by-play failed for %d game(s): %s" % (len(failed), ", ".join(failed)))

    if not games:
        print("No %s games yet; nothing to add." % season)
        return
    if len(games) < before:
        sys.exit("refusing to write: %d games, fewer than the %d stored" % (len(games), before))

    newest = max(g["d"] for g in games.values())
    save_games(season, games, names)
    merge_into_web(web, season, season_totals(games), names, newest, games)

    # guard: no finished season may change
    for s, snap in frozen.items():
        now = json.dumps({p["id"]: p["seasons"].get(s) for p in web["players"]
                          if p["id"] in json.loads(snap)}, sort_keys=True)
        if now != snap:
            sys.exit("refusing to write: season %s changed" % s)

    with open(DATA_PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(web, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(DATA_PATH + ".tmp", DATA_PATH)
    print("%s: %d games (%d from NBA.com), newest %s, %d players"
          % (season, len(games), sum(1 for g in games.values() if g["s"] == "n"), newest,
             sum(1 for p in web["players"] if season in p["seasons"])))


if __name__ == "__main__":
    main()
