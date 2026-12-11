"""The Measurement's record format: the pure half of the in-session plugin."""

import os
from types import SimpleNamespace

import pytest

from mutate4py._measure_record import (
    FixtureSetup,
    ImportEdge,
    SessionFacts,
    SessionLog,
    Timing,
    core_from_sys_info,
    dump_record,
    load_record,
    module_paths_of,
)


def _session(**overrides) -> SessionFacts:
    facts = {
        "core": "ctrace",
        "collected": 1,
        "args": ("tests",),
        "rootdir": "/proj",
        "plugin_files": (),
        "test_files": ("/proj/tests/test_a.py",),
    }
    facts.update(overrides)
    return SessionFacts(**facts)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tracer", "core"),
    [("CTracer", "ctrace"), ("PyTracer", "pytrace"), ("SysMonitor", "sysmon")],
)
def test_the_effective_core_is_read_from_coverage_sys_info(tracer, core):
    assert core_from_sys_info([("version", "7.13.5"), ("core", tracer)]) == core


@pytest.mark.unit
def test_a_tests_duration_spans_setup_call_and_teardown_with_setup_kept_apart():
    log = SessionLog()
    log.test_started("tests/test_a.py::test_x", ("tmp_path",))
    log.test_phase("tests/test_a.py::test_x", "setup", 0.25, failed=False)
    log.test_phase("tests/test_a.py::test_x", "call", 0.5, failed=False)
    log.test_phase("tests/test_a.py::test_x", "teardown", 0.125, failed=False)

    record = log.finish(_session())

    assert record.tests["tests/test_a.py::test_x"] == Timing(duration=0.875, setup=0.25)
    assert record.failed == ()


@pytest.mark.unit
def test_failing_tests_and_collection_errors_are_named_once_each():
    log = SessionLog()
    log.test_phase("tests/test_a.py::test_x", "setup", 0.0, failed=True)
    log.test_phase("tests/test_a.py::test_x", "teardown", 0.0, failed=True)
    log.test_phase("tests/test_a.py::test_y", "call", 0.0, failed=False)
    log.collection_failed("tests/test_broken.py")

    assert log.finish(_session()).failed == ("tests/test_a.py::test_x", "tests/test_broken.py")


@pytest.mark.unit
def test_a_fixture_setup_is_charged_to_the_file_of_the_test_that_triggered_it():
    log = SessionLog()
    log.test_started("tests/test_a.py::test_x", ("db", "tmp_path"))
    log.fixture_set_up("db", "session", 1.5)
    log.test_started("tests/sub/test_b.py::test_y[1]", ("db",))
    log.fixture_set_up("row", "function", 0.25)

    record = log.finish(_session())

    assert record.fixture_setups == (
        FixtureSetup(fixture="db", scope="session", duration=1.5, nodeid="tests/test_a.py::test_x"),
        FixtureSetup(fixture="row", scope="function", duration=0.25, nodeid="tests/sub/test_b.py::test_y[1]"),
    )
    assert record.requested == {
        "tests/test_a.py::test_x": ("db", "tmp_path"),
        "tests/sub/test_b.py::test_y[1]": ("db",),
    }


@pytest.mark.unit
def test_conftests_are_the_registered_plugins_named_conftest():
    facts = _session(plugin_files=("/proj/conftest.py", "/proj/tests/conftest.py", "/venv/pytest_cov/plugin.py"))

    assert SessionLog().finish(facts).conftests == ("/proj/conftest.py", "/proj/tests/conftest.py")


@pytest.mark.unit
def test_a_record_survives_its_json_round_trip():
    log = SessionLog()
    log.test_started("tests/test_a.py::test_x", ("db",))
    log.test_phase("tests/test_a.py::test_x", "call", 0.5, failed=True)
    log.fixture_set_up("db", "module", 0.75)
    record = log.finish(_session(plugin_files=("/proj/tests/conftest.py",)))

    assert load_record(dump_record(record)) == record


@pytest.mark.unit
def test_the_import_edges_module_paths_and_session_roots_are_kept_and_survive_the_round_trip():
    edge = ImportEdge(
        importer="/proj/tests/test_a.py", package="tests", name="calc", level=0, fromlist=("add",), via="import"
    )
    bootstrap = ImportEdge(importer=None, package=None, name="pytest", level=0, fromlist=(), via="import")
    facts = _session(
        plugin_files=("/proj/conftest.py", "/venv/pytest_cov/plugin.py", "/proj/myplugin.py"),
        imports=(edge, bootstrap),
        module_paths={"calc": "/proj/calc.py"},
    )

    record = SessionLog().finish(facts)

    assert record.imports == (edge, bootstrap)
    assert record.module_paths == {"calc": "/proj/calc.py"}
    assert record.session_roots == ("/venv/pytest_cov/plugin.py", "/proj/myplugin.py")
    assert load_record(dump_record(record)) == record


