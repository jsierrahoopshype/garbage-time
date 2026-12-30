#!/usr/bin/env python3
"""Pre-render static, indexable HTML for the HoopsMatic NBA garbage-time site.
Usage:  python3 build_pages.py
"""

import bisect
import hashlib
import html
import json
import os
import random
import re
import unicodedata
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(HERE, "data", "garbage_time_for_web.json")

BASE_URL = "https://jsierrahoopshype.github.io/garbage-time"
# Public host the pages are served from; used for canonical, og:url, sitemap and robots.
CANONICAL_BASE = "https://hoopsmatic.com/garbage-time"

MIN_GAMES = 30
TOP_N = 100
HUB_TOP_N = 25

# Garbage-% green→red gradient (#1, #5). Normalised by GARBAGE_PCT_MAX (value
# that reaches full red), then bent by gamma < 1 so the common 5-40% range
# spreads across green→orange. Shared verbatim with index.html.
GARBAGE_PCT_MAX = 75.0
GARBAGE_PCT_GAMMA = 0.65

FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700'
    '&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">'
)

GARBAGE_STATS = [
    ("pts", "PTS", "Points", "points"),
    ("reb", "REB", "Rebounds", "rebounds"),
    ("ast", "AST", "Assists", "assists"),
    ("stl", "STL", "Steals", "steals"),
    ("blk", "BLK", "Blocks", "blocks"),
]
STAT_LABEL = {s: lab for s, lab, _n, _f in GARBAGE_STATS}
STAT_NAME = {s: name for s, _l, name, _f in GARBAGE_STATS}
STAT_FULL = {s: full for s, _l, _n, full in GARBAGE_STATS}


def slugify(name):
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


ALLSTAR_NAMES = [
    "Stephen Curry", "James Harden", "Russell Westbrook", "Chris Paul", "Damian Lillard",
    "Klay Thompson", "DeMar DeRozan", "Kyrie Irving", "John Wall", "Isaiah Thomas",
    "Bradley Beal", "Victor Oladipo", "Kemba Walker", "Devin Booker", "Donovan Mitchell",
    "Luka Dončić", "Trae Young", "Shai Gilgeous-Alexander", "Jaylen Brown", "Zach LaVine",
    "Ja Morant", "Jalen Brunson", "Tyrese Maxey", "Tyrese Haliburton", "Anthony Edwards",
    "De'Aaron Fox", "Darius Garland", "Dejounte Murray", "Fred VanVleet", "Cade Cunningham",
    "Tyler Herro", "Goran Dragić", "D'Angelo Russell", "Jarrett Allen", "Mike Conley",
    "LeBron James", "Kevin Durant", "Giannis Antetokounmpo", "Kawhi Leonard", "Anthony Davis",
    "Paul George", "Jimmy Butler", "Draymond Green", "Kristaps Porziņģis", "Gordon Hayward",
    "Paul Millsap", "Kevin Love", "Carmelo Anthony", "Blake Griffin", "DeMarcus Cousins",
    "Karl-Anthony Towns", "Joel Embiid", "Nikola Jokić", "Pascal Siakam", "Bam Adebayo",
    "Jayson Tatum", "Khris Middleton", "Nikola Vučević", "Domantas Sabonis", "Julius Randle",
    "Rudy Gobert", "Brandon Ingram", "Jaren Jackson Jr.", "Zion Williamson", "Paolo Banchero",
    "Lauri Markkanen", "Andrew Wiggins", "Kyle Lowry", "Ben Simmons", "Al Horford",
    "Jrue Holiday", "Evan Mobley", "Alperen Şengün", "Scottie Barnes", "Victor Wembanyama",
]
ALLSTAR_SLUGS = frozenset(slugify(n) for n in ALLSTAR_NAMES)
_NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def is_allstar(slug):
    if slug in ALLSTAR_SLUGS:
        return True
    base, _, suf = slug.rpartition("-")
    return bool(base) and suf in _NAME_SUFFIXES and base in ALLSTAR_SLUGS


SCORING_TITLE = {
    "biggest-droppers": "Biggest Droppers",
    "star-stat-padders": "Stars in Garbage Time",
}
SCORING_BLURB = {
    "biggest-droppers": "Players whose scoring falls the most once garbage time is removed (Δ = real PPG − official PPG).",
    "star-stat-padders": "NBA All-Stars (2017-2025 selections), ranked by garbage-time points.",
}

NAV_BOARDS = ([("garbage-%s" % s, "Garbage %s" % lab) for s, lab, _n, _f in GARBAGE_STATS]
              + [("biggest-droppers", "Biggest Droppers"),
                 ("star-stat-padders", "Stars in Garbage Time")])

COUNT_STATS = [("pts", "PTS"), ("reb", "REB"), ("ast", "AST"), ("stl", "STL"),
               ("blk", "BLK"), ("tov", "TOV"), ("fg3m", "3PM")]

COMBINE_STATS = ("pts", "reb", "ast", "stl", "blk")


SORT_SCRIPT = """<script>
(function () {
  function val(td) {
    var raw = td.getAttribute("data-sort");
    if (raw === null) raw = td.textContent;
    raw = raw.trim();
    var num = raw.replace(/,/g, "").replace(/\\s*pp$/, "").replace(/[%+]/g, "").trim();
    if (num !== "" && /^[-+]?[0-9]*\\.?[0-9]+$/.test(num)) return { n: parseFloat(num), s: null };
    return { n: null, s: raw.toLowerCase() };
  }
  Array.prototype.forEach.call(document.querySelectorAll("table.lb.sortable"), function (table) {
    var head = table.tHead && table.tHead.rows[0];
    if (!head) return;
    Array.prototype.forEach.call(head.cells, function (th, idx) {
      if (th.classList.contains("rank")) return;
      th.classList.add("sortable-th");
      th.addEventListener("click", function () {
        var cur = th.classList.contains("sort-desc") ? "desc"
                : th.classList.contains("sort-asc") ? "asc" : null;
        var dir = cur === "desc" ? "asc"
                : cur === "asc" ? "desc"
                : th.classList.contains("left") ? "asc" : "desc";
        Array.prototype.forEach.call(head.cells, function (h) {
          h.classList.remove("sort-asc", "sort-desc");
        });
        th.classList.add(dir === "asc" ? "sort-asc" : "sort-desc");
        var body = table.tBodies[0];
        var rows = Array.prototype.slice.call(body.rows).filter(function (r) {
          return !r.querySelector("td.empty");
        });
        rows.sort(function (a, b) {
          var x = val(a.cells[idx]), y = val(b.cells[idx]), c;
          if (x.n !== null && y.n !== null) c = x.n - y.n;
          else c = (x.s || "").localeCompare(y.s || "");
          return dir === "asc" ? c : -c;
        });
        rows.forEach(function (r) { body.appendChild(r); });
        var rk = 1;
        rows.forEach(function (r) {
          var c = r.querySelector("td.rank");
          if (c) c.textContent = rk++;
        });
      });
    });
  });
})();
</script>"""


def esc(s):
    return html.escape(str(s), quote=True)


# Headshots: nba-headshots' face-fill portraits (the one HoopsMatic headshot look:
# the face fills the circle). A player with no face-fill file shows no picture (never initials).
FACE_BASE = "https://jsierrahoopshype.github.io/nba-headshots/players/headshots/"
FACE_HASHES_URL = ("https://raw.githubusercontent.com/jsierrahoopshype/nba-headshots/main/"
                   "players/headshots/face-fill/.hashes.json")
FACE_STEMS_PATH = os.path.join(HERE, "data", "face_fill_stems.txt")
# On an image load error the whole circle goes (never initials).
FACE_ONERROR = "this.parentNode.remove()"


