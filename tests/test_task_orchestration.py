import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import task_orchestration


SAMPLE = """schema_version = 4

[agents.ops]
enabled = true
model_provider = "nvidia.nim"
risk_profile = "ops"
runtime_profile = "ops"
delegate_same_risk_profile = true

[runtime_profiles.ops]
agentic = true
max_tool_iterations = 3

[risk_profiles.ops]
level = "full"

[risk_profiles.ops.delegation_policy]
mode = "forbidden"

[providers.models.nvidia.nim]
api_key = "placeholder"
"""


class TaskOrchestrationTests(unittest.TestCase):
    def test_adds_bounded_read_only_worker(self):
        updated = task_orchestration.apply_config_text(SAMPLE)
        config = tomllib.loads(updated)

        self.assertEqual(config["agents"]["ops"]["delegates"], [{"agent": "worker", "mode": "bounded"}])
        self.assertFalse(config["agents"]["ops"]["delegate_same_risk_profile"])
        self.assertEqual(config["risk_profiles"]["ops"]["delegation_policy"]["mode"], "allow")
        self.assertTrue(config["runtime_profiles"]["ops"]["parallel_tools"])
        self.assertEqual(config["runtime_profiles"]["ops"]["max_tool_iterations"], 8)
        worker = config["agents"]["worker"]
        self.assertEqual(worker["workspace"]["access"]["ops"], "read")
        risk = config["risk_profiles"]["worker_readonly"]
        self.assertEqual(set(risk["allowed_tools"]), {"file_read", "glob_search", "web_search_tool_tool", "web_fetch"})
        self.assertTrue(risk["workspace_only"])
        self.assertEqual(risk["allowed_commands"], [])
        self.assertEqual(set(risk["auto_approve"]), {"file_read", "glob_search", "web_search_tool_tool", "web_fetch"})
        self.assertEqual(risk["delegation_policy"]["mode"], "forbidden")

    def test_patch_is_idempotent(self):
        once = task_orchestration.apply_config_text(SAMPLE)
        twice = task_orchestration.apply_config_text(once)
        self.assertEqual(once, twice)

    def test_patches_the_sanitized_vm_baseline(self):
        baseline = Path(__file__).resolve().parents[1] / "vm-snapshot" / "config" / "config.redacted.toml"
        original = baseline.read_text(encoding="utf-8")
        updated = task_orchestration.apply_config_text(original)
        config = tomllib.loads(updated)
        self.assertEqual(config["agents"]["ops"]["delegates"], [{"agent": "worker", "mode": "bounded"}])
        self.assertTrue(config["runtime_profiles"]["ops"]["parallel_tools"])
        self.assertEqual(config["agents"]["worker"]["workspace"]["access"]["ops"], "read")
        self.assertEqual(set(config["risk_profiles"]["worker_readonly"]["auto_approve"]),
                         {"file_read", "glob_search", "web_search_tool", "web_fetch"})


    def test_refuses_to_replace_existing_delegate_roster(self):
        conflicting = SAMPLE.replace(
            'delegate_same_risk_profile = true',
            'delegate_same_risk_profile = true\ndelegates = ["another-agent"]',
        )
        with self.assertRaisesRegex(ValueError, "already contains other targets"):
            task_orchestration.apply_config_text(conflicting)


if __name__ == "__main__":
    unittest.main()
