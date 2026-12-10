"""Where pytest finds its inifile, read the way pytest reads it, and the options that override the search."""

import configparser
import os
import shlex
import tomllib

__all__ = [
    "CONFIG_FILES",
    "CONFIG_FILE_OPTIONS",
    "accepted_inifiles",
    "ancestors",
    "config_addopts",
    "conftest_bounds",
    "explicit_bound",
    "inifile_dir",
    "last_option_value",
    "option_values",
    "up_to",
]


def ancestors(path: str) -> list[str]:
    """`path` and every directory above it, up to the filesystem root."""
    found: list[str] = []
    current = os.path.abspath(path)
    while True:
        found.append(current)
        parent = os.path.dirname(current)
        if parent == current:
            return found
        current = parent


CONFIG_FILES = ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg")


def _has_ini_section(path: str, section: str) -> bool:
    """Whether the ini file at `path` has `[section]`. A file that does not parse has none."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return False
    return parser.has_section(section)


def _pyproject_configures_pytest(path: str) -> bool:
    """Whether pyproject.toml carries pytest configuration: `[tool.pytest.ini_options]`, or `[tool.pytest]` keys."""
    try:
        with open(path, "rb") as handle:
            table = tomllib.load(handle).get("tool", {}).get("pytest", {})
    except (tomllib.TOMLDecodeError, AttributeError, UnicodeDecodeError):
        return False
    return isinstance(table, dict) and (any(key != "ini_options" for key in table) or "ini_options" in table)


def _is_inifile(path: str) -> bool:
    """Whether pytest accepts the existing file `path` as its inifile."""
    name = os.path.basename(path)
    if name in ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml"):
        return True
    if name == "pyproject.toml":
        return _pyproject_configures_pytest(path)
    if name == "tox.ini":
        return _has_ini_section(path, "pytest")
    return name == "setup.cfg" and _has_ini_section(path, "tool:pytest")


def _holds_inifile(directory: str) -> bool:
    """Whether `directory` holds a file pytest accepts as its inifile."""
    paths = [os.path.join(directory, name) for name in (*CONFIG_FILES, "pyproject.toml")]
    return any(os.path.isfile(path) and _is_inifile(path) for path in paths)


_SEARCH_ORDER = ("pytest.toml", ".pytest.toml", "pytest.ini", ".pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg")


def accepted_inifiles(directory: str) -> list[str]:
    """The files in `directory` pytest accepts as its inifile, in its search order: the first is the one it reads."""
    paths = (os.path.join(directory, name) for name in _SEARCH_ORDER)
    return [path for path in paths if os.path.isfile(path) and _is_inifile(path)]


def inifile_dir(start: str) -> str | None:
    """The directory of the inifile pytest finds searching up from `start`, or None when there is none."""
    directories = ancestors(start)
    held = next((directory for directory in directories if _holds_inifile(directory)), None)
    return held or next((d for d in directories if os.path.isfile(os.path.join(d, "pyproject.toml"))), None)


def up_to(directories: list[str], bound: str | None) -> list[str]:
    """`directories` (nearest first) cut after `bound`, inclusive; whole when `bound` is not among them or is None."""
    return directories[: directories.index(bound) + 1] if bound in directories else directories


def _attached_value(token: str, name: str) -> str | None:
    """The value `token` carries for option `name`: `--name=value`, or `-Nvalue` for a one-letter option."""
    if name.startswith("--"):
        return token[len(name) + 1 :] if token.startswith(name + "=") else None
    return token[len(name) :] if token.startswith(name) and len(token) > len(name) else None


def _value_at(tokens: list[str], index: int, names: tuple[str, ...]) -> str | None:
    """The value the token at `index` gives to one of `names`: attached to it, or the token after it."""
    token = tokens[index]
    for name in names:
        attached = _attached_value(token, name)
        if attached is not None:
            return attached
        if token == name and index + 1 < len(tokens):
            return tokens[index + 1]
    return None


def option_values(tokens: list[str], *names: str) -> list[str]:
    """Every value given to any of `names`, in argv order: `name value`, `name=value`, or attached to a short name."""
    values = (_value_at(tokens, index, names) for index in range(len(tokens)))
    return [value for value in values if value is not None]


def last_option_value(tokens: list[str], *names: str) -> str | None:
    """The value of the last option among `names`: argparse keeps the last one given."""
    values = option_values(tokens, *names)
    return values[-1] if values else None


_CONFCUTDIR = "--confcutdir"

_OVERRIDE_INI_OPTIONS = ("-o", "--override-ini")

CONFIG_FILE_OPTIONS = ("-c", "--config-file")


def explicit_bound(cwd: str, tokens: list[str]) -> list[str] | None:
    """The bound an explicit option sets: `--confcutdir`, else the directory of the `-c`/`--config-file` file."""
    confcutdir = last_option_value(tokens, "--confcutdir")
    inifile = last_option_value(tokens, *CONFIG_FILE_OPTIONS)
    if confcutdir:
        return [os.path.abspath(os.path.join(cwd, confcutdir))]
    return [os.path.dirname(os.path.abspath(os.path.join(cwd, inifile)))] if inifile else None


def _rootdir_option(cwd: str, tokens: list[str]) -> str | None:
    """The `--rootdir` directory, absolute, or None."""
    value = last_option_value(tokens, "--rootdir")
    return os.path.abspath(os.path.join(cwd, os.path.expandvars(value))) if value else None


def _as_dict(value: object) -> dict:
    """`value` when it is a TOML table, else an empty one."""
    return value if isinstance(value, dict) else {}


def _toml_addopts(data: dict, path: str) -> str:
    """The `addopts` of parsed pytest.toml or pyproject.toml `data`, whichever table declares them."""
    root = _as_dict(data.get("tool")) if os.path.basename(path) == "pyproject.toml" else data
    table = _as_dict(root.get("pytest"))
    values = [table.get("addopts"), _as_dict(table.get("ini_options")).get("addopts")]
    return " ".join(_addopts_string(value) for value in values if value)


def _addopts_string(value: object) -> str:
    """An `addopts` value as one shell-split string: TOML may give a list of arguments, each quoted as needed."""
    return " ".join(shlex.quote(str(item)) for item in value) if isinstance(value, list) else str(value)


def _addopts_of(path: str) -> str:
    """The `addopts` the config file at `path` declares, as one string; empty when it has none or cannot be read."""
    if path.endswith(".toml"):
        try:
            with open(path, "rb") as handle:
                return _toml_addopts(tomllib.load(handle), path)
        except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
            return ""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return ""
    return " ".join(parser.get(section, "addopts", fallback="") for section in ("pytest", "tool:pytest"))


def _searched_config_files(starts: list[str]) -> list[str]:
    """The config files in the inifile directory of each of `starts` (none for a start with no inifile)."""
    directories = [directory for directory in map(inifile_dir, starts) if directory]
    return [os.path.join(directory, name) for directory in directories for name in (*CONFIG_FILES, "pyproject.toml")]


def _addopts_set_confcutdir(cwd: str, tokens: list[str], starts: list[str]) -> bool:
    """Whether `PYTEST_ADDOPTS` or the inifile's `addopts` sets a `--confcutdir`, which this module cannot read."""
    if _CONFCUTDIR in os.environ.get("PYTEST_ADDOPTS", ""):
        return True
    named = [os.path.join(cwd, value) for value in option_values(tokens, *CONFIG_FILE_OPTIONS)]
    paths = named or _searched_config_files(starts)
    return any(_CONFCUTDIR in _addopts_of(path) for path in paths if os.path.isfile(path))


