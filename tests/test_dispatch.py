"""Unit tests for the CLI dispatch and execution functions in _dispatch.py."""

import os

import pytest

from ._dispatch_helpers import make_args


def _make_pkg_tree(tmp_path) -> str:
    """pkg/{mod.py, __init__.py, sub/{deep.py, __init__.py}}; return pkg path."""
    d = tmp_path / "pkg"
    sub = d / "sub"
    sub.mkdir(parents=True)
    for p in (d / "mod.py", d / "__init__.py", sub / "deep.py", sub / "__init__.py"):
        p.write_text("x = 1\n")
    return str(d)


@pytest.mark.unit
def test_run_scan_no_coverage(tmp_path, capsys):
    import argparse

    from mutate4py._dispatch import _run_scan

    src_file = tmp_path / "foo.py"
    src_file.write_text("x = a + b\n")
    args = argparse.Namespace(
        file=str(src_file),
        warning_threshold=1000,
        manifest_file=False,
    )
    _run_scan(args, str(src_file), src_file.read_text())
    out = capsys.readouterr().out
    assert "Total mutation sites: 1" in out


@pytest.mark.unit
def test_run_on_file_wires_args_into_run_mutations(monkeypatch):
    import dataclasses

    from mutate4py._dispatch import _run_on_file

    captured = {}

    def fake_run_mutations(request):
        captured["request"] = request
        return 0

    monkeypatch.setattr("mutate4py._dispatch.run_mutations", fake_run_mutations)

    args = make_args(
        pytest_args=["-x", "-k", "foo"],
        timeout_factor=7,
        min_timeout=2.5,
        warning_threshold=42,
        max_workers=3,
    )
    result = _run_on_file(args, "f.py", "x = 1\n", "/cwd")
    assert result == 0
    assert dataclasses.asdict(captured["request"]) == {
        "path": "f.py",
        "source": "x = 1\n",
        "pytest_args": ["-x", "-k", "foo"],
        "timeout_factor": 7,
        "min_timeout": 2.5,
        "warning_threshold": 42,
        "allow_survivors": False,
        "max_workers": 3,
        "cwd": "/cwd",
        "measurement": None,
        "timing_sink": None,
        "manifest_file": False,
        "forking_requested": True,
        "executor": None,
    }


@pytest.mark.unit
def test_run_on_file_forking_requested_defaults_true(monkeypatch):
    """Default (no --no-fork): run_mutations is asked to use the fast path."""
    from mutate4py._dispatch import _run_on_file

    captured = {}
    monkeypatch.setattr(
        "mutate4py._dispatch.run_mutations",
        lambda request: captured.update(request=request) or 0,
    )
    args = make_args(no_fork=False)
    _run_on_file(args, "f.py", "x = 1\n", "/cwd")
    assert captured["request"].forking_requested is True


@pytest.mark.unit
def test_run_on_file_forking_requested_false_when_disabled(monkeypatch):
    from mutate4py._dispatch import _run_on_file

    captured = {}
    monkeypatch.setattr(
        "mutate4py._dispatch.run_mutations",
        lambda request: captured.update(request=request) or 0,
    )
    args = make_args(no_fork=True)
    _run_on_file(args, "f.py", "x = 1\n", "/cwd")
    assert captured["request"].forking_requested is False


@pytest.mark.unit
def test_load_source_missing_file_exits_2(tmp_path):
    from mutate4py._dispatch import _load_source

    with pytest.raises(SystemExit) as exc:
        _load_source(str(tmp_path / "no_such.py"))
    assert exc.value.code == 2


@pytest.mark.unit
def test_load_source_error_on_stderr(tmp_path, capsys):
    from mutate4py._dispatch import _load_source

    with pytest.raises(SystemExit):
        _load_source(str(tmp_path / "no_such.py"))
    err = capsys.readouterr().err
    assert "error" in err.lower()


