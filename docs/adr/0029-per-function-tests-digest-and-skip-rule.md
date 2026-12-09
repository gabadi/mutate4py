# A per-function tests digest decides whether a scored function is still proven

The `tests_digest` of a function hashes the test files that reach its covered Site lines, their conftests and the support files. For a static Site line the test files are its Importing tests, not every collected test file (below). A function whose Unit hash and digest did not change is skipped, and a run whose `tests_fingerprint` did not change skips its Measurement.

## Importing tests of a static Site (amends the decision above, #138)

A static Site is import-time code that no single test owns, so the Measurement cannot name the tests that reach it. Its Tests digest hashes its Importing tests: the test files whose import chain reaches the module that holds the Site.

- The Measurement records each import call its session makes, with the file that made it: `import`, and `importlib.import_module`. The walk runs backward from the Site's module over those records.
- The walk stops at a test file, which is itself an Importing test, and at a conftest, which stands for every test file under its directory.
- The walk gives ALL, every collected test file as before this amendment, when a module has no recorded importer, when an importer cannot be attributed to a file, or when the importer is the session root (a plugin that is not a conftest, whose importers pytest hides).
- A plain dotted `import pkg.sub` binds `pkg`, so the walk widens to every loaded module under `pkg`. This over-approximates: the digest covers more tests than needed, so it re-scores more often, never less.
- A function with no static Site hashes what it hashed before this amendment.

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
