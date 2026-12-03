import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from authz import caller_for, human_token_ok


class AuthzTest(unittest.TestCase):
    cfg = SimpleNamespace(bridge_token="BRIDGE", agent_token="AGENT")

    def test_bridge_is_human(self):
        self.assertEqual(caller_for(self.cfg, "BRIDGE"), "human")
        self.assertTrue(human_token_ok(self.cfg, "BRIDGE"))

    def test_agent_is_agent(self):
        self.assertEqual(caller_for(self.cfg, "AGENT"), "agent")
        self.assertFalse(human_token_ok(self.cfg, "AGENT"))

    def test_unknown_or_empty_fails_closed(self):
        for token in ("", "nope", "BRIDGE ", "bridge"):
            self.assertEqual(caller_for(self.cfg, token), "agent", token)
            self.assertFalse(human_token_ok(self.cfg, token), token)

    def test_missing_bridge_token_fails_closed(self):
        cfg = SimpleNamespace(bridge_token="", agent_token="AGENT")
        self.assertEqual(caller_for(cfg, "AGENT"), "agent")
        self.assertFalse(human_token_ok(cfg, "AGENT"))


if __name__ == "__main__":
    unittest.main()
