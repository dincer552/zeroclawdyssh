import importlib.util
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "dyssh_agent_control.py"
SPEC = importlib.util.spec_from_file_location("dyssh_agent_control", MODULE_PATH)
control = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(control)


class AgentControlTests(unittest.TestCase):
    def test_status_reports_real_binary_and_service_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / "zeroclaw"
            binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            manifest = root / "manifest.json"
            manifest.write_text(
                '{"integration_version":"1.0.0","source_commit":"abc1234",'
                '"zeroclaw_binary":"' + str(binary) + '"}',
                encoding="utf-8",
            )

            def fake_run(args, timeout=10):
                if args[-1] == "--version":
                    return CompletedProcess(args, 0, "zeroclaw 0.9.0 (6c78ba5)\n", "")
                return CompletedProcess(
                    args,
                    0,
                    "LoadState=loaded\nActiveState=active\nSubState=running\n"
                    "UnitFileState=enabled\nMainPID=4321\n",
                    "",
                )

            with patch.object(control, "MANIFEST_PATH", manifest), patch.object(control, "_run", side_effect=fake_run):
                result = control.status_payload()

        self.assertTrue(result["ok"])
        self.assertEqual(result["agent_version"], "zeroclaw 0.9.0 (6c78ba5)")
        self.assertEqual(result["integration_version"], "1.0.0")
        self.assertEqual(result["source_commit"], "abc1234")
        self.assertTrue(result["service_active"])
        self.assertEqual(result["service_enabled"], "enabled")
        self.assertEqual(result["main_pid"], 4321)

    def test_restart_requires_root(self):
        with patch.object(control.os, "geteuid", return_value=1000):
            result = control.restart_payload()
        self.assertFalse(result["ok"])
        self.assertIn("approved sudo rule", result["error"])


if __name__ == "__main__":
    unittest.main()
