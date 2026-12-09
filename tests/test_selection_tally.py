import pytest

from mutate4py._report import SelectionTally
from mutate4py._test_dispatch import MutantPlan
from mutate4py._worker_results import _summarize_selection


@pytest.mark.unit
def test_add_counts_a_narrowed_plan_without_full_set():
    tally = SelectionTally()
    tally.add("narrowed", full_set=False)
    assert tally.counts == {"narrowed": 1, "static": 0, "full": 0}


@pytest.mark.unit
def test_add_counts_a_static_full_set_plan_in_static_and_full():
    tally = SelectionTally()
    tally.add("static", full_set=True)
    assert tally.counts == {"narrowed": 0, "static": 1, "full": 1}


@pytest.mark.unit
def test_add_ignores_a_plan_with_no_selection():
    tally = SelectionTally()
    tally.add(None, full_set=False)
    assert tally.counts == {"narrowed": 0, "static": 0, "full": 0}


@pytest.mark.unit
@pytest.mark.parametrize("selection", ["narrowed", None])
def test_add_refuses_a_full_set_plan_whose_selection_is_not_static(selection):
    tally = SelectionTally()
    with pytest.raises(ValueError, match="only a static selection"):
        tally.add(selection, full_set=True)
    assert tally.counts == {"narrowed": 0, "static": 0, "full": 0}


@pytest.mark.unit
def test_from_plans_tallies_every_planned_selection():
    plans = [
        MutantPlan(["-q", "tests/test_calc.py::test_f"], 5.0, "narrowed"),
        MutantPlan(["-q"], 5.0, "static", full_set=True),
        MutantPlan(["-q"], 5.0, None),
    ]
    assert SelectionTally.from_plans(plans).counts == {"narrowed": 1, "static": 1, "full": 1}


@pytest.mark.unit
def test_parallel_result_dicts_tally_to_the_same_counts():
    results = [
        {"selection": "narrowed", "full_set": False},
        {"selection": "static", "full_set": True},
        {"selection": None, "full_set": False},
    ]
    assert _summarize_selection(results).counts == {"narrowed": 1, "static": 1, "full": 1}
