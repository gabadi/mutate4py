import dataclasses
import os
import shlex

from mutate4py._equivalent import marker_lines
from mutate4py._manifest import (
    build_manifest,
    extract_manifest,
    functions_with_unmarked_acceptances,
    is_unscored,
    source_sha256,
    strip_manifest,
)
from mutate4py._fingerprint_record import proven_fingerprint
from mutate4py._manifest_storage import read_sidecar_manifest
from mutate4py._tests_fingerprint import TargetFacts, can_skip_measurement, tests_fingerprint


@dataclasses.dataclass(frozen=True)
class _Reading:
    """One target's stored Manifest and the facts the skip decision reads from it."""

    manifest: dict
    facts: TargetFacts


def _facts_for(manifest: dict, clean: str, fingerprint: str | None) -> TargetFacts:
    current = build_manifest(clean)
    return TargetFacts(
        proven_fingerprint=fingerprint,
        source_unchanged=manifest.get("source_sha256") == source_sha256(clean),
        fully_scored=not is_unscored(manifest)
        and all(fn.get("tests_digest") is not None for fn in manifest["functions"]),
        accepted_markers_intact=not functions_with_unmarked_acceptances(manifest, current, marker_lines(clean)),
    )


def _read_target(path: str, *, manifest_file: bool, cwd: str) -> _Reading | None:
    if os.path.isfile(path + ".bak"):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        if manifest_file:
            manifest, _ = read_sidecar_manifest(path)
        else:
            manifest, _ = extract_manifest(source)
        if manifest is None:
            return None
        fingerprint = proven_fingerprint(cwd, path, manifest)
        return _Reading(manifest, _facts_for(manifest, strip_manifest(source), fingerprint))
    except (OSError, UnicodeDecodeError, SyntaxError):
        return None


def skipped_manifests(
    files: list[str],
    pytest_args: list[str],
    cwd: str,
    *,
    manifest_file: bool,
) -> list[dict] | None:
    readings: list[_Reading] = []
    for path in files:
        reading = _read_target(path, manifest_file=manifest_file, cwd=cwd)
        if reading is None:
            return None
        readings.append(reading)
    fresh = tests_fingerprint(cwd, shlex.join(pytest_args))
    if not can_skip_measurement([r.facts for r in readings], fresh):
        return None
    return [r.manifest for r in readings]
