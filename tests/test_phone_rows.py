"""Phones: a ranking table keeps every row and number in two short lines.

Reads styles.css only; the look itself was checked in a browser."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "styles.css").read_text(encoding="utf-8")


def phone_rule(selector):
    """The declarations of `selector` inside the ranking tables' phone block."""
    block = CSS[CSS.index("/* Phones: a ranking table keeps"):]
    found = [body for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", block)
             if selector in [s.strip() for s in sel.split("*/")[-1].split(",")]]
    return ";".join(found)


class PhoneRows(unittest.TestCase):
    def test_numbers_sit_side_by_side(self):
        self.assertIn("flex-wrap:wrap", phone_rule("table.lb.sortable tr"))
        self.assertIn("flex:1 1 15%", phone_rule("table.lb.sortable td"))

    def test_nothing_is_hidden(self):
        block = CSS[CSS.index("/* Phones: a ranking table keeps"):CSS.index("/* Phones: the three stat cards")]
        self.assertNotIn("display:none", block)

    def test_text_is_14px_or_more_and_fields_16(self):
        self.assertIn("font-size:14px", phone_rule("table.lb.sortable td"))
        self.assertRegex(CSS, r"select,input\[type=number\],input\[type=text\]\{font-size:16px")

    def test_a_player_without_a_photo_lines_up(self):
        self.assertRegex(CSS, r"\.pcell>a:first-child[^{]*\{margin-left:calc\(30px \+ \.55rem\)\}")
        self.assertIn("calc(28px + .55rem)", phone_rule("table.lb.sortable td.left .pcell>a:first-child"))


if __name__ == "__main__":
    unittest.main()