def load_face_stems():
    """id -> face-fill stem. Refreshes data/face_fill_stems.txt from nba-headshots
    when it can be reached; otherwise builds from the committed copy."""
    stems = None
    try:
        from urllib.request import urlopen
        with urlopen(FACE_HASHES_URL, timeout=30) as r:
            stems = sorted(json.load(r)["files"])
        with open(FACE_STEMS_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(stems) + "\n")
    except Exception:
        with open(FACE_STEMS_PATH, encoding="utf-8") as f:
            stems = [l.strip() for l in f if l.strip()]
    return {s.split("-", 1)[0]: s for s in stems if s.split("-", 1)[0].isdigit()}


FACE_STEM = {}


def face(player, cls="hs", alt="", big=False):
    """Round headshot, or nothing at all when there is no face-fill file."""
    stem = FACE_STEM.get(str(player["id"]))
    if not stem:
        return ""
    src = "%sface-fill%s/%s.webp" % (FACE_BASE, "-320" if big else "", stem)
    return ('<span class="%s"><img src="%s" alt="%s" loading="lazy" '
            'decoding="async" onerror="%s"></span>' % (cls, src, esc(alt), FACE_ONERROR))


# og:image of a player page: his NBA.com 260x190 headshot. NBA.com answers an
# id it has no photo of with a grey silhouette (HTTP 200, byte for byte its
# file for id 0 at that size): that counts as no photo, and the page shares
# the section card instead (never the silhouette). The build compares each
# headshot's SHA-256 with id 0's, fetched from cdn.nba.com itself (hoopsmatic.com's
# /img/nba-cdn/ puts automated clients through a bot check), and keeps the
# answers in data/nba_photos.json for a build that can't reach cdn.nba.com.
NBA_HEADSHOT = "https://cdn.nba.com/headshots/nba/latest/260x190/%s.png"
# The 260x190 silhouette's SHA-256 (4,937 bytes, November 2026): only a stand-in
# for when id 0 can't be fetched.
NBA_SILHOUETTE_SHA256 = "b3ebe78bfd1cecb8880e51e6a48c9093c5cfb7065f981826d12fb4c01a1b0965"
NBA_PHOTOS_PATH = os.path.join(HERE, "data", "nba_photos.json")
NBA_PHOTO = {}


