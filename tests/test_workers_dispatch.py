"""Unit tests for run_parallel's dispatch: the selection tally, early aborts, and per-Worker priming."""

import pytest

from mutate4py._discovery import discover_sites
from mutate4py._test_dispatch import (
    ConfirmationResult,
    MutantPlan,
    NoTestsCollectedError,
    SurvivorConfirmation,
    TimeoutPolicy,
)
from mutate4py._workers import ParallelRunError, ParallelRunRequest, run_parallel

from ._selection_fake import FakeSelectionSource as _FakeSelectionSource
from ._worker_fakes_helpers import FakeExecutor, noop_on_result

_FIVE_SECOND_POLICY = TimeoutPolicy(factor=1.0, min_timeout=5.0, overhead=0.0, budget_of=lambda node_ids: 0.0)


@pytest.mark.unit
def test_run_parallel_short_result_raises(tmp_path, monkeypatch):
    """_MUTATE4PY_TEST_WORKER_SHORT_RESULT=1 drops one result → ParallelRunError."""
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")
    monkeypatch.setenv("_MUTATE4PY_TEST_WORKER_SHORT_RESULT", "1")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    sites = discover_sites(src)
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)

    with pytest.raises(ParallelRunError, match="mutation workers stopped"):
        run_parallel(
            ParallelRunRequest(
                selected_sites=sites,
                clean_source=src,
                source_path=str(src_file),
                cwd=str(tmp_path),
                pytest_args=[],
                timeout_policy=_FIVE_SECOND_POLICY,
                max_workers=2,
                on_result=noop_on_result,
                injected_executor=FakeExecutor("survived"),
            )
        )


@pytest.mark.unit
def test_run_parallel_refuses_a_target_outside_the_working_directory_before_provisioning_a_worker(
    tmp_path, monkeypatch
):
    import mutate4py._workers as workers_mod

    provisioned = []
    monkeypatch.setattr(workers_mod, "_provision_workers", lambda *args: provisioned.append(args))

    src = "def f(a, b):\n    return a > b\n"
    cwd = tmp_path / "project"
    cwd.mkdir()
    outside = tmp_path / "calc.py"
    outside.write_text(src)

    with pytest.raises(ParallelRunError, match="target file must be inside working directory") as raised:
        run_parallel(
            ParallelRunRequest(
                selected_sites=discover_sites(src),
                clean_source=src,
                source_path=str(outside),
                cwd=str(cwd),
                pytest_args=[],
                timeout_policy=_FIVE_SECOND_POLICY,
                max_workers=2,
                on_result=noop_on_result,
                injected_executor=FakeExecutor("killed"),
            )
        )

    assert str(outside) in str(raised.value)
    assert provisioned == []


@pytest.mark.unit
def test_run_parallel_refuses_a_target_in_a_sibling_directory_sharing_the_working_directory_prefix(tmp_path):
    src = "def f(a, b):\n    return a > b\n"
    cwd = tmp_path / "project"
    cwd.mkdir()
    sibling = tmp_path / "project-other"
    sibling.mkdir()
    target = sibling / "calc.py"
    target.write_text(src)

    with pytest.raises(ParallelRunError, match="target file must be inside working directory"):
        run_parallel(
            ParallelRunRequest(
                selected_sites=discover_sites(src),
                clean_source=src,
                source_path=str(target),
                cwd=str(cwd),
                pytest_args=[],
                timeout_policy=_FIVE_SECOND_POLICY,
                max_workers=2,
                on_result=noop_on_result,
                injected_executor=FakeExecutor("killed"),
            )
        )


@pytest.mark.unit
def test_run_parallel_in_a_fresh_project_leaves_the_self_ignoring_state_folder(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)

    run_parallel(
        ParallelRunRequest(
            selected_sites=discover_sites(src),
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=[],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            injected_executor=FakeExecutor("killed"),
        )
    )

    assert (tmp_path / ".mutate4py" / ".gitignore").read_text().strip() == "*"


