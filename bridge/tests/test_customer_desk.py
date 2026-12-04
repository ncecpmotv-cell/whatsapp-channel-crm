import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crm import CrmClient
from store import Store
import ui


class CustomerDeskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "t.db"))
        self.crm = CrmClient(self.store)

    def tearDown(self):
        self.store.close()

    def test_profile_digest_and_filters(self):
        contact = self.crm.upsert_contact("+966500000001", name="سارة", org="جمعية")
        self.assertEqual(self.crm.contact_digest()[0]["id"], contact["id"])
        updated = self.crm.update_contact_profile(
            contact["id"], intent="تعاون", priority=2, summary="تريد رعاية",
            tags=["رعاية", "إعلام"], stage="qualified", next_action="اتصال",
            next_action_at=1893456000)
        self.assertEqual(updated["intent"], "تعاون")
        self.assertEqual(updated["priority"], 2)
        self.assertEqual(updated["stage"], "qualified")
        self.assertIn("رعاية", updated["tags"])
        self.assertEqual(self.crm.contact_digest(), [])
        self.assertEqual(len(self.crm.list_contacts(intent="تعاون")), 1)
        self.assertEqual(len(self.crm.list_contacts(stage="qualified")), 1)
        self.assertEqual(self.crm.list_contacts(intent="دعم"), [])

    def test_invalid_stage_is_refused(self):
        contact = self.crm.upsert_contact("+966500000002")
        with self.assertRaises(ValueError):
            self.crm.update_contact_profile(contact["id"], stage="nope")

    def test_timeline_unread_and_stats(self):
        contact = self.crm.upsert_contact("+966500000003", name="خالد")
        self.crm.add_message(contact["id"], "in", "كيف أبدأ؟")
        self.crm.add_message(contact["id"], "out", "أرسلنا لك الدليل", read=True)
        self.assertEqual(self.crm.unread_count(), 1)
        detail = self.crm.contact_detail(contact["id"])
        assert detail is not None
        self.assertEqual(len(detail["messages"]), 2)
        self.assertEqual(detail["messages"][0]["direction"], "in")
        stats = self.crm.customer_stats(30)
        self.assertEqual(stats["total_contacts"], 1)
        self.assertEqual(stats["unread_messages"], 1)
        self.assertIsNotNone(stats["avg_response_seconds"])
        self.crm.mark_contact_read(contact["id"])
        self.assertEqual(self.crm.unread_count(), 0)
        self.assertEqual(self.crm.customer_stats(30)["unread_messages"], 0)

    def test_context_post_links_to_the_published_post(self):
        post = self.crm.create_channel_post(
            {"channel_jid": "1@newsletter", "title": "منشور", "body": "x"})
        contact = self.crm.upsert_contact("+966500000004")
        self.crm.add_message(contact["id"], "in", "رد على المنشور",
                             context_post_id=post["id"])
        detail = self.crm.contact_detail(contact["id"])
        assert detail is not None
        self.assertEqual(detail["messages"][0]["context_post_id"], post["id"])

    def test_pages_render_customer_desk(self):
        contact = self.crm.upsert_contact("+966500000005", name="نورة")
        self.crm.update_contact_profile(contact["id"], intent="فرصة", priority=1)
        self.crm.add_message(contact["id"], "in", "أريد عرضًا")
        contacts = self.crm.list_contacts()
        page = ui.contacts_page(contacts, self.crm.customer_stats(30)).decode()
        self.assertIn("صندوق الوارد", page)
        self.assertIn("نورة", page)
        self.assertIn("فرصة", page)
        payload = self.crm.contact_detail(contact["id"])
        assert payload is not None
        detail = ui.contact_page(payload).decode()
        self.assertIn("رد سريع", detail)
        self.assertIn("التصنيف والمتابعة", detail)
        self.assertIn("أريد عرضًا", detail)
        inbox = ui.inbox_page(self.crm.inbox(50), self.crm.customer_stats(30)).decode()
        self.assertIn("صندوق الوارد", inbox)
        self.assertIn("أريد عرضًا", inbox)


if __name__ == "__main__":
    unittest.main()