@pytest.mark.unit
def test_run_scan_output_newline_separated(tmp_path, capsys):
    import argparse

    from mutate4py._dispatch import _run_scan

    src_file = tmp_path / "foo.py"
    src_file.write_text("x = a + b\n")
    args = argparse.Namespace(
        file=str(src_file),
        warning_threshold=1000,
        manifest_file=False,
    )
    _run_scan(args, str(src_file), src_file.read_text())
    out = capsys.readouterr().out
    assert "Mutation scan:" in out
    assert "Total mutation sites:" in out
    assert "\n" in out


@pytest.mark.unit
def test_run_scan_passes_args_file_path(tmp_path, capsys):
    import argparse

    from mutate4py._dispatch import _run_scan

    src_file = tmp_path / "mymod.py"
    src_file.write_text("x = a + b\n")
    args = argparse.Namespace(
        file=str(src_file),
        warning_threshold=1000,
        manifest_file=False,
    )
    _run_scan(args, str(src_file), src_file.read_text())
    out = capsys.readouterr().out
    assert "mymod.py" in out


@pytest.mark.unit
def test_run_scan_separator_is_newline_not_other_string(tmp_path, capsys):
    import argparse

    from mutate4py._dispatch import _run_scan

    src_file = tmp_path / "foo.py"
    src_file.write_text("pass\n")
    args = argparse.Namespace(
        file=str(src_file),
        warning_threshold=1000,
        manifest_file=False,
    )
    _run_scan(args, str(src_file), src_file.read_text())
    out = capsys.readouterr().out
    assert "XX" not in out
    for label in ["Mutation scan:", "Total mutation sites:"]:
        assert label in out


@pytest.mark.unit
def test_parse_pytest_args_none():
    from mutate4py._dispatch import _parse_pytest_args

    assert _parse_pytest_args(None) == []


@pytest.mark.unit
def test_parse_pytest_args_empty_string():
    from mutate4py._dispatch import _parse_pytest_args

    assert _parse_pytest_args("") == []


@pytest.mark.unit
def test_parse_pytest_args_splits_tokens():
    from mutate4py._dispatch import _parse_pytest_args

    assert _parse_pytest_args("-x -k foo") == ["-x", "-k", "foo"]


@pytest.mark.unit
def test_parse_pytest_args_respects_quoting():
    from mutate4py._dispatch import _parse_pytest_args

    assert _parse_pytest_args("-k 'foo bar'") == ["-k", "foo bar"]


@pytest.mark.unit
def test_parse_pytest_args_malformed_quoting_exits_2(capsys):
    from mutate4py._dispatch import _parse_pytest_args

    try:
        _parse_pytest_args("-k 'unclosed")
        assert False, "expected SystemExit"
    except SystemExit as exc:
        assert exc.code == 2
    err = capsys.readouterr().err
    assert "--pytest-args" in err


@pytest.mark.unit
def test_report_excluded_prints_one_line_per_file(capsys):
    from mutate4py._dispatch import _report_excluded

    _report_excluded(["a.py", "b.py"])
    assert capsys.readouterr().out == "Excluded: a.py\nExcluded: b.py\n"


@pytest.mark.unit
def test_report_excluded_prints_nothing_for_an_empty_list(capsys):
    from mutate4py._dispatch import _report_excluded

    _report_excluded([])
    assert capsys.readouterr().out == ""


@pytest.mark.unit
def test_collect_union_files_single_root_returns_survivors(tmp_path):
    from mutate4py._dispatch import _collect_union_files

    d = _make_pkg_tree(tmp_path)
    args = make_args(exclude=["**/sub/*.py"])
    assert _collect_union_files(args, [d], ()) == [
        os.path.join(d, "__init__.py"),
        os.path.join(d, "mod.py"),
    ]


@pytest.mark.unit
def test_collect_union_files_skips_the_given_prune_dirs(tmp_path):
    from mutate4py._dispatch import _collect_union_files

    d = _make_pkg_tree(tmp_path)
    args = make_args()
    assert _collect_union_files(args, [d], (os.path.join(d, "sub"),)) == [
        os.path.join(d, "__init__.py"),
        os.path.join(d, "mod.py"),
    ]


