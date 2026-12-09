"""CLI-level system tests for directory/glob/union dispatch (__main__)."""

import os
import subprocess
import sys

import pytest


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _run_cli_path(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "mutate4py", path] + list(args),
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env={**os.environ, "PYTHONPATH": os.path.join(REPO_ROOT, "src")},
        timeout=30,
    )


def _run_cli_in(cwd: str, *args: str) -> subprocess.CompletedProcess:
    """Run mutate4py with no positional path, from a given cwd."""
    return subprocess.run(
        [sys.executable, "-m", "mutate4py"] + list(args),
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": os.path.join(REPO_ROOT, "src")},
        timeout=30,
    )


def _make_src_dir(tmp_path, files: dict[str, str]) -> str:
    """Create a directory with given {filename: content} mapping; return dir path."""
    d = tmp_path / "src"
    d.mkdir()
    for name, content in files.items():
        (d / name).write_text(content)
    return str(d)


@pytest.mark.system
def test_directory_check_manifest_all_missing_exits_1(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "def f(): pass\n", "b.py": "def g(): pass\n"})
    result = _run_cli_path(d, "--check-manifest")
    assert result.returncode == 1
    assert "Manifest missing:" in result.stdout


@pytest.mark.system
def test_directory_check_manifest_all_current_exits_0(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    for name in ("a.py", "b.py"):
        p = d / name
        p.write_text("def f(): pass\n")
        setup = _run_cli_path(str(p), "--update-manifest")
        assert setup.returncode == 0

    result = _run_cli_path(str(d), "--check-manifest")
    assert result.returncode == 0
    assert "Manifest current:" in result.stdout


@pytest.mark.system
def test_directory_check_manifest_one_stale_exits_1(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    p_a = d / "a.py"
    p_a.write_text("def f(): pass\n")
    setup = _run_cli_path(str(p_a), "--update-manifest")
    assert setup.returncode == 0

    p_b = d / "b.py"
    p_b.write_text("def g(): pass\n")

    result = _run_cli_path(str(d), "--check-manifest")
    assert result.returncode == 1
    assert "Manifest missing:" in result.stdout
    assert "Manifest current:" in result.stdout


@pytest.mark.system
def test_directory_check_manifest_excluded_file_ignored_exits_0(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    p_a = d / "a.py"
    p_a.write_text("def f(): pass\n")
    setup = _run_cli_path(str(p_a), "--update-manifest")
    assert setup.returncode == 0

    (d / "b.py").write_text("def g(): pass\n")

    result = _run_cli_path(str(d), "--check-manifest", "--exclude", "**/b.py")
    assert result.returncode == 0
    assert "Manifest current:" in result.stdout
    assert "b.py" not in result.stdout


@pytest.mark.system
def test_directory_check_manifest_stale_survivor_exits_1(tmp_path):
    """One non-excluded stale file still fails, reporting only that file."""
    d = tmp_path / "src"
    d.mkdir()
    p_a = d / "a.py"
    p_a.write_text("def f(): pass\n")
    setup = _run_cli_path(str(p_a), "--update-manifest")
    assert setup.returncode == 0

    (d / "b.py").write_text("def g(): pass\n")
    (d / "c.py").write_text("def h(): pass\n")

    result = _run_cli_path(str(d), "--check-manifest", "--exclude", "**/c.py")
    assert result.returncode == 1
    assert "Manifest missing:" in result.stdout
    assert "b.py" in result.stdout
    assert "c.py" not in result.stdout


@pytest.mark.system
def test_directory_all_files_excluded_exits_2(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "def f(): pass\n", "b.py": "def g(): pass\n"})
    result = _run_cli_path(d, "--check-manifest", "--exclude", "**/*.py")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr
    assert result.stdout == ""


@pytest.mark.system
def test_directory_with_no_py_files_exits_2(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    (d / "README.md").write_text("docs\n")
    result = _run_cli_path(str(d), "--check-manifest")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr


@pytest.mark.system
def test_directory_all_files_excluded_exits_2_in_scan_mode(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "x = 1\n"})
    result = _run_cli_path(d, "--scan", "--exclude", "**/*.py")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr


@pytest.mark.system
def test_directory_all_files_excluded_exits_2_in_update_manifest_mode(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "x = 1\n"})
    result = _run_cli_path(d, "--update-manifest", "--exclude", "**/*.py")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr
    assert "mutate4py-manifest-begin" not in (tmp_path / "src" / "a.py").read_text()


@pytest.mark.system
def test_directory_all_files_excluded_exits_2_in_run_mode(tmp_path):
    """Run mode bails before acquiring coverage or timing a baseline."""
    d = _make_src_dir(tmp_path, {"a.py": "x = 1\n"})
    result = _run_cli_path(d, "--exclude", "**/*.py")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr


@pytest.mark.system
def test_directory_verbose_reports_excluded_files(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "def f(): pass\n", "b.py": "def g(): pass\n"})
    result = _run_cli_path(d, "--check-manifest", "--exclude", "**/b.py", "--verbose")
    assert f"Excluded: {os.path.join(d, 'b.py')}" in result.stdout
    assert "Excluded: " + os.path.join(d, "a.py") not in result.stdout


