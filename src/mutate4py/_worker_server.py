"""Worker-process entry point for parallel dispatch: a JSON-lines request/response server over stdio."""

import dataclasses
import functools
import json
import logging
import os
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from mutate4py._executor import Executor
from mutate4py._executor_selection import ForkingOptions, _prepare_executor
from mutate4py._plugin_neutralisation import neutralising_args

__all__ = ["WorkerServerArgs", "main", "parse_worker_argv", "worker_environ_updates"]

_DJANGO_WORKER_PLUGIN_ARGS = ["-p", "mutate4py._django_worker_plugin"]


@dataclasses.dataclass(frozen=True)
class WorkerServerArgs:
    """One Worker's startup parameters, as they crossed the process boundary."""

    cwd: str
    guarded_path: str
    forking_requested: bool
    worker_id: str | None
    prime_args: tuple[str, ...] = ()
    ran_at_import: frozenset[int] = frozenset()


def parse_worker_argv(argv: list[str]) -> WorkerServerArgs:
    """Read back what `_worker_protocol.worker_server_argv` encoded; an empty worker_id slot is None."""
    return WorkerServerArgs(
        cwd=argv[0],
        guarded_path=argv[1],
        forking_requested=argv[2] == "1",
        worker_id=argv[3] if len(argv) > 3 and argv[3] else None,
        prime_args=tuple(argv[5:]),
        ran_at_import=_decode_lines(argv[4] if len(argv) > 4 else ""),
    )


def _decode_lines(slot: str) -> frozenset[int]:
    return frozenset(int(line) for line in slot.split(",") if line)


def worker_environ_updates(worker_id: str | None) -> dict[str, str]:
    """The environment entries this Worker's forked children inherit; empty for a Worker with no id."""
    if worker_id is None:
        return {}
    return {"MUTATE4PY_WORKER_ID": worker_id}


def _worker_plugin_args(worker_id: str | None) -> list[str]:
    """The Django worker plugin args for a Worker with an id; its plugin reads the id from the environment."""
    return list(_DJANGO_WORKER_PLUGIN_ARGS) if worker_id is not None else []


def _serve(
    executor: Executor,
    instream: TextIO,
    outstream: TextIO,
    *,
    plugin_args: Sequence[str],
    neutralise: Callable[[Sequence[str]], Sequence[str]],
) -> None:
    """Answer one JSON request per line until instream closes, with a describe or run() reply."""
    for line in instream:
        line = line.strip()
        if not line:
            continue
        request = json.loads(line)
        if "describe" in request:
            outstream.write(json.dumps({"description": dataclasses.asdict(executor.describe())}) + "\n")
        else:
            args = [*request["args"], *neutralise(request["args"]), *plugin_args]
            runner = executor.fresh_interpreter() if request.get("fresh") else executor
            status = runner.run(args, request["timeout"], control=request.get("control", False))
            outstream.write(json.dumps({"status": status}) + "\n")
        outstream.flush()


def _keep_info_off_protocol_stdout() -> None:
    logging.getLogger("mutate4py").setLevel(logging.WARNING)


def main(argv: list[str]) -> None:
    _keep_info_off_protocol_stdout()
    args = parse_worker_argv(argv)
    os.environ.update(worker_environ_updates(args.worker_id))
    executor = _prepare_executor(
        requested=args.forking_requested,
        cwd=args.cwd,
        guarded_path=args.guarded_path,
        forking=ForkingOptions(prime_args=args.prime_args, ran_at_import=args.ran_at_import),
    )
    sys.stdout.write(json.dumps({"ready": True}) + "\n")
    sys.stdout.flush()
    _serve(
        executor,
        sys.stdin,
        sys.stdout,
        plugin_args=_worker_plugin_args(args.worker_id),
        neutralise=functools.partial(neutralising_args, cwd=args.cwd),
    )


if __name__ == "__main__":
    main(sys.argv[1:])
