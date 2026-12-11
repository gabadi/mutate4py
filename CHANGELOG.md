# Changelog

## Unreleased

### Changed

- The tests digest of a function hashes only the test files that reach its covered Site lines. A conftest, a helper module under the tests folders, a data file and the pytest config (`[tool.pytest]` in `pyproject.toml`, `pytest.toml`, `pytest.ini`, `tox.ini`, `setup.cfg`) are no longer inputs, so an edit to one re-scores nothing. A weakened fixture or helper is caught when a function that uses it is next edited. The run fingerprint is unchanged: such an edit still forces one Measurement, which runs no Mutant when no reaching test file changed.
- The tests digest of a unit with a static Site (a Site whose line runs only at import time: a class body or a module constant) hashes the test files that reach any line of its module, and the Naming tests of its module: the collected test files that import it, directly or through other project modules. They are the transitive closure of one import graph that the Measurement builds from the syntax trees of the project modules (absolute and relative imports, `from pkg import name` where the name is a submodule or a re-exported name, and the `__init__` of every imported package). A test that does `from pkg import Box` names `pkg.calc` when `pkg/__init__.py` re-exports `Box` from it. The walk stops at a module outside the project. A test file also reaches what the `conftest.py` files of its directory chain (its directory up to the rootdir) import, and the modules that a `pytest_plugins` assignment of string literals names, in those conftests and in the test file, so a test that gets a class through a conftest fixture names the module the conftest imports. The content of a conftest or a plugin is still not an input of the digest. A plugin loaded by `-p` or by `addopts` is not found. A module name that the code computes stays a gap; a name given as a string literal to `importlib.import_module` or `__import__` is found. Its Importing tests are the fallback when both sets are empty. Before, it always hashed its Importing tests, which are every test file in a project where each test imports each module (a Django `urls.py`), so any test edit re-scored every unit with a static Site of a touched file. The set stays narrow when the Importing tests are every test file. A test that only reads a class constant reaches no line of the module, and the Naming tests keep it as an input. The tests that a static Mutant runs do not change.
- The tests digest of a function also hashes the module that holds the body of a test that reaches it: the module of an inherited test class or of a test function imported from a helper module. The Measurement records the file of each test function and of each class in its MRO, and keeps the files that lie inside the pytest rootdir and outside every virtual-environment folder. Before, an edit to that module re-scored nothing, and the score of a function stayed on tests that had since got weaker. A code file outside the collection roots is a digest input, and the Fingerprint record keeps its path and content hash with the target, so an edit to it alone forces a Measurement and a run does not skip it.
- Known gap: a Survivor that a recorded run lists after a docstring edit keeps its old line number until the function is scored again. The stored Survivor has no Site ordinal, so the new line cannot be found. A comment or a reformat edit above the Survivor has the same gap.
- The Unit hash and the module hash ignore docstrings. A docstring-only edit of a function, a class or a module re-scores nothing. Annotations, decorators and every other statement stay in the hash.
- Stored tests digests and Unit hashes from before this release differ once: the first run after upgrading re-scores each unit once, and there is no migration. `--check-manifest` still passes on a file whose source did not change since its last scoring, and reports a file stale when you edit it, until a run scores it again.

## 0.4.3

### Changed

- On Python 3.14 and later the Measurement runs under coverage.py's `sysmon` core, not `ctrace`. It is faster and takes less CPU: on meli-manager's 3,460 unit tests, user CPU was 29.5% lower. Before Python 3.14 it still runs under `ctrace`. The session re-arms the line events at each test, and it records the annotation-only lines that Python 3.14 runs in `__annotate__` functions, which coverage.py's `sysmon` core skips.
- The Test map under `sysmon` holds every (line, context) pair that the `ctrace` map holds. On meli-manager the two maps are equal: 84,436 pairs, no difference. On mutate4py's own suite the `sysmon` map is a superset: it has extra pairs, only on the lines of the measuring session itself (`_sysmon_session.py` and the lines of `_measure_plugin.py` that call it). No pair is lost, so no kill signal is lost.
- The session takes the first free `sys.monitoring` tool id of 3, 4 and 5. It never takes id 0 (the debugger) or id 2 (the profiler). If none of the three is free, the Measurement runs again under `ctrace` and prints a one-line note.
- A Measurement whose session ran under another coverage.py core than the one mutate4py asked for exits 2 and names both cores. Before, only a `sysmon` session exited 2. A `ctrace` request that coverage.py runs under `pytrace`, because its C tracer is unavailable, is still accepted with its note.
- The Measurement chooses its core and sets `COVERAGE_CORE` itself, whatever the caller's environment asks for.

