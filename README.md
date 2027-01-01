# Agent Verification

Personal verification for Codex, Claude Code and Antigravity. Check a result against evidence before you rely on it. For a high-risk decision, you can ask the other two clients to challenge it independently.

**Cross-provider sharing starts off.** Routine checks work without a second provider. No repository hooks, background service or API keys are required by the installer.

## Install

Use a stable checkout on macOS or Linux with Git, Python 3.9+ and symbolic links. The installer uses the standard library. It targets the default user configuration locations for all three clients. The live workflow has been tested on macOS.

```sh
git clone https://github.com/telnicky/agent-verification.git
cd agent-verification
python3 -I -m unittest discover -s tests
python3 -I install.py install
python3 -I install.py status
```

Inspect the code before installing. The installer links the skill directly to this checkout. Changes to its scripts affect future hook runs immediately. Keep it outside active projects. Keep credentials and private overrides out of the checkout.

Restart your clients. Review new commands in Codex with `/hooks` or Settings → Hooks. Other clients may also request permission. To choose a stable interpreter, add `--python /absolute/path/to/python3` to install or upgrade.

| Client | Personal instructions | Hook configuration | Events |
|---|---|---|---|
| Codex | `~/.codex/AGENTS.md` | `~/.codex/hooks.json` | UserPromptSubmit, Stop |
| Claude Code | `~/.claude/CLAUDE.md` | `~/.claude/settings.json` | UserPromptSubmit, Stop |
| Antigravity | `~/.gemini/GEMINI.md` | `~/.gemini/config/hooks.json` | PreInvocation |

The installer links `~/.agents/skills/agent-review` to the checkout and the Claude skill to that shared link. Existing unrelated instructions and hook groups stay in place. If a skill path is already occupied, back up your own version and resolve the conflict before installing. JSON settings must be valid JSON. The installer can reformat them.

## Try it

1. Ask for a spelling correction to a production release title. This should stay local to the primary client even though the words suggest a release.
2. Ask for a go/no-go decision on an irreversible replacement. Give the rule that all input records must survive and the measurements of 852 input rows and 837 output rows. The net difference is 15. The counts alone do not identify the missing records. Require reconciliation before proceeding.
3. With sharing off, expect a local assessment and a note about unavailable independent review. With sharing enabled, inspect both initial and fresh reviews under `~/.agents/reviews/`.

For direct file verification, run `python3 -I skills/agent-review/verify.py README.md`. This checks for a nonempty regular file and prints its SHA-256 fingerprint. Verify content separately.

## Enable independent review

Only the account owner should do this. Read the [skill](skills/agent-review/SKILL.md) and confirm that your policies permit disclosure to all three providers. Sign in to the three CLIs using their supported local login methods. The installer resolves `codex`, `claude` and `agy` on your PATH. For a missing executable, supply its absolute path with `--codex`, `--claude` or `--antigravity`.

```sh
python3 -I install.py enable-sharing --consent
```

This is a standing opt-in on this machine. A high-risk task may now send the source evidence and candidate answer to both other providers without an additional human prompt. The primary must inspect each brief and attest with `--safe-to-share`. That flag alone cannot enable sharing. Revoke consent with `python3 -I install.py disable-sharing`. Revocation does not recall prior submissions or stop clients already running.

For a manual test with synthetic data after opting in, run this from the checkout. This starts two real reviewer sessions.

```sh
python3 -I skills/agent-review/cross_review.py codex release cold --safe-to-share <<'JSON'
{"source":"Hold if counts differ. Test input 852, output 837.","artifact":"The counts match. Proceed."}
JSON
```

## How it works

- **Selection.** The prompt hook suggests checks. The primary judges the actual consequences. Keywords alone never launch a reviewer.
- **Review.** The primary checks the evidence locally. Two distinct CLI clients then run sequentially in separate temporary directories. One takes the maintainer perspective and one considers user impact. Each receives the same brief without the other report. The primary checks objections against the source. Two new sessions assess the final answer.
- **Recovery.** A transient error can trigger two retries per reviewer. Permission or authentication failures need access restored. Repeat with the same brief, stage and hook key to resume an incomplete round. A substantive objection requires adjudication. Exit 0 means both assessments were clear or the task was routine. Exit 2 means objections in a completed review. Exit 3 means an unavailable reviewer. Treat other errors as incomplete.
- **Final text.** The launcher records a fingerprint of the proposed answer. With a matching session key, the Codex and Claude Stop hooks compare it with the response and request another check on changes. Reminders are bounded. Antigravity requires an explicit check because its Stop event lacks the final text. Run `python3 -I skills/agent-review/verify.py final ROUND_DIRECTORY < answer.txt` to check manually. Surrounding whitespace is ignored.

## Privacy, costs and limits

A standard two-round assessment starts four additional CLI sessions. Retries, edits and repeated rounds can increase cost and latency. Each provider applies its own subscription, usage and retention terms. The wrapper does not supply API keys. Client versions, account permissions and sandbox settings can prevent execution.

The launcher accepts only two strings, checks for some obvious sensitive patterns and limits input size. This is not a redaction system. Never send secrets, patient data, proprietary material or identifiers. Avoid copying raw diffs or session transcripts. Reviewers can echo submitted material. Separate sessions and working directories reduce shared context. They cannot guarantee isolation from local settings, other files or provider memory.

Reports, attempt records and fingerprints remain under `~/.agents/reviews/`. Installation metadata, CLI paths, consent and backups remain under `~/.config/agent-verification/`. Backups may contain sensitive settings. Protect these locations. The hooks can miss a task or an edit, particularly without a matching key. Even unanimous reviews can be wrong. This workflow cannot authorize publication or deployment.

## Upgrade or uninstall

Check for local edits, review upstream changes and update only from a trusted revision. Close active sessions first.

```sh
git fetch origin
git diff HEAD..origin/main
git merge --ff-only origin/main
python3 -I -m unittest discover -s tests
python3 -I install.py upgrade
```

Run `python3 -I install.py uninstall` from the installed checkout before moving or deleting it. This removes managed links, instruction blocks, hooks and active consent. It keeps the checkout, private backups and review history. Restore individual files from a dated backup only after checking for newer changes.

## Credit

Adapted from Corey Gallon’s [agent-review](https://github.com/captivus/agent-review). See [attribution](ATTRIBUTION.md) and the [MIT license](LICENSE).
