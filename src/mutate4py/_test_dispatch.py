"""Per-Mutant dispatch planning: builds the MutantPlan (pytest argument list,
timeout, selection tally) for one Site given its Selection outcome, and settles a
Mutant whose pytest ran no test with a Control run on the original code.

The plan is computed by the orchestrator before dispatch and shared by both
execution paths — the serial loop (`_execution.py`) and parallel Workers
(`_workers.py`) — which is why it sits in the domain layer rather than in
either caller. Planning reads the filesystem to check that node id files exist
(see `plan_mutant`); a Control run writes the original source to the guarded
file and dispatches to an Executor (see `ControlRuns`). See tach.toml before
moving it.
"""

import dataclasses
import logging
import os
import time
from collections.abc import Callable, Mapping

from mutate4py._discovery import Site, apply_mutant
from mutate4py._executor import Executor, MutantTiming
from mutate4py._measure_record import file_of_test
from mutate4py._pytest_argv import POSITIONAL, token_roles

__all__ = [
    "NO_TESTS_HINT",
    "ControlRuns",
    "ConfirmationResult",
    "ControlTarget",
    "MutantPlan",
    "NoTestsCollectedError",
    "PlanInputs",
    "SurvivorConfirmation",
    "TimeoutPolicy",
    "_log_dispatch_abort",
    "confirm_plan",
    "confirm_survivors",
    "plan_mutant",
    "plan_sites",
]

_logger = logging.getLogger(__name__)


class NoTestsCollectedError(Exception):
    """A selected site whose test run exercised no test at all (case 4)."""


# pytest exits 4 (usage error) or 5 (no tests collected) when it runs no test for a
# Mutant. Either the argv it was given is the defect, or the Mutant broke the run (a
# module that raises at import fails the conftest import). `ControlRuns` tells the
# two apart; only a defect of the argv aborts the run.
_ABORT_HINTS = {
    "no-tests-collected": "pytest collected no tests to run (exit 5): a --pytest-args filter "
    "or a node-ID path mismatch deselected everything",
    "usage-error": "pytest exited with a usage error before collecting any test (exit 4): check --pytest-args",
}
NO_TESTS_HINT = _ABORT_HINTS["no-tests-collected"]
"""The hint a run whose pytest collected nothing carries, shared by every path that reports it."""

_NO_TEST_RAN = frozenset(_ABORT_HINTS)
"""The Executor statuses of a pytest that ran no test: exit 4 (usage-error) and exit 5 (no-tests-collected)."""

_TESTS_RAN = frozenset({"survived", "killed"})
"""The Executor statuses that show pytest ran tests: exit 0 (all passed) and exit 1 (a test failed)."""

# How a Control run ended, for the abort message: it ran on the original code and showed no test ran.
_CONTROL_ENDED = {
    "usage-error": "exited with a usage error (exit 4)",
    "no-tests-collected": "collected no tests (exit 5)",
    "timeout": "timed out after {timeout:g}s",
    "errored": "ended with no test result (pytest was interrupted, crashed or did not start)",
}


def _log_dispatch_abort(exc: NoTestsCollectedError) -> int:
    """Log a case-4 abort (pytest ran no test for a Mutant); it exits 2."""
    _logger.error(f"error: pytest ran no test for a Mutant: {exc}")
    return 2


def _without_positionals(pytest_args: list[str], positionals: tuple[str, ...]) -> list[str]:
    """pytest_args minus the run's positional path arguments, which a narrowed Mutant replaces with node ids.

    A token is a positional only when the shared argv reader (`_pytest_argv`) reads
    it so, not the value of a value-taking option, so `-k tests` keeps its `tests`.
    Each positional is dropped once.
    """
    remaining = list(positionals)
    kept: list[str] = []
    for token, role in zip(pytest_args, token_roles(pytest_args)):
        if role == POSITIONAL and token in remaining:
            remaining.remove(token)
        else:
            kept.append(token)
    return kept


