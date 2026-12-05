import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "dyssh_agent_control.py"
SPEC = importlib.util.spec_from_file_location("dyssh_agent_control", MODULE_PATH)
control = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(control)


class AgentControlTests(unittest.TestCase):
    def test_status_reports_dyssh_agent_and_zeroclaw_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            agent_file = root / "agent.py"
            agent_file.write_text('AGENT_VERSION = "1.0.0"\n', encoding="utf-8")
            dyssh_manifest = root / "dyssh-manifest.json"
            dyssh_manifest.write_text(
                '{"agent_version":"1.0.0","source_ref":"main","installed_at_utc":"2026-12-05T00:00:00Z"}',
                encoding="utf-8",
            )
            with patch.object(control, "DYSSH_AGENT_PATH", agent_file), \
                 patch.object(control, "DYSSH_MANIFEST_PATH", dyssh_manifest), \
                 patch.object(control, "_service_properties", side_effect=[
                     {"LoadState":"loaded","ActiveState":"active","SubState":"running","UnitFileState":"enabled","MainPID":"1234"},
                     {"LoadState":"loaded","ActiveState":"active","SubState":"running","UnitFileState":"disabled","MainPID":"5678"},
                 ]), \
                 patch.object(control, "_zeroclaw_info", return_value={
                     "version":"zeroclaw 0.9.0 (6c78ba5)",
                     "service_state":"active",
                     "service_sub_state":"running",
                     "service_enabled":"disabled",
                     "service_loaded":True,
                     "service_active":True,
                     "main_pid":5678,
                     "source_commit":"6c78ba5",
                 }):
                result = control.status_payload()

        self.assertTrue(result["ok"])
        self.assertEqual(result["dyssh_agent_version"], "1.0.0")
        self.assertTrue(result["dyssh_agent_service_active"])
        self.assertEqual(result["dyssh_agent_main_pid"], 1234)
        self.assertEqual(result["zeroclaw_version"], "zeroclaw 0.9.0 (6c78ba5)")
        self.assertTrue(result["zeroclaw_service_active"])
        self.assertEqual(result["zeroclaw_service_enabled"], "disabled")
        self.assertEqual(result["zeroclaw_source_commit"], "6c78ba5")
        self.assertEqual(result["integration_version"], control.CONTROL_VERSION)

    def test_restart_requires_root(self):
        with patch.object(control.os, "geteuid", return_value=1000):
            result = control.restart_payload("dyssh-agent")
        self.assertFalse(result["ok"])
        self.assertIn("approved sudo rule", result["error"])

    def test_restart_rejects_any_service_outside_allowlist(self):
        with patch.object(control.os, "geteuid", return_value=0):
            result = control.restart_payload("sshd")
        self.assertFalse(result["ok"])
        self.assertIn("Unsupported", result["error"])


if __name__ == "__main__":
    unittest.main()
