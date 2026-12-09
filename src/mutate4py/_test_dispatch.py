"""Per-Mutant dispatch planning: builds each Site's MutantPlan and settles exit 4/5 runs with a Control run."""

import dataclasses
import logging
import os
import time
from collections.abc import Callable, Mapping

from mutate4py._discovery import Site, apply_mutant
from mutate4py._executor import Executor, MutantTiming
from mutate4py._importing_tests import ALL
from mutate4py._measure_record import file_of_test
from mutate4py._pytest_argv import POSITIONAL, token_roles
from mutate4py._selection_outcome import Narrowed, SelectionSource, Static, Uncovered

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
    """pytest_args minus the run's positional path arguments, which a narrowed Mutant replaces with node ids."""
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
    """How a Mutant's timeout is derived: max(min_timeout, factor x budget) + overhead."""

    factor: float
    min_timeout: float
    overhead: float
    budget_of: Callable[[frozenset[str] | None], float]

    def timeout_for(self, node_ids: frozenset[str] | None) -> float:
        return max(self.min_timeout, self.factor * self.budget_of(node_ids)) + self.overhead


@dataclasses.dataclass(frozen=True)
class MutantPlan:
    args: list[str]
    timeout: float
    selection: str | None
    full_set: bool = False


@dataclasses.dataclass(frozen=True)
class PlanInputs:
    """The per-run inputs every Mutant's plan is built from."""

    pytest_args: list[str]
    selection_source: SelectionSource | None
    abs_source_path: str
    timeout_policy: TimeoutPolicy
    positionals: tuple[str, ...]
    cwd: str


@dataclasses.dataclass(frozen=True)
class ControlTarget:
    """Where a Control run happens: the guarded file, the original source to restore, and the Executor."""

    path: str
    clean_source: str
    executor: Executor
    abs_source_path: str


def _control_run(target: ControlTarget, plan: MutantPlan) -> str:
    """Run `plan` against the original code: restore `clean_source` at `target.path`, then dispatch it."""
    with open(target.path, "w") as f:
        f.write(target.clean_source)
    return target.executor.run(plan.args, plan.timeout, control=True)


def _control_abort(where: str, status: str, control: str, plan: MutantPlan) -> NoTestsCollectedError:
    """The abort for a Mutant that ended in `status` whose Control run ended in `control` (neither ran tests)."""
    gave = _CONTROL_ENDED.get(control, f"ended in {control}").format(timeout=plan.timeout)
    message = f"{where}: {_ABORT_HINTS[status]}. A Control run of the same pytest args on the original code {gave}"
    if control in _NO_TEST_RAN:
        return NoTestsCollectedError(f"{message} too")
    return NoTestsCollectedError(f"{message}, so it did not show whether the args or the Mutant caused the exit")


@dataclasses.dataclass
class ControlRuns:
    """The argvs whose Control run showed that pytest runs tests on the original code."""

    cleared: set[tuple[str, ...]] = dataclasses.field(default_factory=set)

    def settle(self, status: str, plan: MutantPlan, site: Site, target: ControlTarget) -> str:
        """The Classification (killed, survived or timeout) to tally for the Mutant of `site` that ended in `status`."""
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
    rebased = _rebased_paths(targets, inputs.selection_source.rootdir, inputs.cwd, where)
    return MutantPlan(
        [*_without_positionals(inputs.pytest_args, inputs.positionals), *rebased],
        inputs.timeout_policy.timeout_for(frozenset(node_ids)),
        selection,
    )


def _importing_plan(node_ids: list[str], inputs: PlanInputs, where: str) -> MutantPlan:
    if any("::" in token for token in inputs.positionals):
        return _subset_plan(node_ids, node_ids, inputs, "static", where)
    importing_files = sorted({file_of_test(node_id) for node_id in node_ids})
    return _subset_plan(importing_files, node_ids, inputs, "static", where)


def plan_mutant(site: Site, inputs: PlanInputs) -> MutantPlan:
    if inputs.selection_source is None:
        return MutantPlan(list(inputs.pytest_args), inputs.timeout_policy.timeout_for(None), None)
    found = inputs.selection_source.outcome(inputs.abs_source_path, site.line)
    where = f"{inputs.abs_source_path}:{site.line}"
    if isinstance(found, Narrowed):
        node_ids = sorted(found.node_ids)
        return _subset_plan(node_ids, node_ids, inputs, "narrowed", where)
    if isinstance(found, Static):
        return _static_plan(found, inputs, where)
    if isinstance(found, Uncovered):
        return _full_suite_plan(inputs)
    raise ValueError(f"{inputs.abs_source_path}:{site.line}: unrecognized selection outcome {found!r}")


def _static_plan(found: Static, inputs: PlanInputs, where: str) -> MutantPlan:
    node_ids = [] if found.tests is ALL else inputs.selection_source.node_ids_in(found.tests)
    if node_ids:
        return _importing_plan(node_ids, inputs, where)
    return _full_suite_plan(inputs)


def _full_suite_plan(inputs: PlanInputs) -> MutantPlan:
    full = inputs.timeout_policy.timeout_for(None)
    return MutantPlan(list(inputs.pytest_args), full, "static", full_set=True)


def confirm_plan(pytest_args: list[str], timeout_policy: TimeoutPolicy) -> MutantPlan:
    """Return the MutantPlan that confirms a Survivor: the full test set, unnarrowed."""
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
    """Re-run each Survivor with the full test set through `target`; the result holds those still surviving."""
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
        status = target.executor.run(confirmation.plan.args, confirmation.plan.timeout, control=False)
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