## 0.4.2

### Changed

- The tests digest's data files are the non-Python files under the outermost `tests` or `test` folder above each collected test file that git tracks or does not ignore, and every unit's digest hashes the same set. Outside git, the visible files are walked, with dot-files and dot-directories left out. A run on `tests/unit` takes `tests/data` beside it, because that folder holds no test file. A subfolder whose test files none of this run collected, such as `tests/browser` beside a run on `tests/unit`, is left out, so an edit there re-scores nothing. A subfolder that a `norecursedirs` pattern matches, or that an `--ignore` or `collect_ignore` path reaches, stays in. A run with an `--ignore-glob` or a collect hook leaves out no subfolder. Sidecars, lockfiles, git-ignored files, and files under `__pycache__`, `venv`, `node_modules`, `.pytest_cache`, `.mutate4py` or `.venv` are not data files. The README's Tests digest section lists the limits.
- `uv.lock` is not an input to the tests digest or the run fingerprint. A lockfile change forces no Measurement and re-scores nothing: the test gates cover dependency changes.
- The digest's inputs changed, so every stored digest changes once. The first run after upgrading re-scores each unit once. This is a one-time cost.

### Fixed

- The config file that the tests digest hashes is the one pytest reads, in pytest's search order: `pytest.toml`, `.pytest.toml`, `pytest.ini`, `.pytest.ini`, `pyproject.toml`, `tox.ini` and `setup.cfg`. Editing a file that pytest does not pick does not re-score a unit.
- A data file anywhere under the working directory that git tracks or does not ignore is in the run fingerprint, so editing it forces a Measurement. A new file that git does not yet track counts, and a git-ignored file does not.

## 0.4.1

### Added

- `scripts/check_comments.py`: a check that `just lint` runs. It fails on each `#` comment. The exceptions are a shebang, an encoding line, and a `noqa`, `type:` or `pragma` comment. It also fails on each docstring that spans more than one line. The check has no baseline and no exceptions list.

### Removed

- `scripts/comment_ratchet.py`, its baseline, and its tests. The check above replaces them.

### Fixed

- A Mutant no longer rewrites an operator token that sits inside a comment between two operands. Before, a comment held an operator token (for example `a  # > x` on one line and `> b` on the next). The Mutant rewrote the token in the comment, not the real operator. That Mutant cannot be killed, so users got a false Survivor.

## 0.4.0

### Added

- `scripts/comment_ratchet.py`: a repo-internal dev gate; comment and docstring lines may not grow.

### Changed

- A static Mutant runs only the test files that import its module, and its timeout is budgeted on
  their node ids. Before, it ran the full test set. It still runs the full set when the importing
  tests are ALL or name no collected node id, and an `uncovered` Mutant does too. A Survivor is still
  confirmed on the full set. The Mutation Report's Test selection line becomes
  `Test selection: narrowed <n>, static <k> (<K> on the full set)`, where K counts the static Mutants
  that ran on the full set. Amends ADR 0029.
- The Manifest no longer stores `tested_at` or `tests_fingerprint`. Before, a test edit rewrote
  every Manifest that the run reconciled, even when no Mutant ran for its file. Now a Manifest
  changes only for a score, a Unit hash, or the Tests digest of a unit whose tests changed.
- The no-change skip reads the per-target Fingerprint record, `.mutate4py/fingerprints.json`, not
  the Manifest. The record holds one entry for each target: its fingerprint and the SHA-256 of its
  Manifest. An entry gives no skip when its Manifest hash no longer matches the Manifest on disk. A
  missing, unreadable or malformed record gives no skip, so a fresh clone or CI pays one
  Measurement. The run writes `.mutate4py/.gitignore` with `*`, so git ignores the record. Amends
  ADR 0029.
- A unit with a static Site hashes only its Importing tests: the test files that import its module,
  directly or through another module, and every test under a conftest that imports it. Before, it
  hashed every collected test file, so any test edit re-scored every unit with a static Site. Amends
  ADR 0029.
- The first scored run after an upgrade rewrites each Manifest it reconciles once, and drops
  `tested_at` and `tests_fingerprint` from it. A Manifest that the run does not reconcile keeps both
  keys until a run reconciles it.