@pytest.mark.unit
def test_collect_union_files_single_root_raises_when_all_excluded(tmp_path):
    from mutate4py._dispatch import _collect_union_files
    from mutate4py._target_resolution import NoFilesToProcessError

    d = _make_pkg_tree(tmp_path)
    args = make_args(exclude=["**/*.py"])
    with pytest.raises(NoFilesToProcessError):
        _collect_union_files(args, [d], ())


@pytest.mark.unit
def test_collect_union_files_single_root_verbose_reports_before_raising(tmp_path, capsys):
    from mutate4py._dispatch import _collect_union_files
    from mutate4py._target_resolution import NoFilesToProcessError

    d = _make_pkg_tree(tmp_path)
    args = make_args(exclude=["**/*.py"], verbose=True)
    with pytest.raises(NoFilesToProcessError):
        _collect_union_files(args, [d], ())
    assert capsys.readouterr().out.count("Excluded: ") == 4


@pytest.mark.unit
def test_raise_if_target_excluded_returns_when_no_match(tmp_path):
    from mutate4py._dispatch import _raise_if_target_excluded

    args = make_args(exclude=["*/other.py"])
    _raise_if_target_excluded(args, "pkg/mod.py")


@pytest.mark.unit
def test_raise_if_target_excluded_raises_on_match(capsys):
    from mutate4py._dispatch import _raise_if_target_excluded
    from mutate4py._target_resolution import NoFilesToProcessError

    args = make_args(exclude=["*/mod.py"])
    with pytest.raises(NoFilesToProcessError):
        _raise_if_target_excluded(args, "pkg/mod.py")
    assert capsys.readouterr().out == ""


@pytest.mark.unit
def test_raise_if_target_excluded_verbose_names_the_target(capsys):
    from mutate4py._dispatch import _raise_if_target_excluded
    from mutate4py._target_resolution import NoFilesToProcessError

    args = make_args(exclude=["*/mod.py"], verbose=True)
    with pytest.raises(NoFilesToProcessError):
        _raise_if_target_excluded(args, "pkg/mod.py")
    assert capsys.readouterr().out == "Excluded: pkg/mod.py\n"


def _run_batch(monkeypatch, codes):
    """Drive _run_files_and_exit over fake files returning `codes` in order."""
    import mutate4py._dispatch as m

    files = [f"f{i}.py" for i in range(len(codes))]
    by_file = dict(zip(files, codes))
    seen = []

    def fake_run_on_file(args, py_file, source, cwd, batch=None):
        seen.append(py_file)
        return by_file[py_file]

    monkeypatch.setattr(m, "_load_source", lambda path: "x = 1\n")
    monkeypatch.setattr(m, "_run_on_file", fake_run_on_file)

    with pytest.raises(SystemExit) as exc:
        m._run_files_and_exit(make_args(scan=True), files)
    assert seen == files, "every file must run, even after one fails"
    return exc.value.code


@pytest.mark.unit
@pytest.mark.parametrize(
    "codes,expected",
    [
        ([0, 0, 0], 0),
        ([0, 1, 0], 1),
        ([0, 2, 0], 2),
        ([1, 2, 0], 2),
        ([2, 1, 0], 2),
        ([1, 1, 1], 1),
        ([2, 2], 2),
    ],
)
def test_run_files_and_exit_reports_worst_code(monkeypatch, codes, expected):
    """The batch exit code is the highest-severity per-file code (2 > 1 > 0)."""
    assert _run_batch(monkeypatch, codes) == expected


@pytest.mark.unit
def test_syntax_error_reason_includes_line_number():
    import mutate4py._dispatch as m

    exc = SyntaxError("invalid syntax", ("bad.py", 3, 5, "def f(:\n", 3, 6))
    assert m._syntax_error_reason(exc) == "invalid syntax (line 3)"