@pytest.mark.system
def test_directory_excluded_files_are_silent_without_verbose(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "def f(): pass\n", "b.py": "def g(): pass\n"})
    result = _run_cli_path(d, "--check-manifest", "--exclude", "**/b.py")
    assert "Excluded:" not in result.stdout
    assert "b.py" not in result.stdout


@pytest.mark.system
def test_directory_two_exclude_flags_both_take_effect(tmp_path):
    d = _make_pkg_tree(tmp_path)
    result = _run_cli_path(
        d,
        "--check-manifest",
        "--exclude",
        "**/__init__.py",
        "--exclude",
        "**/sub/deep.py",
        "--verbose",
    )
    assert f"Excluded: {os.path.join(d, '__init__.py')}" in result.stdout
    assert f"Excluded: {os.path.join(d, 'sub', '__init__.py')}" in result.stdout
    assert f"Excluded: {os.path.join(d, 'sub', 'deep.py')}" in result.stdout
    assert "Excluded: " + os.path.join(d, "mod.py") not in result.stdout
    assert "Manifest missing: " + os.path.join(d, "mod.py") in result.stdout


@pytest.mark.system
def test_single_file_matching_exclude_exits_2(tmp_path):
    p = tmp_path / "mod.py"
    p.write_text("def f(): pass\n")
    result = _run_cli_path(str(p), "--check-manifest", "--exclude", "**/mod.py")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr
    assert "Manifest missing:" not in result.stdout


@pytest.mark.system
def test_missing_single_file_reports_not_found_even_when_excluded(tmp_path):
    """A path that does not exist reports the real error, never 'excluded'."""
    missing = str(tmp_path / "mod.py")
    result = _run_cli_path(missing, "--check-manifest", "--exclude", "**/mod.py")
    assert result.returncode == 2
    assert "No such file or directory" in result.stderr
    assert "no Python files to process" not in result.stderr


@pytest.mark.system
def test_existing_single_file_matching_exclude_reports_exclusion_not_not_found(
    tmp_path,
):
    """The companion ordering: an existing target that matches is an exclusion."""
    p = tmp_path / "mod.py"
    p.write_text("def f(): pass\n")
    result = _run_cli_path(str(p), "--check-manifest", "--exclude", "**/mod.py")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr
    assert "No such file or directory" not in result.stderr


@pytest.mark.system
def test_single_file_verbose_reports_the_excluded_target(tmp_path):
    p = tmp_path / "mod.py"
    p.write_text("def f(): pass\n")
    result = _run_cli_path(str(p), "--check-manifest", "--exclude", "**/mod.py", "--verbose")
    assert f"Excluded: {p}" in result.stdout