- A serial run plans every Site before its first dispatch, as a parallel run does. Before, it
  planned one Site at a time, so a node id from another pytest rootdir let the Mutants of earlier
  Sites run before the run aborted.

## 0.3.3

### Fixed

- Survivor confirmation in a parallel run now uses the fork server. The orchestrator builds a
  fork server with the run's prime arguments and confirms a Survivor of a "fresh import" file
  there, as a serial run does. A Survivor of a file that a Worker swaps or runs in its harness
  is confirmed in a fresh interpreter, inside the Worker that ran it, before the Worker closes.
  Before, a parallel run confirmed every Survivor in a new interpreter. Amends ADR 0018.
- A run that aborts writes nothing. The Manifest sidecar is written atomically, and an aborted
  run leaves it as the last finished run wrote it. An embedded Manifest footer is left as it
  was too: an aborted run in embed mode neither adds a footer nor updates one. A failure of a
  parallel Worker counts as an aborted run.
- A Survivor in a class body is recorded in the Manifest, under the class's own entry
  (`class/<Name>`), so `--check-manifest` sees it. Before, it failed the run with exit 3 but
  was not recorded. A class outside a function is now a unit for its own body. Its hash leaves
  out its methods and its nested classes, so an edit to a method does not re-score the class.
  The first run on a file with a class re-scores the class, and `--check-manifest` reports the
  file stale until a run or `--update-manifest` adds the class entries. A Survivor outside every
  function and class is still not recorded; the report now prints each one as `file:line` under
  "Module-level survivors (not recorded in the Manifest):".
- A nested class and its methods carry their enclosing classes in their ids (`class/<Outer>.<Name>`,
  `func/<Outer>.<Class>.<Name>`), so two classes that nest a class of one name keep two entries. Before, both
  shared one id and their entries merged.
- A run started in a directory other than the pytest rootdir no longer aborts. The Measurement
  now exposes its rootdir, and the plan rebases the node ids of a narrowed Mutant from the rootdir
  to the run directory. The timeout is still budgeted on the ids as the Measurement recorded
  them. A node id whose file does not exist still aborts the run with exit 2.
- The tests digest now includes every file that does not end in `.py` under the test folders
  (fixture JSON, golden files, tables). Before, an edit to such a file left a stored proof
  current. The file is shared by every function, so an edit to one re-scores the whole file;
  an edit to a `.py` test still re-scores only the functions it reaches. Hidden files and
  directories and `__pycache__` are not inputs. Amends ADR 0029.

### Changed

- The `Uncovered mutations:` block and the `Uncovered mutation sites:` header count cover the
  run scope: the changed or Unscored functions in a differential run, every function in a full
  run. The block now prints each Site as `file:line` and prints in a differential run too.
  Before, it printed in a full run only, and the count covered every function.

## 0.3.2

### Fixed

