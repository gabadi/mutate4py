Feature: A scored function stays proven while the tests that reach it do not change

  # TRACKING: Issue #88 (acceptance criteria); Issue #106 (skip rule, recorded Survivors)
  #           docs/adr/0029-per-function-tests-digest-and-skip-rule.md;
  #           docs/adr/0026 (Survivors fail the run).
  #
  # CONTRACT:
  #   command: mutate4py <file-or-dir> --pytest-args <args> [--allow-survivors]
  #   skip rule — a function is re-scored when it is unscored, its Unit hash changed,
  #     its fresh tests digest differs from the stored one, an Accepted equivalent lost
  #     its marker, or it has Survivors and no stored digest (a 0.2.x entry). A function
  #     whose hash and digest are both unchanged is skipped, even with Survivors.
  #   report — the progress lines name every function a run re-scored. The Survivors a
  #     skipped function kept from the Manifest print on their own
  #     "Recorded survivors (function unchanged, not re-run):" block, apart from this run's "Survivors:".
  #   exit code — recorded Survivors count like this run's: exit 3, or 0 with
  #     --allow-survivors.
  #   --check-manifest — checks hashes, recorded Survivors and equivalent markers. It
  #     never computes a digest, so a stale digest does not fail it.
  #
  # CONSTRAINTS:
  #   - A function's digest reads only the test files that reach its covered Site lines, and
  #     the files that hold the code of a test that reaches them: the module of an inherited
  #     test class or of a re-imported test function, when it lies inside the pytest rootdir
  #     and outside every virtual-environment folder. A line that only defines the function
  #     (def, decorator) is not a Site line.
  #   - A conftest, a helper module that holds no test's code, a data file and the pytest
  #     config are not digest inputs: an edit to one re-scores nothing. A score goes stale
  #     when the tests that kill its Mutants get weaker, and that happens in the test files
  #     that run the function. A weakened helper is caught when the function is next edited.
  #   - The Unit hash ignores docstrings: a docstring-only edit does not re-score the unit.
  #   - A unit with a static Site (a Site whose line runs only at import time) reads the
  #     files that reached any line of its module, and the Naming tests of its module: the
  #     collected test files that import it, directly or through the project modules they
  #     import (a re-export in a package __init__ counts), and the conftest.py files of
  #     their directory chain and the modules named by pytest_plugins count as imported
  #     by them (the content of a conftest is still not a digest input). Only when both
  #     are empty does it read the Importing tests of its module, and every collected
  #     test file when the walk cannot name them.
  #   - A code file of a test outside the collection roots is a digest input, and the
  #     Fingerprint record keeps its content hash: an edit to it forces a Measurement.
  #   - An entry without a stored digest and without Survivors adopts the fresh digest
  #     with no re-score.

  # ── #88 AC: an edit to a test re-scores only what that test reaches ─────────────

  Scenario: an edit to a test that loads a module re-scores only that module's functions
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/pkg_a/test_alpha.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are func/inc, func/dec

  Scenario: an edit to an unrelated test re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/test_other.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  # ── #88 AC: an edit to an input that is not a reaching test file re-scores nothing ──

  Scenario: an edit to a conftest above a covering test re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/pkg_a/conftest.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to a factory module under the tests directory re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/factories.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to a helper in a sibling directory of the test re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/helpers/builders.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to a data file under the tests directory re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/data/rates.json" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: a change to the pytest options re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the pytest options in "pyproject.toml" are changed
    And mutate4py is run again
    Then no function is re-scored

  # ── a unit with a static Site ───────────────────────────────────────────────────

  Scenario: an edit to a test that does not import the module re-scores nothing
    Given a module whose function runs at import time, scored once
    When the file "tests/test_imp_b.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to a test that imports the module re-scores the function that runs at import time
    Given a module whose function runs at import time, scored once
    When the file "tests/test_imp_a.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are func/double

  Scenario: an edit to a test that names the module and only reads its class body re-scores the class body
    Given a module with a class body and a function, scored once
    When the file "tests/test_mixed_import.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are class/Box

  Scenario: an edit to a test that reaches a function of a module re-scores its class body too
    Given a module with a class body and a function, scored once
    When the file "tests/test_mixed_call.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are class/Box, func/grow

  Scenario: an edit to a test that does not name the module re-scores no class body of it
    Given a module with a class body and a function, scored once
    When the file "tests/test_unrelated.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to a test that reaches a module through a re-export in a package re-scores its class body
    Given a package whose class body is re-exported by its __init__ and read through the package, scored once
    When the file "tests/test_reexport.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are class/Box

  Scenario: an edit to a test that gets a class through a fixture of a conftest re-scores its class body
    Given a package whose class body reaches a test through a fixture of a conftest, scored once
    When the file "tests/test_fixture.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are class/Box

  Scenario: an edit to the conftest that holds the fixture re-scores nothing
    Given a package whose class body reaches a test through a fixture of a conftest, scored once
    When the file "tests/conftest.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  # ── a test whose code lives in another file ─────────────────────────────────────

  Scenario: an edit to the module that holds a test's inherited body re-scores the function the test reaches
    Given a module whose tests inherit their bodies from a helper module, scored once
    When the file "tests/checks.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are func/grow

  Scenario: an edit to a helper module outside the test folder that holds a test's inherited body re-scores the function
    Given a module whose tests inherit their bodies from a helper module outside the test folder, scored once
    When the file "support/box_checks.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are func/grow

  # ── what the digest must not read ───────────────────────────────────────────────

  Scenario: an edit to the docstrings of a module re-scores nothing
    Given a module with a class body and a function, scored once
    When the docstrings of "mixed.py" are changed
    And mutate4py is run again
    Then no function is re-scored

  Scenario: a change to the code of a function re-scores only that function beside a docstring edit
    Given a module with a class body and a function, scored once
    When the docstrings of "mixed.py" are changed
    And the body of "grow" in "mixed.py" is changed
    And mutate4py is run again
    Then the functions re-scored are func/grow

  Scenario: an edit to a helper module outside the tests folders re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tools/stamp.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to a test that only reaches the definition line re-scores nothing
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/test_delta_a_load.py" is edited without changing what it does
    And mutate4py is run again
    Then no function is re-scored

  Scenario: an edit to the test that calls the function re-scores it
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/test_delta_b_call.py" is edited without changing what it does
    And mutate4py is run again
    Then the functions re-scored are func/twice

  # ── the skip rule: a function with Survivors is skipped while nothing it reads moved ──

  Scenario: a function with Survivors whose tests did not change is skipped and its Survivors are recorded
    Given a module whose two functions survive their tests, scored once
    When mutate4py is run again
    Then no function is re-scored
    And the recorded Survivors block names "func/keep" and "func/other"
    And the exit code is 3

  Scenario: recorded Survivors print apart from this run's Survivors
    Given a module whose two functions survive their tests, scored once
    When the body of "other" in "sur.py" is changed
    And mutate4py is run again
    Then the functions re-scored are func/other
    And the Survivors block names only "func/other"
    And the recorded Survivors block names only "func/keep"
    And the exit code is 3

  Scenario: --allow-survivors turns the recorded Survivors into exit 0
    Given a module whose two functions survive their tests, scored once
    When mutate4py is run again with "--allow-survivors"
    Then no function is re-scored
    And the recorded Survivors block names "func/keep" and "func/other"
    And the exit code is 0

  # ── adoption: a 0.2.x entry with Survivors is re-scored once, then skipped ──────

  Scenario: a 0.2.x entry with Survivors is re-scored once and then skipped
    Given a module whose two functions survive their tests, scored once
    And the Manifest is stored as a 0.2.x run left it, with no tests digests
    When mutate4py is run again
    Then the functions re-scored are func/keep, func/other
    And there is no recorded Survivors block
    When mutate4py is run again
    Then no function is re-scored
    And the recorded Survivors block names "func/keep" and "func/other"

  # ── --check-manifest does not read digests ──────────────────────────────────────

  Scenario: --check-manifest states and keeps to what it checks
    Given a project of five modules, each with its own tests, scored once
    When mutate4py is run with "--help"
    Then the "--check-manifest" help states it checks hashes, Survivors and markers, not tests digests

  Scenario: --check-manifest passes while a test the digest reads has changed
    Given a project of five modules, each with its own tests, scored once
    When the file "tests/test_beta.py" is edited without changing what it does
    And mutate4py is run again with "--check-manifest"
    Then the exit code is 0
