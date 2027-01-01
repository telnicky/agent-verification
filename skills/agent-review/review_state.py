import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path.home() / ".agents/reviews"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def turn_key(event):
    identity = event.get("session_id") or event.get("conversationId")
    return digest(str(identity))[:20] if identity else None


def pointer(turn):
    if not re.fullmatch("[0-9a-f]{20}", turn):
        raise ValueError("Invalid review key")
    return ROOT / (".current-" + turn)


def save(path, data):
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
        json.dump(data, temp, indent=2)
        temp.write("\n")
    os.replace(temp.name, path)


def current(turn):
    if not turn or not pointer(turn).exists():
        return None
    folder = pointer(turn).read_text().strip()
    if not re.fullmatch("(cold|fresh)-[a-z0-9_]{8}", folder):
        raise ValueError("Invalid review folder")
    return ROOT / folder


def check_answer(folder, answer):
    receipt = json.loads((folder / "receipt.json").read_text())
    if receipt["stage"] != "fresh" or receipt["status"] != 0:
        return "The latest review is incomplete or has objections."
    if digest(answer.strip()) != receipt["artifact"]:
        return "The answer differs from the text sent to the fresh reviewers."
    return None