def _nba_png(pid):
    from urllib.request import Request, urlopen
    with urlopen(Request(NBA_HEADSHOT % pid, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
        return r.read()


def load_nba_photos(ids):
    """id -> 1 (a real NBA.com photo) or 0 (the silhouette, or none there). An id
    that can't be checked keeps its answer in data/nba_photos.json (1 if new)."""
    from concurrent.futures import ThreadPoolExecutor
    from urllib.error import HTTPError
    try:
        with open(NBA_PHOTOS_PATH, encoding="utf-8") as f:
            known = json.load(f).get("photo", {})
    except (OSError, ValueError):
        known = {}
    try:
        silhouette = hashlib.sha256(_nba_png(0)).hexdigest()
    except Exception:
        silhouette = NBA_SILHOUETTE_SHA256

    def check(pid):
        try:
            return pid, int(hashlib.sha256(_nba_png(pid)).hexdigest() != silhouette)
        except HTTPError as e:
            return pid, 0 if e.code == 404 else known.get(pid, 1)
        except Exception:
            return pid, known.get(pid, 1)

    with ThreadPoolExecutor(max_workers=16) as ex:
        photos = dict(ex.map(check, sorted(set(ids), key=int)))
    with open(NBA_PHOTOS_PATH, "w", encoding="utf-8") as f:
        json.dump({"_about": "1 if NBA.com has a real 260x190 photo of the id, 0 if it "
                             "sends its silhouette (the id 0 file) or nothing. Written by "
                             "build_pages.py; the og:image of a player page.",
                   "photo": photos}, f, indent=0, sort_keys=True)
        f.write("\n")
    return photos


def headshot(pid):
    """og:image only (read by social sites, not loaded by visitors' browsers):
    his NBA.com headshot, or None (the section card) when NBA.com has no photo."""
    return NBA_HEADSHOT % pid if NBA_PHOTO.get(str(pid), 1) else None


def bucket(o, key, b):
    if key == "efg":
        return (o["fgm"][b] + 0.5 * o["fg3m"][b]) / o["fga"][b] if o["fga"][b] else 0.0
    if key == "fgpct":
        return o["fgm"][b] / o["fga"][b] if o["fga"][b] else 0.0
    v = o.get(key)
    return v[b] if isinstance(v, list) else 0


def pg(total, gp):
    return total / gp if gp else 0.0


def fmt_total(total):
    return "{:,}".format(int(round(total)))


def fmt_pct(v):
    return "%.2f%%" % (v * 100)


def signed(n, digits=1):
    return ("%+." + str(digits) + "f") % n


def delta_cls(n):
    if n < -1e-9:
        return "neg"
    if n > 1e-9:
        return "pos"
    return "flat"


def garbage_pct_color(pct):
    """Green (low) → red (high). Mirror of garbagePctColor() in index.html;
    the + 0.5 floor matches JS Math.round so both emit identical hues."""
    t = pct / GARBAGE_PCT_MAX
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    t = t ** GARBAGE_PCT_GAMMA
    hue = int(120 * (1 - t) + 0.5)
    return "hsl(%d, 85%%, 80%%)" % hue


# ---------------------------------------------------------------- teams + prose
# Team per player per season (data/player_teams.json, written by update_teams.py
# from the play-by-play lineups). Names are the franchise names of 2016-17 on;
# none was renamed or moved since, so every season shows the name it played
# under. Each name links to that team's HoopsMatic lineups page for the season.
TEAMS_PATH = os.path.join(HERE, "data", "player_teams.json")
TEAMS = {
    "ATL": ("Atlanta Hawks", "hawks"), "BOS": ("Boston Celtics", "celtics"),
    "BKN": ("Brooklyn Nets", "nets"), "CHA": ("Charlotte Hornets", "hornets"),
    "CHI": ("Chicago Bulls", "bulls"), "CLE": ("Cleveland Cavaliers", "cavaliers"),
    "DAL": ("Dallas Mavericks", "mavericks"), "DEN": ("Denver Nuggets", "nuggets"),
    "DET": ("Detroit Pistons", "pistons"), "GSW": ("Golden State Warriors", "warriors"),
    "HOU": ("Houston Rockets", "rockets"), "IND": ("Indiana Pacers", "pacers"),
    "LAC": ("LA Clippers", "clippers"), "LAL": ("Los Angeles Lakers", "lakers"),
    "MEM": ("Memphis Grizzlies", "grizzlies"), "MIA": ("Miami Heat", "heat"),
    "MIL": ("Milwaukee Bucks", "bucks"), "MIN": ("Minnesota Timberwolves", "timberwolves"),
    "NOP": ("New Orleans Pelicans", "pelicans"), "NYK": ("New York Knicks", "knicks"),
    "OKC": ("Oklahoma City Thunder", "thunder"), "ORL": ("Orlando Magic", "magic"),
    "PHI": ("Philadelphia 76ers", "76ers"), "PHX": ("Phoenix Suns", "suns"),
    "POR": ("Portland Trail Blazers", "trail-blazers"), "SAC": ("Sacramento Kings", "kings"),
    "SAS": ("San Antonio Spurs", "spurs"), "TOR": ("Toronto Raptors", "raptors"),
    "UTA": ("Utah Jazz", "jazz"), "WAS": ("Washington Wizards", "wizards"),
}
LINEUPS_URL = "https://hoopsmatic.com/lineups/%s/%s/"
TEAMS_OF = {}  # season -> {player id: [abbr, ...]}


def team_link(abbr, season):
    name, slug = TEAMS.get(abbr, (abbr, None))
    if not slug:
        return esc(name)
    return '<a href="%s">%s</a>' % (esc(LINEUPS_URL % (slug, season)), esc(name))


def teams_cell(pid, season):
    teams = TEAMS_OF.get(season, {}).get(str(pid), [])
    return ", ".join(team_link(t, season) for t in teams) or "—"


def career_teams(player):
    """[(abbr, last season with him)] newest stint first, each team once."""
    out = {}
    for s in sorted(player["seasons"]):
        for t in TEAMS_OF.get(s, {}).get(str(player["id"]), []):
            out[t] = s
    return sorted(out.items(), key=lambda kv: kv[1], reverse=True)


NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
             "nine", "ten", "11", "12"]


def n_word(n):
    return NUM_WORDS[n] if 0 <= n < len(NUM_WORDS) else str(n)


def teams_phrase(player):
    ct = career_teams(player)
    if not ct:
        return ""
    if len(ct) == 1:
        return "with the %s" % team_link(*ct[0])
    if len(ct) == 2:
        return "with the %s and the %s" % (team_link(*ct[0]), team_link(*ct[1]))
    return "with %s teams, most recently the %s" % (n_word(len(ct)), team_link(*ct[0]))


def peak_season(player):
    """(season, share %) of his most garbage-heavy season (5+ official points), or None."""
    best = None
    for s, o in player["seasons"].items():
        if o["pts"][0] >= 5 and o["pts"][2] > 0:
            share = o["pts"][2] / o["pts"][0] * 100
            if best is None or share > best[1]:
                best = (s, share)
    return best


# Eight plain phrasings of the same two facts; a page's phrasing is fixed by its
# player id, so it never changes from one build to the next. {T} is the team
# phrase, {PS}/{PT}/{PP} the peak season, its team(s) and its share.
PHRASINGS = [
    "{N} has scored {GAR} of his {OFF} points in garbage time, {SH}% of his total over {G} "
    "games {T}. Strip those out and he averages {REAL} real points per game instead of {OPPG} "
    "official, and {C}% of his combined points, rebounds, assists, steals and blocks came in blowouts.",
    "Garbage time accounts for {SH}% of {NP} scoring: {GAR} of {OFF} points across {S} {T}. "
    "His real average is {REAL} points per game, {AD} below the {OPPG} in the box score, while "
    "the garbage share of his full stat line (points, rebounds, assists, steals, blocks) is {C}%.",
    "Of the {OFF} points {N} has scored in {G} games {T}, {GAR} came after the result was already "
    "settled ({SH}%). His most garbage-heavy season was {PS} with the {PT}, at {PP}% of his points, "
    "and over his career {C}% of his combined box-score production came in garbage time.",
    "Once lopsided fourth quarters are removed, {N} averages {REAL} points per game rather than "
    "{OPPG}. The gap comes from {GAR} garbage-time points over {G} games {T}, and adding rebounds, "
    "assists, steals and blocks puts his garbage share at {C}%.",
    "{NP} box score says {OPPG} points per game; without garbage time it is {REAL}. Across {S} "
    "{T}, {SH}% of his scoring ({GAR} points) came in blowouts, as did {C}% of his points, "
    "rebounds, assists, steals and blocks combined.",
    "In {G} games {T}, {N} has scored {GAR} garbage-time points, or {SH}% of his {OFF} total. "
    "{PS} with the {PT} was his most garbage-heavy season, at {PP}%, and his combined garbage "
    "share across points, rebounds, assists, steals and blocks is {C}%.",
    "{N} gets {SH}% of his points in garbage time, measured over {G} games {T}. His real "
    "average of {REAL} points per game compares with {OPPG} official, and {C}% of his total "
    "points, rebounds, assists, steals and blocks were piled up with the game already decided.",
    "Take away the minutes after games were decided and {N} loses {GAR} of his {OFF} points "
    "({SH}%). That leaves his real scoring at {REAL} per game {T}, against an official {OPPG}, "
    "with {C}% of his combined points, rebounds, assists, steals and blocks in garbage time.",
]
NO_PEAK = {2: 1, 5: 0}  # phrasings that need a peak season -> fallback


def possessive(name):
    """AP style: Jokić's, but Ponds'."""
    return name + ("'" if name.endswith("s") else "'s")


def summary_html(player):
    car = player["career"]
    gp = car["gp"]
    name = esc(player["name"])
    t = teams_phrase(player)
    if not car["pts"][0]:
        other = sum(car[k][0] for k in ("reb", "ast", "stl", "blk"))
        other_gar = sum(car[k][2] for k in ("reb", "ast", "stl", "blk"))
        text = ("%s has played %s game%s %s without scoring a point, so there is no garbage-time "
                "share of his scoring to measure yet. His other production so far adds up to %d "
                "rebounds, %d assists, %d steals and %d blocks, and %d of those %d came in garbage "
                "time, as the season and career tables below show."
                % (name, n_word(gp), "" if gp == 1 else "s", t, car["reb"][0], car["ast"][0],
                   car["stl"][0], car["blk"][0], other_gar, other))
        if not other:
            text = ("%s has played %s game%s %s without scoring a point or recording a rebound, "
                    "assist, steal or block, so there is no garbage-time share to measure yet. "
                    "The season and career tables below fill in with official, real and "
                    "garbage-time numbers as soon as he does."
                    % (name, n_word(gp), "" if gp == 1 else "s", t))
        return " ".join(text.split())
    off_ppg, real_ppg = pg(car["pts"][0], gp), pg(car["pts"][1], gp)
    idx = int(player["id"]) % len(PHRASINGS)
    peak = peak_season(player)
    if not peak:
        idx = NO_PEAK.get(idx, idx)
    vals = {
        "N": name, "G": "{:,}".format(gp), "S": "%s season%s" % (
            n_word(len(player["seasons"])), "" if len(player["seasons"]) == 1 else "s"),
        "T": t, "GAR": fmt_total(car["pts"][2]), "OFF": fmt_total(car["pts"][0]),
        "SH": "%.1f" % (car["pts"][2] / car["pts"][0] * 100),
        "REAL": "%.1f" % real_ppg, "OPPG": "%.1f" % off_ppg,
        "AD": "%.1f" % abs(real_ppg - off_ppg),
        "C": "%.1f" % (sum(car[k][2] for k in COMBINE_STATS) * 100.0
                       / max(1, sum(car[k][0] for k in COMBINE_STATS))),
        "NP": possessive(name),
    }
    if peak:
        ps = peak[0]
        pt = TEAMS_OF.get(ps, {}).get(str(player["id"]), [])
        vals.update(PS=ps, PP="%.1f" % peak[1],
                    PT=" and the ".join(team_link(x, ps) for x in pt) or "league")
    text = PHRASINGS[idx]
    for k, v in vals.items():
        text = text.replace("{%s}" % k, v)
    return " ".join(text.split()).replace(" .", ".").replace(" ,", ",")


# ---------------------------------------------------------------- index keep rule
# A player page stays in Google (no noindex, in the sitemap) if ANY of:
#   visits    1+ visit in the HoopsMatic traffic file (data/keep_visits.json,
#             a snapshot written by keep_visits.py)
#   all-star  an All-Star, i.e. on the section's Stars in Garbage Time board
#   roster    on an NBA roster this season: NBA.com's current player index
#             (data/nba_rosters.json, update_teams.py) or any game this season
# Every other player page gets <meta name="robots" content="noindex, follow">,
# leaves the sitemap and stays live and linked. data/index_keep.json records
# the decision per URL. New players follow the all-star and roster rules.
KEEP_VISITS_PATH = os.path.join(HERE, "data", "keep_visits.json")
ROSTERS_PATH = os.path.join(HERE, "data", "nba_rosters.json")
INDEX_KEEP_PATH = os.path.join(HERE, "data", "index_keep.json")
NOINDEX = "noindex, follow"


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def keep_reasons(player, slug, visited, roster_ids, current_season):
    reasons = []
    if slug in visited:
        reasons.append("visits")
    if is_allstar(player["slug"]):
        reasons.append("all-star")
    if str(player["id"]) in roster_ids or (current_season and current_season in player["seasons"]):
        reasons.append("roster")
    return reasons


def write_index_keep(rows):
    with open(INDEX_KEEP_PATH, "w", encoding="utf-8") as f:
        json.dump({"_about": "Index keep rule per player page (build_pages.py): kept pages "
                             "are in the sitemap; the rest carry noindex, follow. Reasons: "
                             "visits (1+ visit), all-star, roster (NBA roster this season).",
                   "kept": sum(1 for r in rows if r["kept"]),
                   "pruned": sum(1 for r in rows if not r["kept"]),
                   "pages": rows}, f, indent=1)
        f.write("\n")


def season_label(season):
    return "Career" if season == "career" else season


def stat_obj(player, season):
    return player["career"] if season == "career" else player["seasons"].get(season)


def build_slug_map(players, newest=None):
    counts = {}
    for p in players:
        counts[p["slug"]] = counts.get(p["slug"], 0) + 1
    dup = {s for s, n in counts.items() if n > 1}
    # A newcomer (only the newest season) who shares a slug with exactly one
    # established player must not move that player's page: the established one
    # keeps the plain slug, the newcomer gets slug-id (December 2026).
    est = {}
    for p in players:
        if p["slug"] in dup and any(s != newest for s in p["seasons"]):
            est.setdefault(p["slug"], []).append(p["id"])
    slug_of = {}
    for p in players:
        keep = len(est.get(p["slug"], [])) == 1 and est[p["slug"]][0] == p["id"]
        slug_of[p["id"]] = ("%s-%s" % (p["slug"], p["id"])) if p["slug"] in dup and not keep else p["slug"]
    return slug_of


def compute_neighbors(players, k=6):
    def share(p):
        c = p["career"]
        return (c["pts"][2] / c["pts"][0] * 100) if c["pts"][0] else 0.0

    gpct_by_id = {p["id"]: share(p) for p in players}
    pool = sorted((p for p in players if p["career"]["gp"] >= MIN_GAMES),
                  key=lambda p: gpct_by_id[p["id"]])
    vals = [gpct_by_id[p["id"]] for p in pool]
    n = len(pool)

    neighbors_by_id = {}
    for p in players:
        v = gpct_by_id[p["id"]]
        i = bisect.bisect_left(vals, v)
        lo, hi = i - 1, i
        picked = []
        while len(picked) < k and (lo >= 0 or hi < n):
            d_lo = (v - vals[lo]) if lo >= 0 else None
            d_hi = (vals[hi] - v) if hi < n else None
            if d_hi is None or (d_lo is not None and d_lo <= d_hi):
                cand = pool[lo]
                lo -= 1
            else:
                cand = pool[hi]
                hi += 1
            if cand["id"] != p["id"]:
                picked.append(cand)
        picked.sort(key=lambda q: gpct_by_id[q["id"]])
        neighbors_by_id[p["id"]] = picked
    return neighbors_by_id, gpct_by_id


# The share image for a page with no player headshot (the leaderboards, the
# All Players index, and a player NBA.com has no photo of): the Garbage Time section card the hoopsmatic.com Worker
# serves, 1200x630. These pages used to point og:image at the github.io site
# address, a web page, not an image (November 19, 2026).
SECTION_CARD = "https://hoopsmatic.com/og-images/sections/garbage-time.jpg?v=1"


def page_head(title, description, canonical_path, og_image=None, og_type="website", robots=None):
    canonical = CANONICAL_BASE + "/" + canonical_path
    img = og_image or SECTION_CARD
    # The card is 1200x630: its size, a large twitter card and twitter:image.
    # A player page keeps its NBA.com headshot and its "summary" card (one
    # NBA.com has no photo of gets the section card).
    if img == SECTION_CARD:
        card_tags = ['<meta property="og:image:width" content="1200">',
                     '<meta property="og:image:height" content="630">',
                     '<meta name="twitter:card" content="summary_large_image">',
                     '<meta name="twitter:image" content="%s">' % esc(img)]
    else:
        card_tags = ['<meta name="twitter:card" content="summary">']
    tags = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>%s</title>" % esc(title),
    ] + (['<meta name="robots" content="%s">' % esc(robots)] if robots else []) + [
        '<meta name="description" content="%s">' % esc(description),
        '<link rel="canonical" href="%s">' % esc(canonical),
        '<meta property="og:type" content="%s">' % og_type,
        '<meta property="og:site_name" content="HoopsMatic">',
        '<meta property="og:title" content="%s">' % esc(title),
        '<meta property="og:description" content="%s">' % esc(description),
        '<meta property="og:url" content="%s">' % esc(canonical),
        '<meta property="og:image" content="%s">' % esc(img),
    ] + card_tags + [
        FONTS,
        '<link rel="stylesheet" href="../styles.css">',
        "</head>",
        "<body>",
        '<div class="container">',
    ]
    return "\n".join(tags)


