import os

__all__ = ["ensure_state_folder", "state_folder"]

_FOLDER = ".mutate4py"
_GITIGNORE = "*\n"


def state_folder(cwd: str) -> str:
    return os.path.join(cwd, _FOLDER)


def ensure_state_folder(cwd: str) -> str:
    folder = state_folder(cwd)
    os.makedirs(folder, exist_ok=True)
    gitignore = os.path.join(folder, ".gitignore")
    if not os.path.exists(gitignore):
        with open(gitignore, "w") as f:
            f.write(_GITIGNORE)
    return folder