@dataclasses.dataclass(frozen=True)
class TimeoutPolicy:
    """How a Mutant's timeout is derived: max(min_timeout, factor x budget) + overhead.

    budget_of maps the node ids a Mutant runs to their budget (the summed measured
    durations of those tests plus the largest fixture setup in their files);
    budget_of(None) is the full test set's budget, which a static Mutant runs.
    overhead is the Per-Mutant overhead, the wall time spent outside the tests.
    """

    factor: float
    min_timeout: float
    overhead: float
    budget_of: Callable[[frozenset[str] | None], float]

    def timeout_for(self, node_ids: frozenset[str] | None) -> float:
        return max(self.min_timeout, self.factor * self.budget_of(node_ids)) + self.overhead


@dataclasses.dataclass(frozen=True)
class MutantPlan:
    """What one Mutant dispatches: the pytest argv, its timeout, its selection tally, and whether
    it runs the full test set. `full_set` is set for a static Mutant that runs the full set (ALL or
    uncovered); the report counts those in K, the part of the static tally that ran on the full set."""

    args: list[str]
    timeout: float
    selection: str | None
    full_set: bool = False


@dataclasses.dataclass(frozen=True)
class PlanInputs:
    """The per-run inputs every Mutant's plan is built from: the run's pytest args,
    its positional path args (stripped from a narrowed Mutant's argv), its timeout
    policy, the selection source that answers for abs_source_path, and the directory
    pytest runs in (cwd), which the node ids of a narrowed Mutant must resolve from.
    """

    pytest_args: list[str]
    selection_source: object
    abs_source_path: str
    timeout_policy: TimeoutPolicy
    positionals: tuple[str, ...]
    cwd: str


@dataclasses.dataclass(frozen=True)
class ControlTarget:
    """Where a Control run happens: the file a Mutant is spliced into, the original source to put back
    there, the Executor that runs it, and the guarded file's absolute path, which an abort names."""

    path: str
    clean_source: str
    executor: Executor
    abs_source_path: str


def _control_run(target: ControlTarget, plan: MutantPlan) -> str:
    """Run `plan` against the original code: restore `clean_source` at `target.path`, then dispatch.

    The caller's own restore, or its next splice, still follows; this leaves the original at `path`.
    The Executor is told it is a Control run, so it leaves the run out of its Mutant counts.
    """
    with open(target.path, "w") as f:
        f.write(target.clean_source)
    return target.executor.run(plan.args, plan.timeout, control=True)


def _control_abort(where: str, status: str, control: str, plan: MutantPlan) -> NoTestsCollectedError:
    """The abort for a Mutant that ended in `status` whose Control run ended in `control` (neither ran tests).

    A Control run that ends in exit 4 or 5 too says the args are the defect. One that timed out or errored
    says nothing of the args, and the abort says so: the Mutant's own exit alone would tell the user to
    check --pytest-args for an argv that may be fine.
    """
    gave = _CONTROL_ENDED.get(control, f"ended in {control}").format(timeout=plan.timeout)
    message = f"{where}: {_ABORT_HINTS[status]}. A Control run of the same pytest args on the original code {gave}"
    if control in _NO_TEST_RAN:
        return NoTestsCollectedError(f"{message} too")
    return NoTestsCollectedError(f"{message}, so it did not show whether the args or the Mutant caused the exit")


