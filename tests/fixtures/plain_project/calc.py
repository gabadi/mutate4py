"""Plain module for the `uv run --with` overlay regression, imported through pytest.ini's pythonpath."""


def is_adult(age):
    return age >= 18


def is_senior(age):
    return age >= 65
