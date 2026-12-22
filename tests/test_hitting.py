"""Minimal hitting sets: checked against brute force, and bounded on what used to blow up."""

import random
import time
import tracemalloc
from itertools import chain, combinations, islice

import pytest

from culpa import World, localize
from culpa.hitting import HittingSets, minimal_hitting_sets
from culpa.search import find_maximal_good_sets


def brute_force(conflicts, items):
    """Every minimal hitting set, by trying every subset, smallest first."""
    found = []
    subsets = chain.from_iterable(combinations(items, k) for k in range(len(items) + 1))
    for subset in map(frozenset, subsets):
        if all(c & subset for c in conflicts) and not any(f <= subset for f in found):
            found.append(subset)
    return found


def random_conflicts(rng, items, n):
    return [frozenset(rng.sample(items, rng.randint(1, 4))) for _ in range(n)]


@pytest.mark.parametrize("max_checks", [None, 0, 25, 100])
def test_every_minimal_hitting_set_comes_once_whatever_the_limit(max_checks):
    rng = random.Random(3)
    items = "abcdefghij"
    for _ in range(80):
        conflicts = random_conflicts(rng, items, rng.randint(0, 9))
        weight = {i: rng.choice([0, 1, 1, 2, 5]) for i in items}.get
        found = HittingSets(conflicts, weight=weight, max_checks=max_checks)
        got = list(found)
        assert len(got) == len(set(got))
        assert set(got) == set(brute_force(conflicts, items))
        costs = [sum(map(weight, h)) for h in got]
        if found.in_order:
            assert costs == sorted(costs)
        assert found.in_order or max_checks is not None


def test_without_a_limit_the_order_is_never_lost():
    pairs = [frozenset((f"x{i}", f"x{i + 1}")) for i in range(12)]
    found = HittingSets(pairs, max_checks=None)
    sizes = [len(h) for h in found]
    assert found.in_order and sizes == sorted(sizes) and sizes[0] == 6


def test_limit_and_nothing_to_hit():
    pairs = [frozenset("ab"), frozenset("cd")]
    assert len(list(minimal_hitting_sets(pairs, limit=3))) == 3
    assert list(minimal_hitting_sets([])) == [frozenset()]
    assert list(minimal_hitting_sets([frozenset()])) == [frozenset()]


def overlapping(seed, *, items=22, conflicts=300, largest=8):
    """Conflicts of ``largest`` items or two fewer, that all hang together."""
    rng = random.Random(seed)
    sizes = [rng.randint(largest - 2, largest) for _ in range(conflicts)]
    return [frozenset(rng.sample(range(items), size)) for size in sizes]


def test_the_function_never_gives_up_the_order():
    """Its callers take the first answer for the cheapest, and cannot see a lost order."""
    conflicts = overlapping(3)
    limited = HittingSets(conflicts, max_checks=20_000)
    assert len(next(limited)) > 7 and not limited.in_order
    assert len(next(minimal_hitting_sets(conflicts))) == 7


def test_the_least_still_to_pay_saves_most_of_the_work():
    """Ranked by what was paid only, this takes fifty times the checks."""
    rng = random.Random(1)
    conflicts = [frozenset(rng.sample(range(40), 4)) for _ in range(40)]
    found = HittingSets(conflicts, max_checks=300_000)
    next(found)
    assert found.in_order and found.checks


def test_past_the_limit_a_cheap_minimal_set_comes_first():
    """One hub in many conflicts: greedy takes it, not one leaf per conflict, unless the
    hub costs more than all of them."""
    star = [frozenset(("hub", f"leaf{i}")) for i in range(30)]
    found = HittingSets(star, max_checks=0)
    assert next(found) == {"hub"} and not found.in_order
    dear = HittingSets(star, max_checks=0, weight=_dear_hub)
    assert len(next(dear)) == 30


def _dear_hub(item):
    return 40 if item == "hub" else 1


def test_past_the_limit_greedy_answers_before_the_rest():
    rng = random.Random(3)
    conflicts = [frozenset(rng.sample("abcdefgh", rng.randint(2, 3))) for _ in range(9)]
    weight = {item: rng.choice([1, 2, 5]) for item in "abcdefgh"}
    first, *rest = (
        sum(map(weight.get, found))
        for found in HittingSets(conflicts, weight=weight.get, max_checks=0)
    )
    assert first == 6 and rest[0] == 14 and min(rest) > 6


def test_groups_that_do_not_overlap_are_combined_without_holding_many():
    """60 pairs apart: 2**60 answers, all of the same cost but for the weights."""
    pairs = [frozenset((f"a{i}", f"b{i}")) for i in range(60)]
    weight = {f"b{i}": 1 + i / 100 for i in range(60)}
    found = HittingSets(pairs, weight=lambda item: weight.get(item, 1))
    tracemalloc.start()
    seen = [sum(weight.get(i, 1) for i in h) for h in islice(found, 5_000)]
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert all(a <= b + 1e-9 for a, b in zip(seen, seen[1:]))
    assert peak < 10_000_000


def test_on_step_can_stop_the_work():
    class Stop(Exception):
        pass

    def stop():
        raise Stop

    with pytest.raises(Stop):
        next(HittingSets([frozenset("ab")], on_step=stop))


