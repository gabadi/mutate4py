"""The JSON sidecar file format, schema-free: serialise, parse, read and write dict-shaped files."""

import json
import os

__all__ = ["SIDECAR_SUFFIX", "parse_json_text", "read_json_sidecar", "serialize_json_sidecar", "write_json_sidecar"]

SIDECAR_SUFFIX = ".manifest.json"


def serialize_json_sidecar(data: dict) -> str:
    """Render data as sidecar-file JSON text: pretty-printed with a trailing newline."""
    return json.dumps(data, indent=2) + "\n"


def parse_json_text(text: str) -> tuple[dict | None, bool]:
    """Parse JSON text. Parse failure => (None, False), never an error."""
    try:
        return json.loads(text), True
    except (json.JSONDecodeError, ValueError):
        return None, False


def read_json_sidecar(path: str) -> tuple[dict | None, bool]:
    """Read path as a JSON sidecar: a missing, unparseable or non-dict file reads as (None, False)."""
    if not os.path.isfile(path):
        return None, False
    with open(path) as f:
        text = f.read()
    parsed, ok = parse_json_text(text)
    return (parsed, True) if ok and isinstance(parsed, dict) else (None, False)


def write_json_sidecar(path: str, data: dict) -> None:
    """Write data as a JSON sidecar file (pretty-printed, trailing newline)."""
    text = serialize_json_sidecar(data)
    tmp_path = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp_path, "w") as f:
            f.write(text)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
