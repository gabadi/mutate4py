"""The environment acceptance gives the pytest runs that mutate4py launches in a fixture project."""

import os
import shlex
from collections.abc import Mapping

AUTOLOAD_SWITCH = "PYTEST_DISABLE_PLUGIN_AUTOLOAD"
ADDOPTS = "PYTEST_ADDOPTS"
NESTED_PYTEST_PLUGINS = ("pytest_cov",)


def addopts_names_plugin(addopts: str, plugin: str) -> bool:
    """Whether `addopts` already loads `plugin` with `-p`, by entry-point name or as a module path inside it."""
    tokens = shlex.split(addopts)
    named = [tokens[i + 1] for i, token in enumerate(tokens[:-1]) if token == "-p"]
    named += [token[2:] for token in tokens if token.startswith("-p") and token != "-p"]
    return any(name == plugin or name.startswith(plugin + ".") for name in named)


def nested_pytest_env(base: Mapping[str, str] | None = None, *, autoload: bool = False) -> dict[str, str]:
    """A copy of `base` (default: os.environ) for a mutate4py run in a fixture project."""
    env = dict(os.environ if base is None else base)
    if autoload:
        env.pop(AUTOLOAD_SWITCH, None)
        return env
    env[AUTOLOAD_SWITCH] = "1"
    addopts = env.get(ADDOPTS, "")
    flags = [f"-p {plugin}" for plugin in NESTED_PYTEST_PLUGINS if not addopts_names_plugin(addopts, plugin)]
    env[ADDOPTS] = " ".join(part for part in (addopts, *flags) if part)
    return env
