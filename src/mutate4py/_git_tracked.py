"""The git paths under a rootdir that are tracked or not git-ignored, read when a Measurement session ends."""

import os
import subprocess

__all__ = ["tracked_files"]


def tracked_files(rootdir: str) -> frozenset[str] | None:
    """The git paths under rootdir that are tracked or not git-ignored, relative to it; None outside git."""
    try:
        listed = subprocess.run(
            ["git", "-C", rootdir, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if listed.returncode != 0:
        return None
    return frozenset(path for path in os.fsdecode(listed.stdout).split("\0") if path)
