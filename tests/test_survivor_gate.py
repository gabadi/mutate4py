"""Survivor gate: a scored run with an unaccepted survivor exits 3."""

import io
import json
import os
from contextlib import redirect_stdout

import pytest

from ._measurement_helpers import measurement_for
from ._pytest_project_helpers import (
    write_always_passing_pytest_project,
    write_content_check_pytest_project,
    write_sleep_if_mutated_pytest_project,
)
from mutate4py._discovery import discover_sites
from mutate4py._fingerprint_record import proven_fingerprint
from mutate4py._runner import RunMutationsRequest, check_manifest, run_mutations, update_manifest

_SRC = "def f(a, b):\n    return a > b\n"
_TWO_FUNCTIONS = "def f(a, b):\n    return a > b\n\n\ndef g(a, b):\n    return a > b\n"

_CONFIRMATION_STARTUP_FLOOR = 5.0


def _write_source(tmp_path, source=_SRC):
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(source)
    return src_path, discover_sites(source)


def _covering(src_path, lines):
    """A Measurement in which the suite reached `lines` at import time (Empty context)."""
    return measurement_for(os.path.abspath(src_path), {"": lines}, wall=0.01)


def _covering_all(src_path, sites):
    return _covering(src_path, [s.line for s in sites])


def _request(tmp_path, src_path, measurement, pytest_args, **extra):
    return RunMutationsRequest(
        path=src_path,
        source=extra.pop("source", _SRC),
        measurement=measurement,
        pytest_args=pytest_args,
        timeout_factor=extra.pop("timeout_factor", 10),
        min_timeout=extra.pop("min_timeout", _CONFIRMATION_STARTUP_FLOOR),
        warning_threshold=1000,
        cwd=str(tmp_path),
        **extra,
    )


def _run(tmp_path, src_path, measurement, pytest_args, **extra):
    request = _request(tmp_path, src_path, measurement, pytest_args, **extra)
    with redirect_stdout(io.StringIO()):
        return run_mutations(request)


@pytest.mark.system
def test_run_mutations_returns_3_when_a_mutant_survives(tmp_path):
    src_path, sites = _write_source(tmp_path)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))

    assert _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args) == 3


@pytest.mark.system
def test_run_mutations_returns_0_when_survivors_allowed(tmp_path):
    src_path, sites = _write_source(tmp_path)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))

    assert _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, allow_survivors=True) == 0


@pytest.mark.system
def test_run_mutations_timeout_is_not_a_survivor(tmp_path):
    src_path, sites = _write_source(tmp_path)
    pytest_args = write_sleep_if_mutated_pytest_project(str(tmp_path), src_path, sites[0].mutant_text, 5)

    measurement = _covering_all(src_path, sites)
    assert _run(tmp_path, src_path, measurement, pytest_args, timeout_factor=1, min_timeout=0.1) == 0


@pytest.mark.system
def test_run_mutations_exits_0_when_every_survivor_is_accepted(tmp_path):
    marked = "def f(a, b):\n    return a > b  # mutate4py: equivalent same for all inputs\n"
    src_path, sites = _write_source(tmp_path, marked)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))

    code = _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, source=marked, manifest_file=True)
    assert code == 0

    fn = _recorded_function(src_path)
    assert fn["survivors"] == []
    assert fn["accepted"][0]["reason"] == "same for all inputs"


@pytest.mark.system
def test_empty_marker_reason_returns_2_before_baseline(tmp_path):
    bare = "def f(a, b):\n    return a > b  # mutate4py: equivalent\n"
    src_path, sites = _write_source(tmp_path, bare)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))
    request = _request(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, source=bare)

    out = io.StringIO()
    with redirect_stdout(out):
        code = run_mutations(request)

    assert code == 2
    assert not os.path.exists(src_path + ".bak")
    with open(src_path) as f:
        assert f.read() == bare
    assert "Mutation Report" not in out.getvalue()


@pytest.mark.unit
def test_allow_survivors_defaults_false_and_parses():
    from mutate4py.__main__ import _build_parser

    parser = _build_parser()

    assert parser.parse_args(["calc.py"]).allow_survivors is False
    assert parser.parse_args(["calc.py", "--allow-survivors"]).allow_survivors is True


@pytest.mark.unit
@pytest.mark.parametrize("mode", ["--scan", "--update-manifest", "--check-manifest"])
def test_allow_survivors_rejected_with_no_run_mode(mode):
    from mutate4py.__main__ import _build_parser
    from mutate4py._cli_validation import ValidationError, _validate_mutual_exclusions

    args = _build_parser().parse_args(["calc.py", mode, "--allow-survivors"])

    with pytest.raises(ValidationError) as exc:
        _validate_mutual_exclusions(args)
    assert exc.value.exit_code == 2


