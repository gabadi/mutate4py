import hashlib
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
).manifest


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
def test_manifest_sha256_ignores_key_order_and_whitespace():
    assert manifest_sha256({"a": 1, "b": [2]}) == manifest_sha256({"b": [2], "a": 1})
    assert manifest_sha256(json.loads('{"a": 1, "b": [2]}')) == manifest_sha256(json.loads('{ "b" :[2],\n "a":1 }'))
    assert manifest_sha256({"a": 1}) != manifest_sha256({"a": 2})


def _code_file(root, name: str, text: str = "VALUE = 1\n") -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return str(path)


def _record_with(root, *code_files: str) -> str:
    target = str(root / "f.py")
    record_fingerprints(str(root), "fp-new", [(target, _SCORED)], code_files)
    return target


@pytest.mark.unit
def test_a_target_proves_its_fingerprint_while_the_code_files_recorded_with_it_are_unchanged(tmp_path):
    target = _record_with(tmp_path, _code_file(tmp_path, "support/box_checks.py"), _code_file(tmp_path, "other.py"))

    assert proven_fingerprint(str(tmp_path), target, _SCORED) == "fp-new"


@pytest.mark.unit
@pytest.mark.parametrize("edit", ["VALUE = 2\n", "VALUE = 1\n# edited\n", ""], ids=["changed", "appended", "emptied"])
def test_an_edit_to_a_code_file_recorded_with_a_target_proves_nothing(tmp_path, edit):
    code_file = _code_file(tmp_path, "support/box_checks.py")
    target = _record_with(tmp_path, code_file)

    (tmp_path / "support" / "box_checks.py").write_text(edit)

    assert proven_fingerprint(str(tmp_path), target, _SCORED) is None


@pytest.mark.unit
def test_a_code_file_recorded_with_a_target_and_removed_since_proves_nothing(tmp_path):
    code_file = _code_file(tmp_path, "support/box_checks.py")
    target = _record_with(tmp_path, code_file)

    os.remove(code_file)

    assert proven_fingerprint(str(tmp_path), target, _SCORED) is None


@pytest.mark.unit
def test_a_code_file_that_was_absent_when_recorded_proves_nothing_once_it_exists(tmp_path):
    target = _record_with(tmp_path, str(tmp_path / "support" / "late.py"))
    assert proven_fingerprint(str(tmp_path), target, _SCORED) == "fp-new"

    _code_file(tmp_path, "support/late.py")

    assert proven_fingerprint(str(tmp_path), target, _SCORED) is None


@pytest.mark.unit
def test_the_record_keeps_each_code_file_by_its_path_from_cwd_with_the_sha_of_its_content(tmp_path):
    _record_with(tmp_path, _code_file(tmp_path, "support/box_checks.py", "VALUE = 1\n"))

    with open(_record_file(tmp_path)) as handle:
        (entry,) = json.load(handle)["targets"].values()

    assert entry["code_files"] == {os.path.join("support", "box_checks.py"): hashlib.sha256(b"VALUE = 1\n").hexdigest()}


@pytest.mark.unit
def test_a_target_recorded_with_no_code_files_keeps_an_empty_list_of_them(tmp_path):
    _record_with(tmp_path)

    with open(_record_file(tmp_path)) as handle:
        (entry,) = json.load(handle)["targets"].values()

    assert entry["code_files"] == {}


@pytest.mark.unit
@pytest.mark.parametrize("recorded", [None, [], "support/x.py", 3], ids=["missing", "list", "string", "number"])
def test_an_entry_whose_code_files_are_missing_or_not_a_map_still_proves_its_fingerprint(tmp_path, recorded):
    target = _record_with(tmp_path)
    with open(_record_file(tmp_path)) as handle:
        record = json.load(handle)
    (entry,) = record["targets"].values()
    entry.pop("code_files")
    if recorded is not None:
        entry["code_files"] = recorded
    with open(_record_file(tmp_path), "w") as handle:
        json.dump(record, handle)

    assert proven_fingerprint(str(tmp_path), target, _SCORED) == "fp-new"


@pytest.mark.unit
def test_a_code_file_is_read_from_the_resolved_cwd_when_cwd_is_a_symlink(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    code_file = _code_file(real, "support/box_checks.py")
    target = str(link / "f.py")

    record_fingerprints(str(link), "fp-new", [(target, _SCORED)], [code_file])

    assert proven_fingerprint(str(link), target, _SCORED) == "fp-new"
    (real / "support" / "box_checks.py").write_text("VALUE = 2\n")
    assert proven_fingerprint(str(link), target, _SCORED) is None