@pytest.mark.unit
def test_syntax_error_reason_without_line_number_omits_it():
    import mutate4py._dispatch as m

    exc = SyntaxError("invalid syntax")
    exc.lineno = None
    assert m._syntax_error_reason(exc) == "invalid syntax"


@pytest.mark.unit
def test_run_files_and_exit_continues_past_syntax_error(monkeypatch, capsys):
    """A SyntaxError on one file must not stop the rest of the batch from running."""
    import mutate4py._dispatch as m

    files = ["good1.py", "bad.py", "good2.py"]
    seen = []

    def fake_run_on_file(args, py_file, source, cwd, batch=None):
        seen.append(py_file)
        if py_file == "bad.py":
            raise SyntaxError("invalid syntax", ("bad.py", 3, 5, "def f(:\n", 3, 6))
        return 0

    monkeypatch.setattr(m, "_load_source", lambda path: "x = 1\n")
    monkeypatch.setattr(m, "_run_on_file", fake_run_on_file)

    with pytest.raises(SystemExit) as exc:
        m._run_files_and_exit(make_args(scan=True), files)

    assert seen == files, "a parse failure must not stop the batch"
    assert exc.value.code == 2


@pytest.mark.unit
def test_run_files_and_exit_syntax_error_message_on_stderr(monkeypatch, capsys):
    import mutate4py._dispatch as m

    def fake_run_on_file(args, py_file, source, cwd, batch=None):
        raise SyntaxError("invalid syntax", ("bad.py", 3, 5, "def f(:\n", 3, 6))

    monkeypatch.setattr(m, "_load_source", lambda path: "x = 1\n")
    monkeypatch.setattr(m, "_run_on_file", fake_run_on_file)

    with pytest.raises(SystemExit):
        m._run_files_and_exit(make_args(scan=True), ["bad.py"])

    err = capsys.readouterr().err
    assert "error: cannot parse bad.py: invalid syntax (line 3)" in err
    assert "Traceback" not in err


@pytest.mark.unit
def test_run_files_and_exit_reports_parse_failure_count(monkeypatch, capsys):
    import mutate4py._dispatch as m

    def fake_run_on_file(args, py_file, source, cwd, batch=None):
        if py_file in ("bad1.py", "bad2.py"):
            raise SyntaxError("invalid syntax", (py_file, 1, 1, "?\n", 1, 2))
        return 0

    monkeypatch.setattr(m, "_load_source", lambda path: "x = 1\n")
    monkeypatch.setattr(m, "_run_on_file", fake_run_on_file)

    with pytest.raises(SystemExit) as exc:
        m._run_files_and_exit(make_args(scan=True), ["bad1.py", "good.py", "bad2.py"])

    assert exc.value.code == 2
    assert "error: 2 files could not be parsed" in capsys.readouterr().err


@pytest.mark.unit
def test_run_files_and_exit_no_parse_failure_summary_when_all_parse(monkeypatch, capsys):
    import mutate4py._dispatch as m

    monkeypatch.setattr(m, "_load_source", lambda path: "x = 1\n")
    monkeypatch.setattr(m, "_run_on_file", lambda *a, **k: 0)

    with pytest.raises(SystemExit) as exc:
        m._run_files_and_exit(make_args(scan=True), ["a.py", "b.py"])

    assert exc.value.code == 0
    assert "could not be parsed" not in capsys.readouterr().err


@pytest.mark.unit
def test_run_files_and_exit_syntax_error_worst_code_wins_either_order(
    monkeypatch,
):
    """A run failure (1) and a parse failure (2) in one batch: the worst code wins in either order."""
    import mutate4py._dispatch as m

    def fake_run_on_file(args, py_file, source, cwd, batch=None):
        if py_file == "bad.py":
            raise SyntaxError("invalid syntax", ("bad.py", 1, 1, "?\n", 1, 2))
        return 1

    monkeypatch.setattr(m, "_load_source", lambda path: "x = 1\n")
    monkeypatch.setattr(m, "_run_on_file", fake_run_on_file)

    for files in (["fails.py", "bad.py"], ["bad.py", "fails.py"]):
        with pytest.raises(SystemExit) as exc:
            m._run_files_and_exit(make_args(scan=True), files)
        assert exc.value.code == 2


