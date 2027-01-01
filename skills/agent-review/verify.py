import os
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_state as state


def check(paths):
    if not paths:
        sys.exit("Supply at least one output file")
    for name in paths:
        path = Path(name)
        if not path.is_file() or not path.stat().st_size:
            sys.exit("ARTIFACT-MISSING file absent or empty")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        print(digest.hexdigest(), json.dumps(name))


def hook(event):
    if os.getenv("PERSONAL_REVIEW_CHILD"):
        return {}
    kind = event.get("hookEventName") or event.get("hook_event_name")
    if kind == "Stop":
        if event.get("agent_id"):
            return {}
        turn = state.turn_key(event)
        message = event.get("last_assistant_message") or ""
        if turn and not message.startswith("REVIEW INCOMPLETE"):
            try:
                folder = state.current(turn)
                if folder:
                    problem = state.check_answer(folder, message)
                    if problem:
                        marker = folder / ".stop-requested"
                        if marker.exists():
                            if marker.read_text() == "last":
                                return {
                                    "systemMessage": "REVIEW INCOMPLETE. The final response has no matching clearance."
                                }
                            marker.write_text("last")
                            return {
                                "decision": "block",
                                "reason": "The review still does not match. Stop revising. Begin with REVIEW INCOMPLETE and state the unresolved issue.",
                            }
                        marker.touch(mode=0o600)
                        return {
                            "decision": "block",
                            "reason": problem
                            + " Use the unchanged, cleared artifact verbatim or run a new fresh review of the exact edited answer with --turn "
                            + turn
                            + ". Never automatically forward the conversation. If blocked or unavailable, begin with REVIEW INCOMPLETE and state the reason. Do not claim a pass.",
                        }
                    return {}
            except (OSError, ValueError, KeyError, TypeError):
                if not event.get("stop_hook_active"):
                    return {
                        "decision": "block",
                        "reason": "Review receipt unreadable. Report REVIEW INCOMPLETE and do not claim clearance.",
                    }
        if event.get("stop_hook_active"):
            return {}
        if not re.search(
            r"^(?:I(?: have)? )?(?:implemented|fixed|updated|created|completed|shipped|deployed|resolved|done)\b",
            message.strip("* "),
            re.I,
        ):
            return {}
        if re.search(
            r"\b(?:verified|checked|tests?|tested|passed|failed|blocked|unverified|untested|validated|couldn't|could not|did not|not run|evidence|confirmed|unable)\b",
            message,
            re.I,
        ):
            return {}
        return {
            "decision": "block",
            "reason": "Check the result against the request. State the check and outcome or explain what remains unverified. Respect exact output formats and access limits.",
        }
    if kind not in ("PreInvocation", "UserPromptSubmit"):
        return {}
    if kind == "PreInvocation" and event.get("invocationNum", 0) > 0:
        return {}
    turn = state.turn_key(event)
    if turn and kind == "UserPromptSubmit":
        state.pointer(turn).unlink(missing_ok=True)
    prompt = event.get("lastUserInput") or event.get("prompt") or ""
    rules = [
        (
            r"ship|release|deploy|tenant isolation|clinical|production|authorization|rollback|irreversible|destructive|access control|payments?|data loss",
            "Assess actual consequences. Only for high-risk work use the independent review section of agent-review. Never dispatch on keywords alone.",
        ),
        (
            r"migrat\w*|backfill\w*|reconcil\w*|billing|invoice\w*|row counts?|totals?",
            "Apply Level 2. Check source totals and individual records. Report differences.",
        ),
        (
            r"fix\w*|bug|regression|root cause",
            "Reproduce the symptom and test the cause on the actual path.",
        ),
        (
            r"faster|latency|performance|optimi[sz]\w*",
            "Compare equivalent workloads before and after.",
        ),
        (
            r"implement\w*|build|create|update|refactor\w*|review|pr|pull request",
            "Inspect the output and check material claims against source and test results.",
        ),
    ]
    cues = [
        cue
        for pattern, cue in rules
        if re.search(r"\b(?:" + pattern + r")\b", prompt, re.I)
    ]
    if not cues:
        return {}
    note = "Use agent-review only for applicable work within this request. " + " ".join(
        cues
    )
    if turn:
        note += (
            " If Phase 3 applies, include --turn "
            + turn
            + " on every call. Fresh artifact must be your entire exact final response. Any edit requires fresh review again."
        )
    if kind == "PreInvocation":
        return {"injectSteps": [{"systemMessage": {"systemMessage": note}}]}
    return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": note}}


if __name__ == "__main__":
    if sys.argv[1:] == ["hook"]:
        try:
            print(json.dumps(hook(json.load(sys.stdin))))
        except (ValueError, TypeError, AttributeError):
            print("{}")
    elif len(sys.argv) == 3 and sys.argv[1] == "final":
        problem = state.check_answer(Path(sys.argv[2]), sys.stdin.read())
        if problem:
            sys.exit(problem)
        print("Exact fresh answer verified")
    else:
        check(sys.argv[1:])