@dataclasses.dataclass
class ControlRuns:
    """The argvs whose Control run showed that pytest runs tests on the original code.

    A Mutant whose pytest exits 4 or 5 ran no test, for one of two causes: the argv is
    the defect, or the Mutant broke the run. Exit codes cannot tell them apart, so the
    first such Mutant of an argv gets a Control run: the same argv on the original code.
    Only exit 0 or 1 there (`survived`, `killed`) shows that tests ran: then the Mutant
    caused the exit, and every later 4 or 5 of that argv needs no further Control run.
    Any other end (4 or 5 again, a timeout, `errored`) shows nothing, so the argv stays
    the suspect and the run aborts.
    """

    cleared: set[tuple[str, ...]] = dataclasses.field(default_factory=set)

    def settle(self, status: str, plan: MutantPlan, site: Site, target: ControlTarget) -> str:
        """The Classification (killed, survived or timeout) to tally for the Mutant of `site` that ended in `status`.

        `errored` (pytest ended without a result: exit 2 or 3, a signal, a start that failed) is a
        kill, as for any Mutant. Exit 4 and 5 are settled: "killed" when the argv is cleared or a
        Control run (the same argv on the original code, through `target`) ran tests. Any other
        status returns unchanged and makes no Control run.

        Raises NoTestsCollectedError if exit 4 or 5 is not cleared and the Control run ran no test.
        """
        if status == "errored":
            return "killed"
        if status not in _NO_TEST_RAN:
            return status
        key = tuple(plan.args)
        if key not in self.cleared:
            control = _control_run(target, plan)
            if control not in _TESTS_RAN:
                raise _control_abort(f"{target.abs_source_path}:{site.line}", status, control, plan)
            self.cleared.add(key)
        return "killed"


def _rebased_paths(paths: list[str], rootdir: str, cwd: str, where: str) -> list[str]:
    """The pytest arguments (node ids, or test file paths) rebased from the rootdir to the run directory.

    A path is a node id or a file path: the part before `::` is the file, and the rest is kept whole.
    """
    real_rootdir, real_cwd = os.path.realpath(rootdir), os.path.realpath(cwd)
    rebased = []
    for path in paths:
        file, separator, test = path.partition("::")
        from_cwd = os.path.relpath(os.path.join(real_rootdir, file), real_cwd)
        if not os.path.exists(os.path.join(real_cwd, from_cwd)):
            raise NoTestsCollectedError(
                f"{where}: pytest would exit 4 on node id {path}: {os.path.join(rootdir, file)} does not exist"
            )
        rebased.append(f"{from_cwd}{separator}{test}")
    return rebased


def _subset_plan(targets: list[str], node_ids: list[str], inputs: PlanInputs, selection: str, where: str) -> MutantPlan:
    """A plan that runs `targets` in place of the run's positionals, budgeted on `node_ids`."""
    rebased = _rebased_paths(targets, inputs.selection_source.rootdir, inputs.cwd, where)
    return MutantPlan(
        [*_without_positionals(inputs.pytest_args, inputs.positionals), *rebased],
        inputs.timeout_policy.timeout_for(frozenset(node_ids)),
        selection,
    )


def _importing_plan(node_ids: list[str], inputs: PlanInputs, where: str) -> MutantPlan:
    """A static plan that runs the Importing tests, the node ids the Measurement collected in their files.

    The positionals are replaced by the Importing test files. A run that named a node id selected only
    the node ids it collected, though, and a whole file would run the rest of it too: those node ids
    replace the positionals instead.
    """
    if any("::" in token for token in inputs.positionals):
        return _subset_plan(node_ids, node_ids, inputs, "static", where)
    importing_files = sorted({file_of_test(node_id) for node_id in node_ids})
    return _subset_plan(importing_files, node_ids, inputs, "static", where)