def page_foot(updated):
    # Footer line removed (#3); just closes the structural wrappers.
    return "</div>\n</body>\n</html>\n"


def nav_tabs(active):
    items = [("Search & Drilldown", "../index.html", "home"),
             ("Leaderboards", "../leaderboards/index.html", "lb"),
             ("All Players", "../p/index.html", "players")]
    out = ['<div class="tabs">']
    for label, href, key in items:
        cls = ' class="active"' if key == active else ""
        out.append('<a href="%s"%s>%s</a>' % (href, cls, esc(label)))
    out.append("</div>")
    return "".join(out)


def board_tabs(active_stem, season):
    out = ['<div class="chips">']
    for stem, label in NAV_BOARDS:
        cls = "chip active" if stem == active_stem else "chip"
        out.append('<a class="%s" href="%s-%s.html">%s</a>' % (cls, stem, season, esc(label)))
    out.append("</div>")
    return "".join(out)


def season_tabs(stem, seasons, active_season):
    chips = ['<a class="chip%s" href="%s-career.html">Career</a>'
             % (" active" if active_season == "career" else "", stem)]
    for s in seasons:
        cls = " active" if s == active_season else ""
        chips.append('<a class="chip%s" href="%s-%s.html">%s</a>' % (cls, stem, s, esc(s)))
    return '<div class="chips" style="margin:.6rem 0 1rem">' + "".join(chips) + "</div>"


# Markers around a player page's "Similar garbage-time profiles" and "Suggested
# NBA stars" blocks (other players' numbers, which change whenever those players
# play). page_hash skips what is between them (December 2026).
OTHERS_START = "<!--others-->"
OTHERS_END = "<!--/others-->"
OTHERS_BLOCK = re.compile(rb"<!--others-->.*?<!--/others-->\n?", re.S)
OTHERS_MARKERS = re.compile(rb"<!--/?others-->\n")


