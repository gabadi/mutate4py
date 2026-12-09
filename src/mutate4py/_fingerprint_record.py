import hashlib
import json
import os
from collections.abc import Iterable

from mutate4py._sidecar_io import read_json_sidecar, write_json_sidecar
from mutate4py._state_folder import ensure_state_folder, state_folder

__all__ = ["manifest_sha256", "proven_fingerprint", "record_fingerprints"]

_RECORD_NAME = "fingerprints.json"


def manifest_sha256(manifest: dict) -> str:
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _target_key(cwd: str, target_path: str) -> str:
    return os.path.relpath(os.path.abspath(target_path), os.path.abspath(cwd))


def _record_path(cwd: str) -> str:
    return os.path.join(state_folder(cwd), _RECORD_NAME)


def _targets(cwd: str) -> dict:
    data, ok = read_json_sidecar(_record_path(cwd))
    if not ok or not isinstance(data.get("targets"), dict):
        return {}
    return data["targets"]


def proven_fingerprint(cwd: str, target_path: str, manifest: dict) -> str | None:
    entry = _targets(cwd).get(_target_key(cwd, target_path))
    if not isinstance(entry, dict) or entry.get("manifest_sha256") != manifest_sha256(manifest):
        return None
    fingerprint = entry.get("fingerprint")
    return fingerprint if isinstance(fingerprint, str) else None


def record_fingerprints(cwd: str, fingerprint: str, written: Iterable[tuple[str, dict]]) -> None:
    targets = _targets(cwd)
    for target_path, manifest in written:
        targets[_target_key(cwd, target_path)] = {
            "fingerprint": fingerprint,
            "manifest_sha256": manifest_sha256(manifest),
        }
    ensure_state_folder(cwd)
    write_json_sidecar(_record_path(cwd), {"targets": targets})