- A scored run no longer fails its Measurement with "unrecognized arguments: --no-cov" (exit
  code 4) when the child pytest does not load pytest-cov: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`
  or `--disable-plugin-autoload` with no `-p pytest_cov`, or `-p no:pytest_cov` (#127). The
  same holds for pytest-benchmark's `--benchmark-disable`. mutate4py drops a plugin's switch
  only when its module is importable and the child provably does not load it; whenever the
  session args, `PYTEST_ADDOPTS`, the ini `addopts`, `PYTEST_PLUGINS` or a conftest names the
  plugin, the switch stays, so a project that loads pytest-cov through its ini `addopts` under
  autoload off is still scored (not silently Uncovered). When unsure, the switch is kept. Amends
  ADR 0020.

## 0.3.1

### Fixed

- A fresh worktree of an unchanged checkout now takes the skip. In 0.3.0 the tests digest keyed
  ancestor config files by path up to the filesystem root, so every new worktree rescored. The
  ancestor walk now stops at pytest's inifile (#119). (Added to these notes in 0.3.2.)
- A Mutant that breaks a module at import time is killed. In 0.3.0 it stopped the run with
  exit 2 (`pytest ran no test for a Mutant ... exit 4`), when a conftest imported the module.
  When a Mutant ends in pytest exit 4 or 5, the run now makes a Control run: the same pytest
  argv on the original code. If tests run there (pytest exit 0 or 1), the Mutant broke the run
  and is killed. If the Control run ends in any other way (exit 4 or 5 again, a timeout, an
  interrupted or crashed pytest), the argv is the suspect and the run still aborts with exit 2
  (ADR 0018 amendment). The abort message says that a Control run on the original code ran and
  how it ended: a Control run that timed out no longer reads as a bad `--pytest-args`.
  The Control run is not a Mutant: the `Executor:` line leaves it out of its counts, as the
  `Time:` line leaves it out of its timing. Before, three Mutants could show as four runs.
- An Executor now reports `errored` for a pytest that ended with no result (exit 2 or 3, any
  other exit code, a signal, a process that did not start). It reported `killed` before, so one
  such Control run could clear a bad argv and score every later exit 4 as killed. A Mutant that
  ends `errored` is still a kill, and the report is unchanged.
- A node id from another pytest rootdir now aborts the run, the same way on every run and
  every Executor. The plan checks the node ids of a Site before it dispatches that Site's
  Mutant. The serial loop plans one Site at a time, so Mutants of earlier Sites run first;
  a parallel run plans every Site before it provisions a Worker. In 0.3.0 the result
  depended on timing: the run aborted, or each Mutant timed out and was scored killed. The
  message names the node id and says to run mutate4py from the pytest rootdir.

## 0.3.0

The run measures coverage itself and re-scores only what changed (spec #89). Decisions
are in [`docs/adr/`](docs/adr/): ADR 0027 (the Measurement), ADR 0028 (executors),
ADR 0029 (the tests digest and skip rule).

### Removed flags

Each flag below is refused with exit 2 and a message naming it, `<flag> removed in 0.3.0: <reason>`.
Remove them from scripts and CI.

- `--cov-cmd`: the run measures coverage itself (the Measurement, ADR 0027). No replacement.
- `--lcov`: the run measures coverage itself; no `lcov.info` is read or written. No replacement.
- `--reuse-coverage`: each scored run takes its Measurement; a rerun with nothing changed skips it. No replacement.
- `--test-contexts`: selection reads the run's own Measurement and its Test map; there is no db to pass. No replacement.
- `--build-test-contexts`: no test-context db is built. No replacement.
- `--since-last-run`: a default run already re-scores only the changed functions. Drop the flag.
- `--lines`: edit a function to re-score it.
- `--mutate-all`: a run scores every changed or Unscored function itself. A run with no Manifest scores every function (an uncovered one gets an `uncovered` score). Drop the flag.

### Changed

- Coverage comes from one Measurement per scored run: one pytest session of the unit tests
  under coverage.py, which also gives the Baseline and the Test map (ADR 0027).
- New runtime dependency: coverage.py, `coverage>=7.10`.
- `--min-timeout` default is 5.0 s, up from 1.0 s. `--timeout-factor` stays at 10.
- The per-Mutant overhead is the Measurement's wall time minus the summed durations of its
  tests. No `--collect-only` pass runs. The overhead hint fires at half of the Measurement's wall.
- A default run re-scores only changed functions. A function is changed when its Unit hash
  or its tests digest differs, it is Unscored, or it records Survivors and has no digest yet
  (ADR 0029). A default run also scores every Unscored function, including one no covered Site reaches (spec #115). A run with no Manifest scores every function (an uncovered one gets an `uncovered` score); `--mutate-all` is removed.
- Unchanged functions are skipped even when they record Survivors. Those Survivors print under
  `Recorded survivors (function unchanged, not re-run):` and still count toward exit 3 (0 with `--allow-survivors`).
- Test selection has two outcomes, `narrowed` and `static`, read from the Measurement's Test map
  (ADR 0018). The report prints `Test selection: narrowed <n>, static <k>`.
- Every non-accepted Survivor is re-run with the full test set, in a fresh interpreter through the
  subprocess executor. It counts only if it survives that run too (ADR 0018 amendment #97, ADR 0028).
- Executors: the forking executor runs Mutants by fresh import or swap mode (ADR 0028); the
  `Executor:` line of the report says how each Mutant ran.
- `--check-manifest` checks unit hashes, recorded Survivors and equivalent markers. It runs no
  test, so it does not check tests digests.

### Migration

- Delete the seven removed flags from scripts and CI. The run needs no prior coverage step, and
  `--pytest-args` still passes through to pytest.
- A Survivor recorded on an unchanged function now fails the run (exit 3) until it is killed or
  accepted with `# mutate4py: equivalent <reason>`.
- A 0.2.x Manifest entry with Survivors and no tests digest is retried once.
- To keep the 1.0 s floor, pass `--min-timeout 1.0`.