def render_player(player, slug, slug_of, neighbors, gpct_of, allstar_pool, updated, robots=None):
    name = player["name"]
    car = player["career"]
    gp = car["gp"]
    off_ppg = pg(car["pts"][0], gp)
    real_ppg = pg(car["pts"][1], gp)
    gar_pts = car["pts"][2]
    d_ppg = real_ppg - off_ppg
    car_share = (car["pts"][2] / car["pts"][0] * 100) if car["pts"][0] else 0.0
    comb_off = sum(car[k][0] for k in COMBINE_STATS)
    comb_real = sum(car[k][1] for k in COMBINE_STATS)
    comb_gar = sum(car[k][2] for k in COMBINE_STATS)
    comb_off_pg = pg(comb_off, gp)
    comb_real_pg = pg(comb_real, gp)
    comb_share = (comb_gar / comb_off * 100) if comb_off else 0.0
    seasons = sorted(player["seasons"].keys(), reverse=True)

    title = "%s Garbage-Time Stats | HoopsMatic" % name
    desc = ("%s's real vs official production once garbage time is stripped out: "
            "career %.2f%% of points come in garbage time (%.1f real PPG vs %.1f official, %s) "
            "over %d games." % (name, car_share, real_ppg, off_ppg, signed(d_ppg), gp))

    head = page_head(title, desc, "p/%s.html" % slug, og_image=headshot(player["id"]),
                     og_type="profile", robots=robots)

    parts = [head]
    parts.append(nav_tabs(None))

    parts.append('<div class="ehead">')
    parts.append(face(player, "hs eimg", alt=name, big=True))
    teams_line = ", ".join(team_link(t, ls) for t, ls in career_teams(player))
    parts.append('<div><h1>%s</h1><div class="esub">Garbage-time splits · '
                 '%d season%s · %d career GP%s</div></div>'
                 % (esc(name), len(seasons), "" if len(seasons) == 1 else "s", gp,
                    (" · " + teams_line) if teams_line else ""))
    parts.append("</div>")
    parts.append('<p class="gt-summary">%s</p>' % summary_html(player))

    parts.append('<div class="stat-cards compact">')
    parts.append('<div class="stat-card"><div class="lbl">Official PPG</div>'
                 '<div class="num flat">%.1f</div><div class="sub">as in the box score</div></div>' % off_ppg)
    parts.append('<div class="stat-card"><div class="lbl">Real PPG</div>'
                 '<div class="num flat">%.1f</div><div class="sub">garbage time removed</div></div>' % real_ppg)
    parts.append('<div class="stat-card gpct-card" style="background:%s">'
                 '<div class="lbl">Garbage %% of points</div>'
                 '<div class="num">%.2f%%</div>'
                 '<div class="sub">%s garbage pts · Δ %s PPG</div></div>'
                 % (garbage_pct_color(car_share), car_share, fmt_total(gar_pts), signed(d_ppg)))
    parts.append("</div>")

    parts.append('<div class="stat-cards compact">')
    parts.append('<div class="stat-card"><div class="lbl">Combined official /g</div>'
                 '<div class="num flat">%.1f</div>'
                 '<div class="sub">PTS+REB+AST+STL+BLK · box-score sum</div></div>' % comb_off_pg)
    parts.append('<div class="stat-card"><div class="lbl">Combined real /g</div>'
                 '<div class="num flat">%.1f</div>'
                 '<div class="sub">garbage time removed</div></div>' % comb_real_pg)
    parts.append('<div class="stat-card gpct-card" style="background:%s">'
                 '<div class="lbl">Combined garbage %%</div>'
                 '<div class="num">%.2f%%</div>'
                 '<div class="sub">garbage sum ÷ official sum</div></div>'
                 % (garbage_pct_color(comb_share), comb_share))
    parts.append("</div>")

    parts.append('<div class="section">')
    parts.append('<div class="section-head"><h2>%s scoring by season — per game</h2></div>' % esc(name))
    parts.append('<div class="table-wrap"><table class="lb"><thead><tr>'
                 '<th class="left">Season</th><th class="left">Team</th><th>GP</th><th>Official PPG</th>'
                 '<th>Real PPG</th><th>Garbage PPG</th><th class="dcol">Garbage %</th>'
                 '<th>Δ PPG</th></tr></thead><tbody>')

    def scoring_row(label, o, career=False):
        o_off = pg(o["pts"][0], o["gp"])
        o_real = pg(o["pts"][1], o["gp"])
        o_gar = pg(o["pts"][2], o["gp"])
        d = o_real - o_off
        share = (o["pts"][2] / o["pts"][0] * 100) if o["pts"][0] else 0.0
        cls = " career-row" if career else ""
        team = "" if career else teams_cell(player["id"], label)
        return ('<tr class="%s"><td class="left">%s</td><td class="left team">%s</td><td>%d</td><td>%.1f</td>'
                '<td>%.1f</td><td>%.1f</td>'
                '<td class="gpct" style="background:%s">%.2f%%</td>'
                '<td class="delta deemph %s">%s</td></tr>'
                % (cls.strip(), esc(label), team, o["gp"], o_off, o_real, o_gar,
                   garbage_pct_color(share), share, delta_cls(d), signed(d)))

    for s in seasons:
        parts.append(scoring_row(s, player["seasons"][s]))
    parts.append(scoring_row("Career", car, career=True))
    parts.append("</tbody></table></div></div>")

    parts.append('<div class="section">')
    parts.append('<div class="section-head"><h2>%s career splits — per game</h2></div>' % esc(name))
    parts.append('<div class="hint">Official = real + garbage. Garbage % is garbage as a share '
                 'of the official total; Δ is real minus official.</div>')
    parts.append('<div class="table-wrap"><table class="lb"><thead><tr>'
                 '<th class="left">Stat</th><th>Official</th><th>Real</th>'
                 '<th>Garbage</th><th class="dcol">Garbage %</th><th>Δ</th>'
                 '</tr></thead><tbody>')
    for key, label in COUNT_STATS:
        o_off = pg(car[key][0], gp)
        o_real = pg(car[key][1], gp)
        o_gar = pg(car[key][2], gp)
        d = o_real - o_off
        share = (car[key][2] / car[key][0] * 100) if car[key][0] else 0.0
        parts.append('<tr><td class="left">%s</td><td>%.1f</td><td>%.1f</td><td>%.1f</td>'
                     '<td class="gpct" style="background:%s">%.2f%%</td>'
                     '<td class="delta deemph %s">%s</td></tr>'
                     % (label, o_off, o_real, o_gar, garbage_pct_color(share), share,
                        delta_cls(d), signed(d)))
    for rkey, rlabel in (("efg", "eFG%"), ("fgpct", "FG%")):
        r_off = bucket(car, rkey, 0)
        r_real = bucket(car, rkey, 1)
        r_gar = bucket(car, rkey, 2)
        parts.append('<tr><td class="left">%s</td><td>%s</td><td>%s</td><td>%s</td>'
                     '<td class="muted">—</td><td class="muted">—</td></tr>'
                     % (rlabel, fmt_pct(r_off), fmt_pct(r_real), fmt_pct(r_gar)))
    parts.append("</tbody></table></div></div>")

    # The two blocks below show other players' numbers only: OTHERS_START/END
    # leave them out of the page's sitemap hash (page_hash).
    parts.append(OTHERS_START)
    if neighbors:
        parts.append('<div class="section">')
        parts.append('<div class="section-head"><h2>Similar garbage-time profiles</h2></div>')
        closest = min(neighbors, key=lambda q: abs(gpct_of[q["id"]] - gpct_of[player["id"]]))
        parts.append('<div class="hint">Players with a comparable career garbage %% of points. '
                     'The closest match to %s is <a href="%s.html">%s</a>, at %.1f%%.</div>'
                     % (esc(name), slug_of[closest["id"]], esc(closest["name"]),
                        gpct_of[closest["id"]]))
        parts.append('<div class="egrid">')
        for nb in neighbors:
            share = gpct_of[nb["id"]]
            parts.append('<a class="ecard" href="%s.html">%s'
                         '<span class="en">%s</span>'
                         '<span class="ec gpct" style="background:%s">%.2f%%</span></a>'
                         % (slug_of[nb["id"]], face(nb), esc(nb["name"]),
                            garbage_pct_color(share), share))
        parts.append("</div></div>")

    # suggested NBA stars — a per-player random sample of All-Stars, seeded by
    # the player's id so it's stable across rebuilds but differs per page (#1).
    cand = [a for a in allstar_pool if a["id"] != player["id"]]
    sugg = random.Random(player["id"]).sample(cand, min(6, len(cand)))
    sugg.sort(key=lambda a: gpct_of[a["id"]], reverse=True)
    if sugg:
        parts.append('<div class="section">')
        parts.append('<div class="section-head"><h2>Suggested NBA stars</h2>'
                     '<a class="more" href="../leaderboards/star-stat-padders-career.html">'
                     'Stars in Garbage Time →</a></div>')
        parts.append('<div class="hint">All-Stars with the most career garbage-time points.</div>')
        parts.append('<div class="egrid">')
        for a in sugg:
            share = gpct_of[a["id"]]
            parts.append('<a class="ecard" href="%s.html">%s'
                         '<span class="en">%s</span>'
                         '<span class="ec gpct" style="background:%s">%.2f%%</span></a>'
                         % (slug_of[a["id"]], face(a), esc(a["name"]),
                            garbage_pct_color(share), share))
        parts.append("</div></div>")
    parts.append(OTHERS_END)

    parts.append('<p style="margin:.2rem 0 1rem"><a class="chip" href="../index.html">'
                 '← Search other players</a></p>')

    parts.append(page_foot(updated))
    return "\n".join(parts)


