"""Card rendering: layout helpers always run; pixels only when Pillow + Raqm exist."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import card  # noqa: E402


class CardTest(unittest.TestCase):
    def test_title_size_shrinks_with_length(self):
        self.assertGreater(card._title_size("قصير"), card._title_size("ط" * 120))

    def test_palette_falls_back_to_defaults(self):
        colors = card._palette({"palette": {"deep": "#000000", "gold": "not-a-color"}})
        self.assertEqual(colors["deep"], (0, 0, 0))
        self.assertEqual(colors["gold"], (197, 160, 89))

    def test_render_produces_a_png_when_the_stack_is_present(self):
        if not card.available():
            self.skipTest("Pillow+Raqm+fonts not installed here")
        import tempfile
        result = card.render("أتمتة تقارير المانحين: من ساعات إلى دقائق",
                             "احصر التقارير المتكررة\nحدّد المؤشر ومصدر البيانات",
                             "list", {"name": "قناة", "palette": card.DEFAULTS},
                             out_dir=tempfile.mkdtemp())
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertGreater(result["bytes"], 10_000)
        self.assertEqual((result["width"], result["height"]), (1080, 1350))


if __name__ == "__main__":
    unittest.main()
