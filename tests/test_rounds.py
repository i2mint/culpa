"""Two rounds of runs: the truth is found, whatever fails, and the waits are few."""

import random
import threading
from types import SimpleNamespace

import pytest

from culpa import Outcome, Verdict, World, in_threads, localize, schedules
from culpa.plan import two_round_design, two_round_runs
from culpa.rounds import one_by_one, shuffled_pools, split_in_two_rounds


def _worlds(count, **kwargs):
    for seed in range(count):
        rng = random.Random(seed)
        yield World.random(
            rng.randint(1, 40), rng.choice([0, 0.02, 0.1, 0.4]), seed=seed, **kwargs
        )


def _batch(evaluate):
    return lambda subsets: [evaluate(subset) for subset in subsets]


def _failing(broken):
    return _batch(
        lambda s: Outcome(s, Verdict.FAIL if set(broken) & s else Verdict.PASS)
    )


@pytest.mark.parametrize("p", [None, 0.0, 0.05, 0.3, 1.0])
def test_every_culprit_is_found_in_two_rounds_whatever_rate_is_assumed(p):
    for world in _worlds(60):
        found = split_in_two_rounds(world.items, _batch(world.oracle), p=p)
        assert set(found.culprits) == world.culprits
        assert set(found.cleared) == set(world.items) - world.culprits
        assert found.rounds <= 2 and found.runs == world.runs


def test_the_two_strategies_agree_on_culprits_and_interactions():
    for world in _worlds(80, pair_rate=0.01):
        options = dict(all_conflicts=True)
        split = localize(world.items, world.oracle, **options)
        rounds = localize(world.items, world.oracle, strategy="two-round", **options)
        assert set(rounds.conflicts) == set(split.conflicts)
        assert rounds.kept == split.kept and rounds.exhausted


def test_a_batch_goes_to_evaluate_many_and_the_rest_to_evaluate():
    world = World.random(200, 0.02, seed=3)
    batches = []

    def many(subsets):
        batches.append(len(subsets))
        return [world.oracle(s) for s in subsets]

    alone = []

    def evaluate(subset):
        alone.append(subset)
        return world.oracle(subset)

    found = localize(world.items, evaluate, strategy="two-round", evaluate_many=many)
    assert set(found.dropped) == world.culprits != set()
    assert len(batches) == 2 and len(alone) == 2  # everything, and what is kept
    assert found.rounds == 4 and found.runs == sum(batches) + 2 == world.runs


def test_runs_that_wait_for_each_other_are_a_round_each():
    world = World.random(60, 0.05, seed=2)
    found = localize(world.items, world.oracle, strategy="two-round")
    assert found.rounds == found.runs == world.runs
    alone = split_in_two_rounds("abcdefgh", _failing("bg"), p=0.1)
    again = split_in_two_rounds(
        "abcdefgh",
        _failing("bg"),
        p=0.1,
        confirm_many=one_by_one(lambda s: _failing("bg")([s])[0]),
    )
    assert (alone.rounds, again.rounds) == (2, 4)


def test_threads_really_run_together():
    barrier = threading.Barrier(4, timeout=20)

    def evaluate(subset):
        barrier.wait()  # passes only when four runs are under way
        return Outcome(subset, Verdict.PASS)

    outcomes = in_threads(evaluate, workers=4)([frozenset(c) for c in "abcd"])
    assert [set(o.subset) for o in outcomes] == [{"a"}, {"b"}, {"c"}, {"d"}]


def test_plain_bools_are_accepted_in_a_batch():
    found = localize(
        range(30),
        lambda s: 7 not in s,
        strategy="two-round",
        evaluate_many=lambda subsets: [7 not in s for s in subsets],
    )
    assert found.dropped == {7}


def test_an_item_that_needs_a_culprit_is_blocked_not_blamed():
    needs = {"b": "a", "c": "b", "e": "d"}
    asked = []

    def many(subsets):
        asked.extend(subsets)
        return _failing("a")(subsets)

    found = split_in_two_rounds("edcba", many, depends_on=needs)
    assert found.culprits == ["a"] and set(found.blocked) == {"b", "c"}
    assert set(found.cleared) == {"d", "e"}
    for subset in asked:
        assert all(needs[i] in subset for i in subset if i in needs)


