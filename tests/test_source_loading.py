"""Unit tests for run-loop source loading (_source_loading.py)."""

import os

from mutate4py._manifest_storage import ManifestLocation
from mutate4py._source_loading import _finalize_source
import pytest


class _CleanScoredRunStub:
    """Stands in for ScoredRun: every named function scored clean in this run."""

    def function_scores(self, function_ids):
        return {
            fid: {"score": {"killed": 1, "survived": 0, "uncovered": 0}, "survivors": [], "accepted": []}
            for fid in function_ids
        }


@pytest.mark.unit
def test_finalize_source_records_the_fresh_digest_of_a_function_scored_in_this_run(tmp_path):
    """A rescored function takes the fresh tests digest handed to _finalize_source (#105)."""
    import json

    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)

    _finalize_source(
        src,
        bak_path,
        ManifestLocation(path=src_path),
        cwd=str(tmp_path),
        scored_run=_CleanScoredRunStub(),
        fresh_digests={"func/f": "digest-of-f"},
    )

    with open(src_path) as f:
        content = f.read()
    manifest_line = [ln for ln in content.splitlines() if ln.startswith("# {")][0]
    (fn,) = json.loads(manifest_line[2:])["functions"]
    assert fn["tests_digest"] == "digest-of-f"


@pytest.mark.unit
def test_finalize_source_embeds_manifest_without_tested_at(tmp_path):
    import json

    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)

    _finalize_source(src, bak_path, ManifestLocation(path=src_path), cwd=str(tmp_path))

    with open(src_path) as f:
        content = f.read()

    assert "mutate4py-manifest-begin" in content
    manifest_line = [ln for ln in content.splitlines() if ln.startswith("# {")][0]
    manifest = json.loads(manifest_line[2:])
    assert "tested_at" not in manifest


@pytest.mark.unit
def test_finalize_source_removes_bak_when_present(tmp_path):
    """_finalize_source removes the .bak file if it exists after writing."""
    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)
    with open(bak_path, "w") as f:
        f.write(src)

    _finalize_source(src, bak_path, ManifestLocation(path=src_path), cwd=str(tmp_path))

    assert not os.path.isfile(bak_path)


@pytest.mark.unit
def test_finalize_source_manifest_is_valid_dict(tmp_path):
    """The embedded manifest is valid JSON dict (not null, not a string)."""
    import json

    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)

    _finalize_source(src, bak_path, ManifestLocation(path=src_path), cwd=str(tmp_path))

    with open(src_path) as f:
        content = f.read()

    manifest_line = [ln for ln in content.splitlines() if ln.startswith("# {")][0]
    manifest = json.loads(manifest_line[2:])
    assert isinstance(manifest, dict)
    assert "functions" in manifest


@pytest.mark.unit
def test_finalize_source_sidecar_writes_manifest_file_not_footer(tmp_path):
    """manifest_file=True => sidecar JSON gets the manifest; source stays footer-free."""
    import json

    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)
    sidecar_path = src_path + ".manifest.json"

    _finalize_source(src, bak_path, ManifestLocation(path=src_path, manifest_file=True), cwd=str(tmp_path))

    with open(src_path) as f:
        content = f.read()
    assert content == src
    assert "mutate4py-manifest-begin" not in content

    with open(sidecar_path) as f:
        sidecar = json.load(f)
    assert "tested_at" not in sidecar
    assert sidecar["functions"][0]["id"] == "func/f"


@pytest.mark.unit
def test_finalize_source_sidecar_removes_bak_when_present(tmp_path):
    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)
    with open(bak_path, "w") as f:
        f.write(src)

    _finalize_source(src, bak_path, ManifestLocation(path=src_path, manifest_file=True), cwd=str(tmp_path))

    assert not os.path.isfile(bak_path)


@pytest.mark.unit
def test_finalize_source_retains_existing_manifest_when_structurally_equal(tmp_path):
    import json

    from mutate4py._manifest import build_manifest

    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(src)

    existing_manifest = build_manifest(src)

    _finalize_source(
        src,
        bak_path,
        ManifestLocation(path=src_path),
        cwd=str(tmp_path),
        existing_manifest=existing_manifest,
    )

    with open(src_path) as f:
        content = f.read()
    manifest_line = [ln for ln in content.splitlines() if ln.startswith("# {")][0]
    manifest = json.loads(manifest_line[2:])
    assert manifest == existing_manifest


