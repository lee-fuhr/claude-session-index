"""Work out where a session was opened and whether it can still be resumed."""

import json
import os
import re
import shlex
import sys
from functools import lru_cache
from pathlib import Path

try:
    from . import config
except ImportError:
    import config


def _encode(path: str) -> str:
    """Encode a path the way Claude Code names its project folders."""
    return re.sub(r"[^a-zA-Z0-9]", "-", path)


@lru_cache(maxsize=1)
def _history_paths() -> dict:
    """Map project folder name -> real path, from Claude Code's prompt history."""
    paths = {}
    history = config.get_projects_dir().parent / "history.jsonl"
    try:
        with open(history, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    project = json.loads(line).get("project")
                except (ValueError, AttributeError):
                    continue
                if isinstance(project, str) and project:
                    paths.setdefault(_encode(project), project)
    except OSError:
        pass
    return paths


def _path_from_transcript(transcript: Path, folder: str):
    """Return the recorded cwd that matches the transcript's project folder."""
    try:
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"cwd"' not in line:
                    continue
                try:
                    cwd = json.loads(line).get("cwd")
                except (ValueError, AttributeError):
                    continue
                if isinstance(cwd, str) and _encode(cwd) == folder:
                    return cwd
    except OSError:
        pass
    return None


@lru_cache(maxsize=None)
def _path_from_disk(folder: str):
    """Find an existing directory whose encoded path is `folder`, if only one is."""
    found = []

    def walk(base: str):
        prefix = _encode(base).rstrip("-") + "-"
        try:
            entries = list(os.scandir(base))
        except OSError:
            return
        for entry in entries:
            encoded = prefix + _encode(entry.name)
            if folder != encoded and not folder.startswith(encoded + "-"):
                continue
            try:
                if not entry.is_dir():
                    continue
            except OSError:
                continue
            if folder == encoded:
                found.append(entry.path)
            else:
                walk(entry.path)

    walk("/")
    return found[0] if len(found) == 1 else None


def find_transcript(session_id: str, file_path: str = None):
    """Return the transcript's current path, or None if it no longer exists."""
    if file_path and Path(file_path).is_file():
        return Path(file_path)
    return next(config.get_projects_dir().glob(f"*/{session_id}.jsonl"), None)


def location_lines(session: dict) -> list[str]:
    """Path and resume lines for a session. Needs session_id and file_path."""
    session_id = session["session_id"]
    file_path = session.get("file_path")
    transcript = find_transcript(session_id, file_path)
    source = transcript or (Path(file_path) if file_path else None)
    folder = source.parent.name if source else ""

    path = None
    if transcript:
        path = _path_from_transcript(transcript, folder)
    path = path or _history_paths().get(folder) or _path_from_disk(folder)

    lines = [f"📁 {path}" if path else f"📁 {folder or 'unknown'} (exact path unknown)"]
    problem = None
    if not transcript:
        problem = "can't resume: transcript no longer on disk"
    elif path and not Path(path).is_dir():
        problem = "can't resume from here: folder no longer exists"

    if problem:
        text = f"✗ {problem}"
        if sys.stdout.isatty():
            text = f"\033[0;31m{text}\033[0m"
        lines.append(text)
    elif path:
        lines.append(f"→ cd {shlex.quote(path)} && claude --resume {session_id}")
    else:
        lines.append(f"→ claude --resume {session_id}")
    return lines