@pytest.mark.parametrize("max_runs", range(1, 30))
def test_a_budget_is_never_passed_and_no_culprit_is_invented(max_runs):
    world = World.random(60, 0.05, seed=5)
    found = localize(world.items, world.oracle, strategy="two-round", max_runs=max_runs)
    assert world.runs <= max_runs
    assert set().union(*found.culprits) <= world.culprits
    assert not found.exhausted and found.undecided
    assert not world.truly_fails(found.kept)


def test_an_error_keeps_what_its_round_learned():
    def many(subsets):
        for subset in subsets:
            if len(subset) == 1 and "i3" in subset:
                yield Outcome(subset, Verdict.ERROR, note="no machine")
            else:
                yield from _failing({"i3", "i5"})([subset])

    found = split_in_two_rounds([f"i{k}" for k in range(8)], many, p=0.1)
    assert found.errored and found.error == "no machine"
    assert found.culprits == ["i5"]
    assert "i3" not in found.cleared and not found.unexplained


def test_a_culprit_that_passes_when_run_again_is_not_believed():
    found = split_in_two_rounds(
        "abcdefgh", _failing("bg"), p=0.1, confirm_many=_failing("g")
    )
    assert found.culprits == ["g"] and found.refuted == [frozenset("b")]
    assert found.rounds == 3 and "b" not in found.cleared


def test_risky_items_are_run_alone_in_the_first_round():
    batches = []

    def many(subsets):
        batches.append(list(subsets))
        return _failing("a")(subsets)

    found = split_in_two_rounds("abcdefgh", many, p=0.05, risk={"a": 0.9})
    assert found.culprits == ["a"] and len(batches) == 1
    assert [s for s in batches[0] if "a" in s] == [frozenset("a")]


def test_every_item_is_in_as_many_pools_as_asked():
    pools = shuffled_pools(range(50), size=8, copies=3)
    assert all(sum(i in pool for pool in pools) == 3 for i in range(50))
    assert max(map(len, pools)) <= 8 and pools[0] == list(range(7))


@pytest.mark.parametrize(
    "options, said",
    [
        (dict(evaluate_many=lambda s: []), "'split' runs one set at a time"),
        (dict(strategy="two-round", clusters=["ab"]), "for strategy='split'"),
        (dict(strategy="two-round", pool_size="zigzag"), "for strategy='split'"),
        (dict(strategy="two-round", evaluate_many=lambda s: []), "owes one for each"),
    ],
)
def test_what_does_not_fit_together_is_refused(options, said):
    with pytest.raises(ValueError, match=said):
        localize("abc", lambda s: not s, **options)


@pytest.mark.parametrize("n, p", [(200, 0.005), (300, 0.05), (40, 0.1)])
def test_the_formula_matches_the_simulation(n, p):
    size, copies = two_round_design(n, p)
    firsts, seconds = set(), []
    for seed in range(1500):
        world = World.random(n, p, seed=seed)
        pools = shuffled_pools(world.items, size=size, copies=copies, seed=seed)
        clear = set().union(*(q for q in pools if not world.culprits & set(q)))
        firsts.add(len(pools))
        seconds.append(n - len(clear))
    first, second = two_round_runs(n, p, size, copies)
    assert firsts == {first}
    assert sum(seconds) / len(seconds) == pytest.approx(second, rel=0.1)


def test_with_one_machine_the_fewest_runs_finish_first():
    assert schedules(200, 0.02, machines=1)[0].name == "split"
    assert schedules(20, 0.0005, machines=1)[0].name == "split"
    soonest = schedules(200, 0.02)[0]
    assert round(soonest.waits) == 3 and soonest.strategy is None


def test_the_price_counts_the_searches_one_run_ends():
    n, p = 200, 0.003
    waits = []
    for seed in range(400):
        world = World.random(n, p, seed=seed)
        found = localize(
            world.items,
            world.oracle,
            strategy="two-round",
            evaluate_many=_batch(world.oracle),
            p=p,
        )
        waits.append(found.rounds)
    price = next(s for s in schedules(n, p) if s.strategy == "two-round")
    assert sum(waits) / len(waits) == pytest.approx(price.waits, rel=0.1)


@pytest.mark.parametrize(
    "options",
    [
        dict(risk=dict.fromkeys("abc", 0.5)),
        dict(known_culprits="abc"),
        dict(known_conflicts=["a", "b", "c"]),
    ],
)
def test_nothing_left_to_pool_is_no_crash(options):
    found = localize("abc", lambda s: False, strategy="two-round", **options)
    assert not found.kept and split_in_two_rounds([], _failing("a")).runs == 0