@pytest.mark.unit
def test_finalize_source_embeds_a_fresh_manifest_when_existing_manifest_differs(tmp_path):
    import json

    from mutate4py._manifest import build_manifest

    old_src = "def f(a, b):\n    return a > b\n"
    new_src = "def f(a, b):\n    return a >= b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(new_src)

    existing_manifest = build_manifest(old_src)

    _finalize_source(
        new_src,
        bak_path,
        ManifestLocation(path=src_path),
        cwd=str(tmp_path),
        existing_manifest=existing_manifest,
    )

    with open(src_path) as f:
        content = f.read()
    manifest_line = [ln for ln in content.splitlines() if ln.startswith("# {")][0]
    manifest = json.loads(manifest_line[2:])
    assert manifest == build_manifest(new_src)


@pytest.mark.unit
def test_finalize_source_without_write_manifest_restores_the_source_and_keeps_the_sidecar(tmp_path):
    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    bak_path = src_path + ".bak"
    sidecar_path = src_path + ".manifest.json"
    with open(src_path, "w") as f:
        f.write("def f(a, b):\n    return a >= b\n")
    with open(sidecar_path, "w") as f:
        f.write("previous sidecar")

    _finalize_source(
        src,
        bak_path,
        ManifestLocation(path=src_path, manifest_file=True),
        cwd=str(tmp_path),
        write_manifest=False,
    )

    with open(src_path) as f:
        assert f.read() == src
    with open(sidecar_path) as f:
        assert f.read() == "previous sidecar"


def _embedded_footer_run(tmp_path, *, existing_manifest):
    src = "def f(a, b):\n    return a > b\n"
    src_path = str(tmp_path / "f.py")
    with open(src_path, "w") as f:
        f.write("def f(a, b):\n    return a >= b\n")
    _finalize_source(
        src,
        src_path + ".bak",
        ManifestLocation(path=src_path, manifest_file=False),
        cwd=str(tmp_path),
        existing_manifest=existing_manifest,
        write_manifest=False,
    )
    with open(src_path) as f:
        return src, f.read()


@pytest.mark.unit
def test_finalize_source_without_write_manifest_writes_the_previous_footer_back_in_embed_mode(tmp_path):
    from mutate4py._manifest import embed_manifest

    previous = {"schema": 1, "functions": [{"id": "func/f", "hash": "old"}]}

    src, written = _embedded_footer_run(tmp_path, existing_manifest=previous)

    assert written == embed_manifest(src, previous)


@pytest.mark.unit
def test_finalize_source_without_write_manifest_writes_no_footer_in_embed_mode_when_there_was_none(tmp_path):
    src, written = _embedded_footer_run(tmp_path, existing_manifest=None)

    assert written == src


@pytest.mark.unit
def test_apply_digest_changes_adds_the_functions_whose_tests_digest_moved_to_the_changed_set(monkeypatch):
    from mutate4py import _source_loading
    from mutate4py._source_loading import LoadedSource, apply_digest_changes

    monkeypatch.setattr(_source_loading, "functions_with_changed_digest", lambda manifest, fresh: {"func/f"})
    loaded = LoadedSource(
        source="",
        clean_source="",
        existing_manifest=None,
        manifest_exists=True,
        changed_fn_ids={"func/g"},
        all_sites=[],
        changed_count=0,
    )

    apply_digest_changes(loaded, {"func/f": "new"})

    assert loaded.changed_fn_ids == {"func/f", "func/g"}


@pytest.mark.unit
def test_run_setup_fingerprints_the_source_after_the_backup_restore_and_before_any_mutant_is_written(
    tmp_path, monkeypatch
):
    from mutate4py import _source_loading
    from mutate4py._source_loading import _prepare_run_setup

    clean = "def f(a, b):\n    return a > b\n"
    mutant = "def f(a, b):\n    return a >= b\n"
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(mutant)
    with open(src_path + ".bak", "w") as f:
        f.write(clean)
    seen_by_fingerprint = []

    def fingerprint(cwd, pytest_args):
        with open(src_path) as f:
            seen_by_fingerprint.append(f.read())
        return "fp"

    monkeypatch.setattr(_source_loading, "tests_fingerprint", fingerprint)

    _prepare_run_setup(path=src_path, source=mutant, manifest_file=False, cwd=str(tmp_path), pytest_args=[])

    assert seen_by_fingerprint == [clean]
