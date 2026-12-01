"""A percentage without a source is the shape of a fabricated statistic."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crm import CrmClient  # noqa: E402
from store import Store  # noqa: E402


class UnsourcedStatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "t.db"))
        self.crm = CrmClient(self.store)

    def tearDown(self):
        self.store.close()

    def _post(self, body: str) -> str:
        post = self.crm.create_channel_post({
            "channel_jid": "1203630@newsletter", "title": "خبر", "body": body})
        return post["id"]

    def _codes(self, post_id: str) -> list[str]:
        return [issue["code"] for issue in self.crm.lint_post(post_id)["issues"]]

    def test_percentage_without_a_link_is_an_error(self):
        codes = self._codes(self._post("تقلل وقت الاستجابة بنسبة ٧٠٪. المصدر: تقارير التحول الرقمي."))
        self.assertIn("unsourced_stat", codes)
        self.assertFalse(self.crm.lint_post(self._post("٧٠٪ بلا مصدر"))["ok"])

    def test_percentage_with_a_link_passes(self):
        body = "وفق تقرير Fast Forward، ٨٤٪ يحتاجون تمويلًا. https://www.ffwd.org/ai-for-humanity-report"
        self.assertNotIn("unsourced_stat", self._codes(self._post(body)))

    def test_explicit_estimate_is_allowed(self):
        self.assertNotIn("unsourced_stat", self._codes(self._post("تقديري أن ٣٠٪ من الوقت يذهب للتقارير.")))


if __name__ == "__main__":
    unittest.main()
