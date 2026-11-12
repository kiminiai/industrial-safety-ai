"""Identify a clean Git checkout at process startup, including linked worktrees."""
from functools import lru_cache
from pathlib import Path
import re
import subprocess


def checkout_commit(folder):
    def git(*args):
        return subprocess.run(
            ['git', '--no-optional-locks', '-C', str(folder), *args],
            capture_output=True, text=True, errors='replace', timeout=8, check=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        ).stdout.strip()
    try:
        head = git('rev-parse', '--verify', 'HEAD')
        if not re.fullmatch(r'[0-9a-f]{40,64}', head) or git('status', '--porcelain', '--untracked-files=normal'):
            return None
        return head if git('rev-parse', '--verify', 'HEAD') == head else None
    except (OSError, subprocess.SubprocessError):
        return None


@lru_cache(maxsize=1)
def running_commit():
    return checkout_commit(Path(__file__).resolve().parents[1])
