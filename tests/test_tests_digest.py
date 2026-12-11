"""Unit tests for _tests_digest: the per-function tests digest, over real files in a temp dir."""

import hashlib
import json

import pytest

from mutate4py._importing_tests import ALL
from mutate4py._tests_digest import DigestInputs, FunctionUnit, function_digest

SRC = "src/app.py"
UNIT = FunctionUnit(path=SRC, function_id="func/handler")


def _write(root, rel, text):
    """Write text to root/rel, creating directories, and return rel."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return rel


def _inputs(root, *, reach=None, all_tests=(), importing=None):
    return DigestInputs(
        rootdir=root,
        reach=reach or {},
        all_test_files=frozenset(all_tests),
        importing=importing or {},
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
