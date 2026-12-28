import pytest
from scipy.stats import expon

from reliability_core import (
    Component,
    Cost,
    Empirical,
    Extension,
    Factory,
    GaussianCopula,
    Policy,
    Shock,
    Stage,
    System,
    cut_sets,
    k_of_n,
    network,
    parallel,
    series,
    simulate,
)


def test_horizon_tail_and_failure_priority():
    r = simulate(System([Component("p", 2, Policy(every=2))], 5))
    assert r.summary["inspections"] == 0 and r.summary["failures"] == 2
    s = simulate(System([Component("p", 4.5, Policy(every=3))], 5))
    assert s.summary["first_failure_time"] == 4.5


def test_probability_laws_and_age():
    s = System(
        [Component("A", Empirical([1, 10, 20]), age=11), Component("B", expon(scale=30), age=31)], 1
    )
    r = simulate(s, seed=3)
    assert r.components["A"]["remaining"] == 8
    assert r.components["B"]["limit"] > 31
    assert r.summary == simulate(s, seed=r.summary["seed"]).summary
    with pytest.raises(ValueError):
        simulate(System([Component("A", Empirical([1, 10]), age=10)], 1))


def test_calendar_speed_and_hazard_transfer():
    s = System(
        [Component("a", 10)],
        8,
        environment_step=1,
        environment=lambda t, up: {"a": 2 if t >= 2 else 1},
    )
    assert simulate(s).summary["first_failure_time"] == 6
    # The residual integrated exponential hazard at year 1 is carried to a doubled rate.
    a = Component("a", expon(scale=50))
    initial = simulate(System([a], 1), seed=5).components["a"]["limit"]
    assert initial > 1
    s = System(
        [a],
        initial,
        environment_step=1,
        max_failures=0,
        environment=lambda t, up: {"a": expon(scale=25)} if t == 1 else {},
    )
    assert simulate(s, seed=5).summary["first_failure_time"] == pytest.approx(1 + (initial - 1) / 2)


def test_load_transfer_changes_due_time():
    p = Policy(corrective="none")
    s = System(
        [Component("a", 1, p), Component("b", 5, p)],
        6,
        structure=parallel,
        load_transfer=lambda t, x: {"b": 1 if x[0] else 2},
    )
    r = simulate(s)
    assert r.summary["first_failure_time"] == 3
    assert r.summary["failures"] == 2
    assert r.summary["downtime"] == 3


def test_overlap_and_cross_period_downtime():
    s = System(
        [
            Component("a", 0.75, replacement_duration=1.5),
            Component("b", 1.25, replacement_duration=1.5),
        ],
        end=2.8,
    )
    r = simulate(s)
    assert r.summary["downtime"] == pytest.approx(2)
    assert r.summary["system_failures"] == 1
    assert [p["downtime"] for p in r.periods.values()] == [0.25, 1, 0.75]
    assert r.components["a"]["downtime"] == 1.5


def test_snapshot_in_flight_and_branch():
    s = System([Component("a", 2, Policy(every=1), replacement_duration=1)], 8)
    r = simulate(s, seed=19, snapshots=[2.5, 4, 8])
    for snap in r.snapshots.values():
        other = snap.resume()
        assert r.events == other.events
        assert r.components == other.components
        assert r.periods == other.periods
        assert r.summary == other.summary
    branch = r.snapshots[2.5].resume(stages=[Stage("abandon", {"a": Policy(corrective="none")})])
    assert branch.summary["replacements"] == 1
    assert branch.summary["downtime"] == 4
    assert r.snapshots[2.5].resume().summary == r.summary


def test_budget_transition_and_event_inspection():
    a = Component("A", 2, cost=Cost(50, 10, 0))
    b = Component("B", 20, Policy(on_failure_of=("A",)), Cost(0, 0, 5))
    stages = [
        Stage("maintain", until=lambda s: s.total_cost >= 65),
        Stage("stop", {"A": Policy(corrective="none"), "B": Policy()}),
    ]
    r = simulate(System([a, b], 6, stages=stages))
    assert r.summary["inspections"] == 1
    assert r.summary["total_cost"] == 115
    assert r.summary["downtime"] == 2


@pytest.mark.parametrize("online,expected", [(False, 1), (True, 0)])
def test_planned_maintenance(online, expected):
    p = Policy(at=(2,), threshold=0.2)
    s = System(
        [Component("a", 10, p, online=online, replacement_duration=1), Component("b", 10)],
        4,
        structure=parallel,
    )
    r = simulate(s)
    assert r.summary["downtime"] == expected
    assert r.summary["system_failures"] == 0


def test_inspection_duration_and_late_extension():
    p = Policy(at=(1, 3), threshold=0.3, preventive=Extension(0.5, relative=True))
    s = System([Component("p", 5, p, inspection_duration=0.5, repair_duration=0.25)], 4.5)
    r = simulate(s, level=3)
    assert [x.time for x in r.inspections] == [1.5, 3.5]
    assert r.components["p"]["limit"] == 10
    assert r.components["p"]["age"] == 4
    assert r.summary["extensions"] == 2
    assert r.summary["downtime"] == 0.5