@pytest.mark.unit
def test_run_on_file_passes_allow_survivors(monkeypatch):
    from mutate4py.__main__ import _build_parser
    from mutate4py._dispatch import _run_on_file

    captured = {}

    def fake_run_mutations(request):
        captured["request"] = request
        return 0

    monkeypatch.setattr("mutate4py._dispatch.run_mutations", fake_run_mutations)

    args = _build_parser().parse_args(["calc.py", "--allow-survivors"])
    _run_on_file(args, "calc.py", _SRC, "/cwd")

    assert captured["request"].allow_survivors is True


_SURVIVOR_FN = "func/f"


def _recorded_function(src_path, function_id=_SURVIVOR_FN):
    from mutate4py._manifest_storage import read_sidecar_manifest

    manifest, _ = read_sidecar_manifest(src_path)
    return next(fn for fn in manifest["functions"] if fn["id"] == function_id)


@pytest.mark.system
def test_scored_run_records_survivor_in_sidecar(tmp_path):
    src_path, sites = _write_source(tmp_path)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))

    assert _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, manifest_file=True) == 3

    fn = _recorded_function(src_path)
    assert fn["score"] == {"killed": 0, "survived": 1, "uncovered": 0}
    assert fn["survivors"] == [{"line": sites[0].line, "desc": sites[0].desc}]


@pytest.mark.system
def test_default_rerun_retries_survivor_function_once_its_tests_change_and_clears_it(tmp_path):
    src_path, sites = _write_source(tmp_path)
    context = "tests/test_content_check.py::test_not_mutated"
    measurement = measurement_for(os.path.abspath(src_path), {context: [s.line for s in sites]}, wall=0.01)
    pytest_args = write_content_check_pytest_project(str(tmp_path), src_path, "NEVER_PRESENT_IN_THE_SOURCE")
    assert _run(tmp_path, src_path, measurement, pytest_args, manifest_file=True) == 3
    assert _recorded_function(src_path)["survivors"] == [{"line": sites[0].line, "desc": sites[0].desc}]

    pytest_args = write_content_check_pytest_project(str(tmp_path), src_path, sites[0].mutant_text)
    assert _run(tmp_path, src_path, measurement, pytest_args, manifest_file=True) == 0

    fn = _recorded_function(src_path)
    assert fn["survivors"] == []
    assert fn["score"]["survived"] == 0


@pytest.mark.system
def test_default_run_without_coverage_keeps_recorded_survivor(tmp_path):
    src_path, sites = _write_source(tmp_path)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))
    assert _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, manifest_file=True) == 3

    assert _run(tmp_path, src_path, _covering(src_path, []), pytest_args, manifest_file=True) == 3

    assert _recorded_function(src_path)["survivors"] == [{"line": sites[0].line, "desc": sites[0].desc}]
    with open(src_path) as f:
        assert check_manifest(path=src_path, source=f.read(), manifest_file=True) == 1


_TWO_SITES_IN_F = "def f(a, b):\n    x = a > b\n    return x < b\n"


@pytest.mark.system
def test_default_run_keeps_survivor_whose_line_lost_coverage(tmp_path):
    src_path, sites = _write_source(tmp_path, _TWO_SITES_IN_F)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))
    run = dict(source=_TWO_SITES_IN_F, manifest_file=True)
    assert _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, **run) == 3
    lost, kept = sites[0], sites[-1]

    assert _run(tmp_path, src_path, _covering(src_path, [kept.line]), pytest_args, **run) == 3

    assert {"line": lost.line, "desc": lost.desc} in _recorded_function(src_path)["survivors"]


@pytest.mark.system
def test_default_run_scores_every_function_of_a_014_sidecar(tmp_path):
    src_path = str(tmp_path / "calc.py")
    with open(src_path, "w") as f:
        f.write(_TWO_FUNCTIONS)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))
    assert update_manifest(path=src_path, source=_TWO_FUNCTIONS, manifest_file=True) == 0

    measurement = _covering(src_path, [2])
    assert _run(tmp_path, src_path, measurement, pytest_args, source=_TWO_FUNCTIONS, manifest_file=True) == 3

    with open(src_path + ".manifest.json") as f:
        after = json.load(f)
    assert all("score" in fn for fn in after["functions"])
    assert _recorded_function(src_path)["score"] == {"killed": 0, "survived": 1, "uncovered": 0}
    assert _recorded_function(src_path, "func/g")["score"] == {"killed": 0, "survived": 0, "uncovered": 1}
    assert "tests_fingerprint" not in after
    assert proven_fingerprint(str(tmp_path), src_path, after) is not None


@pytest.mark.unit
def test_compute_manifest_diff_includes_functions_with_survivors(tmp_path):
    from mutate4py._manifest import build_manifest
    from mutate4py._manifest_storage import ManifestLocation, write_sidecar_manifest
    from mutate4py._source_loading import _compute_manifest_diff

    src_path = str(tmp_path / "calc.py")
    manifest = build_manifest(_SRC)
    manifest["functions"][0].update(
        score={"killed": 0, "survived": 1, "uncovered": 0},
        survivors=[{"line": 2, "desc": "a > b -> a >= b"}],
        accepted=[],
    )
    write_sidecar_manifest(src_path, manifest)

    changed = _compute_manifest_diff(_SRC, ManifestLocation(path=src_path, manifest_file=True)).changed_fn_ids

    assert changed == {_SURVIVOR_FN}


