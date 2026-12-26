import pathlib
import re
import unittest

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


class TgLinkListTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = (WEB / "app.js").read_text(encoding="utf-8")
        self.i18n = (WEB / "i18n.js").read_text(encoding="utf-8")
        self.html = (WEB / "index.html").read_text(encoding="utf-8")
        self.css = (WEB / "styles.css").read_text(encoding="utf-8")

    def test_keys_in_both_languages(self) -> None:
        for key in ("tg.listHint", "tg.openShort"):
            self.assertEqual(len(re.findall(rf'"{re.escape(key)}":', self.i18n)), 2, key)
        self.assertIn("шт.", self.i18n)
        self.assertIn("Open each file in Telegram ({count})", self.i18n)

    def test_all_skipped_items_passed(self) -> None:
        self.assertNotIn("largeItems[0]", self.app)
        self.assertNotIn("cloudLarge[0]", self.app)
        self.assertIn("renderTgLinkList(items)", self.app)
        self.assertIn("items.length > 1", self.app)

    def test_markup_and_scroll_limits(self) -> None:
        self.assertIn('id="tgLinkList"', self.html)
        self.assertRegex(self.css, r"\.tg-link-list \{[^}]*max-height")
        self.assertRegex(self.css, r"\.tg-link-name \{[^}]*text-overflow: ellipsis")


if __name__ == "__main__":
    unittest.main()
