"""Offline regression tests. Run with python3 -I -m unittest discover -s tests."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agent-review"))
import cross_review
import review_state
import verify


def response(verdict="CLEAR"):
    payload = dict(
        verdict=verdict,
        claim="record count",
        check="Compared the input and output counts",
        findings="None" if verdict == "CLEAR" else "Count mismatch",
    )
    return subprocess.CompletedProcess([], 0, json.dumps(payload))


class ReviewTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        for module in (review_state, cross_review):
            override = patch.object(module, "ROOT", Path(workspace.name))
            override.start()
            self.addCleanup(override.stop)
        consent = patch.object(
            cross_review, "CONSENT", Path(workspace.name) / "sharing.json"
        )
        consent.start()
        self.addCleanup(consent.stop)
        self.paths = {
            name: str(Path(workspace.name) / name) for name in cross_review.TOOLS
        }
        cross_review.CONSENT.write_text(json.dumps(self.paths))
        self.event = {"session_id": "test-only", "hook_event_name": "Stop"}
        self.key = review_state.turn_key(self.event)

    def launch(self, replies, answer="draft", stage="fresh"):
        args = [
            "cross_review.py",
            "claude",
            "release",
            stage,
            "--turn",
            self.key,
            "--safe-to-share",
        ]
        packet = json.dumps(dict(source="synthetic", artifact=answer))
        with (
            patch.object(sys, "argv", args),
            patch.object(sys, "stdin", io.StringIO(packet)),
            patch.object(subprocess, "run", side_effect=replies) as client,
            patch("time.sleep"),
            redirect_stdout(io.StringIO()),
        ):
            status = cross_review.main()
        return status, [call.args[0][0] for call in client.call_args_list]

    def stop(self, text):
        return verify.hook(dict(self.event, last_assistant_message=text))

    def test_no_consent_no_client(self):
        cross_review.CONSENT.unlink()
        with self.assertRaisesRegex(SystemExit, "Local checks only"):
            self.launch([])

    def test_retry_only_the_unavailable_reviewer(self):
        result, calls = self.launch(
            [
                response(),
                subprocess.TimeoutExpired("test", 1),
                subprocess.CompletedProcess([], 0, "bad JSON"),
                response(),
            ]
        )
        self.assertEqual(result, 0)
        self.assertEqual(calls, [self.paths["antigravity"]] + [self.paths["codex"]] * 3)

    def test_exhaustion_survives_resume(self):
        self.assertEqual(self.launch([response()] + [ValueError()] * 3)[0], 3)
        self.assertEqual(self.launch([]), (3, []))
        self.assertEqual(self.stop("draft")["decision"], "block")

    def test_permission_recovery_preserves_other_review(self):
        self.assertEqual(self.launch([PermissionError(), response()])[0], 3)
        self.assertEqual(self.launch([response()]), (0, [self.paths["antigravity"]]))

    def test_substantive_objections_are_not_retried(self):
        self.assertEqual(self.launch([response("BLOCK"), response("OPEN")])[0], 2)
        self.assertEqual(self.stop("draft")["decision"], "block")

    def test_edit_needs_another_fresh_pair(self):
        self.launch([response(), response()], stage="cold")
        self.assertEqual(self.stop("draft")["decision"], "block")
        self.launch([response(), response()])
        self.assertEqual(self.stop("draft"), {})
        self.assertEqual(self.stop("edited")["decision"], "block")
        status, calls = self.launch([response(), response()], "edited")
        self.assertEqual((status, len(calls)), (0, 2))
        self.assertEqual(self.stop("edited"), {})
        self.assertEqual(self.stop("draft")["decision"], "block")
        self.assertEqual(self.stop("REVIEW INCOMPLETE. Cannot verify."), {})

    def test_repeated_mismatch_stops_prompting(self):
        self.launch([response(), response()])
        for _ in range(2):
            self.assertEqual(self.stop("changed")["decision"], "block")
        self.assertIn("REVIEW INCOMPLETE", self.stop("changed")["systemMessage"])
        self.assertEqual(self.stop("draft"), {})

    def test_next_prompt_does_not_inherit_clearance(self):
        self.launch([response(), response()])
        verify.hook(
            dict(self.event, hook_event_name="UserPromptSubmit", prompt="Hello")
        )
        self.assertIsNone(review_state.current(self.key))
        self.assertEqual(self.stop("Unrelated answer"), {})


if __name__ == "__main__":
    unittest.main()