@pytest.mark.unit
def test_compute_manifest_diff_includes_functions_without_a_score_block(tmp_path):
    from mutate4py._manifest import build_manifest
    from mutate4py._manifest_storage import ManifestLocation, write_sidecar_manifest
    from mutate4py._source_loading import _compute_manifest_diff

    src_path = str(tmp_path / "calc.py")
    write_sidecar_manifest(src_path, build_manifest(_SRC))

    changed = _compute_manifest_diff(_SRC, ManifestLocation(path=src_path, manifest_file=True)).changed_fn_ids

    assert changed == {_SURVIVOR_FN}


@pytest.mark.unit
def test_compute_manifest_diff_leaves_out_a_scored_function_without_survivors(tmp_path):
    from mutate4py._manifest import build_manifest
    from mutate4py._manifest_storage import ManifestLocation, write_sidecar_manifest
    from mutate4py._source_loading import _compute_manifest_diff

    src_path = str(tmp_path / "calc.py")
    manifest = build_manifest(_SRC)
    manifest["functions"][0].update(score={"killed": 1, "survived": 0, "uncovered": 0}, survivors=[], accepted=[])
    write_sidecar_manifest(src_path, manifest)

    changed = _compute_manifest_diff(_SRC, ManifestLocation(path=src_path, manifest_file=True)).changed_fn_ids

    assert changed == set()


@pytest.mark.unit
def test_finalize_source_without_scored_run_keeps_unchanged_scores(tmp_path):
    from mutate4py._manifest import build_manifest
    from mutate4py._manifest_storage import ManifestLocation
    from mutate4py._source_loading import _finalize_source

    src_path = str(tmp_path / "calc.py")
    bak_path = src_path + ".bak"
    with open(src_path, "w") as f:
        f.write(_SRC)
    existing = build_manifest(_SRC)
    survivors = [{"line": 2, "desc": "a > b -> a >= b"}]
    existing["functions"][0].update(
        score={"killed": 0, "survived": 1, "uncovered": 0}, survivors=survivors, accepted=[]
    )

    _finalize_source(
        _SRC,
        bak_path,
        ManifestLocation(path=src_path, manifest_file=True),
        cwd=str(tmp_path),
        existing_manifest=existing,
    )

    fn = _recorded_function(src_path)
    assert fn["score"] == {"killed": 0, "survived": 1, "uncovered": 0}
    assert fn["survivors"] == survivors


_MARKED = "def f(a, b):\n    return a > b  # mutate4py: equivalent same for all inputs\n"
_UNMARKED = "def f(a, b):\n    return a > b\n"


@pytest.mark.system
def test_default_rerun_retests_function_whose_marker_was_removed(tmp_path):
    src_path, sites = _write_source(tmp_path, _MARKED)
    pytest_args = write_always_passing_pytest_project(str(tmp_path))
    assert (
        _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, source=_MARKED, manifest_file=True) == 0
    )
    assert _recorded_function(src_path)["accepted"] == [
        {"line": sites[0].line, "desc": sites[0].desc, "reason": "same for all inputs"}
    ]

    src_path, sites = _write_source(tmp_path, _UNMARKED)
    assert (
        _run(tmp_path, src_path, _covering_all(src_path, sites), pytest_args, source=_UNMARKED, manifest_file=True) == 3
    )

    assert _recorded_function(src_path)["accepted"] == []


_MEMOISED = "_cache = {}\n\n\ndef f(a):\n    if a not in _cache:\n        _cache[a] = a * 3 + 1\n    return _cache[a]\n"


def _write_memoised_project(tmp_path) -> list[str]:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / "test_a_first_call.py").write_text(
        "from calc import f\n\n\ndef test_first_call_is_positive():\n    assert f(2) > 0\n"
    )
    (tests_dir / "test_b_cached_call.py").write_text(
        "from calc import f\n\n\ndef test_cached_call_is_seven():\n    assert f(2) == 7\n"
    )
    return ["-q", "tests"]


@pytest.mark.system
def test_memoised_body_survivor_is_confirmed_killed_by_the_full_set(tmp_path):
    src_path, _ = _write_source(tmp_path, _MEMOISED)
    pytest_args = _write_memoised_project(tmp_path)
    body_lines = [5, 6, 7]
    measurement = measurement_for(
        os.path.abspath(src_path),
        {"tests/test_a_first_call.py::test_first_call_is_positive": body_lines},
        wall=0.01,
    )

    assert _run(tmp_path, src_path, measurement, pytest_args, source=_MEMOISED, manifest_file=True) == 0

    fn = _recorded_function(src_path)
    assert fn["survivors"] == []
    assert fn["score"]["survived"] == 0