# Minimum games per board. Career and finished seasons: MIN_GAMES (30). The season
# in progress uses the prorated minimum update_data.py writes to the JSON
# ("min_games": 30 scaled by the share of the regular season played), and its
# boards say so in plain words (December 2026).
SEASON_MIN = {}


def min_games(season):
    return SEASON_MIN.get(season, MIN_GAMES)


def so_far(season):
    return " so far this season" if season in SEASON_MIN else ""


def leaderboard_rows(players, season):
    rows = []
    for p in players:
        o = stat_obj(p, season)
        if not o or o["gp"] < min_games(season):
            continue
        gp = o["gp"]
        rows.append({
            "p": p, "gp": gp,
            "off_ppg": pg(o["pts"][0], gp),
            "real_ppg": pg(o["pts"][1], gp),
            "gar_pts": o["pts"][2],
            "off_pts": o["pts"][0],
        })
    for r in rows:
        r["d_ppg"] = r["real_ppg"] - r["off_ppg"]
        r["gar_share"] = (r["gar_pts"] / r["off_pts"] * 100) if r["off_pts"] else 0.0
    return rows


def garbage_stat_rows(players, season, stat):
    rows = []
    for p in players:
        o = stat_obj(p, season)
        if not o or o["gp"] < min_games(season):
            continue
        gp = o["gp"]
        off = bucket(o, stat, 0)
        gar = bucket(o, stat, 2)
        rows.append({
            "p": p, "gp": gp,
            "off_pg": pg(off, gp),
            "gar_pg": pg(gar, gp),
            "gar_tot": gar,
            "off_tot": off,
            "gar_pct": (gar / off * 100) if off else 0.0,
        })
    rows.sort(key=lambda r: r["gar_pg"], reverse=True)
    return rows[:TOP_N]


def _garbage_cols(label):
    return [
        ("GP", False, lambda r: "%d" % r["gp"], None, None),
        ("Official %s /g" % label, False, lambda r: "%.1f" % r["off_pg"], None, None),
        ("Garbage %s /g" % label, True, lambda r: "%.2f" % r["gar_pg"], "desc", None),
        ("Garbage %s" % label, False, lambda r: fmt_total(r["gar_tot"]), None, None),
        ("Garbage %% of %s" % label, False, lambda r: "%.2f%%" % r["gar_pct"], None,
         lambda r: garbage_pct_color(r["gar_pct"])),
    ]


def _droppers_cols():
    return [
        ("GP", False, lambda r: "%d" % r["gp"], None, None),
        ("Official PPG", False, lambda r: "%.1f" % r["off_ppg"], None, None),
        ("Real PPG", False, lambda r: "%.1f" % r["real_ppg"], None, None),
        ("Δ PPG", True, lambda r: ('<span class="delta %s">%s</span>'
                                   % (delta_cls(r["d_ppg"]), signed(r["d_ppg"]))), "asc", None),
        ("Garbage % of pts", False, lambda r: "%.2f%%" % r["gar_share"], None,
         lambda r: garbage_pct_color(r["gar_share"])),
    ]


def _stars_cols():
    return [
        ("GP", False, lambda r: "%d" % r["gp"], None, None),
        ("Official PPG", False, lambda r: "%.1f" % r["off_ppg"], None, None),
        ("Garbage PTS", True, lambda r: fmt_total(r["gar_pts"]), "desc", None),
        ("Garbage % of pts", False, lambda r: "%.2f%%" % r["gar_share"], None,
         lambda r: garbage_pct_color(r["gar_share"])),
    ]


def board_data(board_key, season, players):
    slabel = season_label(season)
    MIN_GAMES = min_games(season)  # noqa: N806 (this board's minimum)
    sofar = so_far(season)
    if board_key.startswith("garbage-"):
        stat = board_key.split("-", 1)[1]
        label, name, full = STAT_LABEL[stat], STAT_NAME[stat], STAT_FULL[stat]
        rows = garbage_stat_rows(players, season, stat)
        disp = "Garbage-Time %s" % name
        if rows:
            desc = ("NBA players ranked by garbage-time %s per game, %s. %s leads at %.2f garbage "
                    "%s per game (%s total). Min %d games%s."
                    % (full, slabel, rows[0]["p"]["name"], rows[0]["gar_pg"], full,
                       fmt_total(rows[0]["gar_tot"]), MIN_GAMES, sofar))
        else:
            desc = "NBA garbage-time %s leaderboard, %s. Min %d games%s." % (full, slabel, MIN_GAMES, sofar)
        blurb = ("Players ranked by their garbage-time %s — production accrued once the game "
                 "was already decided." % full)
        subtitle = "%s %s" % (esc(blurb), esc("Minimum %d games%s." % (MIN_GAMES, sofar)))
        title = "NBA %s — %s | HoopsMatic" % (disp, slabel)
        cols = _garbage_cols(label)
    else:
        rows = leaderboard_rows(players, season)
        if board_key == "biggest-droppers":
            rows.sort(key=lambda r: r["d_ppg"])
            rows = rows[:TOP_N]
            cols = _droppers_cols()
            disp = SCORING_TITLE[board_key]
            note = "Minimum %d games%s." % (MIN_GAMES, sofar)
            if rows:
                desc = ("NBA players whose scoring drops most once garbage time is removed, %s. "
                        "%s leads at %s real-minus-official PPG. Min %d games%s."
                        % (slabel, rows[0]["p"]["name"], signed(rows[0]["d_ppg"]), MIN_GAMES, sofar))
            else:
                desc = "NBA garbage-time biggest droppers leaderboard, %s. Min %d games%s." % (slabel, MIN_GAMES, sofar)
        else:
            rows = [r for r in rows if is_allstar(r["p"]["slug"])]
            rows.sort(key=lambda r: r["gar_pts"], reverse=True)
            rows = rows[:TOP_N]
            cols = _stars_cols()
            disp = SCORING_TITLE[board_key]
            note = "Minimum %d games%s · 2017–2025 All-Star selections." % (MIN_GAMES, sofar)
            if rows:
                desc = ("NBA All-Stars (2017–2025 selections) ranked by garbage-time points, %s. "
                        "%s tops it with %s garbage points. Min %d games%s."
                        % (slabel, rows[0]["p"]["name"], fmt_total(rows[0]["gar_pts"]), MIN_GAMES, sofar))
            else:
                desc = "NBA All-Star garbage-time leaderboard, %s. Min %d games%s." % (slabel, MIN_GAMES, sofar)
        subtitle = "%s %s" % (esc(SCORING_BLURB[board_key]), esc(note))
        title = "NBA Garbage-Time %s — %s | HoopsMatic" % (disp, slabel)

    return {
        "stem": board_key, "nav_stem": board_key, "canonical_stem": board_key,
        "disp": disp, "title": title, "heading": "%s · %s" % (disp, slabel),
        "subtitle": subtitle, "desc": desc, "cols": cols, "rows": rows,
    }


