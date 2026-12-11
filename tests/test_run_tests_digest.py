"""A scored run records each scored function's tests digest in the Manifest."""

import io
import json
import logging
import os
import re
import subprocess
from contextlib import redirect_stdout

import pytest

from ._worker_fakes_helpers import FakeExecutor
from mutate4py._runner import RunMutationsRequest, run_mutations

SRC = "def f(a, b):\n    return a > b\n"
TEST_CALC = "from calc import f\n\n\ndef test_gt():\n    assert f(2, 1) is True\n"


def _write_project(tmp_path) -> str:
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(SRC)
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_calc.py").write_text(TEST_CALC)
    return src_path


def _on_disk(src_path: str) -> str:
    with open(src_path) as f:
        return f.read()


def _execute(src_path: str, executor: FakeExecutor, **fields: object) -> int:
    request = RunMutationsRequest(
        **{
            "path": src_path,
            "source": _on_disk(src_path),
            "pytest_args": ["-q", "tests"],
            "timeout_factor": 10,
            "warning_threshold": 1000,
            "cwd": os.path.dirname(src_path),
            "executor": executor,
            **fields,
        }
    )
    with redirect_stdout(io.StringIO()):
        return run_mutations(request)


def _run(
    src_path: str,
    executor: FakeExecutor,
    *,
    manifest_file: bool,
    allow_survivors: bool = False,
    pytest_args: tuple[str, ...] = ("-q", "tests"),
) -> int:
    return _execute(
        src_path,
        executor,
        manifest_file=manifest_file,
        allow_survivors=allow_survivors,
        pytest_args=list(pytest_args),
    )


def _run_from(root, src_path: str, pytest_args: tuple[str, ...] = ("-q", "tests")) -> int:
    """A run whose working directory is `root`, for a module that is not beside its tests folder."""
    return _execute(src_path, FakeExecutor("killed"), manifest_file=False, cwd=str(root), pytest_args=list(pytest_args))


def _manifest_of(src_path: str, *, manifest_file: bool) -> dict:
    """The Manifest as stored: the sidecar JSON, or the footer line of the source."""
    if manifest_file:
        with open(src_path + ".manifest.json") as f:
            return json.load(f)
    footer = [ln for ln in _on_disk(src_path).splitlines() if ln.startswith("# {")][0]
    return json.loads(footer[2:])


def _forget_digests(src_path: str, *, manifest_file: bool) -> None:
    """Store the Manifest as a 0.2.x run left it: no tests_digest on any entry."""
    manifest = _manifest_of(src_path, manifest_file=manifest_file)
    for fn in manifest["functions"]:
        fn.pop("tests_digest", None)
    if manifest_file:
        with open(src_path + ".manifest.json", "w") as f:
            json.dump(manifest, f)
        return
    lines = [
        f"# {json.dumps(manifest)}\n" if ln.startswith("# {") else ln for ln in _on_disk(src_path).splitlines(True)
    ]
    with open(src_path, "w") as f:
        f.write("".join(lines))


@pytest.mark.system
@pytest.mark.parametrize("manifest_file", [False, True], ids=["footer", "sidecar"])
def test_a_scored_run_records_the_tests_digest_and_an_unchanged_function_without_one_gains_it_on_rerun(
    tmp_path, manifest_file
):
    """A rerun over a 0.2.x Manifest gives the unchanged function its tests digest."""
    src_path = _write_project(tmp_path)
    first_executor = FakeExecutor("killed")

    rc = _run(src_path, first_executor, manifest_file=manifest_file)

    assert rc == 0
    assert first_executor.calls, "the function must be scored in this run"
    (first,) = _manifest_of(src_path, manifest_file=manifest_file)["functions"]
    assert first["id"] == "func/f"
    assert isinstance(first["tests_digest"], str) and first["tests_digest"]
    _forget_digests(src_path, manifest_file=manifest_file)
    executor = FakeExecutor("killed")

    rc = _run(src_path, executor, manifest_file=manifest_file)

    assert rc == 0
    assert executor.calls == [], "an unchanged, Survivor-free function is not rescored"
    (fn,) = _manifest_of(src_path, manifest_file=manifest_file)["functions"]
    assert fn["tests_digest"] == first["tests_digest"]
    assert fn["score"] == first["score"]