def plan_mutant(site: Site, inputs: PlanInputs) -> MutantPlan:
    """Return the MutantPlan for site; selection is None without a selection source.

    The selection source is the Measurement, which answers
    `tests_for_line(path, line)`. "narrowed" runs only the tests covering
    site.line, with the run's positional path args (`positionals`) removed from
    pytest_args so the path does not run beside the node ids.

    "static" (import-time code that no single test owns) runs only its Importing
    tests: the test files that import the Site's module, which the source names by
    node id. The argv carries those files, rebased like node ids, in place of the
    positionals, and the timeout is budgeted on the node ids; a run that named a node
    id carries those node ids instead, as a narrowed run does. When no Importing test
    is named (ALL), the static Mutant runs the full pytest_args as the run was asked
    to, and is marked `full_set`. "uncovered" (a line no test reached) also runs the
    full pytest_args, tallied as "static" and marked `full_set`.

    The Measurement records node ids relative to its pytest rootdir, and pytest resolves
    them from the directory it runs in (`inputs.cwd`). A narrowed Mutant's argv carries each
    node id rebased to `inputs.cwd`; its timeout is budgeted on the ids as recorded. A node id
    whose file does not exist is a pytest exit 4 for every Mutant, so it raises
    NoTestsCollectedError here, before that Site's Mutant is dispatched: left to the Mutant,
    that exit races the Mutant timeout.
    The serial loop plans one Site at a time, so Mutants of earlier Sites have run by then;
    a parallel run plans every Site before it provisions a Worker.
    """
    if inputs.selection_source is None:
        return MutantPlan(list(inputs.pytest_args), inputs.timeout_policy.timeout_for(None), None)
    outcome, node_ids = inputs.selection_source.tests_for_line(inputs.abs_source_path, site.line)
    where = f"{inputs.abs_source_path}:{site.line}"
    if outcome == "narrowed":
        return _subset_plan(list(node_ids), list(node_ids), inputs, "narrowed", where)
    if outcome == "static" and node_ids:
        return _importing_plan(list(node_ids), inputs, where)
    if outcome in ("static", "uncovered"):
        full = inputs.timeout_policy.timeout_for(None)
        return MutantPlan(list(inputs.pytest_args), full, "static", full_set=True)
    # Every other outcome raises, so an unrecognized one can never fall through to
    # a full-suite run that the report would then miscount as narrowed.
    raise ValueError(f"{inputs.abs_source_path}:{site.line}: unrecognized selection outcome {outcome!r}")


def confirm_plan(pytest_args: list[str], timeout_policy: TimeoutPolicy) -> MutantPlan:
    """Return the MutantPlan that confirms a Survivor: the full test set, unnarrowed.

    A Survivor of a narrowed Mutant may survive only because its covering tests
    did not reach the state a later test reads, so it is re-run with every test
    the run selects: pytest_args verbatim (positional path kept), budgeted as the
    full set. Confirmation is never narrowed, so its selection tally is None.
    """
    return MutantPlan(list(pytest_args), timeout_policy.timeout_for(None), None)


@dataclasses.dataclass(frozen=True)
class SurvivorConfirmation:
    plan: MutantPlan
    markers: Mapping[int, str]


@dataclasses.dataclass(frozen=True)
class ConfirmationResult:
    still: list[Site]
    runs: int
    kills: int


def confirm_survivors(
    survivors: list[Site], target: ControlTarget, confirmation: SurvivorConfirmation, timing: MutantTiming
) -> ConfirmationResult:
    """Re-run each Survivor with the full test set through `target`; the result holds those still surviving.

    A Survivor ran with only the tests that cover its line, which can miss a test
    that reads state a covering test left behind (a memoised body), so it counts
    only once the full set lets it through. A Survivor on an equivalent-marker line
    is accepted by design and is not re-run. The Mutant is spliced into target.path
    as the serial loop splices it. A kill or a timeout under the full set both
    fold into killed (ADR 0011).
    """
    controls = ControlRuns()
    still: list[Site] = []
    runs = kills = 0
    for site in survivors:
        if site.line in confirmation.markers:
            still.append(site)
            continue
        with open(target.path, "w") as f:
            f.write(apply_mutant(target.clean_source, site))
        started = time.monotonic()
        status = target.executor.run(confirmation.plan.args, confirmation.plan.timeout)
        elapsed = time.monotonic() - started
        status = controls.settle(status, confirmation.plan, site, target)
        runs += 1
        timing.record_confirmation(status, elapsed)
        if status in ("killed", "timeout"):
            kills += 1
        else:
            still.append(site)
    return ConfirmationResult(still, runs, kills)


def plan_sites(sites: list[Site], inputs: PlanInputs) -> list[MutantPlan]:
    """Return the MutantPlan of each site, in the order given."""
    return [plan_mutant(site, inputs) for site in sites]
