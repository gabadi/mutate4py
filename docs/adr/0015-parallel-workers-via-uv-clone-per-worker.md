# Parallel workers use clone-per-worker, because PEP 660 breaks the upstream model

Each Worker is a tree copy of the project with its own `uv` venv, under `.mutate4py/workers/`.

## Considered Options

- **mutate4go's model: copy the tree and run the tests with `cwd` set to the copy.** A PEP 660 editable install pins an absolute path to the original source, and `cwd` or `sys.path` cannot redirect it (mutmut v3 #456).
- **Bytecode spoof (mutatest): write the Mutant as `__pycache__` bytecode with a spoofed mtime.** It is a different mutation engine. It discards the byte-offset splice and restore, and its crash safety.
- **A `git clone` per Worker.** It needs a git repository and misses uncommitted edits.
- **Start each Worker through `uv run`.** It prescribes the runner and wraps it two times.
- **Continue when a Worker fails.** The result is not deterministic and reports too few Survivors. A Worker failure fails the run, with no Mutation Report.
- **A test database under BASE_DIR.** Each Worker tree copy has its own BASE_DIR, so the files never collide. A shared `MUTATE4PY_FIXTURE_DB_DIR` models a server-side database NAME.
- **Put the project's import root on PYTHONPATH.** It shadows the project's mutate4py when the repo runs itself (dogfood).
- **A caller PYTHONPATH kept verbatim.** An entry inside the project points at the original tree, and the Worker imports the unmutated module first.
- **A .pth file that sorts before the editable install's `_<name>.pth`.** The other mutate4py would win over the project's under dogfood.
- **pytest-xdist's 0-based worker ids.** Worker ids start at 1, not at xdist's 0.
- **Score exit 1 from a Worker venv without pytest as killed.** The venv has no pytest, so the exit says nothing about the Mutant.
- **Re-derive the args and timeout in the Worker.** The Worker takes both from the orchestrator and never computes its own.