def render_lb_table(cols, rows, slug_of, sortable, empty_label):
    table_cls = "lb sortable" if sortable else "lb"
    th = ['<th class="rank">#</th>',
          '<th class="left%s">Player</th>' % (" sortable-th" if sortable else "")]
    for header, is_d, _fn, dflt, _bg in cols:
        cls = ["dcol"] if is_d else []
        if sortable:
            cls.append("sortable-th")
        if dflt == "asc":
            cls.append("sort-asc")
        elif dflt == "desc":
            cls.append("sort-desc")
        th.append('<th class="%s">%s</th>' % (" ".join(cls), esc(header)))
    out = ['<div class="table-wrap"><table class="%s"><thead><tr>%s</tr></thead><tbody>'
           % (table_cls, "".join(th))]
    if not rows:
        out.append('<tr><td colspan="%d" class="empty">No players meet the filters '
                   'for %s.</td></tr>' % (len(cols) + 2, esc(empty_label)))
    else:
        for i, r in enumerate(rows, 1):
            p = r["p"]
            pslug = slug_of[p["id"]]
            namecell = ('<td class="left"><span class="pcell">%s'
                        '<a href="../p/%s.html">%s</a></span></td>'
                        % (face(p), pslug, esc(p["name"])))
            cells = []
            for header, is_d, fn, _d, bg in cols:
                klass = "dcol" if is_d else ""
                style = ""
                if bg:
                    color = bg(r)
                    if color:
                        style = ' style="background:%s"' % color
                        klass = (klass + " gpct").strip()
                # data-label drives the mobile card layout (td::before) (#2)
                cells.append('<td class="%s" data-label="%s"%s>%s</td>'
                             % (klass, esc(header), style, fn(r)))
            out.append('<tr><td class="rank">%d</td>%s%s</tr>' % (i, namecell, "".join(cells)))
    out.append("</tbody></table></div>")
    return "\n".join(out)


def _board_page(data, season, seasons, slug_of, updated):
    nav = data["nav_stem"]
    parts = [page_head(data["title"], data["desc"],
                       "leaderboards/%s-%s.html" % (data["canonical_stem"], season))]
    parts.append(nav_tabs("lb"))
    parts.append('<div class="hdr"><h1>%s</h1><span class="brand">HoopsMatic</span></div>'
                 % esc(data["heading"]))
    parts.append('<div class="subtitle">%s</div>' % data["subtitle"])
    parts.append(board_tabs(nav, season))
    parts.append(season_tabs(nav, seasons, season))
    parts.append(render_lb_table(data["cols"], data["rows"], slug_of, True, season_label(season)))
    parts.append(SORT_SCRIPT)
    parts.append(page_foot(updated))
    return "\n".join(parts)


def render_full_board(board_key, season, players, slug_of, seasons, updated, display=None):
    data = board_data(board_key, season, players)
    if display:
        slabel = season_label(season)
        data["title"] = "NBA %s — %s | HoopsMatic" % (display, slabel)
        data["heading"] = "%s · %s" % (display, slabel)
    return _board_page(data, season, seasons, slug_of, updated)


def render_players_index(players, slug_of, gpct_by_id, updated):
    title = "All NBA Players — Garbage-Time Stats | HoopsMatic"
    desc = ("Browse garbage-time real-vs-official stats for every NBA player, %d in all, "
            "seasons %s through %s." % (len(players), SEASON_SPAN[0], SEASON_SPAN[1]))
    head = page_head(title, desc, "p/index.html")
    parts = [head]
    parts.append(nav_tabs("players"))
    parts.append('<div class="hdr"><h1>All Players</h1><span class="brand">HoopsMatic</span></div>')
    parts.append('<div class="subtitle">%d players · career totals, click any name for the full '
                 'garbage-time splits.</div>' % len(players))

    ordered = sorted(players, key=lambda p: p["name"].lower())
    groups = {}
    for p in ordered:
        letter = p["name"].strip()[:1].upper()
        if not letter.isalpha():
            letter = "#"
        groups.setdefault(letter, []).append(p)

    for letter in sorted(groups.keys()):
        parts.append('<div class="dir-letter">%s</div>' % esc(letter))
        parts.append('<div class="table-wrap"><table class="lb sortable"><thead><tr>'
                     '<th class="left sortable-th">Player</th><th class="sortable-th">GP</th>'
                     '<th class="sortable-th">Official PPG</th>'
                     '<th class="sortable-th">Garbage PPG</th>'
                     '<th class="dcol sortable-th">Garbage %</th>'
                     '</tr></thead><tbody>')
        for p in groups[letter]:
            car = p["career"]
            gpn = car["gp"]
            off = pg(car["pts"][0], gpn)
            gar_pg = pg(car["pts"][2], gpn)
            share = gpct_by_id[p["id"]]
            parts.append('<tr><td class="left"><span class="pcell">%s'
                         '<a href="%s.html">%s</a></span></td>'
                         '<td data-label="GP">%d</td>'
                         '<td data-label="Official PPG">%.1f</td>'
                         '<td data-label="Garbage PPG">%.1f</td>'
                         '<td class="gpct" data-label="Garbage %%" style="background:%s">%.2f%%</td></tr>'
                         % (face(p), slug_of[p["id"]], esc(p["name"]),
                            gpn, off, gar_pg, garbage_pct_color(share), share))
        parts.append("</tbody></table></div>")
    parts.append(SORT_SCRIPT)
    parts.append(ALL_PLAYERS_TAG + page_foot(updated))
    return "\n".join(parts)


def render_leaderboards_index(players, slug_of, seasons, updated):
    title = "NBA Garbage-Time Leaderboards | HoopsMatic"
    desc = ("Garbage-time leaderboards: points, rebounds, assists, steals and blocks leaders, "
            "plus biggest droppers and stars in garbage time — career and every season from "
            "%s to %s." % SEASON_SPAN)
    parts = [page_head(title, desc, "leaderboards/index.html")]
    parts.append(nav_tabs("lb"))
    parts.append('<div class="hdr"><h1>Leaderboards</h1><span class="brand">HoopsMatic</span></div>')
    parts.append('<div class="subtitle">Career top %d on every board — open a board for the full '
                 'top %d and season-by-season tables. Minimum %d games.</div>'
                 % (HUB_TOP_N, TOP_N, MIN_GAMES))

    for board_key, _label in NAV_BOARDS:
        data = board_data(board_key, "career", players)
        parts.append('<div class="section">')
        parts.append('<div class="section-head"><h2>%s</h2>'
                     '<a class="more" href="%s-career.html">View full leaderboard →</a></div>'
                     % (esc(data["disp"]), board_key))
        parts.append('<div class="hint">%s</div>' % data["subtitle"])
        parts.append(render_lb_table(data["cols"], data["rows"][:HUB_TOP_N], slug_of, True, "Career"))
        parts.append("</div>")
    parts.append(SORT_SCRIPT)
    parts.append(page_foot(updated))
    return "\n".join(parts)


# Per-URL <lastmod> (November 19, 2026): each URL's date is the day its page
# last changed, not the data file's date for every URL. data/sitemap-hashes.json
# keeps {url: {"hash": sha256 of the page file, "lastmod": date}}:
#   same hash         keep the stored date
#   changed or new    today's date (UTC), store the new hash
# A URL with no stored hash yet keeps the date the committed sitemap.xml gives
# it (the first run only seeds the store), else today. So a build with no
# content change leaves every <lastmod> as it was.
SITEMAP_HASHES_PATH = os.path.join(HERE, "data", "sitemap-hashes.json")


def page_file_for(url):
    rel = url[len(CANONICAL_BASE) + 1:] if url.startswith(CANONICAL_BASE + "/") else None
    if rel is None:
        raise ValueError("sitemap URL not under %s: %s" % (CANONICAL_BASE, url))
    return os.path.join(HERE, rel or "index.html")


# Headshot markup is decoration, not content: it is left out of the hash, so a
# change in how faces are drawn (November 25, 2026: no initials circle when a
# player has no photo) moves no <lastmod>. Covers the old and the new markup.
FACE_MARKUP = re.compile(
    rb'<span class="hs(?: eimg)?"(?: data-ini="[^"]*")?>(?:<img [^>]*>|[^<]*)</span>')


# The phone layout of the All Players page (one list, 50 at a time). Layout, not
# content: page_hash leaves the tag out, so adding or changing it moves no <lastmod>.
ALL_PLAYERS_TAG = '<script src="../all-players.js?v=1" defer></script>\n'
ALL_PLAYERS_TAG_RE = re.compile(rb'<script src="\.\./all-players\.js[^"]*" defer></script>\n')


