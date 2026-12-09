"""Manifest storage adapters for the run loop: a sidecar JSON file or the embedded source footer."""

import dataclasses

from mutate4py._manifest import embed_manifest, extract_manifest
from mutate4py._sidecar_io import SIDECAR_SUFFIX, read_json_sidecar, write_json_sidecar

__all__ = [
    "ManifestLocation",
    "read_sidecar_manifest",
    "write_sidecar_manifest",
]


@dataclasses.dataclass(frozen=True)
class ManifestLocation:
    """Where a source file's manifest lives: sidecar JSON alongside it, or an embedded footer."""

    path: str
    manifest_file: bool = False


def _sidecar_path(source_path: str) -> str:
    """Return the sidecar manifest path for a source file: <source_path>.manifest.json."""
    return source_path + SIDECAR_SUFFIX


def read_sidecar_manifest(source_path: str) -> tuple[dict | None, bool]:
    """Read source_path's manifest from its sidecar JSON file; a missing or invalid one gives (None, False)."""
    return read_json_sidecar(_sidecar_path(source_path))


def write_sidecar_manifest(source_path: str, manifest: dict) -> None:
    """Write source_path's manifest to its own sidecar JSON file."""
    write_json_sidecar(_sidecar_path(source_path), manifest)


def _read_existing_manifest(source: str, loc: ManifestLocation) -> tuple[dict | None, bool]:
    """Read the prior manifest from its configured storage (sidecar or in-source footer)."""
    if loc.manifest_file:
        return read_sidecar_manifest(loc.path)
    return extract_manifest(source)


def _write_manifest_output(
    clean_source: str,
    manifest: dict | None,
    loc: ManifestLocation,
    *,
    write_source: bool = True,
    write_manifest: bool = True,
) -> None:
    """Write clean_source and manifest to their configured storage, as one file when they are embedded."""
    if loc.manifest_file:
        if write_source:
            with open(loc.path, "w") as f:
                f.write(clean_source)
        if write_manifest:
            write_sidecar_manifest(loc.path, manifest)
    else:
        with open(loc.path, "w") as f:
            f.write(clean_source if manifest is None else embed_manifest(clean_source, manifest))
