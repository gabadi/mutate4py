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
def test_switch_returns_the_context_it_replaces_so_a_nested_context_can_restore_it():
    recorder = ReadRecorder()
    previous = recorder.switch("tests/test_a.py::test_x")

    assert recorder.switch("fixture:db") == "tests/test_a.py::test_x"
    assert previous == ""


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
def test_python_source_and_bytecode_are_not_reads(name):
    recorder = ReadRecorder()

    recorder.observe("open", (f"/proj/tests/{name}", "rb"))

    assert recorder.reads == {}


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
