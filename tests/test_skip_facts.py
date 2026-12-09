"""Unit tests for _skip_facts.py (design 89 §5b): the stored Manifests an invocation reads to decide its skip.

The fingerprint a skip compares is the one the Fingerprint record proves for each target's Manifest (#135 part B),
so a scored target here is a Manifest plus the record entry a completed scored run would have written.
"""

import copy
from pathlib import Path

import pytest

from mutate4py._fingerprint_record import record_fingerprints
from mutate4py._manifest import build_manifest, embed_manifest, reconcile_manifest
from mutate4py._manifest_storage import write_sidecar_manifest
from mutate4py._skip_facts import skipped_manifests
from mutate4py._tests_fingerprint import tests_fingerprint as fingerprint_of


SRC = "def f(a, b):\n    return a > b\n\n\ndef g(x):\n    return x + 1\n"

_CLEAN = {"score": {"killed": 1, "survived": 0, "uncovered": 0}, "survivors": [], "accepted": []}
_SCORES = {"func/f": _CLEAN, "func/g": _CLEAN}
_DIGESTS = {"func/f": "digest-f", "func/g": "digest-g"}


def _project(root: Path) -> None:
    (root / "tests").mkdir()
    (root / "tests" / "test_a.py").write_text("def test_a():\n    assert True\n")


def _embed_scored(path: Path, fingerprint: str, *, scores=_SCORES, digests=_DIGESTS, sidecar=False) -> str:
    """Write a scored Manifest for a plain target, and the record entry a completed scored run writes for it."""
    source = path.read_text()
    manifest = reconcile_manifest(None, build_manifest(source), scores, fresh_digests=digests)
    if sidecar:
        write_sidecar_manifest(str(path), manifest)
    else:
        path.write_text(embed_manifest(source, manifest))
    record_fingerprints(str(path.parent), fingerprint, [(str(path), manifest)])
    return str(path)


def _scored_target(root: Path, name: str = "f.py", **kwargs) -> str:
    """A target as a scored run leaves it: the plain body is written first, so the fingerprint sees it."""
    path = root / name
    path.write_text(SRC)
    return _embed_scored(path, fingerprint_of(str(root), ""), **kwargs)


def _skip(paths, root, *, manifest_file=False):
    return skipped_manifests(paths, [], str(root), manifest_file=manifest_file)


@pytest.mark.unit
def test_a_complete_unchanged_manifest_with_the_fresh_fingerprint_lets_the_run_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path)

    assert _skip([path], tmp_path) is not None


@pytest.mark.unit
def test_the_sidecar_manifest_of_a_scored_target_lets_the_run_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path, sidecar=True)

    assert _skip([path], tmp_path, manifest_file=True) is not None


@pytest.mark.unit
def test_an_invocation_with_no_targets_never_skips(tmp_path):
    _project(tmp_path)

    assert _skip([], tmp_path) is None


@pytest.mark.unit
def test_a_target_without_a_manifest_blocks_the_skip(tmp_path):
    _project(tmp_path)
    (tmp_path / "f.py").write_text(SRC)

    assert _skip([str(tmp_path / "f.py")], tmp_path) is None


@pytest.mark.unit
def test_a_manifest_with_no_fingerprint_record_never_skips(tmp_path):
    """A fresh clone or CI checkout has the committed Manifests but no record: one Measurement runs."""
    _project(tmp_path)
    path = _scored_target(tmp_path)
    (tmp_path / ".mutate4py" / "fingerprints.json").unlink()

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_a_manifest_that_differs_from_its_recorded_hash_blocks_the_skip(tmp_path):
    """A hand edit or a branch switch changes the Manifest on disk; the record no longer proves it."""
    _project(tmp_path)
    path = _scored_target(tmp_path)
    target = Path(path)
    edited = copy.deepcopy(build_manifest(SRC))
    edited["functions"][0]["score"] = {"killed": 0, "survived": 1, "uncovered": 0}
    target.write_text(embed_manifest(SRC, reconcile_manifest(None, edited, _SCORES)))

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
@pytest.mark.parametrize("content", ["not json", "[]", '{"targets": "nope"}'])
def test_a_malformed_fingerprint_record_blocks_the_skip(tmp_path, content):
    _project(tmp_path)
    path = _scored_target(tmp_path)
    (tmp_path / ".mutate4py" / "fingerprints.json").write_text(content)

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_a_target_scored_under_an_older_fingerprint_does_not_skip_on_a_newer_one(tmp_path):
    """a.py is scored, then the tests change and b.py is scored; a.py keeps its own entry and must not skip on b's."""
    _project(tmp_path)
    first = _scored_target(tmp_path, "a.py")
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    assert 1 == 1\n")
    second = _scored_target(tmp_path, "b.py")

    assert _skip([first], tmp_path) is None
    assert _skip([second], tmp_path) is not None


@pytest.mark.unit
def test_a_function_without_a_score_blocks_the_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path, scores={"func/f": _CLEAN})

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_a_function_without_a_tests_digest_blocks_the_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path, digests={"func/f": "digest-f"})

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_an_accepted_survivor_whose_marker_is_missing_blocks_the_skip(tmp_path):
    _project(tmp_path)
    accepted = copy.deepcopy(_SCORES)
    accepted["func/f"] = {
        "score": {"killed": 0, "survived": 1, "uncovered": 0},
        "survivors": [],
        "accepted": [{"line": 2, "desc": "a > b -> a >= b", "reason": "equivalent here"}],
    }
    path = _scored_target(tmp_path, scores=accepted)

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_an_edited_body_blocks_the_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path)
    target = Path(path)
    target.write_text(target.read_text().replace("a > b", "a >= b", 1))

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_an_unparseable_body_blocks_the_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path)
    target = Path(path)
    target.write_text(target.read_text().replace("return a > b", "return a > (", 1))

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_a_leftover_backup_blocks_the_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path)
    (tmp_path / "f.py.bak").write_text(SRC)

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_a_changed_test_file_blocks_the_skip(tmp_path):
    _project(tmp_path)
    path = _scored_target(tmp_path)
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    assert 1 == 1\n")

    assert _skip([path], tmp_path) is None


@pytest.mark.unit
def test_one_unskippable_target_blocks_the_skip_for_the_whole_batch(tmp_path):
    _project(tmp_path)
    scored = _scored_target(tmp_path, "scored.py")
    (tmp_path / "plain.py").write_text(SRC)

    assert _skip([scored, str(tmp_path / "plain.py")], tmp_path) is None


@pytest.mark.unit
def test_a_batch_of_scored_targets_returns_every_manifest(tmp_path):
    _project(tmp_path)
    first, second = tmp_path / "first.py", tmp_path / "second.py"
    first.write_text(SRC)
    second.write_text(SRC)
    fingerprint = fingerprint_of(str(tmp_path), "")
    paths = [_embed_scored(first, fingerprint), _embed_scored(second, fingerprint)]

    manifests = _skip(paths, tmp_path)

    assert manifests is not None
    assert len(manifests) == 2
