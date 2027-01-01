"""Manage a personal installation. Run with python3 -I install.py --help."""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import tempfile
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parent
HOME = Path.home()
CONFIG = HOME / ".config/agent-verification"
MANIFEST = CONFIG / "install.json"
SHARING = CONFIG / "sharing.json"
SKILL = REPO / "skills/agent-review"
SHARED = HOME / ".agents/skills/agent-review"
LINKS = {SHARED: SKILL, HOME / ".claude/skills/agent-review": SHARED}
CLIENTS = {
    "codex": (".codex/AGENTS.md", ".codex/hooks.json", "codex"),
    "claude": (".claude/CLAUDE.md", ".claude/settings.json", "claude"),
    "antigravity": (".gemini/GEMINI.md", ".gemini/config/hooks.json", "agy"),
}
START = "<!-- agent-verification begin -->"
END = "<!-- agent-verification end -->"


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if content is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)


def read(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to replace symbolic link {path}")
    return path.read_bytes() if path.exists() else None


def instructions(text, old, new):
    if START in text or END in text:
        if not old or text.count(START) != 1 or text.count(END) != 1 or old not in text:
            raise ValueError(
                "Instruction block conflict. Preserve local edits before continuing."
            )
        return text.replace(old, new)
    return text + new


def hooks(cfg, name, old, new):
    if name == "antigravity":
        key = "agent-verification"
        if key in cfg:
            if not old or cfg[key] != {"PreInvocation": [old]}:
                raise ValueError("Antigravity hook name conflict")
            del cfg[key]
        if new:
            cfg[key] = {"PreInvocation": [new]}
        return
    groups = cfg.setdefault("hooks", {})
    for event in ("UserPromptSubmit", "Stop"):
        entries = groups.setdefault(event, [])
        if not isinstance(entries, list):
            raise ValueError("Expected hook group list")
        positions = [i for i, g in enumerate(entries) if old and g == {"hooks": [old]}]
        if len(positions) > 1:
            raise ValueError("Duplicate personal hook")
        index = positions[0] if positions else len(entries)
        if positions:
            entries.pop(index)
        if new:
            entries.insert(index, {"hooks": [new]})
        if not entries:
            del groups[event]
    if not groups:
        del cfg["hooks"]


def handler(python):
    exe = str(Path(python).absolute())
    if not Path(exe).is_file() or not os.access(exe, os.X_OK):
        raise ValueError("Python must be an executable file")
    target = str(SHARED / "verify.py")
    quoted = (
        '"' + target + '"'
        if not any(ch in target for ch in '"$`\\\n')
        else shlex.quote(target)
    )
    return {
        "type": "command",
        "command": f"{shlex.quote(exe)} -I {quoted} hook",
        "timeout": 5,
    }


def apply(changes, links):
    original = {path: read(path) for path in changes}
    changes = {k: v for k, v in changes.items() if original[k] != v}
    if not changes and not links:
        print("Already up to date")
        return
    backup = (
        CONFIG / "backups" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    )
    backup.mkdir(parents=True)
    for path in changes:
        if original[path] is not None:
            write(backup / path.relative_to(HOME), original[path])
    print("Backup", backup)
    touched = []
    linked = []
    try:
        for path, target in links.items():
            if target:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(target)
            else:
                path.unlink()
            linked.append(path)
        for path, content in changes.items():
            if read(path) != original[path]:
                raise ValueError(f"Concurrent edit to {path}")
            write(path, content)
            touched.append(path)
    except BaseException:
        for path in reversed(touched):
            write(path, original[path])
        for path in reversed(linked):
            if links[path]:
                path.unlink()
            else:
                path.symlink_to(LINKS[path])
        raise


def configure(action, python):
    previous = json.loads(read(MANIFEST) or b"{}")
    if previous and previous.get("checkout") != str(REPO):
        raise ValueError("Run this command from the installed checkout")
    remove = action == "uninstall"
    if not previous and remove:
        print("No managed installation")
        return
    if action == "upgrade" and not previous:
        raise ValueError("Install first")
    links = {}
    for path, target in LINKS.items():
        if path.is_symlink() or path.exists():
            if (
                not previous
                or not path.is_symlink()
                or Path(os.readlink(path)) != target
            ):
                raise ValueError(f"Unmanaged skill at {path}")
            if remove:
                links[path] = None
        elif not remove:
            links[path] = target
    changes = {}
    block = (
        ""
        if remove
        else "\n\n"
        + START
        + "\n"
        + (REPO / "instructions.md").read_text().strip()
        + "\n"
        + END
        + "\n"
    )
    new = None if remove else handler(python or previous.get("python", sys.executable))
    created = previous.get("created", [])
    for name, (rules, settings, _) in CLIENTS.items():
        for relative in (rules, settings):
            path = HOME / relative
            raw = read(path)
            if raw is None and relative not in created:
                created.append(relative)
            if relative == rules:
                result = instructions(
                    (raw or b"").decode(), previous.get("block"), block
                )
                content = result.encode() if result or relative not in created else None
            else:
                cfg = json.loads(raw or b"{}")
                if not isinstance(cfg, dict):
                    raise ValueError(f"Expected JSON object at {path}")
                before = json.dumps(cfg)
                hooks(cfg, name, previous.get("handler"), new)
                if json.dumps(cfg) == before:
                    continue
                content = (
                    (json.dumps(cfg, indent=2, ensure_ascii=False) + "\n").encode()
                    if cfg or relative not in created
                    else None
                )
            if raw is not None or not remove:
                changes[path] = content
    manifest = dict(
        checkout=str(REPO),
        handler=new,
        block=block,
        created=created,
        python=str(Path(python or previous.get("python", sys.executable)).absolute()),
    )
    changes[MANIFEST] = None if remove else json.dumps(manifest, indent=2).encode()
    if remove:
        changes[SHARING] = None
    apply(changes, links)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "install",
            "upgrade",
            "uninstall",
            "enable-sharing",
            "disable-sharing",
            "status",
        ],
    )
    parser.add_argument(
        "--python", help="Absolute path to the Python interpreter for hooks"
    )
    parser.add_argument(
        "--consent",
        action="store_true",
        help="Allow reviewed, shareable briefs to be sent to the other two providers",
    )
    for name in CLIENTS:
        parser.add_argument(
            "--" + name, help="Absolute client executable path for enable-sharing"
        )
    args = parser.parse_args()
    if args.action == "status":
        print(
            "Checkout",
            json.loads(read(MANIFEST) or b"{}").get("checkout", "not installed"),
        )
        print("Cross-provider sharing", "enabled" if SHARING.is_file() else "disabled")
    elif args.action == "disable-sharing":
        SHARING.unlink(missing_ok=True)
    elif args.action == "enable-sharing":
        if not args.consent or not MANIFEST.is_file():
            parser.error(
                "Install first and explicitly pass --consent for cross-provider sharing"
            )
        clients = {}
        for name, (_, _, cli) in CLIENTS.items():
            exe = getattr(args, name) or shutil.which(cli)
            if (
                not exe
                or not Path(exe).is_absolute()
                or not Path(exe).is_file()
                or not os.access(exe, os.X_OK)
            ):
                parser.error(f"Specify the executable with --{name}")
            clients[name] = exe
        write(SHARING, json.dumps(clients, indent=2).encode())
        print("Sharing enabled for reviewed briefs only")
    else:
        configure(args.action, args.python)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, AttributeError) as exc:
        sys.exit(str(exc))
