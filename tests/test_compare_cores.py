"""Unit tests for scripts/compare_cores.py, which says whether two coverage cores give the same Test map."""

import importlib.util
from pathlib import Path

import pytest

from ._measurement_helpers import measurement_for

REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("compare_cores", REPO_ROOT / "scripts" / "compare_cores.py")
compare = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(compare)


def _measurement(tmp_path, lines_by_context):
    target = tmp_path / "mod.py"
    target.write_text("x = 1\n")
    for context in lines_by_context:
        if context:
            test_file = tmp_path / context.split("::")[0]
            test_file.parent.mkdir(parents=True, exist_ok=True)
            test_file.write_text("")
    return measurement_for(str(target), lines_by_context), str(target)


@pytest.mark.unit
def test_the_pairs_of_a_measurement_are_its_named_contexts_and_its_empty_context(tmp_path):
    named = "tests/test_a.py::test_one"
    measurement, path = _measurement(tmp_path, {"": [1, 2], named: [2, 3]})

    assert compare.pairs_of(measurement, [path]) == {(path, 1, ""), (path, 2, ""), (path, 2, named), (path, 3, named)}


@pytest.mark.unit
def test_two_equal_maps_are_reported_identical():
    pairs = {("m.py", 1, ""), ("m.py", 2, "t::a")}

    lines = compare.report_lines(pairs, set(pairs))

    assert lines == [
        "lines: ctrace=2 sysmon=2",
        "(line, context) pairs: ctrace=2 sysmon=2",
        "pairs only in ctrace: 0",
        "pairs only in sysmon: 0",
        "lines whose contexts differ: 0",
        "identical: True",
    ]


@pytest.mark.unit
def test_pairs_held_by_one_core_only_are_counted_per_core_and_per_line():
    ctrace = {("m.py", 1, ""), ("m.py", 2, "t::a"), ("m.py", 2, "t::b")}
    sysmon = {("m.py", 1, ""), ("m.py", 2, "t::a"), ("m.py", 3, "t::a")}

    lines = compare.report_lines(ctrace, sysmon)

    assert lines == [
        "lines: ctrace=2 sysmon=3",
        "(line, context) pairs: ctrace=3 sysmon=3",
        "pairs only in ctrace: 1",
        "pairs only in sysmon: 1",
        "lines whose contexts differ: 2",
        "identical: False",
    ]


@pytest.mark.unit
def test_the_targets_are_the_python_files_below_the_root_less_the_excluded_ones(tmp_path):
    for name in ("pkg/a.py", "pkg/sub/b.py", "pkg/skip_me.py", "other/c.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")

    assert compare._targets(str(tmp_path), "pkg", ["skip_me"]) == ("pkg/a.py", "pkg/sub/b.py")


@pytest.mark.unit
def test_an_excluded_word_is_matched_against_the_path_below_the_project_not_the_whole_path(tmp_path):
    project = tmp_path / "skip_me_dir"
    (project / "pkg").mkdir(parents=True)
    (project / "pkg" / "a.py").write_text("")

    assert compare._targets(str(project), "pkg", ["skip_me"]) == ("pkg/a.py",)


@pytest.mark.unit
@pytest.mark.parametrize(("same", "status"), [(True, 0), (False, 1)])
def test_the_script_measures_each_core_and_exits_1_when_the_maps_differ(tmp_path, monkeypatch, capsys, same, status):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("")
    asked = []

    def fake_measure(core, cwd, targets, pytest_args):
        asked.append((core, cwd, targets, tuple(pytest_args)))
        return core

    def fake_pairs(measurement, paths):
        extra = {("a.py", 2, "")} if measurement == "sysmon" and not same else set()
        return {("a.py", 1, "")} | extra

    monkeypatch.setattr(compare, "_measure", fake_measure)
    monkeypatch.setattr(compare, "pairs_of", fake_pairs)

    code = compare.main([str(tmp_path), "pkg", "--", "-q", "tests"])

    assert code == status
    assert asked == [
        ("ctrace", str(tmp_path), ("pkg/a.py",), ("-q", "tests")),
        ("sysmon", str(tmp_path), ("pkg/a.py",), ("-q", "tests")),
    ]
    assert capsys.readouterr().out.startswith("files: 1\n")
