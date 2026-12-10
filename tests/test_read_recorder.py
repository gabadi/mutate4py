"""Unit tests for the read recorder: which files each pytest context opens for reading (_read_recorder.py)."""

import os
from pathlib import Path

import pytest

from mutate4py._read_recorder import ReadRecorder, _is_write


@pytest.mark.unit
def test_a_read_is_credited_to_the_context_that_was_current_when_it_happened(tmp_path):
    data = tmp_path / "rates.json"
    recorder = ReadRecorder()
    recorder.switch("tests/test_a.py::test_x")

    recorder.observe("open", (str(data), "r"))

    assert recorder.reads == {"tests/test_a.py::test_x": (str(data),)}


@pytest.mark.unit
def test_switch_replaces_the_context_and_returns_nothing():
    recorder = ReadRecorder()

    assert recorder.switch("tests/test_a.py::test_x") is None
    assert recorder.current == "tests/test_a.py::test_x"


@pytest.mark.unit
def test_a_sqlite_database_connected_to_is_a_read(tmp_path):
    db = str(tmp_path / "rates.db")
    recorder = ReadRecorder()

    recorder.observe("sqlite3.connect", (db,))

    assert recorder.reads == {"": (db,)}


@pytest.mark.unit
def test_a_sqlite_uri_is_credited_as_its_database_file_without_the_query(tmp_path):
    db = tmp_path / "rates.db"
    recorder = ReadRecorder()

    recorder.observe("sqlite3.connect", (f"file:{db}?mode=ro",))

    assert recorder.reads == {"": (str(db),)}


@pytest.mark.unit
def test_a_sqlite_uri_with_an_empty_authority_is_credited_as_its_database_file(tmp_path):
    db = tmp_path / "rates.db"
    recorder = ReadRecorder()

    recorder.observe("sqlite3.connect", (f"file://{db}?mode=ro",))

    assert recorder.reads == {"": (str(db),)}


@pytest.mark.unit
def test_a_sqlite_uri_with_percent_escapes_is_credited_as_the_decoded_file_name(tmp_path):
    recorder = ReadRecorder()

    recorder.observe("sqlite3.connect", (f"file:{tmp_path}/my%20rates.db",))

    assert recorder.reads == {"": (str(tmp_path / "my rates.db"),)}


@pytest.mark.unit
def test_an_open_of_a_file_whose_name_starts_with_file_is_the_name_itself(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    recorder = ReadRecorder()

    recorder.observe("open", ("file:notes.txt", "r"))

    assert recorder.reads == {"": (str(tmp_path / "file:notes.txt"),)}


@pytest.mark.unit
def test_a_relative_open_is_credited_as_the_file_it_named_in_the_working_directory_at_the_time(tmp_path, monkeypatch):
    data = tmp_path / "tests" / "data"
    data.mkdir(parents=True)
    recorder = ReadRecorder()
    monkeypatch.chdir(data)

    recorder.observe("open", ("rates.json", "r"))
    monkeypatch.undo()

    assert recorder.reads == {"": (str(data / "rates.json"),)}


@pytest.mark.unit
def test_a_relative_sqlite_path_is_credited_as_the_file_it_named_in_the_working_directory_at_the_time(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    recorder = ReadRecorder()

    recorder.observe("sqlite3.connect", ("rates.db",))
    monkeypatch.undo()

    assert recorder.reads == {"": (str(tmp_path / "rates.db"),)}


@pytest.mark.unit
def test_a_relative_sqlite_uri_is_credited_as_the_file_it_names_in_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    recorder = ReadRecorder()

    recorder.observe("sqlite3.connect", ("file:rates.db?mode=ro",))
    monkeypatch.undo()

    assert recorder.reads == {"": (str(tmp_path / "rates.db"),)}


@pytest.mark.unit
def test_a_relative_read_is_dropped_when_the_working_directory_no_longer_exists(monkeypatch):
    def gone():
        raise FileNotFoundError("the working directory was removed")

    monkeypatch.setattr(os, "getcwd", gone)
    recorder = ReadRecorder()

    recorder.observe("open", ("rates.json", "r"))

    assert recorder.reads == {}


@pytest.mark.unit
def test_an_absolute_read_is_credited_even_when_the_working_directory_no_longer_exists(tmp_path, monkeypatch):
    def gone():
        raise FileNotFoundError("the working directory was removed")

    monkeypatch.setattr(os, "getcwd", gone)
    recorder = ReadRecorder()

    recorder.observe("open", (str(tmp_path / "rates.json"), "r"))

    assert recorder.reads == {"": (str(tmp_path / "rates.json"),)}


@pytest.mark.unit
@pytest.mark.parametrize("mode", ["w", "a", "x", "r+", "wb"])
def test_an_open_for_writing_is_not_a_read(mode):
    recorder = ReadRecorder()

    recorder.observe("open", ("/proj/out.json", mode))

    assert recorder.reads == {}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("mode_and_flags", "writes"),
    [
        ((), False),
        (("r",), False),
        (("wb",), True),
        ((None, os.O_WRONLY), True),
        ((None, os.O_RDONLY), False),
        ((None,), False),
    ],
)
def test_is_write_reads_the_mode_string_or_the_os_open_flags(mode_and_flags, writes):
    assert _is_write(mode_and_flags) is writes


@pytest.mark.unit
@pytest.mark.parametrize("name", ["calc.py", "calc.pyc"])
def test_a_python_source_or_bytecode_read_is_recorded_for_the_digest_to_filter(name):
    recorder = ReadRecorder()

    recorder.observe("open", (f"/proj/tests/{name}", "rb"))

    assert recorder.reads == {"": (f"/proj/tests/{name}",)}


@pytest.mark.unit
def test_an_open_without_a_mode_is_a_read(tmp_path):
    data = str(tmp_path / "rates.json")
    recorder = ReadRecorder()

    recorder.observe("open", (data,))

    assert recorder.reads == {"": (data,)}


@pytest.mark.unit
def test_a_path_object_or_bytes_is_recorded_as_its_str_path(tmp_path):
    data = tmp_path / "rates.json"
    recorder = ReadRecorder()

    recorder.observe("open", (Path(data), "r"))
    recorder.observe("open", (os.fsencode(data), "rb"))

    assert recorder.reads == {"": (str(data),)}


@pytest.mark.unit
def test_a_file_descriptor_is_not_a_path():
    recorder = ReadRecorder()

    recorder.observe("open", (3, "r"))

    assert recorder.reads == {}


@pytest.mark.unit
@pytest.mark.parametrize("event", ["os.listdir", "os.scandir", "os.stat", "subprocess.Popen"])
def test_other_audit_events_are_not_reads(event):
    recorder = ReadRecorder()

    recorder.observe(event, ("/proj/tests/data",))

    assert recorder.reads == {}
