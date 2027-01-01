import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="home with spaces ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.shared = self.home / ".agents/skills/agent-review"
        self.rules = self.home / ".codex/AGENTS.md"
        self.config = self.home / ".claude/settings.json"
        self.hooks = self.home / ".gemini/config/hooks.json"

    def cli(self, *args, ok=True):
        proc = subprocess.run(
            [sys.executable, "-I", str(ROOT / "install.py"), *args],
            cwd=self.home,
            env=dict(os.environ, HOME=str(self.home)),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode == 0, ok, proc.stderr)
        return proc.stdout

    def test_lifecycle(self):
        self.rules.parent.mkdir()
        self.rules.write_text("my existing rules")
        self.config.parent.mkdir()
        other = {
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "true"}]}]},
            "theme": "dark",
        }
        self.config.write_text(json.dumps(other))
        self.cli("install")
        self.assertTrue(self.shared.samefile(self.home / ".claude/skills/agent-review"))
        self.assertIn("disabled", self.cli("status"))
        self.assertIn("Already", self.cli("upgrade"))
        self.assertIn("Already", self.cli("install"))
        self.assertEqual(len(json.loads(self.config.read_text())["hooks"]["Stop"]), 2)
        for path, key in [
            (self.hooks, "PreInvocation"),
            (self.config, "UserPromptSubmit"),
            (self.home / ".codex/hooks.json", "UserPromptSubmit"),
        ]:
            cfg = json.loads(path.read_text())
            command = (
                cfg["agent-verification"][key][0]
                if key == "PreInvocation"
                else cfg["hooks"][key][-1]["hooks"][0]
            )
            result = subprocess.run(
                command["command"],
                shell=True,
                cwd=self.home,
                env=dict(os.environ, HOME=str(self.home)),
                input=json.dumps(
                    dict(prompt="fix", lastUserInput="fix", hookEventName=key)
                ),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Reproduce", result.stdout)
        self.rules.write_text(self.rules.read_text() + "\nadded later")
        self.cli("uninstall")
        self.assertEqual(self.rules.read_text(), "my existing rules\nadded later")
        self.assertEqual(json.loads(self.config.read_text()), other)
        self.assertFalse(self.shared.is_symlink())
        self.assertFalse(self.hooks.exists())
        self.cli("uninstall")

    def test_consent(self):
        self.cli("install")
        self.cli("enable-sharing", ok=False)
        self.cli(
            "enable-sharing",
            "--consent",
            "--codex",
            sys.executable,
            "--claude",
            sys.executable,
            "--antigravity",
            sys.executable,
        )
        self.assertIn("enabled", self.cli("status"))
        self.cli("disable-sharing")
        self.assertIn("disabled", self.cli("status"))

    def test_conflict_before_writes(self):
        self.shared.mkdir(parents=True)
        self.cli("install", ok=False)
        self.assertFalse(self.rules.exists())

    def test_invalid_json_does_not_change_rules(self):
        self.hooks.parent.mkdir(parents=True)
        self.hooks.write_text("{broken")
        self.cli("install", ok=False)
        self.assertFalse(self.rules.exists())
        self.assertFalse(self.shared.exists())

    def test_installed_launcher_is_local_until_both_checks_pass(self):
        self.cli("install")
        stub = self.home / "fake client"
        stub.write_text("""#!/bin/sh
printf '%s\n' '{"verdict":"CLEAR","claim":"count","check":"Verified the two supplied counts","findings":"None"}'
""")
        stub.chmod(0o700)

        def launch(extra, source="synthetic"):
            return subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(self.shared / "cross_review.py"),
                    "claude",
                    "release",
                    "fresh",
                    *extra,
                ],
                cwd=self.home,
                env=dict(os.environ, HOME=str(self.home)),
                input=json.dumps(dict(source=source, artifact="Hold.")),
                capture_output=True,
                text=True,
            )

        safe = ["--safe-to-share"]
        self.assertNotEqual(launch(safe).returncode, 0)
        self.cli(
            "enable-sharing",
            "--consent",
            "--claude",
            str(stub),
            "--antigravity",
            str(stub),
            "--codex",
            str(stub),
        )
        self.assertNotEqual(launch([]).returncode, 0)
        self.assertNotEqual(launch(safe, "sample@example.com").returncode, 0)
        self.assertFalse((self.home / ".agents/reviews").exists())
        result = launch(safe)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("CLEAR"), 2)
        self.cli("disable-sharing")
        self.assertNotEqual(launch(safe).returncode, 0)

    def test_upgrade_replaces_only_owned_blocks(self):
        self.cli("install")
        path = self.home / ".config/agent-verification/install.json"
        config = json.loads(path.read_text())
        old = config["block"]
        config["block"] = old.replace(
            "Personal verification workflow", "Previous version"
        )
        path.write_text(json.dumps(config))
        for name in [".codex/AGENTS.md", ".claude/CLAUDE.md", ".gemini/GEMINI.md"]:
            (self.home / name).write_text("retain" + config["block"])
        self.cli("upgrade")
        self.assertEqual(self.rules.read_text(), "retain" + old)
