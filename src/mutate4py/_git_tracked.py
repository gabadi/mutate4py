"""The git index paths under a rootdir, read once when a Measurement session ends."""

import os
import subprocess

__all__ = ["tracked_files"]


def tracked_files(rootdir: str) -> frozenset[str] | None:
    """The git index paths under rootdir, relative to it; None when rootdir is not inside a git repository."""
    try:
        listed = subprocess.run(["git", "-C", rootdir, "ls-files", "-z"], capture_output=True, check=False)
    except OSError:
        return None
    if listed.returncode != 0:
        return None
    return frozenset(path for path in os.fsdecode(listed.stdout).split("\0") if path)
