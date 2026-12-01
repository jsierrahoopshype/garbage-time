#!/usr/bin/env python3
"""Snapshot of the player pages that ever had a visit (index keep rule (a)).

    python3 keep_visits.py PATH/TO/hoopsmatic-seo-audit/data/traffic/daily.json

Reads the HoopsMatic traffic file (jsierrahoopshype/hoopsmatic-seo-audit, a
private repo the daily Action can't read, so this runs by hand) and writes
data/keep_visits.json: the slug of every /garbage-time/p/<slug>.html page with
1+ visit on any day in the file. Only slugs and the date range are stored,
no counts. build_pages.py keeps every slug listed here in Google.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "keep_visits.json")
PLAYER_PATH = re.compile(r"^/garbage-time/p/([a-z0-9-]+?)(?:\.html)?/?$")


def visited_slugs(daily):
    slugs = set()
    for day in daily.get("days", {}).values():
        hits = []
        for path, vals in day.get("paths", {}).items():
            v = vals[1] if isinstance(vals, list) and len(vals) > 1 else 0
            hits.append((path, v))
        hits += list(day.get("googlePaths", {}).items())  # clicks from Google
        for path, v in hits:
            if not v:
                continue
            m = PLAYER_PATH.match(path.split("?", 1)[0].split("#", 1)[0].lower())
            if m and m.group(1) != "index":
                slugs.add(m.group(1))
    return slugs


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as f:
        daily = json.load(f)
    days = sorted(daily.get("days", {}))
    slugs = sorted(visited_slugs(daily))
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"_about": "Player pages with 1+ visit in hoopsmatic-seo-audit "
                             "data/traffic/daily.json. Written by keep_visits.py.",
                   "from": days[0] if days else None, "to": days[-1] if days else None,
                   "slugs": slugs}, f, indent=1)
        f.write("\n")
    print("%d visited player pages (%s to %s)" % (len(slugs), days[0], days[-1]))


if __name__ == "__main__":
    main()