@pytest.mark.unit
def test_run_on_file_propagates_syntax_error(monkeypatch):
    import mutate4py._dispatch as m

    def fake_run_mutations(request):
        raise SyntaxError("invalid syntax", ("mod.py", 2, 1, "def f(:\n", 2, 2))

    monkeypatch.setattr(m, "run_mutations", fake_run_mutations)
    args = make_args(file="mod.py")

    with pytest.raises(SyntaxError):
        m._run_on_file(args, "mod.py", "def f(:\n", os.getcwd())


@pytest.mark.unit
def test_collect_union_files_unions_and_dedups_across_roots(tmp_path):
    from mutate4py._dispatch import _collect_union_files

    a_dir = tmp_path / "a_pkg"
    b_dir = tmp_path / "b_pkg"
    a_dir.mkdir()
    b_dir.mkdir()
    (a_dir / "a.py").write_text("x = 1\n")
    (b_dir / "b.py").write_text("x = 2\n")
    args = make_args(exclude=None, verbose=False)
    files = _collect_union_files(args, [str(a_dir), str(b_dir), str(a_dir)], ())
    assert files == [str(a_dir / "a.py"), str(b_dir / "b.py")]


@pytest.mark.unit
def test_collect_union_files_raises_when_the_whole_union_is_empty(tmp_path):
    from mutate4py._dispatch import _collect_union_files
    from mutate4py._target_resolution import NoFilesToProcessError

    a_dir = tmp_path / "a_pkg"
    b_dir = tmp_path / "b_pkg"
    a_dir.mkdir()
    b_dir.mkdir()
    args = make_args(exclude=None, verbose=False)
    with pytest.raises(NoFilesToProcessError):
        _collect_union_files(args, [str(a_dir), str(b_dir)], ())


@pytest.mark.unit
def test_collect_union_files_verbose_reports_excluded_per_root(tmp_path, capsys):
    from mutate4py._dispatch import _collect_union_files

    a_dir = tmp_path / "a_pkg"
    b_dir = tmp_path / "b_pkg"
    a_dir.mkdir()
    b_dir.mkdir()
    (a_dir / "a.py").write_text("x = 1\n")
    (b_dir / "b.py").write_text("x = 2\n")
    args = make_args(exclude=["**/b.py"], verbose=True)
    files = _collect_union_files(args, [str(a_dir), str(b_dir)], ())
    assert files == [str(a_dir / "a.py")]
    assert f"Excluded: {b_dir / 'b.py'}" in capsys.readouterr().out


@pytest.mark.unit
def test_collect_union_files_single_root_dedups_symlink_aliases(tmp_path):
    from mutate4py._dispatch import _collect_union_files

    d = _make_pkg_tree(tmp_path)
    os.symlink(os.path.join(d, "mod.py"), os.path.join(d, "alias.py"))
    files = _collect_union_files(make_args(), [d], ())
    mod_real = os.path.realpath(os.path.join(d, "mod.py"))
    assert [os.path.realpath(f) for f in files].count(mod_real) == 1
    assert len(files) == 4


@pytest.mark.unit
def test_dispatch_missing_target_reports_unreadable_before_excluded(monkeypatch, capsys):
    import mutate4py._dispatch as m

    monkeypatch.setattr(m, "check_run_env", lambda *a: None)
    monkeypatch.setattr(m, "_resolve_roots", lambda args: (["missing/mod.py"], ()))
    args = make_args(exclude=["*/mod.py"])
    with pytest.raises(SystemExit) as exc:
        m._dispatch(args)
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert "missing/mod.py" in captured.err
    assert "Excluded" not in captured.out
