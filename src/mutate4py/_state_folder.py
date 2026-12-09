"""The `.mutate4py/` state folder: the local state a run keeps in the target project (the Fingerprint record, the
fork server's scratch directory, the parallel run's Worker trees). It never belongs in git.

Every path that creates or writes into the folder calls `ensure_state_folder`, which also writes the folder's
self-ignoring `.gitignore` (`*`) when that file is missing. So the folder stays out of `git status` whichever path a
run takes first, including a folder an earlier run left without one.
"""

import os

__all__ = ["ensure_state_folder", "state_folder"]

_FOLDER = ".mutate4py"
_GITIGNORE = "*\n"


def state_folder(cwd: str) -> str:
    """The folder's path under cwd. Names the folder without touching the disk, so a read creates nothing."""
    return os.path.join(cwd, _FOLDER)


def ensure_state_folder(cwd: str) -> str:
    """Create the folder under cwd when missing, write its `.gitignore` when missing, and return the folder's path.

    An existing `.gitignore` is left as it is.
    """
    folder = state_folder(cwd)
    os.makedirs(folder, exist_ok=True)
    gitignore = os.path.join(folder, ".gitignore")
    if not os.path.exists(gitignore):
        with open(gitignore, "w") as f:
            f.write(_GITIGNORE)
    return folder