def test_a_search_resumed_from_a_log_gets_further_each_time():
    """What the log answers is free: the budget is for the runs that are new."""
    world, log = World.random(60, 0.1, seed=1), {}

    def evaluate(subset):
        known = subset in log
        if not known:
            log[subset] = world.oracle(subset).verdict
        return SimpleNamespace(verdict=log[subset], cached=known)

    for session in range(1, 12):
        before = world.runs
        found = localize(
            world.items,
            evaluate,
            strategy="two-round",
            evaluate_many=_batch(evaluate),
            max_runs=10,
        )
        assert found.runs == world.runs - before <= 10
        if found.exhausted:
            break
        assert found.runs == 10
    assert set(found.dropped) == world.culprits


@pytest.mark.parametrize("use_cache", [True, False])
def test_the_batches_and_the_single_runs_share_one_memory(use_cache):
    """The pool of an item and all it needs is the full set, which already ran alone."""
    asked = []

    def evaluate(subset):
        asked.append(subset)
        return "a" not in subset

    localize(
        "abcd",
        evaluate,
        strategy="two-round",
        evaluate_many=_batch(evaluate),
        depends_on={"b": "a", "c": "b", "d": "c"},
        use_cache=use_cache,
    )
    assert (len(asked) == len(set(asked))) is use_cache


def test_what_a_batch_showed_is_told_when_the_search_is_cut_short():
    found = localize(
        "abcdefgh",
        lambda s: "a" not in s,
        strategy="two-round",
        evaluate_many=_batch(lambda s: "a" not in s),
        p=0.2,
        max_runs=3,
    )
    assert found.kept and found.rounds == 2 and found.runs == 3


def test_seconds_are_looked_at_before_each_run_when_runs_go_in_turn(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("time.monotonic", lambda: clock[0])

    def evaluate(subset):
        clock[0] += 1
        return "i07" not in subset

    items = [f"i{k:02d}" for k in range(50)]
    found = localize(items, evaluate, strategy="two-round", max_seconds=4)
    assert found.runs == 4 and "max_seconds" in found.stopped_because
    clock[0] = 0.0
    given = one_by_one(evaluate)  # as good as not given
    again = localize(
        items, evaluate, strategy="two-round", evaluate_many=given, max_seconds=4
    )
    assert (again.runs, again.rounds) == (4, 4)


def test_localize_hands_on_prerequisites_and_confirmation():
    asked = []

    def evaluate(subset):
        asked.append(subset)
        return "a" not in subset

    options = dict(strategy="two-round", evaluate_many=_batch(evaluate))
    found = localize("abcd", evaluate, depends_on={"b": "a"}, **options)
    assert found.kept == {"c", "d"} and not found.interactions
    assert all("a" in subset for subset in asked if "b" in subset)

    confirmed = []
    found = localize(
        "abcd",
        evaluate,
        confirm=lambda s: confirmed.append(s) or evaluate(s),
        **options,
    )
    assert confirmed == [frozenset("a")] and found.dropped == {"a"}


def test_members_of_an_unexplained_failure_are_not_cleared():
    pair = _batch(
        lambda s: Outcome(s, Verdict.FAIL if set("ab") <= s else Verdict.PASS)
    )
    found = split_in_two_rounds("abcdefgh", pair, p=0.1)
    assert found.unexplained and not found.culprits
    assert not set(found.cleared) & set().union(*found.unexplained)


@pytest.mark.parametrize("strategy", ["split", "conflicts", "two-round"])
@pytest.mark.parametrize("clustered", [False, True])
def test_runs_made_in_turn_are_a_round_each(strategy, clustered):
    for world in _worlds(20, pair_rate=0.01):
        groups = [world.items[k : k + 5] for k in range(0, len(world.items), 5)]
        clusters = groups if clustered and strategy == "split" else None
        found = localize(
            world.items, world.oracle, strategy=strategy, clusters=clusters
        )
        assert found.rounds == found.runs == world.runs


def test_a_mapping_is_not_a_list_of_outcomes():
    with pytest.raises(TypeError, match="not a mapping"):
        split_in_two_rounds("ab", lambda subsets: dict.fromkeys(subsets, True))


def test_a_bad_rate_is_refused_before_anything_runs():
    ran = []
    with pytest.raises(ValueError, match="between 0 and 1"):
        localize("ab", ran.append, strategy="two-round", p=1.5)
    assert not ran