@pytest.mark.system
def test_single_file_not_matching_exclude_is_a_no_op(tmp_path):
    p = tmp_path / "mod.py"
    p.write_text("def f(): pass\n")
    result = _run_cli_path(str(p), "--check-manifest", "--exclude", "**/other.py")
    assert result.returncode == 1
    assert "Manifest missing:" in result.stdout


@pytest.mark.system
def test_directory_update_manifest_processes_all_files(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "def f(): pass\n", "b.py": "def g(): pass\n"})
    result = _run_cli_path(d, "--update-manifest")
    assert result.returncode == 0
    for name in ("a.py", "b.py"):
        content = (tmp_path / "src" / name).read_text()
        assert "mutate4py-manifest-begin" in content


@pytest.mark.system
def test_directory_scan_processes_all_files(tmp_path):
    d = _make_src_dir(tmp_path, {"a.py": "x = a > b\n", "b.py": "y = c + d\n"})
    result = _run_cli_path(d, "--scan")
    assert result.returncode == 0
    assert result.stdout.count("Mutation scan:") == 2


@pytest.mark.system
def test_directory_manifest_file_writes_one_sidecar_per_file(tmp_path):
    import json

    d = _make_src_dir(
        tmp_path,
        {
            "a.py": "def f(a, b):\n    return a > b\n",
            "b.py": "def g(c, d):\n    return c + d\n",
        },
    )

    result = _run_cli_path(d, "--update-manifest", "--manifest-file")

    assert result.returncode == 0
    a_path = str(tmp_path / "src" / "a.py")
    b_path = str(tmp_path / "src" / "b.py")
    for path in (a_path, b_path):
        assert "mutate4py-manifest-begin" not in open(path).read()

    a_sidecar = json.loads(open(a_path + ".manifest.json").read())
    b_sidecar = json.loads(open(b_path + ".manifest.json").read())
    assert a_sidecar["functions"][0]["id"] == "func/f"
    assert b_sidecar["functions"][0]["id"] == "func/g"

    check_result = _run_cli_path(d, "--check-manifest", "--manifest-file")
    assert check_result.returncode == 0
    assert check_result.stdout.count("Manifest current:") == 2


def _make_pkg_tree(tmp_path) -> str:
    """pkg/{mod.py, __init__.py, sub/{deep.py, __init__.py}}; return pkg path."""
    d = tmp_path / "pkg"
    sub = d / "sub"
    sub.mkdir(parents=True)
    for p in (d / "mod.py", d / "__init__.py", sub / "deep.py", sub / "__init__.py"):
        p.write_text("x = 1\n")
    return str(d)


@pytest.mark.unit
def test_main_directory_run_mode_exits_1_when_measurement_has_no_tests(tmp_path, monkeypatch):
    import mutate4py.__main__ as m
    from mutate4py._measurement import MeasurementFailed

    def no_tests(**kwargs):
        raise MeasurementFailed(no_tests=True)

    monkeypatch.setattr("mutate4py._dispatch.measure_in_scratch", no_tests)
    d = tmp_path / "src"
    d.mkdir()
    (d / "a.py").write_text("x = a > b\n")
    sys.argv = ["mutate4py", str(d)]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 1


