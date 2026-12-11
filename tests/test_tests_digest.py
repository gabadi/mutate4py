"""Unit tests for _tests_digest: the per-function tests digest, over real files in a temp dir."""

import hashlib
import json
import os

import pytest

from mutate4py._importing_tests import ALL
from mutate4py._tests_digest import DigestInputs, FunctionUnit, function_digest

from ._measurement_helpers import measurement_for, record_for

SRC = "src/app.py"
UNIT = FunctionUnit(path=SRC, function_id="func/handler")


def _write(root, rel, text):
    """Write text to root/rel, creating directories, and return rel."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return rel


def _inputs(root, *, reach=None, all_tests=(), importing=None, naming=None):
    return DigestInputs(
        rootdir=root,
        reach=reach or {},
        all_test_files=frozenset(all_tests),
        importing=importing or {},
        naming=naming or {},
    )


@pytest.mark.unit
def test_reaching_test_file_content_changes_the_digest(tmp_path):
    test_a = _write(tmp_path, "tests/test_app.py", "def test_a():\n    assert handler() == 1\n")
    inputs = _inputs(tmp_path, reach={SRC: {3: frozenset({test_a})}}, all_tests=[test_a])
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    _write(tmp_path, test_a, "def test_a():\n    assert handler() == 2\n")
    after = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    assert before != after


@pytest.mark.unit
def test_test_file_reaching_no_covered_site_line_does_not_change_the_digest(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    assert other()\n")
    inputs = _inputs(
        tmp_path,
        reach={SRC: {3: frozenset({test_a})}, "src/other.py": {3: frozenset({test_b})}},
        all_tests=[test_a, test_b],
    )
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    _write(tmp_path, test_b, "def test_b():\n    assert other() is None\n")
    after = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    assert before == after


@pytest.mark.unit
def test_definition_and_decorator_lines_never_add_a_test_file(tmp_path):
    test_def = _write(tmp_path, "tests/test_def.py", "def test_def():\n    pass\n")
    test_body = _write(tmp_path, "tests/test_body.py", "def test_body():\n    assert handler()\n")
    reach = {SRC: {1: frozenset({test_def}), 3: frozenset({test_body})}}
    inputs = _inputs(tmp_path, reach=reach, all_tests=[test_def, test_body])
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    _write(tmp_path, test_def, "def test_def():\n    assert True\n")
    after = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    assert before == after


@pytest.mark.unit
def test_every_test_file_reaching_any_covered_site_line_counts(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    assert handler()\n")
    reach = {SRC: {3: frozenset({test_a}), 5: frozenset({test_b})}}
    inputs = _inputs(tmp_path, reach=reach, all_tests=[test_a, test_b])
    before = function_digest(inputs, UNIT, frozenset({3, 5}), frozenset())

    _write(tmp_path, test_b, "def test_b():\n    assert handler() == 0\n")
    after = function_digest(inputs, UNIT, frozenset({3, 5}), frozenset())

    assert before != after


@pytest.mark.unit
def test_static_site_line_digests_every_collected_test_file(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    pass\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    pass\n")
    inputs = _inputs(tmp_path, all_tests=[test_a, test_b])
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset({3}))

    _write(tmp_path, test_b, "def test_b():\n    assert True\n")
    after = function_digest(inputs, UNIT, frozenset({3}), frozenset({3}))

    assert before != after


@pytest.mark.unit
def test_static_site_digests_only_the_test_files_that_import_its_source(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    pass\n")
    inputs = _inputs(tmp_path, all_tests=[test_a, test_b], importing={SRC: frozenset({test_a})})
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset({3}))

    _write(tmp_path, test_b, "def test_b():\n    assert True\n")
    assert function_digest(inputs, UNIT, frozenset({3}), frozenset({3})) == before

    _write(tmp_path, test_a, "def test_a():\n    assert handler() == 2\n")
    assert function_digest(inputs, UNIT, frozenset({3}), frozenset({3})) != before


@pytest.mark.unit
def test_static_site_digests_the_test_files_that_reach_any_line_of_its_module_not_the_importing_ones(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    pass\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    assert handler()\n")
    inputs = _inputs(
        tmp_path,
        reach={SRC: {5: frozenset({test_b})}},
        all_tests=[test_a, test_b],
        importing={SRC: frozenset({test_a})},
    )
    before = function_digest(inputs, UNIT, frozenset({3, 5}), frozenset({3}))

    _write(tmp_path, test_a, "def test_a():\n    assert True\n")
    assert function_digest(inputs, UNIT, frozenset({3, 5}), frozenset({3})) == before

    _write(tmp_path, test_b, "def test_b():\n    assert handler() == 0\n")
    assert function_digest(inputs, UNIT, frozenset({3, 5}), frozenset({3})) != before


@pytest.mark.unit
def test_static_site_digests_the_test_files_that_reach_another_function_of_its_module(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    pass\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    assert other_function()\n")
    inputs = _inputs(tmp_path, reach={SRC: {20: frozenset({test_b})}}, all_tests=[test_a, test_b])
    before = function_digest(inputs, UNIT, frozenset(), frozenset({3}))

    _write(tmp_path, test_a, "def test_a():\n    assert True\n")
    assert function_digest(inputs, UNIT, frozenset(), frozenset({3})) == before

    _write(tmp_path, test_b, "def test_b():\n    assert other_function() == 0\n")
    assert function_digest(inputs, UNIT, frozenset(), frozenset({3})) != before


@pytest.mark.unit
def test_static_site_digest_ignores_the_test_files_that_reach_another_module(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    pass\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    assert other()\n")
    inputs = _inputs(
        tmp_path,
        reach={"src/other.py": {3: frozenset({test_b})}},
        all_tests=[test_a, test_b],
        importing={SRC: frozenset({test_a})},
    )
    before = function_digest(inputs, UNIT, frozenset(), frozenset({3}))

    _write(tmp_path, test_b, "def test_b():\n    assert other() == 0\n")
    assert function_digest(inputs, UNIT, frozenset(), frozenset({3})) == before

    _write(tmp_path, test_a, "def test_a():\n    assert True\n")
    assert function_digest(inputs, UNIT, frozenset(), frozenset({3})) != before


@pytest.mark.unit
def test_renaming_a_digested_file_changes_the_digest(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    inputs = _inputs(tmp_path, reach={SRC: {3: frozenset({test_a})}}, all_tests=[test_a])
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    renamed = _write(tmp_path, "tests/test_renamed.py", (tmp_path / test_a).read_text(encoding="utf-8"))
    (tmp_path / test_a).unlink()
    inputs = _inputs(tmp_path, reach={SRC: {3: frozenset({renamed})}}, all_tests=[renamed])
    after = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    assert before != after


@pytest.mark.unit
def test_the_digest_is_the_hash_of_the_sorted_path_and_content_hash_of_each_reaching_test_file(tmp_path):
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    assert handler()\n")
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    inputs = _inputs(
        tmp_path, reach={SRC: {3: frozenset({test_b}), 5: frozenset({test_a})}}, all_tests=[test_a, test_b]
    )

    digest = function_digest(inputs, UNIT, frozenset({3, 5}), frozenset())

    pairs = [[rel, hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest()] for rel in (test_a, test_b)]
    assert digest == hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()


@pytest.mark.unit
def test_a_reaching_test_file_deleted_since_measurement_gives_a_digest_not_an_error(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    inputs = _inputs(tmp_path, reach={SRC: {3: frozenset({test_a})}}, all_tests=[test_a])
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    (tmp_path / test_a).unlink()
    after = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    assert after != before


@pytest.mark.unit
def test_a_static_site_with_no_named_importing_tests_digests_every_collected_test_file(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    pass\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    pass\n")
    inputs = _inputs(tmp_path, all_tests=[test_a, test_b], importing={SRC: ALL})
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset({3}))

    _write(tmp_path, test_b, "def test_b():\n    assert True\n")

    assert function_digest(inputs, UNIT, frozenset({3}), frozenset({3})) != before


@pytest.mark.unit
def test_a_static_site_digests_the_test_files_that_name_its_module_not_every_collected_one(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "from app import Box\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    pass\n")
    inputs = _inputs(tmp_path, all_tests=[test_a, test_b], importing={SRC: ALL}, naming={SRC: frozenset({test_a})})
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset({3}))

    _write(tmp_path, test_b, "def test_b():\n    assert True\n")
    assert function_digest(inputs, UNIT, frozenset({3}), frozenset({3})) == before

    _write(tmp_path, test_a, "from app import Box\n\nassert Box\n")
    assert function_digest(inputs, UNIT, frozenset({3}), frozenset({3})) != before


@pytest.mark.unit
def test_a_static_site_digests_the_test_files_that_name_its_module_beside_those_that_reach_it(tmp_path):
    named = _write(tmp_path, "tests/test_named.py", "from app import Box\n")
    reaching = _write(tmp_path, "tests/test_reaching.py", "def test_r():\n    assert handler()\n")
    inputs = _inputs(
        tmp_path,
        reach={SRC: {5: frozenset({reaching})}},
        all_tests=[named, reaching],
        naming={SRC: frozenset({named})},
    )
    before = function_digest(inputs, UNIT, frozenset(), frozenset({3}))

    _write(tmp_path, named, "from app import Box\n\nassert Box\n")
    after_named = function_digest(inputs, UNIT, frozenset(), frozenset({3}))
    _write(tmp_path, reaching, "def test_r():\n    assert handler() == 0\n")
    after_reaching = function_digest(inputs, UNIT, frozenset(), frozenset({3}))

    assert len({before, after_named, after_reaching}) == 3


@pytest.mark.unit
def test_the_test_files_that_name_its_module_replace_the_importing_tests_of_a_static_site(tmp_path):
    named = _write(tmp_path, "tests/test_named.py", "from app import Box\n")
    importing = _write(tmp_path, "tests/test_importing.py", "def test_i():\n    pass\n")
    inputs = _inputs(
        tmp_path,
        all_tests=[named, importing],
        importing={SRC: frozenset({importing})},
        naming={SRC: frozenset({named})},
    )
    before = function_digest(inputs, UNIT, frozenset(), frozenset({3}))

    _write(tmp_path, importing, "def test_i():\n    assert True\n")

    assert function_digest(inputs, UNIT, frozenset(), frozenset({3})) == before


@pytest.mark.unit
def test_the_test_files_that_name_another_module_are_not_inputs_of_a_static_site(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "from other import X\n")
    test_b = _write(tmp_path, "tests/test_b.py", "def test_b():\n    pass\n")
    inputs = _inputs(
        tmp_path, all_tests=[test_a, test_b], importing={SRC: ALL}, naming={"src/other.py": frozenset({test_a})}
    )
    before = function_digest(inputs, UNIT, frozenset(), frozenset({3}))

    _write(tmp_path, test_a, "from other import X\n\nassert X\n")

    assert function_digest(inputs, UNIT, frozenset(), frozenset({3})) != before


@pytest.mark.unit
def test_a_function_with_no_static_site_does_not_read_the_test_files_that_name_its_module(tmp_path):
    test_a = _write(tmp_path, "tests/test_a.py", "def test_a():\n    assert handler()\n")
    named = _write(tmp_path, "tests/test_named.py", "from app import Box\n")
    inputs = _inputs(
        tmp_path, reach={SRC: {3: frozenset({test_a})}}, all_tests=[test_a, named], naming={SRC: frozenset({named})}
    )
    before = function_digest(inputs, UNIT, frozenset({3}), frozenset())

    _write(tmp_path, named, "from app import Box\n\nassert Box\n")

    assert function_digest(inputs, UNIT, frozenset({3}), frozenset()) == before


_CALC_FILE = "tests/test_calc.py"
_MORE_FILE = "tests/sub/test_more.py"


@pytest.mark.unit
def test_all_test_files_are_relative_to_rootdir(digest_project):
    inputs = DigestInputs.from_record(digest_project.record, {}, {})

    assert inputs.all_test_files == frozenset({_CALC_FILE, _MORE_FILE})
    assert inputs.rootdir == digest_project.root


@pytest.mark.unit
def test_the_importing_tests_are_copied_into_the_inputs(digest_project):
    importing = {"/proj/src/calc.py": frozenset({_CALC_FILE}), "/proj/src/other.py": ALL}

    inputs = DigestInputs.from_record(digest_project.record, {}, importing)

    assert inputs.importing == importing
    assert inputs.importing is not importing


@pytest.mark.unit
def test_each_covered_line_maps_to_the_test_files_that_reached_it(digest_project):
    src = str(digest_project.root / "src" / "calc.py")
    measurement = measurement_for(
        src,
        {"tests/test_calc.py::test_f": [2], "tests/sub/test_more.py::test_g": [2], "": [1]},
        record=digest_project.record,
    )

    inputs = measurement.digest_inputs()

    assert inputs.reach[os.path.realpath(src)] == {
        1: frozenset(),
        2: frozenset({_CALC_FILE, _MORE_FILE}),
    }


@pytest.mark.unit
def test_a_test_whose_code_lives_in_another_project_file_is_reached_by_that_file_too(digest_project):
    src = str(digest_project.root / "src" / "calc.py")
    record = record_for(
        rootdir=str(digest_project.root),
        test_files=(str(digest_project.root / _CALC_FILE),),
        test_code_files={
            "tests/test_calc.py::TestCalc::test_f": (
                str(digest_project.root / "tests" / "calc_checks.py"),
                str(digest_project.root / "tests" / "test_calc.py"),
            )
        },
    )
    measurement = measurement_for(
        src, {"tests/test_calc.py::TestCalc::test_f": [2], "tests/test_calc.py::test_g": [4]}, record=record
    )

    reach = measurement.digest_inputs().reach[os.path.realpath(src)]

    assert reach == {
        2: frozenset({_CALC_FILE, "tests/calc_checks.py"}),
        4: frozenset({_CALC_FILE}),
    }


@pytest.mark.unit
def test_the_naming_tests_of_each_measured_module_are_read_from_the_collected_test_files(digest_project):
    src = str(digest_project.root / "src" / "calc.py")
    (digest_project.root / _CALC_FILE).write_text("import calc\n")
    record = record_for(
        rootdir=str(digest_project.root),
        test_files=tuple(str(digest_project.root / rel) for rel in (_CALC_FILE, _MORE_FILE)),
        module_paths={"calc": os.path.realpath(src)},
    )
    measurement = measurement_for(src, {"": [1]}, record=record)

    assert measurement.digest_inputs().naming == {os.path.realpath(src): frozenset({_CALC_FILE})}