def is_maximal(world, found):
    return not world.truly_fails(found.kept) and all(
        world.truly_fails(found.kept | {item}) for item in found.dropped
    )


@pytest.mark.parametrize("n, pairs", [(200, 48), (400, 178)])
def test_many_interactions_finish_with_the_cheapest_kept_set(n, pairs):
    """Both ended in a MemoryError under 1 GB (i2mint/culpa#10)."""
    world = World.random(n, 0.02, pair_rate=0.002, seed=1)
    assert len(world.interactions) == pairs
    found = localize(world.items, world.oracle)
    assert found.exhausted and found.cheapest_proven and is_maximal(world, found)


def dense_world():
    """60 items, about 350 pairs that fail together: one component, no cheap proof."""
    return World.random(60, 0.0, pair_rate=0.2, seed=0)


def test_the_answer_says_when_the_cheapest_is_not_proven():
    world = dense_world()
    found = localize(world.items, world.oracle, max_checks=2_000)
    assert found.exhausted and is_maximal(world, found)
    assert not found.cheapest_proven
    assert "Another may drop less" in found.summary()


def test_prerequisites_can_make_the_kept_set_drop_more_than_it_must():
    """Dropping i1 takes i2 with it; dropping i3 alone would do."""
    world = World(["i0", "i1", "i2", "i3"], interactions=[frozenset(("i1", "i3"))])
    needs = {"i2": "i1", "i3": "i0"}
    found = localize(world.items, world.oracle, depends_on=needs)
    assert found.dropped == {"i1", "i2"} and found.exhausted
    assert not found.cheapest_proven
    every = localize(world.items, world.oracle, depends_on=needs, all_conflicts=True)
    assert every.dropped == {"i3"} and every.cheapest_proven


def test_a_cheaper_way_that_failed_proves_nothing_of_the_one_kept():
    """The budget trips after a cheap candidate failed: the kept set is an earlier one."""
    pairs = [frozenset(("i4", "i5")), frozenset(("i1", "i2", "i3"))]
    world = World([f"i{k}" for k in range(7)], interactions=pairs)
    needs = {"i1": "i0", "i3": "i0", "i4": "i1", "i5": "i4", "i6": "i1"}
    asked = dict(depends_on=needs, all_conflicts=True, strategy="conflicts")
    found = localize(world.items, world.oracle, max_runs=8, **asked)
    assert len(found.dropped) == 4 and not found.cheapest_proven
    found = localize(world.items, world.oracle, **asked)
    assert found.dropped == {"i2", "i5"} and found.cheapest_proven


def test_the_limit_is_for_all_the_groups_together():
    groups = [
        [frozenset((g, item) for item in conflict) for conflict in overlapping(g)]
        for g in range(5)
    ]
    found = HittingSets(chain.from_iterable(groups), max_checks=100_000)
    next(found)
    assert not found.in_order
    assert found.checks < 125_000  # the limit, a hundredth for each group, one step


def test_trying_every_way_proves_the_cheapest_after_all():
    world = World(list("abcd"), interactions=[frozenset("ab"), frozenset("bc")])
    state = find_maximal_good_sets(world.items, world.oracle, max_checks=0)
    assert state.exhausted and state.cheapest_proven
    first = find_maximal_good_sets(world.items, world.oracle, max_checks=0, max_sets=1)
    assert not first.cheapest_proven


def test_seconds_are_looked_at_while_choosing_the_next_set(monkeypatch):
    """The clock passes the budget inside the enumeration, where no run is made."""
    now = [0.0]

    def tick():
        now[0] += 0.001
        return now[0]

    monkeypatch.setattr(time, "time", tick)
    pairs = dense_world().interactions
    items = sorted(frozenset().union(*pairs))
    runs = []
    state = find_maximal_good_sets(
        items, runs.append, known_conflicts=pairs, max_seconds=0.05
    )
    assert not runs and not state.exhausted
    assert state.stopped_because == "max_seconds (0.05) reached"


def test_a_clock_set_back_does_not_make_a_timeout_a_finished_search(monkeypatch):
    now = iter([0.0, 0.0, 9.0])  # started, the top of the loop, one step: then back
    monkeypatch.setattr(time, "time", lambda: next(now, 0.0))
    state = find_maximal_good_sets("ab", None, known_conflicts=["ab"], max_seconds=5)
    assert not state.exhausted
    assert state.stopped_because == "max_seconds (5) reached"


def test_the_enumeration_starts_again_only_when_a_conflict_was_learned(monkeypatch):
    started = []

    class Counted(HittingSets):
        def __init__(self, conflicts, **kwargs):
            started.append(list(conflicts))
            super().__init__(conflicts, **kwargs)

    monkeypatch.setattr("culpa.search.HittingSets", Counted)
    world = World(list("abcdef"), interactions=[frozenset("ab"), frozenset("cd")])
    found = localize(world.items, world.oracle, all_conflicts=True)
    assert found.conflicts_complete and len(found.interactions) == 2
    assert len(started) == len(set(map(tuple, started))) <= 3