@pytest.mark.unit
def test_main_directory_check_manifest_missing_exits_1(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    (d / "a.py").write_text("def f(): pass\n")
    sys.argv = ["mutate4py", str(d), "--check-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 1
    assert "Manifest missing:" in capsys.readouterr().out


@pytest.mark.unit
def test_main_directory_check_manifest_current_exits_0(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    p = d / "a.py"
    p.write_text("def f(): pass\n")
    sys.argv = ["mutate4py", str(p), "--update-manifest"]
    with pytest.raises(SystemExit):
        m.main()
    capsys.readouterr()

    sys.argv = ["mutate4py", str(d), "--check-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 0
    assert "Manifest current:" in capsys.readouterr().out


@pytest.mark.unit
def test_main_directory_update_manifest_exits_0(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    (d / "a.py").write_text("def f(): pass\n")
    sys.argv = ["mutate4py", str(d), "--update-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 0
    assert "mutate4py-manifest-begin" in (d / "a.py").read_text()


@pytest.mark.unit
def test_main_directory_scan_exits_0(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    (d / "a.py").write_text("x = a > b\n")
    sys.argv = ["mutate4py", str(d), "--scan"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 0
    assert "Mutation scan:" in capsys.readouterr().out


@pytest.mark.unit
def test_main_directory_scan_continues_past_syntax_error(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    (d / "good.py").write_text("x = a > b\n")
    (d / "bad.py").write_text("def broken(:\n    pass\n")
    (d / "zlast.py").write_text("y = c > d\n")
    sys.argv = ["mutate4py", str(d), "--scan"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert f"Mutation scan: {d / 'good.py'}" in out
    assert f"Mutation scan: {d / 'zlast.py'}" in out
    assert f"error: cannot parse {d / 'bad.py'}:" in err
    assert "error: 1 files could not be parsed" in err
    assert "Traceback" not in err


@pytest.mark.system
def test_main_directory_run_mode_continues_past_syntax_error(tmp_path, capsys, monkeypatch):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    good = d / "good.py"
    bad = d / "bad.py"
    zlast = d / "zlast.py"
    good.write_text("def f(a, b):\n    return a > b\n")
    bad.write_text("def broken(:\n    pass\n")
    zlast.write_text("def g(c, d):\n    return c > d\n")

    (tmp_path / "conftest.py").write_text(f"import sys\n\nsys.path.insert(0, {str(d)!r})\n")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_suite.py").write_text(
        "from good import f\nfrom zlast import g\n\n\n"
        "def test_f():\n    assert f(2, 1)\n\n\n"
        "def test_g():\n    assert g(2, 1)\n"
    )
    monkeypatch.chdir(tmp_path)

    sys.argv = [
        "mutate4py",
        str(d),
        "--pytest-args",
        "-q tests",
        "--no-fork",
    ]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert f"Mutation run: {good}" in out
    assert f"Mutation run: {zlast}" in out
    assert f"error: cannot parse {bad}:" in err
    assert "error: 1 files could not be parsed" in err
    assert "Traceback" not in err


@pytest.mark.unit
def test_main_directory_update_manifest_continues_past_syntax_error(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    (d / "good.py").write_text("x = a > b\n")
    (d / "bad.py").write_text("def broken(:\n    pass\n")
    (d / "zlast.py").write_text("y = c > d\n")
    sys.argv = ["mutate4py", str(d), "--update-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "mutate4py-manifest-begin" in (d / "good.py").read_text()
    assert "mutate4py-manifest-begin" in (d / "zlast.py").read_text()
    assert (d / "bad.py").read_text() == "def broken(:\n    pass\n"
    assert f"error: cannot parse {d / 'bad.py'}:" in err
    assert "error: 1 files could not be parsed" in err
    assert "Traceback" not in err


@pytest.mark.unit
def test_main_directory_check_manifest_continues_past_a_hand_edited_syntax_error(tmp_path, capsys):
    import mutate4py.__main__ as m

    d = tmp_path / "src"
    d.mkdir()
    (d / "good.py").write_text("def f(): pass\n")
    (d / "zlast.py").write_text("def g(): pass\n")
    bad = d / "bad.py"
    bad.write_text("def f(): pass\n")
    sys.argv = ["mutate4py", str(bad), "--update-manifest"]
    with pytest.raises(SystemExit):
        m.main()
    capsys.readouterr()
    bad.write_text(bad.read_text().replace("def f(): pass\n", "def f(:\n    pass\n", 1))

    sys.argv = ["mutate4py", str(d), "--check-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert f"Manifest missing: {d / 'good.py'}" in out
    assert f"Manifest missing: {d / 'zlast.py'}" in out
    assert f"error: cannot parse {bad}:" in err
    assert "error: 1 files could not be parsed" in err
    assert "Traceback" not in err


@pytest.mark.unit
def test_main_single_file_syntax_error_exits_nonzero_no_traceback(tmp_path, capsys):
    import mutate4py.__main__ as m

    p = tmp_path / "bad.py"
    p.write_text("def broken(:\n    pass\n")
    sys.argv = ["mutate4py", str(p), "--scan"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert f"error: cannot parse {p}:" in err
    assert "Traceback" not in err


@pytest.mark.unit
def test_main_two_positionals_dispatches_the_union_path_in_process(tmp_path, capsys):
    import mutate4py.__main__ as m

    a_dir = tmp_path / "a_pkg"
    b_dir = tmp_path / "b_pkg"
    a_dir.mkdir()
    b_dir.mkdir()
    (a_dir / "a.py").write_text("def f(): pass\n")
    (b_dir / "b.py").write_text("def g(): pass\n")
    sys.argv = ["mutate4py", str(a_dir), str(b_dir), "--check-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert f"Manifest missing: {a_dir / 'a.py'}" in out
    assert f"Manifest missing: {b_dir / 'b.py'}" in out


@pytest.mark.unit
def test_main_union_batch_check_manifest_continues_past_a_hand_edited_syntax_error(tmp_path, capsys):
    import mutate4py.__main__ as m

    a_dir = tmp_path / "a_pkg"
    b_dir = tmp_path / "b_pkg"
    a_dir.mkdir()
    b_dir.mkdir()
    (a_dir / "a.py").write_text("def f(): pass\n")
    bad = a_dir / "bad.py"
    bad.write_text("def h(): pass\n")
    (b_dir / "b.py").write_text("def g(): pass\n")
    sys.argv = ["mutate4py", str(bad), "--update-manifest"]
    with pytest.raises(SystemExit):
        m.main()
    capsys.readouterr()
    bad.write_text(bad.read_text().replace("def h(): pass\n", "def h(:\n    pass\n", 1))

    sys.argv = ["mutate4py", str(a_dir), str(b_dir), "--check-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    assert f"Manifest missing: {a_dir / 'a.py'}" in out
    assert f"Manifest missing: {b_dir / 'b.py'}" in out
    assert f"error: cannot parse {bad}:" in err
    assert "error: 1 files could not be parsed" in err
    assert "Traceback" not in err


@pytest.mark.unit
def test_main_zero_positionals_dispatches_autodiscovery_in_process(tmp_path, capsys, monkeypatch):
    import mutate4py.__main__ as m

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "pyproject.toml").write_text("[tool.uv.workspace]\n")
    (ws / "a.py").write_text("def f(): pass\n")
    monkeypatch.chdir(ws)
    sys.argv = ["mutate4py", "--check-manifest"]
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 1
    assert f"Manifest missing: {ws / 'a.py'}" in capsys.readouterr().out


@pytest.mark.system
def test_union_glob_pattern_matching_two_files_processes_both(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    (d / "a.py").write_text("def f(): pass\n")
    (d / "b.py").write_text("def g(): pass\n")
    result = _run_cli_path(str(d / "*.py"), "--check-manifest")
    assert result.returncode == 1
    assert f"Manifest missing: {d / 'a.py'}" in result.stdout
    assert f"Manifest missing: {d / 'b.py'}" in result.stdout


@pytest.mark.system
def test_single_glob_match_dispatches_as_a_single_file(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    (d / "only.py").write_text("def f(): pass\n")
    result = _run_cli_path(str(d / "*.py"), "--check-manifest")
    assert result.returncode == 1
    assert f"Manifest missing: {d / 'only.py'}" in result.stdout


@pytest.mark.system
def test_glob_matched_non_py_file_is_dropped_silently(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    (d / "a.py").write_text("def f(): pass\n")
    (d / "README.md").write_text("docs\n")
    result = _run_cli_path(str(d / "*"), "--check-manifest")
    assert result.returncode == 1
    assert "README.md" not in result.stdout
    assert f"Manifest missing: {d / 'a.py'}" in result.stdout


@pytest.mark.system
def test_literal_non_py_single_target_is_never_dropped_for_its_suffix(tmp_path):
    p = tmp_path / "README.md"
    p.write_text("x = 1\n")
    result = _run_cli_path(str(p), "--check-manifest")
    assert result.returncode == 1
    assert f"Manifest missing: {p}" in result.stdout


@pytest.mark.system
def test_pattern_matching_nothing_exits_2_naming_the_pattern(tmp_path):
    pattern = str(tmp_path / "nosuch" / "*.py")
    result = _run_cli_path(pattern, "--check-manifest")
    assert result.returncode == 2
    assert pattern in result.stderr


@pytest.mark.system
def test_union_fails_fast_before_processing_any_file(tmp_path):
    a_dir = tmp_path / "a_pkg"
    a_dir.mkdir()
    (a_dir / "a.py").write_text("def f(): pass\n")
    missing = str(tmp_path / "no_such_file.py")
    result = _run_cli_path(str(a_dir), missing, "--check-manifest")
    assert result.returncode == 2
    assert result.stdout == ""
    assert missing in result.stderr


@pytest.mark.system
def test_union_dedups_the_same_root_given_twice(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    (d / "a.py").write_text("def f(): pass\n")
    result = _run_cli_path(str(d), str(d), "--check-manifest")
    assert result.returncode == 1
    assert result.stdout.count("a.py") == 1


@pytest.mark.system
def test_union_preserves_root_order_not_a_global_sort(tmp_path):
    z_dir = tmp_path / "z_pkg"
    a_dir = tmp_path / "a_pkg"
    z_dir.mkdir()
    a_dir.mkdir()
    (z_dir / "zz.py").write_text("def f(): pass\n")
    (a_dir / "aa.py").write_text("def g(): pass\n")
    result = _run_cli_path(str(z_dir), str(a_dir), "--check-manifest")
    assert result.stdout.index("zz.py") < result.stdout.index("aa.py")


@pytest.mark.system
def test_union_empty_root_is_silent_when_another_root_has_files(tmp_path):
    empty_dir = tmp_path / "empty_pkg"
    full_dir = tmp_path / "full_pkg"
    empty_dir.mkdir()
    full_dir.mkdir()
    (full_dir / "a.py").write_text("def f(): pass\n")
    result = _run_cli_path(str(empty_dir), str(full_dir), "--check-manifest")
    assert result.returncode == 1
    assert "no Python files to process" not in result.stderr


@pytest.mark.system
def test_union_whole_union_empty_exits_2(tmp_path):
    empty_a = tmp_path / "empty_a"
    empty_b = tmp_path / "empty_b"
    empty_a.mkdir()
    empty_b.mkdir()
    result = _run_cli_path(str(empty_a), str(empty_b), "--check-manifest")
    assert result.returncode == 2
    assert "error: no Python files to process." in result.stderr


@pytest.mark.system
def test_union_exclude_composes_with_multiple_roots(tmp_path):
    a_dir = tmp_path / "a_pkg"
    b_dir = tmp_path / "b_pkg"
    a_dir.mkdir()
    b_dir.mkdir()
    (a_dir / "a.py").write_text("def f(): pass\n")
    (b_dir / "b.py").write_text("def g(): pass\n")
    result = _run_cli_path(str(a_dir), str(b_dir), "--check-manifest", "--exclude", "**/b.py")
    assert result.returncode == 1
    assert f"Manifest missing: {a_dir / 'a.py'}" in result.stdout
    assert "b.py" not in result.stdout


@pytest.mark.system
def test_zero_positionals_triggers_autodiscovery(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "mutate4py", "--scan"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env={**os.environ, "PYTHONPATH": os.path.join(REPO_ROOT, "src")},
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert os.path.join(REPO_ROOT, "pyproject.toml") in result.stderr
    assert "[tool.uv.workspace]" in result.stderr


def _write_workspace(tmp_path, members=None, exclude=None):
    """Build a workspace at tmp_path/"ws"; return its path."""
    ws = tmp_path / "ws"
    ws.mkdir()
    lines = ["[tool.uv.workspace]"]
    if members is not None:
        items = ", ".join(f'"{m}"' for m in members)
        lines.append(f"members = [{items}]")
    if exclude is not None:
        items = ", ".join(f'"{e}"' for e in exclude)
        lines.append(f"exclude = [{items}]")
    (ws / "pyproject.toml").write_text("\n".join(lines) + "\n")
    return ws


@pytest.mark.system
def test_autodiscovery_single_root_workspace_check_manifest(tmp_path):
    ws = _write_workspace(tmp_path)
    (ws / "a.py").write_text("def f(): pass\n")
    result = _run_cli_in(str(ws), "--check-manifest")
    assert result.returncode == 1
    assert f"Manifest missing: {ws / 'a.py'}" in result.stdout


@pytest.mark.system
def test_autodiscovery_multi_member_workspace_unions_all_roots(tmp_path):
    ws = _write_workspace(tmp_path, members=["pkgs/*"])
    a_dir, b_dir = ws / "pkgs" / "a", ws / "pkgs" / "b"
    a_dir.mkdir(parents=True)
    b_dir.mkdir(parents=True)
    (a_dir / "pyproject.toml").write_text('[project]\nname = "a"\n')
    (b_dir / "pyproject.toml").write_text('[project]\nname = "b"\n')
    (a_dir / "a.py").write_text("def f(): pass\n")
    (b_dir / "b.py").write_text("def g(): pass\n")
    result = _run_cli_in(str(ws), "--check-manifest")
    assert result.returncode == 1
    assert f"Manifest missing: {a_dir / 'a.py'}" in result.stdout
    assert f"Manifest missing: {b_dir / 'b.py'}" in result.stdout


@pytest.mark.system
def test_autodiscovery_exclude_removes_member_files_from_the_union(tmp_path):
    ws = _write_workspace(tmp_path, members=["pkgs/*"], exclude=["pkgs/b"])
    a_dir, b_dir = ws / "pkgs" / "a", ws / "pkgs" / "b"
    a_dir.mkdir(parents=True)
    b_dir.mkdir(parents=True)
    (a_dir / "pyproject.toml").write_text('[project]\nname = "a"\n')
    (b_dir / "pyproject.toml").write_text('[project]\nname = "b"\n')
    (a_dir / "a.py").write_text("def f(): pass\n")
    (b_dir / "b.py").write_text("def g(): pass\n")
    result = _run_cli_in(str(ws), "--check-manifest")
    assert result.returncode == 1
    assert f"Manifest missing: {a_dir / 'a.py'}" in result.stdout
    assert "b.py" not in result.stdout


@pytest.mark.system
def test_autodiscovery_no_workspace_found_exits_2(tmp_path):
    isolated = tmp_path / "isolated"
    isolated.mkdir()
    result = _run_cli_in(str(isolated), "--scan")
    assert result.returncode == 2
    assert result.stdout == ""
    assert "pyproject.toml" in result.stderr
    assert str(isolated) in result.stderr


@pytest.mark.system
def test_autodiscovery_help_mentions_it(tmp_path):
    result = _run_cli_in(str(tmp_path), "--help")
    assert result.returncode == 0
    assert "autodiscov" in result.stdout.lower()
