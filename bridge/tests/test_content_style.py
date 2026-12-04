import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crm import CrmClient
from store import Store


class ContentStyleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "t.db"))
        self.crm = CrmClient(self.store)

    def tearDown(self):
        self.store.close()

    def _post(self, body):
        post = self.crm.create_channel_post({
            "channel_jid": "1@newsletter", "title": "عنوان", "body": body})
        return post["id"]

    def _issues(self, body):
        return {i["code"] for i in self.crm.lint_post(self._post(body))["issues"]}

    def test_markdown_bold_is_a_blocking_error(self):
        issues = self.crm.lint_post(self._post("**قرار مهم** هذا الأسبوع"))["issues"]
        self.assertIn("markdown_bold", {i["code"] for i in issues})
        self.assertFalse(self.crm.lint_post(self._post("**قرار مهم**"))["ok"])

    def test_markdown_heading_and_link_are_blocking(self):
        self.assertIn("markdown_heading", self._issues("## عنوان\nنص"))
        self.assertIn("markdown_link", self._issues("اقرأ [التقرير](https://example.com)"))

    def test_whatsapp_native_format_passes(self):
        body = "*قرار واحد* هذا الأسبوع\n- ابدأ بسؤال\n- اجمع ثلاث نقاط\nتفاعل بـ👍"
        result = self.crm.lint_post(self._post(body))
        self.assertTrue(result["ok"], result["issues"])
        self.assertNotIn("markdown_bold", {i["code"] for i in result["issues"]})

    def test_emoji_overload_is_a_warning(self):
        issues = self.crm.lint_post(self._post("نص 😀 😀 😀"))["issues"]
        self.assertIn("emoji_overload", {i["code"] for i in issues})

    def test_academic_opening_is_a_warning(self):
        issues = self.crm.lint_post(self._post("يشهد قطاع المنظمات تحولًا كبيرًا"))["issues"]
        self.assertIn("academic_opening", {i["code"] for i in issues})

    def test_markdown_table_is_a_warning(self):
        issues = self.crm.lint_post(self._post("| بند | قيمة |\n|---|---|\n| أ | ١ |"))["issues"]
        self.assertIn("markdown_table", {i["code"] for i in issues})


if __name__ == "__main__":
    unittest.main()