def test_failure_cancels_pending_read():
    p = Policy(at=(1,))
    r = simulate(System([Component("A", 1.5, p, inspection_duration=1)], 2))
    assert r.summary["inspections"] == 0
    assert r.summary["failures"] == 1


def test_adaptive_policy_and_continuous_monitoring():
    a = Component("a", 10, Policy(continuous=True, threshold=0.45))
    b = Component("b", 100, Policy(every=1, next_time=lambda r, rng: r.time + 2))
    r = simulate(System([a, b], 9), level=3)
    assert [x.time for x in r.inspections if x.component == "a"] == [4.5, 9]
    assert [x.time for x in r.inspections if x.component == "b"] == [1, 3, 5, 7, 9]
    assert r.summary["preventive"] == 2


def test_custom_observation_and_decision():
    p = Policy(
        at=(0, 1),
        observe=lambda a, age, t, rng: 2 * t,
        error=lambda rng, a, t: 1,
        decide=lambda r: "replace" if r.measured > 2 else "none",
    )
    r = simulate(System([Component("p", 50, p)], 2), level=3)
    assert [o.measured for o in r.inspections] == [1, 3]
    assert r.summary["preventive"] == 1


@pytest.mark.parametrize("kind", ["spearman", "kendall", "latent"])
def test_perfect_positive_correlation(kind):
    law = expon(scale=10)
    s = System(
        [Component("A", law), Component("B", law)],
        40,
        dependence=GaussianCopula([[1, 1], [1, 1]], kind),
    )
    r = simulate(s, seed=25)
    assert r.components["A"] == r.components["B"]
    assert r.summary["failures"] == 2 * r.summary["system_failures"]


def test_factory_shared_parameters():
    shared = Factory(lambda rng: 100 + rng.random(), key="lot")
    r = simulate(System([Component("A", shared), Component("B", shared)], 1))
    assert r.components["A"]["limit"] == r.components["B"]["limit"]


@pytest.mark.parametrize(
    "structure,expected",
    [
        (series, 1),
        (parallel, 0),
        (k_of_n(2), 1),
        (cut_sets([0, 1], [2]), 1),
        (network([[-1, 0, 2], [-1, -1, 1], [-1, -1, -1]], 0, 2), 0),
    ],
)
def test_topologies(structure, expected):
    s = System(
        [Component(k, 20) for k in "ABC"], 3, shocks=[Shock(1, ("A", "B"))], structure=structure
    )
    assert simulate(s).summary["system_failures"] == expected


@pytest.mark.parametrize(
    "make",
    [
        lambda: Component("x", 1, speed=-1),
        lambda: Cost(0, -1, 0),
        lambda: Policy(every=0),
        lambda: Policy(continuous=True, threshold=0),
        lambda: GaussianCopula([[1, 1], [0.3, 1]]),
        lambda: GaussianCopula([[1, 0.99, 0.99], [0.99, 1, -0.99], [0.99, -0.99, 1]]),
        lambda: System([], 10),
        lambda: System([Component("A", 2)], 1, max_failures=-1),
        lambda: simulate(System([Component("p", 2, age=3)], 5)),
        lambda: simulate(
            System([Component("p", 2, Policy(every=1, next_time=lambda r, g: r.time))], 5)
        ),
    ],
)
def test_bad_input(make):
    with pytest.raises(ValueError):
        make()


@pytest.mark.parametrize("seed", range(10))
def test_invariants_on_random_paths(seed):
    p = Policy(every=0.3, threshold=0.83, error=lambda rng, *_: rng.normal(0, 0.05))
    parts = [
        Component(
            str(i),
            expon(scale=2),
            p,
            Cost(50, 4, 1),
            inspection_duration=0.02,
            replacement_duration=0.4,
        )
        for i in range(4)
    ]
    r = simulate(System(parts, 9, structure=k_of_n(3), period=0.4), seed=seed, level=3)
    assert [e.time for e in r.events] == sorted(e.time for e in r.events)
    assert r.summary["inspections"] == len(r.inspections)
    assert r.summary["total_cost"] == sum(e.cost for e in r.events)
    assert r.summary["uptime"] + r.summary["downtime"] == pytest.approx(9)
    for key in (
        "system_failures",
        "failures",
        "inspections",
        "visits",
        "replacements",
        "downtime",
        "total_cost",
    ):
        assert sum(p[key] for p in r.periods.values()) == pytest.approx(r.summary[key])
    for key in ("failures", "inspections", "replacements", "total_cost"):
        assert sum(c[key] for c in r.components.values()) == r.summary[key]


def test_independent_exponential_first_failure_analytical_check():
    # In a series system with no renewals, the rates add.
    s = System([Component("A", expon(scale=3)), Component("B", expon(scale=6))], 2, max_failures=0)
    import math

    trials = 1000
    p = 1 - math.exp(-2 * (1 / 3 + 1 / 6))
    measured = (
        sum(not simulate(s, seed=i, level=0).summary["censored"] for i in range(trials)) / trials
    )
    assert abs(measured - p) < 5 * math.sqrt(p * (1 - p) / trials)