HASH_VERSION = 2  # 2: the page's own content only (no other players' blocks)


def page_hash(url, version=HASH_VERSION):
    """sha256 of the page without headshot markup, the All Players layout tag and, from version 2, without
    the blocks that only show other players' numbers. version 1 is the old
    hash (those blocks included), used once to carry dates over (write_sitemap)."""
    with open(page_file_for(url), "rb") as f:
        data = f.read().replace(b"\r\n", b"\n")
    if version >= 2:
        data = OTHERS_BLOCK.sub(b"", data)
    else:
        data = OTHERS_MARKERS.sub(b"", data)
    data = ALL_PLAYERS_TAG_RE.sub(b"", data)
    return hashlib.sha256(FACE_MARKUP.sub(b"", data)).hexdigest()


def write_sitemap(urls, fallback_lastmod):
    try:
        with open(SITEMAP_HASHES_PATH, encoding="utf-8") as f:
            store = json.load(f).get("urls", {})
    except (OSError, ValueError):
        store = {}
    committed = {}
    try:
        with open(os.path.join(HERE, "sitemap.xml"), encoding="utf-8") as f:
            for loc, lm in re.findall(r"<loc>([^<]+)</loc><lastmod>([^<]+)</lastmod>", f.read()):
                committed[html.unescape(loc)] = lm
    except OSError:
        pass
    today = datetime.now(timezone.utc).date().isoformat()
    new_store, lines = {}, ['<?xml version="1.0" encoding="UTF-8"?>',
                            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        h = page_hash(u)
        old = store.get(u)
        if old and old.get("v", 1) < HASH_VERSION:
            # first build with the new hash: same date if the page is unchanged
            # by the old measure, so switching hashes moves no <lastmod> itself
            if old.get("hash") == page_hash(u, old.get("v", 1)):
                old = {"hash": h, "lastmod": old["lastmod"]}
        if old and old.get("hash") == h:
            lm = old["lastmod"]
        elif old:
            lm = today
        else:
            lm = committed.get(u) or fallback_lastmod or today
        new_store[u] = {"hash": h, "lastmod": lm, "v": HASH_VERSION}
        lines.append("  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(u), lm))
    lines.append("</urlset>\n")
    with open(os.path.join(HERE, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(SITEMAP_HASHES_PATH, "w", encoding="utf-8") as f:
        json.dump({"_about": "Content hash and <lastmod> per sitemap URL. Written by "
                             "build_pages.py; commit it with sitemap.xml.",
                   "urls": new_store}, f, indent=1, sort_keys=True)
        f.write("\n")


def write_robots():
    body = "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % CANONICAL_BASE
    with open(os.path.join(HERE, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(body)


# First and last season on the site, e.g. ("2016-17", "2026-27"); set in main().
SEASON_SPAN = ("2016-17", "2025-26")

MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.",
          "Oct.", "Nov.", "Dec."]


def ap_date(iso):
    """2026-11-30 -> Nov. 30, 2026 (AP style)."""
    d = datetime.strptime(iso[:10], "%Y-%m-%d").date()
    return "%s %d, %d" % (MONTHS[d.month - 1], d.day, d.year)


def update_index_html(updated):
    """index.html is hand-written: refresh its season span and its 'Updated <date>'
    stamp (plain text in the HTML, read by the HoopsMatic freshness check; the
    script no longer overwrites it). Only these two bits change."""
    path = os.path.join(HERE, "index.html")
    with open(path, encoding="utf-8") as f:
        page = f.read()
    page = re.sub(r"2016-17 (to|through) \d{4}-\d{2}",
                  lambda m: "%s %s %s" % (SEASON_SPAN[0], m.group(1), SEASON_SPAN[1]), page)
    if updated:
        page = re.sub(r'<span class="stamp" id="stamp">[^<]*</span>',
                      '<span class="stamp" id="stamp">· Updated %s</span>' % ap_date(updated), page)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


def write(path, content):
    full = os.path.join(HERE, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(content)


def main():
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)

    players = [p for p in data["players"] if (p.get("name") or "").strip()]
    seasons = sorted(data.get("seasons", []), reverse=True)
    updated = data.get("updated", "")
    lastmod = updated if updated else date.today().isoformat()
    try:
        lastmod = datetime.fromisoformat(lastmod.replace("Z", "+00:00")).date().isoformat()
    except Exception:
        lastmod = date.today().isoformat()

    global SEASON_SPAN
    if seasons:
        SEASON_SPAN = (min(seasons), max(seasons))
    update_index_html(updated)
    SEASON_MIN.update(data.get("min_games") or {})

    FACE_STEM.update(load_face_stems())
    NBA_PHOTO.update(load_nba_photos(str(p["id"]) for p in players))
    # id -> stem for the players on the site, read by index.html (search + table)
    with open(os.path.join(HERE, "data", "face_fill.json"), "w", encoding="utf-8") as f:
        json.dump({str(p["id"]): FACE_STEM[str(p["id"])]
                   for p in sorted(players, key=lambda p: int(p["id"]))
                   if str(p["id"]) in FACE_STEM}, f, separators=(",", ":"))
        f.write("\n")

    slug_of = build_slug_map(players, max(seasons) if seasons else None)
    neighbors_by_id, gpct_by_id = compute_neighbors(players)

    # full All-Star pool; each player page samples its own 6 (seeded by id)
    allstar_pool = [p for p in players if is_allstar(p["slug"])]

    urls = [CANONICAL_BASE + "/", CANONICAL_BASE + "/p/index.html", CANONICAL_BASE + "/leaderboards/index.html"]

    TEAMS_OF.update(_load_json(TEAMS_PATH, {}).get("seasons", {}))
    visited = set(_load_json(KEEP_VISITS_PATH, {}).get("slugs", []))
    roster_ids = set(_load_json(ROSTERS_PATH, {}).get("players", {}))
    current_season = max(seasons) if seasons else None
    keep_rows = []
    for p in players:
        slug = slug_of[p["id"]]
        url = "%s/p/%s.html" % (CANONICAL_BASE, slug)
        reasons = keep_reasons(p, slug, visited, roster_ids, current_season)
        keep_rows.append({"url": url, "kept": bool(reasons),
                          "reason": "+".join(reasons) if reasons else "none"})
        write("p/%s.html" % slug,
              render_player(p, slug, slug_of, neighbors_by_id[p["id"]], gpct_by_id,
                            allstar_pool, updated, robots=None if reasons else NOINDEX))
        if reasons:
            urls.append(url)
    keep_rows.sort(key=lambda r: r["url"])
    write_index_keep(keep_rows)
    write("p/index.html", render_players_index(players, slug_of, gpct_by_id, updated))

    season_keys = ["career"] + seasons
    lb_pages = 0

    for board_key, _label in NAV_BOARDS:
        for season in season_keys:
            write("leaderboards/%s-%s.html" % (board_key, season),
                  render_full_board(board_key, season, players, slug_of, seasons, updated))
            urls.append("%s/leaderboards/%s-%s.html" % (CANONICAL_BASE, board_key, season))
            lb_pages += 1

    alias_pages = 0
    for season in season_keys:
        write("leaderboards/stat-padders-%s.html" % season,
              render_full_board("garbage-pts", season, players, slug_of, seasons, updated,
                                display="Garbage-Time Leaders"))
        alias_pages += 1

    write("leaderboards/index.html",
          render_leaderboards_index(players, slug_of, seasons, updated))

    write_sitemap(urls, lastmod)
    write_robots()

    print("Generated %d player pages (%d kept in Google, %d noindex), %d leaderboard pages "
          "(+%d stat-padders aliases), sitemap (%d urls), robots.txt"
          % (len(players), sum(r["kept"] for r in keep_rows),
             sum(not r["kept"] for r in keep_rows), lb_pages, alias_pages, len(urls)))


if __name__ == "__main__":
    main()