@pytest.mark.unit
def test_every_file_path_in_the_record_is_stored_resolved_through_a_symlink(tmp_path):
    real = tmp_path / "real"
    (real / "tests").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    canonical = os.path.realpath(real)
    helper = os.path.join(link, "tests", "helpers.py")
    facts = _session(
        rootdir=str(link),
        test_files=(os.path.join(link, "tests", "test_a.py"),),
        plugin_files=(os.path.join(link, "tests", "conftest.py"),),
        module_paths={"helpers": helper},
        imports=(
            ImportEdge(
                importer=os.path.join(link, "tests", "test_a.py"),
                package="tests",
                name="helpers",
                level=0,
                fromlist=(),
                via="import",
            ),
        ),
    )

    record = SessionLog().finish(facts)

    assert record.rootdir == canonical
    assert record.test_files == (os.path.join(canonical, "tests", "test_a.py"),)
    assert record.conftests == (os.path.join(canonical, "tests", "conftest.py"),)
    assert record.module_paths == {"helpers": os.path.join(canonical, "tests", "helpers.py")}
    assert record.imports[0].importer == os.path.join(canonical, "tests", "test_a.py")


@pytest.mark.unit
def test_module_paths_of_keeps_only_the_modules_with_a_file_path():
    modules = {
        "pkg": SimpleNamespace(__file__="/proj/pkg/__init__.py"),
        "builtin": SimpleNamespace(),
        "namespace": SimpleNamespace(__file__=None),
    }

    assert module_paths_of(modules) == {"pkg": "/proj/pkg/__init__.py"}


def _code_files_of(files_by_test: dict[str, tuple[str, ...]], **overrides) -> dict[str, tuple[str, ...]]:
    log = SessionLog()
    for nodeid, files in files_by_test.items():
        log.test_started(nodeid, (), files)
    return log.finish(_session(**overrides)).test_code_files


@pytest.mark.unit
def test_each_tests_code_files_are_kept_in_order_without_repeats():
    files = ("/proj/tests/test_a.py", "/proj/tests/box_checks.py", "/proj/box_base.py", "/proj/tests/test_a.py")

    assert _code_files_of({"tests/test_a.py::test_x": files}) == {
        "tests/test_a.py::test_x": ("/proj/tests/test_a.py", "/proj/tests/box_checks.py", "/proj/box_base.py")
    }


@pytest.mark.unit
@pytest.mark.parametrize(
    "outside",
    [
        "/other/lib.py",
        "/projx/lib.py",
        "/proj/.venv/lib/python3.13/site-packages/django/test/testcases.py",
        "/proj/venv/lib/x.py",
        "/proj/node_modules/x.py",
        "/proj/tests/__pycache__/x.py",
        "/proj/env/lib/python3.13/site-packages/x.py",
        "/proj/.tox/py313/x.py",
        "/proj/pkg/.hidden/x.py",
        "/proj/pkg/sub/site-packages/x.py",
    ],
)
def test_a_code_file_outside_the_project_or_inside_its_environment_folders_is_not_kept(outside):
    kept = "/proj/tests/box_checks.py"

    assert _code_files_of({"tests/test_a.py::test_x": (outside, kept)}) == {"tests/test_a.py::test_x": (kept,)}


@pytest.mark.unit
def test_a_test_with_no_code_file_of_the_project_is_left_out():
    assert _code_files_of(
        {
            "tests/test_a.py::test_none": ("/other/lib.py",),
            "tests/test_a.py::test_empty": (),
            "tests/test_a.py::test_some": ("/proj/tests/box_checks.py",),
        }
    ) == {"tests/test_a.py::test_some": ("/proj/tests/box_checks.py",)}


@pytest.mark.unit
def test_a_test_started_without_code_files_records_none():
    log = SessionLog()
    log.test_started("tests/test_a.py::test_x", ("db",))

    assert log.finish(_session()).test_code_files == {}


@pytest.mark.unit
def test_a_code_file_is_stored_resolved_through_a_symlink_and_judged_against_the_resolved_rootdir(tmp_path):
    real = tmp_path / "real"
    (real / "tests").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    through_link = os.path.join(link, "tests", "box_checks.py")

    kept = _code_files_of({"tests/test_a.py::test_x": (through_link,)}, rootdir=str(link))

    assert kept == {"tests/test_a.py::test_x": (os.path.join(os.path.realpath(real), "tests", "box_checks.py"),)}


@pytest.mark.unit
def test_the_code_files_survive_the_round_trip():
    log = SessionLog()
    log.test_started("tests/test_a.py::test_x", (), ("/proj/tests/box_checks.py",))
    record = log.finish(_session())

    assert record.test_code_files == {"tests/test_a.py::test_x": ("/proj/tests/box_checks.py",)}
    assert load_record(dump_record(record)) == record
