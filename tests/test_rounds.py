"""Two rounds of runs: the truth is found, whatever fails, and the waits are few."""

import random
import threading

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


def _failing(broken):
    return one_by_one(
        lambda s: Outcome(s, Verdict.FAIL if set(broken) & s else Verdict.PASS)
    )


@pytest.mark.parametrize("p", [None, 0.0, 0.05, 0.3, 1.0])
def test_every_culprit_is_found_in_two_rounds_whatever_rate_is_assumed(p):
    for world in _worlds(60):
        found = split_in_two_rounds(world.items, one_by_one(world.oracle), p=p)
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
        (dict(evaluate_many=lambda s: []), "for strategy='two-round'"),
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
    assert schedules(200, 0.02)[0].waits == 3
