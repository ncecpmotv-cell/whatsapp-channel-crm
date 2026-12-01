"""Settings page: the owner switches the agent's model without a shell."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

import modelwatch
import settings  # noqa: F401  (module under test)

CONFIG = {
    "model_list": [
        {"model_name": "freeride", "api_base": "http://127.0.0.1:11343/v1",
         "model": "gemma4:31b", "enabled": True},
        {"model_name": "default", "api_base": "https://ollama.com/v1",
         "model": "deepseek-v4.1-flash", "enabled": True},
        {"model_name": "fallback", "api_base": "https://openrouter.ai/api/v1",
         "model": "baidu/ernie-5.5:free", "enabled": True},
    ],
    "agents": {"defaults": {"model_name": "freeride"}},
}


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._write("freeride")

    def _write(self, active: str):
        data = json.loads(json.dumps(CONFIG))
        data["agents"]["defaults"]["model_name"] = active
        with open(os.path.join(self.tmp, "config.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def test_options_mark_the_active_model_and_carry_labels(self):
        rows = settings.options(self.tmp)
        self.assertEqual([r["name"] for r in rows], ["freeride", "default", "fallback"])
        self.assertEqual([r["active"] for r in rows], [True, False, False])
        self.assertEqual(rows[0]["label"], "FreeRide")
        self.assertEqual(rows[1]["label"], "Direct")
        self.assertEqual(rows[0]["host"], "127.0.0.1:11343")

    def test_switch_rejects_an_unknown_name_without_shelling_out(self):
        with mock.patch.object(modelwatch, "switch") as sw:
            result = settings.switch("nope", self.tmp)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "unknown_model")
        sw.assert_not_called()

    def test_switch_writes_the_default_and_reports_restart(self):
        def fake_switch(name, home):
            self._write(name)
            return True, "ok"

        with mock.patch.object(modelwatch, "switch", side_effect=fake_switch), \
             mock.patch.object(settings, "restart_agent", return_value=True):
            result = settings.switch("default", self.tmp)
        self.assertTrue(result["ok"])
        self.assertEqual(result["active"], "default")
        self.assertTrue(result["restarted"])
        self.assertEqual(modelwatch.current_model(self.tmp), "default")

    def test_restart_is_soft_when_the_device_has_no_runit(self):
        with mock.patch.object(settings, "SV", "/nonexistent/sv"):
            self.assertFalse(settings.restart_agent())

    def test_probe_all_uses_the_short_timeout(self):
        with mock.patch.object(modelwatch, "probe", return_value=(True, "ok")) as probe:
            rows = settings.probe_all(self.tmp, timeout=2.0)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["healthy"] for r in rows))
        self.assertEqual(probe.call_args.kwargs["timeout"], 2.0)


if __name__ == "__main__":
    unittest.main()
