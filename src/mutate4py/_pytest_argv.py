"""How a pytest argv reads: which token is a flag, which is the value a flag takes, and which a positional."""

from collections.abc import Sequence

__all__ = ["FLAG", "POSITIONAL", "VALUE", "VALUE_OPTIONS", "flag_tokens", "positional_tokens", "token_roles"]

FLAG = "flag"
VALUE = "value"
POSITIONAL = "positional"

VALUE_OPTIONS = frozenset(
    {
        "-k",
        "-m",
        "-p",
        "-o",
        "-c",
        "--config-file",
        "-W",
        "-r",
        "-n",
        "--rootdir",
        "--ignore",
        "--ignore-glob",
        "--deselect",
        "--tb",
        "--maxfail",
        "--basetemp",
        "--junitxml",
        "--import-mode",
        "--log-level",
        "--capture",
        "--durations",
        "--confcutdir",
        "--override-ini",
    }
)


def token_roles(tokens: Sequence[str]) -> list[str]:
    """The role of each token: FLAG, VALUE (the value a value option takes), or POSITIONAL."""
    roles: list[str] = []
    value_next = False
    for token in tokens:
        if value_next:
            roles.append(VALUE)
            value_next = False
        elif token in VALUE_OPTIONS:
            roles.append(FLAG)
            value_next = True
        elif token.startswith("-"):
            roles.append(FLAG)
        else:
            roles.append(POSITIONAL)
    return roles


def flag_tokens(tokens: Sequence[str]) -> list[str]:
    """The tokens pytest reads as flags, value options included, in argv order."""
    return [token for token, role in zip(tokens, token_roles(tokens)) if role == FLAG]


def positional_tokens(tokens: Sequence[str]) -> list[str]:
    """The tokens pytest reads as positional arguments, in argv order."""
    return [token for token, role in zip(tokens, token_roles(tokens)) if role == POSITIONAL]
