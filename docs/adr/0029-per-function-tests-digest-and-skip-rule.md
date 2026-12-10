# A per-function tests digest decides whether a scored function is still proven

The `tests_digest` of a function hashes the test files that reach its covered Site lines (for a static Site, its Importing tests), their conftests, the support files and the data files those tests read (see README). Reads made at collection, or in a fixture wider than function scope, belong to the Empty context, which every unit reaches. A function whose Unit hash and digest did not change is skipped, and a run whose Fingerprint record entry proves its Manifest skips its Measurement.

## Considered Options

- **One digest over the whole tests tree** (the `.harden-proof.json` of a consumer). Each test edit invalidates each proof, which is the problem of issue #88.
- **A digest over each line in the span of the function.** The `def` and decorator lines make a test that only imports the module an input.
- **An upgrade branch that scores each 0.2.x entry again.** A clean entry has nothing to prove again, and its digest costs one read.
- **A Mutation Report from the stored totals on a skipped run.** The numbers would look like the score of this run, but this run scored nothing.
- **Skip for each target in a batch.** The batch shares one Measurement, so a partial skip still measures the files that it should skip.
- **Stop the fingerprint walk at the nearest `pyproject.toml`.** In a monorepo it can be below a conftest or a pytest config that pytest loads. Pytest skips a `pyproject.toml` with no pytest table when a real inifile is above it.
- **Walk only the directories of the test files for non-Python files.** A fixture directory next to the test directories (`tests/data` next to `tests/unit`) is then missed.
- **Walk every ancestor of the test files for non-Python files.** In a monorepo it reaches the folders of the sibling apps.
- **Every collected test file for a static Site.** Any test edit re-scores every function with import-time code (#138).
- **A per-test-module `sys.modules` diff** for the Importing tests. A module an earlier test file loaded is credited to that file alone.
- **An AST import graph** for the same set. It cannot resolve a computed `importlib.import_module` name or tell which conftest ran an import.
- **Climb the import walk through pytest's own modules.** Pytest imports every test file, so the walk would name them all.
- **Widen a plain import only to the named module.** `import pkg` binds `pkg`, so a later `pkg.mod.f()` reaches a module the walk would miss, and a missed test is a wrong skip.
- **Keep the fingerprint in the Manifest.** It is run-level, so every test edit rewrote every committed Manifest (#135).
- **One fingerprint for the whole run.** A later run on `b.py` would prove `a.py`'s Manifest on a measurement it never had; the record keeps one entry per target with its Manifest's hash.
- **Write the state folder's `.gitignore` only when the record is created.** A folder an earlier run left (the fork server's scratch directory) never gets one (#136).
- **Skip a function that has no scored Mutant.** Skipping it would block the no-change skip, so an Unscored function is scored, not skipped.
- **Per-distribution pins of the third-party packages each test imports, in place of `uv.lock`.** A module an earlier test loaded emits no import event, so the import cannot be attributed to each test. A dependency upgrade also does not justify a re-score, because the test gates catch what it breaks.
- **Walk every non-Python file under the test folders for data files.** A file that no test reads re-scores each unit beside it, and so does a git-ignored file.
- **Count every read under rootdir, git-ignored files included.** A git-ignored file that a run rewrites would re-score its units on every run.
- **Credit a collection-time read only to the test module that imported it.** Only the first module to import a helper would get the read, so an edit to that helper would miss the other modules that use it.
- **Credit a shared fixture's reads only to the tests that request it by name.** A fixture set up through `request.getfixturevalue` is not in `item.fixturenames`, so its reads would be missed.
- **Hash every accepted config file in full.** Pytest reads one inifile. An edit to an unread one would change the run fingerprint and force a Measurement that changes no unit.
- **Keep `uv.lock` as a digest input.** A lockfile change would re-score every unit. The test gates catch a dependency upgrade that changes test results.
