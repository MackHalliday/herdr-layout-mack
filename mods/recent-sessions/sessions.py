"""Print the newest Copilot and Claude sessions as JSON: sessions.py [count]."""

import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()


def copilot_sessions():
    for meta in HOME.glob(".copilot/session-state/*/workspace.yaml"):
        folder = meta.parent
        events = folder / "events.jsonl"
        if not events.exists():
            continue
        fields = dict(re.findall(r"^(id|cwd|name): *(.+)$", meta.read_text(errors="replace"), re.M))
        if "name" not in fields:
            continue
        yield events.stat().st_mtime, lambda f=fields, d=folder: {
            "tool": "copilot",
            "id": d.name,
            "title": f["name"].strip().strip("\"'"),
            "cwd": f.get("cwd", str(HOME)),
            "open": any(alive(lock) for lock in d.glob("inuse.*.lock")),
        }


def alive(lock):
    try:
        os.kill(int(lock.name.split(".")[1]), 0)
        return True
    except (OSError, ValueError):
        return False


def claude_sessions():
    for path in HOME.glob(".claude/projects/*/*.jsonl"):
        if not path.name.startswith("agent-"):
            yield path.stat().st_mtime, lambda p=path: claude_details(p)


def claude_details(path):
    cwd = named = generated = prompt = None
    with path.open(errors="replace") as lines:
        for line in lines:
            # Transcripts can be large: only parse the lines that matter.
            if not ('"cwd"' in line and cwd is None) and '-title"' not in line and not ('"type":"user"' in line and prompt is None):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            cwd = cwd or row.get("cwd")
            named = row.get("customTitle") or named
            generated = row.get("aiTitle") or generated
            if prompt is None and row.get("type") == "user" and not row.get("isMeta") and not row.get("isSidechain"):
                content = row.get("message", {}).get("content")
                if isinstance(content, list):
                    content = next((c.get("text") for c in content if c.get("type") == "text"), None)
                if content and not content.startswith("<"):
                    prompt = " ".join(content.split())[:80]
    title = named or generated or prompt
    if not title or not cwd:
        return None
    return {"tool": "claude", "id": path.stem, "title": title, "cwd": cwd, "open": False}


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    found = sorted([*copilot_sessions(), *claude_sessions()], key=lambda s: s[0], reverse=True)
    out = []
    for updated, details in found:
        try:
            session = details()
        except OSError:
            continue
        if not session:
            continue
        session["updated"] = int(updated * 1000)
        if not os.path.isdir(session["cwd"]):
            # Claude only finds a session from its own folder.
            if session["tool"] == "claude":
                continue
            session["missing"] = True
        out.append(session)
        if len(out) == count:
            break
    print(json.dumps(out))


if __name__ == "__main__":
    main()
