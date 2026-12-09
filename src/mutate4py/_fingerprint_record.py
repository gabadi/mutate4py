"""The Fingerprint record: the tests fingerprint each target's Manifest was last scored under (design 89 §5b, #135).

The record is local state, not part of the committed Manifest. It lives at `<cwd>/.mutate4py/fingerprints.json`
with one entry per target, keyed by the target's path relative to cwd. An entry holds the fingerprint and the
SHA-256 of the Manifest written for that target, so a Manifest that changed since (a hand edit, a branch switch)
proves nothing. A missing, unreadable or malformed record proves nothing either. Creating the folder also writes
a `.gitignore` holding `*`, so the folder never shows in `git status`.
"""

import hashlib
import json
import os
from collections.abc import Iterable

from mutate4py._sidecar_io import read_json_sidecar, write_json_sidecar

__all__ = ["manifest_sha256", "proven_fingerprint", "record_fingerprints"]

_FOLDER = ".mutate4py"
_RECORD_NAME = "fingerprints.json"
_GITIGNORE = "*\n"


def manifest_sha256(manifest: dict) -> str:
    """SHA-256 of the Manifest's canonical JSON, so key order and whitespace never change it."""
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _target_key(cwd: str, target_path: str) -> str:
    return os.path.relpath(os.path.abspath(target_path), os.path.abspath(cwd))


def _record_path(cwd: str) -> str:
    return os.path.join(cwd, _FOLDER, _RECORD_NAME)


def _targets(cwd: str) -> dict:
    """Every entry of the record; an absent, unreadable or misshapen record holds none."""
    data, ok = read_json_sidecar(_record_path(cwd))
    if not ok or not isinstance(data.get("targets"), dict):
        return {}
    return data["targets"]


def proven_fingerprint(cwd: str, target_path: str, manifest: dict) -> str | None:
    """The fingerprint the record proves for target_path's Manifest, or None when nothing is proven.

    Nothing is proven when the record has no entry for the target, the entry is malformed, or its Manifest hash
    differs from the Manifest given (the one on disk).
    """
    entry = _targets(cwd).get(_target_key(cwd, target_path))
    if not isinstance(entry, dict) or entry.get("manifest_sha256") != manifest_sha256(manifest):
        return None
    fingerprint = entry.get("fingerprint")
    return fingerprint if isinstance(fingerprint, str) else None


def record_fingerprints(cwd: str, fingerprint: str, written: Iterable[tuple[str, dict]]) -> None:
    """Record fingerprint for every (target_path, manifest) written, keeping the other targets' entries."""
    targets = _targets(cwd)
    for target_path, manifest in written:
        targets[_target_key(cwd, target_path)] = {
            "fingerprint": fingerprint,
            "manifest_sha256": manifest_sha256(manifest),
        }
    folder = os.path.join(cwd, _FOLDER)
    if not os.path.isdir(folder):
        os.makedirs(folder)
        with open(os.path.join(folder, ".gitignore"), "w") as f:
            f.write(_GITIGNORE)
    write_json_sidecar(_record_path(cwd), {"targets": targets})
