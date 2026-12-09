"""Unit tests for the Fingerprint record (#135 part B): the proof a Manifest was scored under a fingerprint.

The record lives at `<cwd>/.mutate4py/fingerprints.json`. A target's entry holds the fingerprint and the SHA-256 of the
Manifest written for it, so a Manifest changed by hand or by a branch switch proves nothing.
"""

import json
import os

import pytest

from mutate4py._fingerprint_record import manifest_sha256, proven_fingerprint, record_fingerprints
from mutate4py._manifest import build_manifest, reconcile_manifest

SRC = "def f(a, b):\n    return a > b\n"
_SCORED = reconcile_manifest(
    None,
    build_manifest(SRC),
    {"func/f": {"score": {"killed": 1, "survived": 0, "uncovered": 0}, "survivors": [], "accepted": []}},
)


def _record_file(root) -> str:
    return os.path.join(str(root), ".mutate4py", "fingerprints.json")


@pytest.mark.unit
def test_without_a_record_no_fingerprint_is_proven(tmp_path):
    assert proven_fingerprint(str(tmp_path), str(tmp_path / "f.py"), _SCORED) is None


@pytest.mark.unit
def test_a_recorded_target_proves_the_fingerprint_it_was_recorded_with(tmp_path):
    target = str(tmp_path / "f.py")

    record_fingerprints(str(tmp_path), "fp-new", [(target, _SCORED)])

    assert proven_fingerprint(str(tmp_path), target, _SCORED) == "fp-new"


@pytest.mark.unit
def test_a_manifest_that_differs_from_the_recorded_one_proves_nothing(tmp_path):
    target = str(tmp_path / "f.py")
    record_fingerprints(str(tmp_path), "fp-new", [(target, _SCORED)])
    edited = {**_SCORED, "source_sha256": "elsewhere"}

    assert proven_fingerprint(str(tmp_path), target, edited) is None


@pytest.mark.unit
def test_each_target_keeps_its_own_entry(tmp_path):
    first, second = str(tmp_path / "a.py"), str(tmp_path / "b.py")
    record_fingerprints(str(tmp_path), "fp-old", [(first, _SCORED)])

    record_fingerprints(str(tmp_path), "fp-new", [(second, _SCORED)])

    assert proven_fingerprint(str(tmp_path), first, _SCORED) == "fp-old"
    assert proven_fingerprint(str(tmp_path), second, _SCORED) == "fp-new"


@pytest.mark.unit
def test_recording_a_target_again_replaces_its_fingerprint(tmp_path):
    target = str(tmp_path / "f.py")
    record_fingerprints(str(tmp_path), "fp-old", [(target, _SCORED)])

    record_fingerprints(str(tmp_path), "fp-new", [(target, _SCORED)])

    assert proven_fingerprint(str(tmp_path), target, _SCORED) == "fp-new"


@pytest.mark.unit
def test_entries_are_keyed_by_the_target_path_relative_to_cwd(tmp_path):
    (tmp_path / "pkg").mkdir()
    target = str(tmp_path / "pkg" / "f.py")

    record_fingerprints(str(tmp_path), "fp", [(target, _SCORED)])

    with open(_record_file(tmp_path)) as f:
        targets = json.load(f)["targets"]
    assert list(targets) == [os.path.join("pkg", "f.py")]


@pytest.mark.unit
def test_the_record_folder_ignores_itself(tmp_path):
    record_fingerprints(str(tmp_path), "fp", [(str(tmp_path / "f.py"), _SCORED)])

    with open(os.path.join(str(tmp_path), ".mutate4py", ".gitignore")) as f:
        assert f.read().strip() == "*"


@pytest.mark.unit
def test_a_record_written_into_a_folder_an_earlier_run_left_still_ignores_itself(tmp_path):
    """A folder holding only `forkserver/` from an earlier run has no `.gitignore`; the write adds it (#136)."""
    os.makedirs(os.path.join(str(tmp_path), ".mutate4py", "forkserver"))

    record_fingerprints(str(tmp_path), "fp", [(str(tmp_path / "f.py"), _SCORED)])

    with open(os.path.join(str(tmp_path), ".mutate4py", ".gitignore")) as f:
        assert f.read().strip() == "*"


@pytest.mark.unit
def test_reading_the_record_creates_no_folder(tmp_path):
    proven_fingerprint(str(tmp_path), str(tmp_path / "f.py"), _SCORED)

    assert not os.path.exists(os.path.join(str(tmp_path), ".mutate4py"))


@pytest.mark.unit
@pytest.mark.parametrize(
    "content",
    ["not json at all", "[1, 2, 3]", '{"targets": []}', '{"targets": {"f.py": "fp"}}'],
)
def test_a_malformed_record_proves_nothing_and_the_next_record_replaces_it(tmp_path, content):
    target = str(tmp_path / "f.py")
    os.makedirs(os.path.join(str(tmp_path), ".mutate4py"))
    with open(_record_file(tmp_path), "w") as f:
        f.write(content)
    assert proven_fingerprint(str(tmp_path), target, _SCORED) is None

    record_fingerprints(str(tmp_path), "fp-new", [(target, _SCORED)])

    assert proven_fingerprint(str(tmp_path), target, _SCORED) == "fp-new"


@pytest.mark.unit
def test_manifest_sha256_does_not_depend_on_key_order():
    assert manifest_sha256({"a": 1, "b": [2]}) == manifest_sha256({"b": [2], "a": 1})
    assert manifest_sha256({"a": 1}) != manifest_sha256({"a": 2})
