import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jids import InvalidJid, is_channel_jid, normalize_channel_jid, normalize_recipient


class ChannelJidTest(unittest.TestCase):
    def test_canonical_is_unchanged(self):
        self.assertEqual(normalize_channel_jid("120363409750144525@newsletter"),
                         "120363409750144525@newsletter")

    def test_abbreviated_example_is_rejected(self):
        with self.assertRaises(InvalidJid) as ctx:
            normalize_channel_jid("1203630...@newsletter")
        self.assertIn("dots", str(ctx.exception))

    def test_thousands_separators_are_rejected_not_repaired(self):
        with self.assertRaises(InvalidJid):
            normalize_channel_jid("120.363.409.750.144.525@newsletter")

    def test_scientific_notation_is_rejected(self):
        with self.assertRaises(InvalidJid):
            normalize_channel_jid("1.2036340975014453e+17@newsletter")

    def test_letters_and_missing_server_are_rejected(self):
        for value in ("1203xxxxxxxxxxxxxx@newsletter", "120363409750144525",
                      "@newsletter", "120363409750144525@c.us"):
            with self.assertRaises(InvalidJid, msg=value):
                normalize_channel_jid(value)

    def test_invisible_characters_and_quotes_are_stripped(self):
        raw = '\u200f"120363409750144525@newsletter"\u200e'
        self.assertEqual(normalize_channel_jid(raw), "120363409750144525@newsletter")

    def test_is_channel_jid(self):
        self.assertTrue(is_channel_jid("120363409750144525@newsletter"))
        self.assertFalse(is_channel_jid("1203630...@newsletter"))


class RecipientTest(unittest.TestCase):
    def test_channel(self):
        self.assertEqual(normalize_recipient("120363409750144525@newsletter"),
                         "120363409750144525@newsletter")

    def test_phone_keeps_owner_format(self):
        self.assertEqual(normalize_recipient("+966 50 236 9637"), "+966 50 236 9637")
        self.assertEqual(normalize_recipient("+966502369637"), "+966502369637")

    def test_group_and_user_jids_pass_through(self):
        self.assertEqual(normalize_recipient("123456789-987654@g.us"),
                         "123456789-987654@g.us")
        self.assertEqual(normalize_recipient("966502369637@s.whatsapp.net"),
                         "966502369637@s.whatsapp.net")

    def test_placeholder_is_rejected(self):
        for value in ("1203630...@newsletter", "+9665...", "abc"):
            with self.assertRaises(InvalidJid, msg=value):
                normalize_recipient(value)


if __name__ == "__main__":
    unittest.main()
