# A per-function tests digest decides whether a scored function is still proven

The `tests_digest` of a function hashes the path and content of the test files that reach its covered Site lines, and no other file. A static Site hashes the test files that reach a function of its module, or its Importing tests when none does. A function whose Unit hash and digest did not change is skipped, and a run whose Fingerprint record entry proves its Manifest skips its Measurement.

## Considered Options

- **One digest over the whole tests tree** (the `.harden-proof.json` of a consumer). Each test edit invalidates each proof, which is the problem of issue #88.
- **A digest over each line in the span of the function.** The `def` and decorator lines make a test that only imports the module an input.
- **An upgrade branch that scores each 0.2.x entry again.** A clean entry has nothing to prove again, and its digest costs one read.
- **A Mutation Report from the stored totals on a skipped run.** The numbers would look like the score of this run, but this run scored nothing.
- **Skip for each target in a batch.** The batch shares one Measurement, so a partial skip still measures the files that it should skip.
- **Stop the fingerprint walk at the nearest `pyproject.toml`.** In a monorepo it can be below a conftest or a pytest config that pytest loads. Pytest skips a `pyproject.toml` with no pytest table when a real inifile is above it.
- **Every collected test file for a static Site.** Any test edit re-scores every function with import-time code (#138).
- **A per-test-module `sys.modules` diff** for the Importing tests. A module an earlier test file loaded is credited to that file alone.
- **An AST import graph** for the same set. It cannot resolve a computed `importlib.import_module` name or tell which conftest ran an import.
- **Climb the import walk through pytest's own modules.** Pytest imports every test file, so the walk would name them all.
- **Widen a plain import only to the named module.** `import pkg` binds `pkg`, so a later `pkg.mod.f()` reaches a module the walk would miss, and a missed test is a wrong skip.
- **Keep the fingerprint in the Manifest.** It is run-level, so every test edit rewrote every committed Manifest (#135).
- **One fingerprint for the whole run.** A later run on `b.py` would prove `a.py`'s Manifest on a measurement it never had; the record keeps one entry per target with its Manifest's hash.
- **Write the state folder's `.gitignore` only when the record is created.** A folder an earlier run left (the fork server's scratch directory) never gets one (#136).
- **Skip a function that has no scored Mutant.** Skipping it would block the no-change skip, so an Unscored function is scored, not skipped.
- **Per-distribution pins of the third-party packages each test imports.** A module an earlier test loaded emits no import event, so the import cannot be attributed to each test. A dependency upgrade also does not justify a re-score, because the test gates catch what it breaks.
- **Walk every non-Python file under the working directory inside git, for the run fingerprint.** A git-ignored file that a run writes (a cache or a report) would change the fingerprint on each run and force a Measurement each time. Inside git, `git ls-files --cached --others --exclude-standard` lists the candidates. Outside git, no data file is hashed.
- **Per-test read tracking.** An audit hook credits each file a test opens to that test, and it misses reads it cannot see. A helper cached by an earlier test is not read again, so a later test that uses it gets no credit (cached helper reads). A read made by a subprocess does not reach the hook (subprocess reads). Under xdist, each worker's hook records only the reads of its own tests (xdist workers).
- **Hash every accepted config file in full.** Pytest reads one inifile. An edit to an unread one would change the run fingerprint and force a Measurement that changes no unit.
- **Hash `uv.lock` in the tests digest or the run fingerprint.** A lockfile change would re-score every unit, or force a Measurement that changes no unit. The test gates catch a dependency upgrade that changes test results.
- **Hash the conftests, the support files, the data files or the pytest config in each digest.** A score goes stale only when the tests that kill its Mutants get weaker, and that happens in the test files that run the function. An edit to a global input (`--capture=sys` added to `addopts`) re-scored Mutants of modules with no edit. A weakened fixture or helper is caught when a function that uses it is next edited. The run fingerprint still reads these inputs, so the Measurement runs again and finds the same digests.
- **Importing tests for a static Site when a test reaches a function of its module.** In a Django project every test imports every module through `urls.py`, so the Importing tests are all tests and any test edit re-scores every static unit of a touched file. A static Site reads the test files that reach a function of its module, and its Importing tests only when none does. The tests that a static Mutant runs do not change.