@pytest.mark.unit
def test_run_parallel_dispatches_each_mutant_as_a_counted_run_and_closes_the_executor(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\n"
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("killed")

    run_parallel(
        ParallelRunRequest(
            selected_sites=discover_sites(src),
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=[],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=1,
            on_result=noop_on_result,
            injected_executor=executor,
        )
    )

    assert executor.controls == [False]
    assert executor.closed


@pytest.mark.unit
def test_run_parallel_composes_narrowed_dispatch_with_workers(tmp_path, monkeypatch):
    """A test-context db in play reaches each Worker's dispatch args, not only the serial loop's."""
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    sites = discover_sites(src)
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text("def test_f():\n    assert True\n")
    executor = FakeExecutor("killed")

    result = run_parallel(
        ParallelRunRequest(
            selected_sites=sites,
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=["-q"],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            selection_source=_FakeSelectionSource("narrowed", ("tests/test_calc.py::test_f",), rootdir=str(tmp_path)),
            abs_source_path=str(src_file),
            injected_executor=executor,
        )
    )
    assert result.counts == {"killed": 2, "timeout": 0, "survived": 0}
    assert result.survivors == []
    assert result.selection_counts.counts == {"narrowed": 2, "static": 0, "full": 0}
    assert executor.calls == [["-q", "tests/test_calc.py::test_f"]] * 2


@pytest.mark.unit
def test_run_parallel_dispatches_node_ids_rebased_from_the_rootdir_to_the_run_directory(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    member = tmp_path / "member"
    (member / "tests").mkdir(parents=True)
    (member / "tests" / "test_calc.py").write_text("")
    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    src_file = member / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("killed")

    run_parallel(
        ParallelRunRequest(
            selected_sites=discover_sites(src),
            clean_source=src,
            source_path=str(src_file),
            cwd=str(member),
            pytest_args=["-q"],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            selection_source=_FakeSelectionSource(
                "narrowed", ("member/tests/test_calc.py::test_f",), rootdir=str(tmp_path)
            ),
            abs_source_path=str(src_file),
            injected_executor=executor,
        )
    )

    assert executor.calls == [["-q", "tests/test_calc.py::test_f"]] * 2


@pytest.mark.unit
def test_run_parallel_composes_static_dispatch_with_workers(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    sites = discover_sites(src)
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("killed")

    result = run_parallel(
        ParallelRunRequest(
            selected_sites=sites,
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=["-q"],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            selection_source=_FakeSelectionSource("static", rootdir=str(tmp_path)),
            abs_source_path=str(src_file),
            injected_executor=executor,
        )
    )
    assert result.selection_counts.counts == {"narrowed": 0, "static": 2, "full": 2}
    assert executor.calls == [["-q"]] * 2


@pytest.mark.unit
def test_run_parallel_unrecognized_outcome_aborts_before_any_worker_is_provisioned(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    provisioned: list[str] = []
    monkeypatch.setattr(
        workers_mod,
        "_provision_workers",
        lambda run_root, n_workers, real_cwd: provisioned.append(run_root) or [],
    )

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("killed")

    with pytest.raises(ValueError, match="unrecognized selection outcome"):
        run_parallel(
            ParallelRunRequest(
                selected_sites=discover_sites(src),
                clean_source=src,
                source_path=str(src_file),
                cwd=str(tmp_path),
                pytest_args=["-q"],
                timeout_policy=_FIVE_SECOND_POLICY,
                max_workers=2,
                on_result=noop_on_result,
                selection_source=_FakeSelectionSource("bogus", rootdir=str(tmp_path)),
                abs_source_path=str(src_file),
                injected_executor=executor,
            )
        )
    assert provisioned == []
    assert executor.calls == []
    assert src_file.read_text() == src


@pytest.mark.unit
def test_run_parallel_node_id_file_missing_aborts_before_any_worker_is_provisioned(tmp_path, monkeypatch):
    """A node id whose file is not under the run directory is a pytest exit 4 for every Mutant."""
    import mutate4py._workers as workers_mod

    provisioned: list[str] = []
    monkeypatch.setattr(
        workers_mod,
        "_provision_workers",
        lambda run_root, n_workers, real_cwd: provisioned.append(run_root) or [],
    )

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("killed")

    with pytest.raises(NoTestsCollectedError, match="member/tests/test_calc.py::test_f"):
        run_parallel(
            ParallelRunRequest(
                selected_sites=discover_sites(src),
                clean_source=src,
                source_path=str(src_file),
                cwd=str(tmp_path),
                pytest_args=["-q"],
                timeout_policy=_FIVE_SECOND_POLICY,
                max_workers=2,
                on_result=noop_on_result,
                selection_source=_FakeSelectionSource(
                    "narrowed", ("member/tests/test_calc.py::test_f",), rootdir=str(tmp_path)
                ),
                abs_source_path=str(src_file),
                injected_executor=executor,
            )
        )
    assert provisioned == []
    assert executor.calls == []


@pytest.mark.unit
def test_run_parallel_primes_worker_executor_once_for_multiple_sites(tmp_path, monkeypatch):
    """max_workers=1 runs every site in one Worker thread, so prime() and run() counts are deterministic."""
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\ndef h(a, b):\n    return a >= b\n"
    sites = discover_sites(src)
    assert len(sites) == 3
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("survived")

    result = run_parallel(
        ParallelRunRequest(
            selected_sites=sites,
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=[],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=1,
            on_result=noop_on_result,
            injected_executor=executor,
        )
    )
    assert result.counts == {"killed": 0, "timeout": 0, "survived": 3}
    assert executor.prime_calls == 1
    assert len(executor.calls) == 3


@pytest.mark.unit
def test_run_parallel_shared_injected_executor_primed_per_worker_thread(tmp_path, monkeypatch):
    """An executor shared by several Worker threads is primed once per thread; each site still runs once."""
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = (
        "def f(a, b):\n    return a > b\n"
        "def g(a, b):\n    return a < b\n"
        "def h(a, b):\n    return a >= b\n"
        "def k(a, b):\n    return a <= b\n"
    )
    sites = discover_sites(src)
    assert len(sites) == 4
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)
    executor = FakeExecutor("survived")

    result = run_parallel(
        ParallelRunRequest(
            selected_sites=sites,
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=[],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            injected_executor=executor,
        )
    )
    assert result.counts == {"killed": 0, "timeout": 0, "survived": 4}
    assert executor.prime_calls == 2
    assert len(executor.calls) == 4


@pytest.mark.unit
def test_run_parallel_reports_the_executor_description_its_workers_gave(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)

    result = run_parallel(
        ParallelRunRequest(
            selected_sites=discover_sites(src),
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=[],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            injected_executor=FakeExecutor("survived"),
        )
    )
    assert result.executor_description.render() == "subprocess (--no-fork)"


@pytest.mark.unit
def test_run_parallel_times_each_mutant_into_the_bucket_its_status_names(tmp_path, monkeypatch):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")

    src = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"
    src_file = tmp_path / "calc.py"
    src_file.write_text(src)

    result = run_parallel(
        ParallelRunRequest(
            selected_sites=discover_sites(src),
            clean_source=src,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=[],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=1,
            on_result=noop_on_result,
            injected_executor=FakeExecutor("timeout"),
        )
    )
    assert (result.timing.timeouts_count, result.timing.mutants_count) == (2, 0)


_FULL_SET = ["-q", "tests"]
_TWO_FUNCTIONS = "def f(a, b):\n    return a > b\ndef g(a, b):\n    return a < b\n"


class _FreshInterpreterFake(FakeExecutor):
    def __init__(self, fresh_status: str) -> None:
        super().__init__("survived")
        self.fresh = FakeExecutor(fresh_status)

    def fresh_interpreter(self) -> FakeExecutor:
        return self.fresh


def _parallel_run_over_two_functions(tmp_path, monkeypatch, executor, confirmation):
    import mutate4py._workers as workers_mod

    monkeypatch.setattr(workers_mod, "_provision_worker", lambda root, required: None)
    monkeypatch.setattr(workers_mod, "_link_import_root", lambda worker_root, package_dir: worker_root + "-import")
    src_file = tmp_path / "calc.py"
    src_file.write_text(_TWO_FUNCTIONS)
    return run_parallel(
        ParallelRunRequest(
            selected_sites=discover_sites(_TWO_FUNCTIONS),
            clean_source=_TWO_FUNCTIONS,
            source_path=str(src_file),
            cwd=str(tmp_path),
            pytest_args=["-q"],
            timeout_policy=_FIVE_SECOND_POLICY,
            max_workers=2,
            on_result=noop_on_result,
            injected_executor=executor,
            confirmation=confirmation,
        )
    )


@pytest.mark.unit
def test_run_parallel_confirms_every_survivor_on_the_workers_fresh_interpreter(tmp_path, monkeypatch):
    executor = _FreshInterpreterFake("killed")
    confirmation = SurvivorConfirmation(plan=MutantPlan(_FULL_SET, 9.0, None), markers={})

    result = _parallel_run_over_two_functions(tmp_path, monkeypatch, executor, confirmation)

    assert result.confirmation == ConfirmationResult(still=[], runs=2, kills=2)
    assert executor.fresh.calls == [_FULL_SET, _FULL_SET]
    assert executor.calls == [["-q"], ["-q"]]


@pytest.mark.unit
def test_run_parallel_keeps_the_survivors_that_survive_confirmation_in_site_order(tmp_path, monkeypatch):
    executor = _FreshInterpreterFake("survived")
    confirmation = SurvivorConfirmation(plan=MutantPlan(_FULL_SET, 9.0, None), markers={})

    result = _parallel_run_over_two_functions(tmp_path, monkeypatch, executor, confirmation)

    sites = discover_sites(_TWO_FUNCTIONS)
    assert result.confirmation == ConfirmationResult(still=sites, runs=2, kills=0)
    assert result.survivors == sites


@pytest.mark.unit
def test_run_parallel_counts_the_confirmation_runs_in_the_timing_it_returns(tmp_path, monkeypatch):
    executor = _FreshInterpreterFake("killed")
    confirmation = SurvivorConfirmation(plan=MutantPlan(_FULL_SET, 9.0, None), markers={})

    result = _parallel_run_over_two_functions(tmp_path, monkeypatch, executor, confirmation)

    assert (result.timing.confirmation_runs, result.timing.confirmation_kills) == (2, 2)
    assert result.timing.mutants_count == 2


@pytest.mark.unit
def test_run_parallel_does_not_rerun_a_survivor_on_an_equivalent_marker_line(tmp_path, monkeypatch):
    executor = _FreshInterpreterFake("killed")
    sites = discover_sites(_TWO_FUNCTIONS)
    confirmation = SurvivorConfirmation(plan=MutantPlan(_FULL_SET, 9.0, None), markers={sites[0].line: "category"})

    result = _parallel_run_over_two_functions(tmp_path, monkeypatch, executor, confirmation)

    assert result.confirmation == ConfirmationResult(still=[sites[0]], runs=1, kills=1)
    assert executor.fresh.calls == [_FULL_SET]


@pytest.mark.unit
def test_run_parallel_leaves_the_survivors_to_the_caller_without_a_confirmation(tmp_path, monkeypatch):
    executor = _FreshInterpreterFake("killed")

    result = _parallel_run_over_two_functions(tmp_path, monkeypatch, executor, None)

    assert result.confirmation is None
    assert result.survivors == discover_sites(_TWO_FUNCTIONS)
    assert executor.fresh.calls == []


@pytest.mark.unit
def test_run_parallel_asks_for_no_fresh_interpreter_from_a_worker_with_no_survivor(tmp_path, monkeypatch):
    confirmation = SurvivorConfirmation(plan=MutantPlan(_FULL_SET, 9.0, None), markers={})

    result = _parallel_run_over_two_functions(tmp_path, monkeypatch, FakeExecutor("killed"), confirmation)

    assert result.confirmation == ConfirmationResult(still=[], runs=0, kills=0)
