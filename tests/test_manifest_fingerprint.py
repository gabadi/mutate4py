import json

import pytest

from mutate4py._fingerprint_record import proven_fingerprint
from mutate4py._manifest import build_manifest
from mutate4py._manifest import extract_manifest
from mutate4py._manifest import reconcile_manifest
from mutate4py._manifest_modes import check_manifest
from mutate4py._manifest_modes import update_manifest
from mutate4py._manifest_storage import ManifestLocation
from mutate4py._manifest_storage import write_sidecar_manifest
from mutate4py._source_loading import _finalize_source
from mutate4py._source_loading import _prepare_run_setup

SRC = "def f(a, b):\n    return a > b\n\n\ndef g(x):\n    return x + 1\n"

_SCORES = {
    "func/f": {
        "score": {"killed": 0, "survived": 1, "uncovered": 0},
        "survivors": [{"line": 2, "desc": "a > b -> a >= b"}],
        "accepted": [],
    },
    "func/g": {
        "score": {"killed": 1, "survived": 0, "uncovered": 0},
        "survivors": [],
        "accepted": [],
    },
}


@pytest.mark.unit
def test_a_scored_reconcile_never_writes_a_tests_fingerprint_into_the_manifest():
    result = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest

    assert "tests_fingerprint" not in result
    assert result["functions"][0]["score"] == _SCORES["func/f"]["score"]


@pytest.mark.unit
def test_an_unchanged_manifest_reports_no_change():
    existing = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest

    _, changed = reconcile_manifest(existing, build_manifest(SRC), _SCORES)

    assert not changed


@pytest.mark.unit
def test_a_stored_tests_fingerprint_is_dropped_by_the_first_reconcile_only():
    existing = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest
    existing["tests_fingerprint"] = "fp-old"

    first, first_changed = reconcile_manifest(existing, build_manifest(SRC), _SCORES)
    _, second_changed = reconcile_manifest(first, build_manifest(SRC), _SCORES)

    assert "tests_fingerprint" not in first
    assert first_changed
    assert not second_changed


@pytest.mark.unit
def test_a_stored_tested_at_and_tests_fingerprint_are_both_dropped_together():
    existing = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest
    existing.update(tested_at="2026-01-01T00:00:00Z", tests_fingerprint="fp-old")

    result = reconcile_manifest(existing, build_manifest(SRC), _SCORES).manifest

    assert "tested_at" not in result
    assert "tests_fingerprint" not in result


class _CompletedRunStub:
    """Stands in for ScoredRun: every named function scored clean in a run that completed."""

    def function_scores(self, function_ids):
        return {
            fid: {"score": {"killed": 1, "survived": 0, "uncovered": 0}, "survivors": [], "accepted": []}
            for fid in function_ids
        }


def _embedded_manifest(path):
    with open(path) as f:
        manifest, _ = extract_manifest(f.read())
    return manifest


@pytest.mark.unit
def test_finalize_source_records_the_fingerprint_of_a_completed_scored_run(tmp_path):
    src_path = str(tmp_path / "f.py")
    with open(src_path, "w") as f:
        f.write(SRC)

    _finalize_source(
        SRC,
        src_path + ".bak",
        ManifestLocation(path=src_path),
        scored_run=_CompletedRunStub(),
        fingerprint="fp-new",
        cwd=str(tmp_path),
    )

    assert proven_fingerprint(str(tmp_path), src_path, _embedded_manifest(src_path)) == "fp-new"


@pytest.mark.unit
def test_finalize_source_of_an_unscored_run_records_no_fingerprint(tmp_path):
    src_path = str(tmp_path / "f.py")
    with open(src_path, "w") as f:
        f.write(SRC)
    existing = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest

    _finalize_source(
        SRC,
        src_path + ".bak",
        ManifestLocation(path=src_path),
        existing_manifest=existing,
        scored_run=None,
        fingerprint="fp-new",
        cwd=str(tmp_path),
    )

    assert proven_fingerprint(str(tmp_path), src_path, _embedded_manifest(src_path)) is None


class _ScoredNothingStub:
    """Stands in for ScoredRun in a run that completed but wrote no score block: every function was skipped."""

    def function_scores(self, function_ids):
        return {}


@pytest.mark.unit
def test_finalize_source_of_a_run_that_scored_nothing_still_records_its_fingerprint(tmp_path):
    src_path = str(tmp_path / "f.py")
    with open(src_path, "w") as f:
        f.write(SRC)
    existing = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest

    written = _finalize_source(
        SRC,
        src_path + ".bak",
        ManifestLocation(path=src_path),
        existing_manifest=existing,
        scored_run=_ScoredNothingStub(),
        fingerprint="fp-new",
        cwd=str(tmp_path),
    )

    assert written == existing
    assert proven_fingerprint(str(tmp_path), src_path, _embedded_manifest(src_path)) == "fp-new"


@pytest.mark.unit
def test_run_setup_fingerprints_the_tests_the_run_will_measure(tmp_path):
    (tmp_path / "tests").mkdir()
    test_file = tmp_path / "tests" / "test_calc.py"
    test_file.write_text("def test_f():\n    assert True\n")
    src_path = str(tmp_path / "f.py")
    with open(src_path, "w") as f:
        f.write(SRC)

    first = _prepare_run_setup(
        path=src_path, source=SRC, manifest_file=False, cwd=str(tmp_path), pytest_args=["tests"]
    ).fingerprint
    test_file.write_text("def test_f():\n    assert 1 == 1\n")
    second = _prepare_run_setup(
        path=src_path, source=SRC, manifest_file=False, cwd=str(tmp_path), pytest_args=["tests"]
    ).fingerprint

    assert first != second


@pytest.mark.unit
def test_update_manifest_drops_a_stored_tests_fingerprint_once(tmp_path):
    src_path = str(tmp_path / "f.py")
    (tmp_path / "f.py").write_text(SRC)
    stored = reconcile_manifest(None, build_manifest(SRC), _SCORES).manifest
    stored["tests_fingerprint"] = "fp-old"
    write_sidecar_manifest(src_path, stored)

    assert update_manifest(path=src_path, source=SRC, manifest_file=True) == 0

    with open(src_path + ".manifest.json") as f:
        rewritten = json.load(f)
    assert "tests_fingerprint" not in rewritten
    assert rewritten["functions"][0]["score"] == _SCORES["func/f"]["score"]


@pytest.mark.unit
@pytest.mark.parametrize("stored", [None, "fp-old"])
def test_check_manifest_passes_an_unchanged_source_whatever_the_stored_fingerprint(tmp_path, stored):
    src_path = str(tmp_path / "f.py")
    manifest = build_manifest(SRC)
    if stored is not None:
        manifest["tests_fingerprint"] = stored
    write_sidecar_manifest(src_path, manifest)

    assert check_manifest(path=src_path, source=SRC, manifest_file=True) == 0
