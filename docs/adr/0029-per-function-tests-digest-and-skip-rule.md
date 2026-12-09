# A per-function tests digest decides whether a scored function is still proven

The `tests_digest` of a function hashes the test files that reach its covered Site lines, their conftests and the support files. For a static Site line the test files are its Importing tests, not every collected test file (below). A function whose Unit hash and digest did not change is skipped, and a run whose fingerprint did not change skips its Measurement. The fingerprint lives in the Fingerprint record, not the Manifest (below).

## Importing tests of a static Site (amends the decision above, #138)

A static Site is import-time code that no single test owns, so the Measurement cannot name the tests that reach it. Its Tests digest hashes its Importing tests: the test files whose import chain reaches the module that holds the Site.

- The Measurement records each import call its session makes, with the file that made it: `import`, and `importlib.import_module`. The walk runs backward from the Site's module over those records.
- The walk has two phases. From the Site's module it climbs through modules that are neither test files nor conftests, and stops at the first test file or conftest on each path. From there it climbs only through the test files and conftests that import it: pytest imports each test file through its own internals, and an upward walk through those would reach every test file that imports any pytest module. Each test file reached is an Importing test. A conftest stands for every test file under its directory, and for each test file that imports it.
- The walk does not climb through a non-test module between two test files: a test file that reaches the Site only through such a helper, imported by another test file, is not named. Naming it would need the walk through project modules, which cannot be told apart from pytest's own modules by path alone.
- The walk gives ALL, every collected test file as before this amendment, when a module has no recorded importer, when an importer cannot be attributed to a file, or when the importer is the session root (a plugin that is not a conftest, whose importers pytest hides).
- A plain import, bare `import pkg` or dotted `import pkg.sub`, binds `pkg`, so the walk widens to every loaded module under `pkg`, its submodules included: a later `pkg.mod.f()` reaches them through the name the import bound. This over-approximates: the digest covers more tests than needed, so it re-scores more often, never less.
- A function with no static Site hashes what it hashed before this amendment.

## Static Mutants run their Importing tests (amends the decision above, #139)

A static Mutant runs the test files that import its module, not the full test set. Its positional path is replaced by those files, and its timeout is budgeted on the node IDs the Measurement collected in them. A run that named a node ID as a positional selected only the node IDs it collected, so the Mutant runs those node IDs in place of the positional instead: a whole file would run the rest of it too. A Survivor of such a Mutant is still confirmed on the full test set, so a kill that only the narrowed run gives is checked there.

- The Importing tests of a static Site are the test files above. When that set is ALL, or names no collected node ID (a test file that imports the module and collects no test), the Mutant runs the full `--pytest-args` verbatim.
- An `uncovered` outcome planned for a Mutant also runs the full test set.
- The Mutation Report counts the static Mutants that ran on the full set (K) beside the static count: `Test selection: narrowed <n>, static <k> (<K> on the full set)`.

## Fingerprint record (amends the skip rule, #136)

The fingerprint that gates a Measurement's skip lives in the Fingerprint record, `.mutate4py/fingerprints.json` in the run's working directory, not in the Manifest. The Manifest is committed per file, so a run-level value there rewrote every target's Manifest after any test edit, even when no score moved. The record keeps one entry per target, keyed by its path relative to the working directory: the run's fingerprint, and the SHA-256 of the Manifest that run wrote for that target.

- A run skips its Measurement only when the target's entry holds the fresh fingerprint and the hash of the Manifest on disk. A branch switch or a hand edit changes that hash, so it blocks the skip.
- No proof blocks the skip: a missing, unreadable or malformed record, a missing or malformed entry, or a hash mismatch. A fresh clone and CI have no record, so their Measurement runs.
- A scored run writes the record after its Manifest. A record left stale by an interrupted run fails the hash check, so the write order cannot make a skip wrong.
- The `.mutate4py/` folder gets a `.gitignore` containing `*`, so the record never shows in `git status`. Every path that creates or writes into the folder (the record, the fork server's scratch directory, the parallel Workers' trees) ensures it through one helper, `_state_folder`, so a folder an earlier run left without one still gets it (#136).
- A stored Manifest that still holds `tests_fingerprint` or `tested_at` counts as changed, so the next reconcile drops those keys once.

## Considered Options

- **One digest over the whole tests tree** (the `.harden-proof.json` of a consumer). Each test edit invalidates each proof, which is the problem of issue #88.
- **A digest over each line in the span of the function.** The `def` and decorator lines make a test that only imports the module an input.
- **An upgrade branch that scores each 0.2.x entry again.** A clean entry has nothing to prove again, and its digest costs one read.
- **A Mutation Report from the stored totals on a skipped run.** The numbers would look like the score of this run, but this run scored nothing.
- **Skip for each target in a batch.** The batch shares one Measurement, so a partial skip still measures the files that it should skip.
- **Stop the fingerprint walk at the nearest `pyproject.toml`.** In a monorepo it can be below a conftest or a pytest config that pytest loads. Pytest skips a `pyproject.toml` with no pytest table when a real inifile is above it.
- **Find the files that a test opens.** The Measurement traces imports, not file reads, so a data file that a test opens without importing is in no Importing tests set. The non-Python files under the test folders cover it instead.
- **Walk only the directories of the test files for non-Python files.** A fixture directory next to the test directories (`tests/data` next to `tests/unit`) is then missed.
- **Walk every ancestor of the test files for non-Python files.** In a monorepo it reaches the folders of the sibling apps.
- **A per-test-module `sys.modules` diff** for a static Site's Importing tests. A module that an earlier test file imported at collection is already loaded when a later one runs, so the diff credits it to the first importer alone.
- **An AST import graph** for the same set. A static walk cannot name the module of an `importlib.import_module` call whose name is computed, and it cannot tell which conftest or plugin ran an import. The recorder sees each call as it runs.
- **Keep the fingerprint in the Manifest.** The value is run-level, so every test edit would rewrite each target's Manifest though no unit's score moved. This is the churn of #135.
- **One run-level fingerprint value.** A run on `b.py` after a test edit would overwrite the shared value. A Manifest scored earlier for `a.py` would then match it and skip on a proof it never had. A per-target entry keeps each target's proof its own.