def conftest_bounds(cwd: str, tokens: list[str], starts: list[str]) -> list[str] | None:
    """The directories where conftest loading ends, or None when it reaches the filesystem root."""
    if _addopts_set_confcutdir(cwd, tokens, starts):
        return None
    explicit = explicit_bound(cwd, tokens)
    if explicit:
        return explicit
    fallback = _rootdir_option(cwd, tokens)
    bounds = list(dict.fromkeys(inifile_dir(start) or fallback for start in starts))
    return None if None in bounds else list(filter(None, bounds))


def _accepted_config_files(starts: list[str]) -> list[str]:
    """Each config file pytest accepts as an inifile in the inifile directory of each of `starts`."""
    return [path for path in _searched_config_files(starts) if os.path.isfile(path) and _is_inifile(path)]


def _addopts_overrides(tokens: list[str]) -> list[str]:
    """The value of every `-o addopts=...` / `--override-ini addopts=...`, in argv order."""
    values = option_values(tokens, *_OVERRIDE_INI_OPTIONS)
    return [value[len("addopts=") :] for value in values if value.startswith("addopts=")]


def config_addopts(cwd: str, tokens: list[str], starts: list[str]) -> list[str]:
    """The `addopts` pytest may take from its configuration, one string per source that could supply them."""
    overrides = _addopts_overrides(tokens)
    if overrides:
        return overrides[-1:]
    named = last_option_value(tokens, *CONFIG_FILE_OPTIONS)
    paths = [os.path.join(cwd, named)] if named else _accepted_config_files(starts)
    return [_addopts_of(path) for path in paths if os.path.isfile(path)]