ACCEPTANCE_STEPS = "STEP = 'first'\n"
OUTSIDE_HELPER = "VALUE = 'first'\n"
CALC_SUPPORT = "LABEL = 'first'\n"
TEST_CALC_WITH_HELPERS = (
    "from acceptance import steps\n"
    "from outside_helper import VALUE\n"
    "from calc import f\n"
    "from calc_support import LABEL\n\n\n"
    "def test_gt():\n"
    "    assert f(2, 1) is True\n"
    "    assert steps.STEP and VALUE and LABEL\n"
)


def _write_files(root, files: dict[str, str]) -> None:
    for relpath, text in files.items():
        path = root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _git_init(root) -> None:
    """Make root a real git repository: the run fingerprint lists the tracked files from its index."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)


def _write_project_with_helpers(tmp_path) -> str:
    _git_init(tmp_path)
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(SRC)
    _write_files(
        tmp_path,
        {
            "tests/test_calc.py": TEST_CALC_WITH_HELPERS,
            "tests/calc_support.py": CALC_SUPPORT,
            "acceptance/steps.py": ACCEPTANCE_STEPS,
            "outside_helper.py": OUTSIDE_HELPER,
        },
    )
    return src_path


@pytest.mark.system
def test_an_acceptance_helper_or_a_file_outside_the_test_roots_never_changes_the_digest(tmp_path):
    src_path = _write_project_with_helpers(tmp_path)
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    (first,) = _manifest_of(src_path, manifest_file=False)["functions"]
    _forget_digests(src_path, manifest_file=False)
    _write_files(
        tmp_path,
        {
            "acceptance/steps.py": "STEP = 'second, and longer'\n",
            "outside_helper.py": "VALUE = 'second, and longer'\n",
        },
    )
    executor = FakeExecutor("killed")

    rc = _run(src_path, executor, manifest_file=False)

    assert rc == 0
    assert executor.calls == [], "an unchanged, Survivor-free function is not rescored"
    (second,) = _manifest_of(src_path, manifest_file=False)["functions"]
    assert second["tests_digest"] == first["tests_digest"]


@pytest.mark.system
def test_a_digestless_entry_adopts_a_reaching_test_change_as_its_digest_without_rescoring(tmp_path):
    src_path = _write_project_with_helpers(tmp_path)
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    (first,) = _manifest_of(src_path, manifest_file=False)["functions"]
    _forget_digests(src_path, manifest_file=False)
    _write_files(tmp_path, {"tests/test_calc.py": TEST_CALC_WITH_HELPERS.replace("f(2, 1)", "f(3, 1)")})
    executor = FakeExecutor("killed")

    rc = _run(src_path, executor, manifest_file=False)

    assert rc == 0
    assert executor.calls == [], "an unchanged, Survivor-free function is not rescored"
    (second,) = _manifest_of(src_path, manifest_file=False)["functions"]
    assert second["tests_digest"] != first["tests_digest"]


TWO_FUNCTIONS = "def f(a, b):\n    return a > b\n\n\ndef g(a, b):\n    return a > b\n"
TEST_F = "from calc import f\n\n\ndef test_f():\n    assert f(2, 1) is True\n"
TEST_G = "from calc import g\n\n\ndef test_g():\n    assert g(2, 1) is True\n"
TEST_UNRELATED = "def test_unrelated():\n    assert 1 + 1 == 2\n"
TEST_IMPORT_ONLY = "from calc import f, g\n\n\ndef test_nothing():\n    pass\n"
_PROGRESS_FID = re.compile(r"^\[\d+/\d+\] \S+ line \d+ .*: (\S+)$")


def _write_two_function_project(tmp_path) -> str:
    _git_init(tmp_path)
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(TWO_FUNCTIONS)
    _write_files(tmp_path, {"tests/test_f.py": TEST_F, "tests/test_g.py": TEST_G})
    return src_path


def _digests(src_path: str) -> dict[str, str]:
    return {fn["id"]: fn["tests_digest"] for fn in _manifest_of(src_path, manifest_file=False)["functions"]}


def _rescored_ids(caplog) -> set[str]:
    """The FunctionIDs whose Mutants ran in the run, read from its per-Mutant progress lines."""
    lines = [line for record in caplog.records for line in record.getMessage().splitlines()]
    return {m.group(1) for m in (_PROGRESS_FID.match(line) for line in lines) if m}


@pytest.mark.system
def test_an_edit_to_a_test_that_reaches_a_function_re_scores_only_that_function(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_f.py": TEST_F.replace("f(2, 1)", "f(3, 1)")})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == {"func/f"}
    second = _digests(src_path)
    assert second["func/f"] != first["func/f"]
    assert second["func/g"] == first["func/g"]


@pytest.mark.system
@pytest.mark.parametrize(
    ("relpath", "text"),
    [
        ("tests/calc_support.py", "LABEL = 'second, and longer'\n"),
        ("tests/conftest.py", "CONF = 'second'\n"),
        ("pytest.ini", "[pytest]\naddopts = --capture=sys\n"),
        ("tests/data/rates.json", '{"rate": 2}\n'),
    ],
    ids=["helper-under-the-tests", "conftest", "pytest-config", "data-file"],
)
def test_an_edit_to_a_helper_a_conftest_the_pytest_config_or_a_data_file_re_scores_nothing(
    tmp_path, caplog, relpath, text
):
    caplog.set_level(logging.INFO)
    src_path = _write_project_with_helpers(tmp_path)
    _write_files(
        tmp_path,
        {
            "tests/conftest.py": "CONF = 'first'\n",
            "pytest.ini": "[pytest]\naddopts = --capture=fd\n",
            "tests/data/rates.json": '{"rate": 1}\n',
        },
    )
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {relpath: text})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


@pytest.mark.system
def test_an_edit_to_the_test_that_reaches_a_function_re_scores_it_in_a_project_with_helpers(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_project_with_helpers(tmp_path)
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_calc.py": TEST_CALC_WITH_HELPERS.replace("f(2, 1)", "f(3, 1)")})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == {"func/f"}
    assert _digests(src_path)["func/f"] != first["func/f"]


@pytest.mark.system
def test_a_file_outside_the_test_roots_re_scores_nothing_once_a_digest_is_stored(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_project_with_helpers(tmp_path)
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(
        tmp_path,
        {
            "acceptance/steps.py": "STEP = 'second, and longer'\n",
            "outside_helper.py": "VALUE = 'second, and longer'\n",
        },
    )
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


@pytest.mark.system
def test_an_edit_to_uv_lock_re_scores_nothing(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    _write_files(tmp_path, {"uv.lock": "version = 1\n"})
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"uv.lock": "version = 2\n"})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


@pytest.mark.system
def test_an_edit_to_a_non_python_file_outside_the_tests_re_scores_nothing(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    _write_files(tmp_path, {"config/rates.json": '{"rate": 1}\n'})
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"config/rates.json": '{"rate": 2}\n'})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


@pytest.mark.system
def test_an_unrelated_test_edit_re_scores_nothing(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    _write_files(tmp_path, {"tests/test_unrelated.py": TEST_UNRELATED})
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_unrelated.py": TEST_UNRELATED.replace("1 + 1", "2 + 0")})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


@pytest.mark.system
def test_an_edit_to_a_test_file_whose_tests_are_all_deselected_re_scores_nothing(tmp_path, caplog):
    """A deselected test module is imported to collect it, but it is a test file, not a helper (#110)."""
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    slow = "from calc import f\n\n\ndef test_slow():\n    assert f(2, 1) is True\n"
    _write_files(tmp_path, {"tests/test_slow.py": slow})
    args = ("-q", "tests", "-k", "not slow")
    _run(src_path, FakeExecutor("killed"), manifest_file=False, pytest_args=args)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_slow.py": slow.replace("f(2, 1)", "f(3, 1)")})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False, pytest_args=args)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


@pytest.mark.system
def test_a_definition_line_only_reach_change_re_scores_nothing(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    _write_files(tmp_path, {"tests/test_import_only.py": TEST_IMPORT_ONLY})
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_import_only.py": TEST_IMPORT_ONLY.replace("pass", "pass  # edited")})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


DOCUMENTED = (
    '"""Module doc."""\n\n\n'
    "class Box:\n"
    '    """Class doc."""\n\n'
    "    SIZE = 1 + 1\n\n\n"
    "def f(a, b):\n"
    '    """Function doc."""\n'
    "    return a > b\n"
)
TEST_DOCUMENTED = "from calc import Box, f\n\n\ndef test_all():\n    assert f(2, 1) is True\n    assert Box.SIZE == 2\n"


def _write_documented_project(tmp_path) -> str:
    _git_init(tmp_path)
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(DOCUMENTED)
    _write_files(tmp_path, {"tests/test_all.py": TEST_DOCUMENTED})
    return src_path


def _edit_source(src_path: str, old: str, new: str) -> None:
    with open(src_path) as f:
        text = f.read()
    assert old in text
    with open(src_path, "w") as f:
        f.write(text.replace(old, new))


def _unit_hashes(src_path: str) -> dict[str, str]:
    return {fn["id"]: fn["hash"] for fn in _manifest_of(src_path, manifest_file=False)["functions"]}


@pytest.mark.system
@pytest.mark.parametrize(
    "old",
    ["Module doc.", "Class doc.", "Function doc."],
    ids=["module", "class", "function"],
)
def test_a_docstring_only_edit_re_scores_nothing(tmp_path, caplog, old):
    caplog.set_level(logging.INFO)
    src_path = _write_documented_project(tmp_path)
    assert _run(src_path, FakeExecutor("killed"), manifest_file=False) == 0
    assert _rescored_ids(caplog) == {"class/Box", "func/f"}
    first, first_hashes = _digests(src_path), _unit_hashes(src_path)
    _edit_source(src_path, old, "A new text, and a much longer one.")
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first
    assert _unit_hashes(src_path) == first_hashes


@pytest.mark.system
def test_a_code_edit_re_scores_its_function_even_with_a_docstring_edit_beside_it(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_documented_project(tmp_path)
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    _edit_source(src_path, "Function doc.", "A new text.")
    _edit_source(src_path, "return a > b", "return a >= b")
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == {"func/f"}


@pytest.mark.system
@pytest.mark.parametrize("manifest_file", [False, True], ids=["footer", "sidecar"])
def test_a_0_2_x_entry_with_survivors_is_re_scored_once_then_skipped(tmp_path, manifest_file):
    src_path = _write_project(tmp_path)
    assert _run(src_path, FakeExecutor("survived"), manifest_file=manifest_file) == 3
    _forget_digests(src_path, manifest_file=manifest_file)
    once = FakeExecutor("survived")

    assert _run(src_path, once, manifest_file=manifest_file) == 3
    assert once.calls, "a 0.2.x entry with recorded survivors is re-scored once"
    (fn,) = _manifest_of(src_path, manifest_file=manifest_file)["functions"]
    assert isinstance(fn["tests_digest"], str) and fn["tests_digest"]

    skipped = FakeExecutor("survived")
    assert _run(src_path, skipped, manifest_file=manifest_file) == 3
    assert skipped.calls == [], "once it has a digest, an unchanged function with survivors is skipped"


@pytest.mark.system
@pytest.mark.parametrize(
    ("allow_survivors", "rc"),
    [(False, 3), (True, 0)],
    ids=["gate", "allow-survivors"],
)
def test_recorded_survivors_of_a_skipped_function_print_apart_and_count_toward_the_exit_code(
    tmp_path, caplog, allow_survivors, rc
):
    caplog.set_level(logging.INFO)
    src_path = _write_two_function_project(tmp_path)
    _run(src_path, FakeExecutor("survived"), manifest_file=False)
    with open(src_path) as f:
        current = f.read()
    with open(src_path, "w") as f:
        f.write(current.replace("def g(a, b):\n    return a > b", "def g(a, b):\n    return a >= b"))
    caplog.clear()

    got = _run(src_path, FakeExecutor("survived"), manifest_file=False, allow_survivors=allow_survivors)

    assert got == rc
    report = caplog.text
    this_run, marker, recorded = report.partition("Recorded survivors (function unchanged, not re-run):")
    assert marker, "the recorded survivors print in their own block"
    assert "func/g" in this_run and "Survivors:" in this_run
    assert "func/f" not in this_run
    assert "  line 2 a > b -> a >= b func/f" in recorded
    assert "func/g" not in recorded


PKG_CALC = "def add(a, b):\n    return a + b\n\n\nclass Box:\n    SIZE = 1 + 2\n"
TEST_PKG_ADD = "from pkg.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
BOX_IMPORTS = {
    "from-import": ("from pkg.calc import Box\n", "Box"),
    "import": ("import pkg.calc\n", "pkg.calc.Box"),
    "from-package": ("from pkg import calc\n", "calc.Box"),
}


def _box_test(import_line: str, name: str, check: str) -> str:
    return f"{import_line}\n\ndef test_size():\n    assert {name}.SIZE{check}\n"


def _write_package_project(tmp_path, box_test: str, extra: dict[str, str] | None = None) -> str:
    _git_init(tmp_path)
    _write_files(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/calc.py": PKG_CALC,
            "tests/test_calc.py": TEST_PKG_ADD,
            "tests/test_box.py": box_test,
            **(extra or {}),
        },
    )
    return str(tmp_path / "pkg" / "calc.py")


@pytest.mark.system
@pytest.mark.parametrize(("import_line", "name"), BOX_IMPORTS.values(), ids=BOX_IMPORTS)
def test_an_edit_to_a_test_that_only_reads_a_class_constant_re_scores_the_class_body(
    tmp_path, caplog, import_line, name
):
    caplog.set_level(logging.INFO)
    src_path = _write_package_project(tmp_path, _box_test(import_line, name, " == 3"))
    _run_from(tmp_path, src_path)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_box.py": _box_test(import_line, name, "")})
    caplog.clear()

    rc = _run_from(tmp_path, src_path)

    assert rc == 0
    assert _rescored_ids(caplog) == {"class/Box"}
    second = _digests(src_path)
    assert second["class/Box"] != first["class/Box"]
    assert second["func/add"] == first["func/add"]


@pytest.mark.system
def test_an_edit_to_a_test_that_does_not_import_the_module_leaves_its_class_body_alone(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_package_project(tmp_path, _box_test(*BOX_IMPORTS["from-import"], " == 3"))
    _write_files(tmp_path, {"tests/test_unrelated.py": TEST_UNRELATED})
    _run_from(tmp_path, src_path)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_unrelated.py": TEST_UNRELATED.replace("1 + 1", "2 + 0")})
    caplog.clear()

    rc = _run_from(tmp_path, src_path)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


RELATIVE_IMPORTS = {
    "from-parent": ("from ..calc import Box\n", "Box"),
    "from-package": ("from .. import calc\n", "calc.Box"),
}


@pytest.mark.system
@pytest.mark.parametrize(("import_line", "name"), RELATIVE_IMPORTS.values(), ids=RELATIVE_IMPORTS)
def test_a_test_that_reads_a_class_constant_through_a_relative_import_re_scores_the_class_body(
    tmp_path, caplog, import_line, name
):
    caplog.set_level(logging.INFO)
    _git_init(tmp_path)
    _write_files(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/calc.py": PKG_CALC,
            "pkg/tests/__init__.py": "",
            "pkg/tests/test_calc.py": TEST_PKG_ADD.replace("from pkg.calc", "from ..calc"),
            "pkg/tests/test_box.py": _box_test(import_line, name, " == 3"),
        },
    )
    src_path = str(tmp_path / "pkg" / "calc.py")
    args = ("-q", "pkg/tests")
    _run_from(tmp_path, src_path, args)
    first = _digests(src_path)
    _write_files(tmp_path, {"pkg/tests/test_box.py": _box_test(import_line, name, "")})
    caplog.clear()

    rc = _run_from(tmp_path, src_path, args)

    assert rc == 0
    assert _rescored_ids(caplog) == {"class/Box"}
    assert _digests(src_path)["func/add"] == first["func/add"]


REACHED_BY_IMPORTS = {
    "re-export-of-a-name": ({"pkg/__init__.py": "from .calc import Box\n"}, "from pkg import Box\n", "Box"),
    "re-export-of-a-submodule": ({"pkg/__init__.py": "from . import calc\n"}, "import pkg\n", "pkg.calc.Box"),
    "helper-module": ({"tests/helpers.py": "from pkg.calc import Box\n"}, "from helpers import Box\n", "Box"),
    "chain-of-modules": (
        {"pkg/__init__.py": "from .api import Box\n", "pkg/api.py": "from .calc import Box\n"},
        "from pkg import Box\n",
        "Box",
    ),
    "import-inside-a-function": (
        {"tests/helpers.py": "def box():\n    from pkg.calc import Box\n\n    return Box\n"},
        "from helpers import box\n",
        "box()",
    ),
}


@pytest.mark.system
@pytest.mark.parametrize(("extra", "import_line", "name"), REACHED_BY_IMPORTS.values(), ids=REACHED_BY_IMPORTS)
def test_a_test_that_reaches_a_module_through_the_imports_of_the_project_re_scores_its_class_body(
    tmp_path, caplog, extra, import_line, name
):
    caplog.set_level(logging.INFO)
    src_path = _write_package_project(tmp_path, _box_test(import_line, name, " == 3"), extra)
    _run_from(tmp_path, src_path)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_box.py": _box_test(import_line, name, "")})
    caplog.clear()

    rc = _run_from(tmp_path, src_path)

    assert rc == 0
    assert _rescored_ids(caplog) == {"class/Box"}
    assert _digests(src_path)["func/add"] == first["func/add"]


@pytest.mark.system
def test_a_test_that_imports_a_package_with_no_import_of_the_module_leaves_its_class_body_alone(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    src_path = _write_package_project(tmp_path, "import pkg\n\n\ndef test_package():\n    assert pkg\n")
    _run_from(tmp_path, src_path)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/test_box.py": "import pkg\n\n\ndef test_package():\n    assert pkg is not None\n"})
    caplog.clear()

    rc = _run_from(tmp_path, src_path)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


FIXTURE_MODULE = "import pytest\nfrom pkg.calc import Box\n\n\n@pytest.fixture\ndef box_cls():\n    return Box\n"
FIXTURE_TEST = "def test_size(box_cls):\n    assert {check}\n"
REACHED_BY_FIXTURES = {
    "conftest-beside-the-test": ("tests/test_box.py", "", {"tests/conftest.py": FIXTURE_MODULE}),
    "conftest-at-the-rootdir": ("tests/test_box.py", "", {"conftest.py": FIXTURE_MODULE}),
    "conftest-above-the-test": ("tests/sub/test_deep.py", "", {"tests/conftest.py": FIXTURE_MODULE}),
    "conftest-through-a-helper": (
        "tests/test_box.py",
        "",
        {"tests/conftest.py": "from helpers import *\n", "tests/helpers.py": FIXTURE_MODULE},
    ),
    "plugin-of-the-conftest": (
        "tests/test_box.py",
        "",
        {"conftest.py": 'pytest_plugins = ["box_plugin"]\n', "box_plugin.py": FIXTURE_MODULE},
    ),
    "plugin-of-the-test": (
        "tests/test_box.py",
        'pytest_plugins = ["box_plugin"]\n\n\n',
        {"box_plugin.py": FIXTURE_MODULE},
    ),
}


@pytest.mark.system
@pytest.mark.parametrize(("test_path", "header", "extra"), REACHED_BY_FIXTURES.values(), ids=REACHED_BY_FIXTURES)
def test_a_test_that_gets_a_class_through_a_fixture_of_a_conftest_re_scores_its_class_body(
    tmp_path, caplog, test_path, header, extra
):
    caplog.set_level(logging.INFO)
    strong = header + FIXTURE_TEST.format(check="box_cls.SIZE == 3")
    weak = header + FIXTURE_TEST.format(check="box_cls is not None")
    src_path = _write_package_project(tmp_path, TEST_UNRELATED, {**extra, test_path: strong})
    _run_from(tmp_path, src_path)
    first = _digests(src_path)
    _write_files(tmp_path, {test_path: weak})
    caplog.clear()

    rc = _run_from(tmp_path, src_path)

    assert rc == 0
    assert _rescored_ids(caplog) == {"class/Box"}
    second = _digests(src_path)
    assert second["class/Box"] != first["class/Box"]
    assert second["func/add"] == first["func/add"]


@pytest.mark.system
def test_an_edit_to_a_conftest_that_a_test_gets_a_class_through_re_scores_nothing(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    strong = FIXTURE_TEST.format(check="box_cls.SIZE == 3")
    src_path = _write_package_project(
        tmp_path, TEST_UNRELATED, {"tests/conftest.py": FIXTURE_MODULE, "tests/test_size.py": strong}
    )
    _run_from(tmp_path, src_path)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/conftest.py": FIXTURE_MODULE + "\n\ndef unused():\n    return None\n"})
    caplog.clear()

    rc = _run_from(tmp_path, src_path)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first


BOX_SRC = "class Box:\n    SIZE = 3\n\n    def area(self):\n        return self.SIZE * self.SIZE\n"
BOX_CHECKS = "from box import Box\n\n\nclass BoxChecks:\n    def test_area(self):\n        assert Box().area() == 9\n"
BOX_CHECKS_WEAK = BOX_CHECKS.replace(" == 9", "")
INHERITING_TEST = "from box_checks import BoxChecks\n\n\nclass TestBox(BoxChecks):\n    pass\n"
REIMPORTING_TEST = "from box_checks import test_area  # noqa: F401\n"
BOX_FUNCTION_CHECKS = "from box import Box\n\n\ndef test_area():\n    assert Box().area() == 9\n"
TEST_BODY_IN_A_HELPER = {
    "inherited-class": (INHERITING_TEST, BOX_CHECKS, BOX_CHECKS_WEAK),
    "re-imported-function": (REIMPORTING_TEST, BOX_FUNCTION_CHECKS, BOX_FUNCTION_CHECKS.replace(" == 9", "")),
}


@pytest.mark.system
@pytest.mark.parametrize(("test_text", "body", "weak_body"), TEST_BODY_IN_A_HELPER.values(), ids=TEST_BODY_IN_A_HELPER)
def test_an_edit_to_the_module_that_holds_a_tests_body_re_scores_the_function_the_test_reaches(
    tmp_path, caplog, test_text, body, weak_body
):
    caplog.set_level(logging.INFO)
    _git_init(tmp_path)
    src_path = str(tmp_path / "box.py")
    _write_files(tmp_path, {"box.py": BOX_SRC, "tests/test_box.py": test_text, "tests/box_checks.py": body})
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(tmp_path, {"tests/box_checks.py": weak_body})
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert "func/Box.area" in _rescored_ids(caplog)
    assert _digests(src_path)["func/Box.area"] != first["func/Box.area"]


@pytest.mark.system
def test_an_edit_to_a_base_class_inside_a_virtual_environment_of_the_repository_re_scores_nothing(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    _git_init(tmp_path)
    site_packages = ".venv/lib/python3.13/site-packages"
    src_path = str(tmp_path / "box.py")
    _write_files(
        tmp_path,
        {
            "box.py": BOX_SRC,
            "pytest.ini": f"[pytest]\npythonpath = {site_packages}\n",
            "tests/test_box.py": INHERITING_TEST.replace("box_checks", "vendor_checks"),
            "tests/test_unrelated.py": TEST_UNRELATED,
            f"{site_packages}/vendor_checks.py": BOX_CHECKS,
        },
    )
    _run(src_path, FakeExecutor("killed"), manifest_file=False)
    first = _digests(src_path)
    _write_files(
        tmp_path,
        {
            f"{site_packages}/vendor_checks.py": BOX_CHECKS_WEAK,
            "tests/test_unrelated.py": TEST_UNRELATED.replace("1 + 1", "2 + 0"),
        },
    )
    caplog.clear()

    rc = _run(src_path, FakeExecutor("killed"), manifest_file=False)

    assert rc == 0
    assert _rescored_ids(caplog) == set()
    assert _digests(src_path) == first
