import pytest
from scipy.stats import weibull_min

from reliability_core import (
    CODES,
    Component,
    Cost,
    Extension,
    Level,
    Policy,
    Shock,
    Stage,
    System,
    simulate,
)


def times(run, code):
    return [e.time for e in run.events if e.code == code]


def test_original_acceptance_case():
    a = Component("pipe", 3, Policy(every=10, threshold=0.8), Cost(10000, 1000, 100))
    r = simulate(System([a], 11), seed=42)
    assert times(r, "E03") == [3, 6, 9]
    assert times(r, "E10") == [3, 6, 9]
    assert times(r, "E08") == [10]
    assert times(r, "E04") == [3, 6, 9]
    assert not times(r, "E12")
    assert r.summary["first_failure_time"] == 3
    assert r.summary["availability"] == 1
    assert r.summary["total_cost"] == 33100 == sum(e.cost for e in r.events)
    assert r.components["pipe"]["remaining"] == 1
    assert r.periods[9]["failures"] == 1


def test_fifty_full_visits_have_52_rows():
    p = Policy(every=1)
    r = simulate(System([Component(f"P{i}", 100, p) for i in range(10000)], 50), seed=1)
    assert len(r.events) == 52
    assert r.summary["inspections"] == 500000
    assert r.summary["visits"] == 50
    assert r.inspections == []
    assert [e.count for e in r.events[1:-1]] == [10000] * 50
    assert not any(e.members for e in r.events)
    assert "P9999" not in repr(r)


def test_batches_and_drilldown():
    P = Policy
    s = System(
        [
            Component("A", 10, P(at=(8,), threshold=0.8), Cost(0, 5, 1)),
            Component("B", 10, P(at=(8,), threshold=0.8, preventive=Extension(2)), Cost(0, 7, 1)),
            Component("C", 20, P(at=(8,), threshold=0.8), Cost(0, 9, 1)),
        ],
        9,
    )
    r = simulate(s, seed=1)
    assert [e.code for e in r.events] == ["E01", "E08", "E09", "E11", "E17"]
    visit = r.events[1]
    assert visit.count == 3 and visit.cost == 3
    assert r.details(visit.id) == ()
    a, b = r.actions_for(visit.id)
    assert r.details(a.id)[0].name == "A"
    assert r.details(b.id)[0].added == 2
    assert r.summary["total_cost"] == 15
    assert r.components["B"]["remaining"] == 3
    assert r.components["B"]["instance"] == 1
    assert r.components["A"]["instance"] == 2
    obs = simulate(s, seed=1, level="detailed").details(visit.id)
    assert [x.action for x in obs] == ["replace", "extend", "none"]
    with pytest.raises(KeyError):
        r.details(200)


def test_log_level_is_observational_only():
    p = Policy(every=0.75, threshold=0.72, error=lambda rng, *_: rng.normal(0, 0.1))
    s = System(
        [
            Component(
                str(i), weibull_min(2, scale=4), p, Cost(100, 10, 1), replacement_duration=0.25
            )
            for i in range(3)
        ],
        20,
        shocks=[Shock(1, ("0", "1"))],
        cascades={"1": ("2",)},
    )
    runs = [simulate(s, seed=90, level=level, snapshots=[0.5]) for level in Level]
    for r in runs:
        assert r.summary == runs[0].summary
        assert r.components == runs[0].components
        assert r.periods == runs[0].periods
        assert r.snapshots[0.5].resume().events == r.events
    off, critical, standard, detailed, debug = runs
    assert not off.events and not off.system_history
    assert {e.code for e in critical.events} == {"E03", "E04", "E06", "E07", "E17"}
    assert standard.events == detailed.events == debug.events
    assert not standard.inspections and detailed.inspections == debug.inspections
    assert not detailed.debug and debug.debug
    assert sum(e.cost for e in standard.events) == standard.summary["total_cost"]


def test_causal_chain_and_duplicate_targets():
    s = System(
        [Component(k, 100) for k in "ABCD"],
        3,
        shocks=[Shock(2, ("A", "A", "B"), "flood")],
        cascades={"A": ("C",), "B": ("C",), "C": ("D",), "D": ("A",)},
    )
    r = simulate(s)
    assert times(r, "E03") == [2]
    assert r.summary["failures"] == 4
    assert r.summary["replacements"] == 4
    assert [e.count for e in r.events if e.code == "E02"] == [2, 1, 1]
    assert len(times(r, "E07")) == 2
    assert r.events[2].parents == (r.events[1].id,)
    assert r.events[1].members[0].age == 2
    assert all(e.id > i for e in r.events for i in e.parents)


def test_early_termination_and_censoring():
    r = simulate(System([Component("p", 1, cost=Cost(50, 10, 1))], 5, max_failures=0))
    assert [e.code for e in r.events] == ["E01", "E02", "E03", "E16", "E17"]
    assert r.summary["total_cost"] == 50
    assert r.summary["end_time"] == 1 and not r.summary["censored"]
    late = simulate(System([Component("p", 1)], 5, max_failures=1))
    assert late.summary["system_failures"] == 2
    assert late.summary["replacements"] == 1
    quiet = simulate(System([Component("p", 10)], 1))
    assert quiet.summary["censored"] and quiet.summary["first_failure_time"] is None


def test_performance_bands_and_stage_switches():
    s = System(
        [Component("A", 2, upgrades=((1, 15),), replacement_duration=1), Component("B", 20)],
        5,
        structure=lambda x: sum(x) / len(x),
        bands=(0.75,),
        stages=[
            Stage("start", until=lambda status: status.failures >= 1),
            Stage("watch", {"B": Policy(every=1)}, until=4),
            Stage("stop", {"B": Policy()}),
        ],
    )
    r = simulate(s)
    assert times(r, "E05") == [2, 3]
    assert times(r, "E14") == times(r, "E13") == [2, 4]
    assert times(r, "E08") == [3, 4]
    assert times(r, "E15") == times(r, "E12") == [3]
    assert r.summary["system_failures"] == 0
    assert r.components["A"]["limit"] == 15
    assert set(CODES) == {f"E{i:02d}" for i in range(1, 18)}


def test_no_rows_for_continuous_status_updates_within_band():
    r = simulate(
        System(
            [Component("A", 10), Component("B", 20)],
            4,
            structure=lambda up: sum(up) / 2,
            bands=(0.25,),
            shocks=(Shock(2, ("A",)),),
        )
    )
    assert not times(r, "E05")
    assert len(r.system_history) == 3


def test_bounded_timeline_and_detail_lookup():
    r = simulate(System([Component("A", 1)], 40))
    assert len(r.timeline().splitlines()) == 27
    assert "narrow" in r.timeline()
    preview = r.timeline(codes="E03", start=1.5, end=2)
    assert "system failure" in preview and len(preview.splitlines()) == 2
    assert "Member" not in preview
    with pytest.raises(ValueError):
        r.timeline(limit=0)


def test_batch_for_10000_components_with_only_28_actions():
    a = Policy(every=1, threshold=0.8)
    b = Policy(every=1, threshold=0.8, preventive=Extension(1))
    parts = [Component(str(i), 1.2 if i < 28 else 90, b if i < 5 else a) for i in range(10000)]
    r = simulate(System(parts, 1))
    assert len(r.events) == 5
    assert r.events[1].count == 10000
    assert {e.code: e.count for e in r.actions_for(r.events[1].id)} == {"E09": 23, "E11": 5}
    assert sum(len(e.members) for e in r.events) == 28
