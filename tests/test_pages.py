"""Checks on the built site (run after build_pages.py): python3 -m unittest discover tests"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build_pages as bp  # noqa: E402

BASE = bp.CANONICAL_BASE


def page(url):
    rel = url[len(BASE) + 1:] or "index.html"
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class KeepRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "data", "index_keep.json"), encoding="utf-8") as f:
            cls.keep = json.load(f)["pages"]
        with open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8") as f:
            cls.sitemap = re.findall(r"<loc>([^<]+)</loc>", f.read())

    def test_every_player_page_decided(self):
        files = {f for f in os.listdir(os.path.join(ROOT, "p")) if f != "index.html"}
        self.assertEqual(files, {r["url"].rsplit("/", 1)[1] for r in self.keep})

    def test_reasons(self):
        for r in self.keep:
            self.assertEqual(r["kept"], r["reason"] != "none", r["url"])
            if r["kept"]:
                self.assertTrue(set(r["reason"].split("+")) <= {"visits", "all-star", "roster"})

    def test_pruned_pages(self):
        sm = set(self.sitemap)
        for r in self.keep:
            if r["kept"]:
                continue
            h = page(r["url"])
            head = h.split("</head>", 1)[0]
            self.assertEqual(len(re.findall(r'<meta name="robots"', h)), 1, r["url"])
            self.assertIn('<meta name="robots" content="noindex, follow">', head)
            self.assertNotIn(r["url"], sm)

    def test_kept_pages(self):
        sm = set(self.sitemap)
        for r in self.keep:
            if not r["kept"]:
                continue
            h = page(r["url"])
            self.assertNotIn('name="robots"', h, r["url"])
            self.assertIn('<link rel="canonical" href="%s">' % r["url"], h)
            self.assertIn('class="gt-summary"', h)
            self.assertIn(r["url"], sm)

    def test_sitemap_is_kept_plus_section_pages(self):
        players = [u for u in self.sitemap if "/p/" in u and not u.endswith("/p/index.html")]
        self.assertEqual(sorted(players), sorted(r["url"] for r in self.keep if r["kept"]))
        self.assertIn(BASE + "/", self.sitemap)
        self.assertEqual(len(self.sitemap), len(set(self.sitemap)))

    def test_allstars_kept(self):
        for r in self.keep:
            slug = r["url"].rsplit("/", 1)[1][:-5]
            if bp.is_allstar(slug):
                self.assertIn("all-star", r["reason"])


class Prose(unittest.TestCase):
    def test_phrasings(self):
        self.assertEqual(len(bp.PHRASINGS), 8)
        for t in bp.PHRASINGS:
            self.assertNotIn("—", t)  # no em dashes in the prose

    def test_possessive(self):
        self.assertEqual(bp.possessive("Shamorie Ponds"), "Shamorie Ponds'")
        self.assertEqual(bp.possessive("Nikola Jokić"), "Nikola Jokić's")

    def test_keep_reasons(self):
        p = {"id": "1", "slug": "lebron-james", "seasons": {"2016-17": {}}}
        self.assertEqual(bp.keep_reasons(p, "x", set(), set(), "2026-27"), ["all-star"])
        q = {"id": "2", "slug": "nobody", "seasons": {"2026-27": {}}}
        self.assertEqual(bp.keep_reasons(q, "nobody", {"nobody"}, set(), "2026-27"),
                         ["visits", "roster"])
        self.assertEqual(bp.keep_reasons(dict(q, seasons={}), "y", set(), {"2"}, "2026-27"),
                         ["roster"])
        self.assertEqual(bp.keep_reasons(dict(q, seasons={}), "y", set(), set(), "2026-27"), [])


if __name__ == "__main__":
    unittest.main()
