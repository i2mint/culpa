"""Minimal hitting sets: checked against brute force, and bounded on what used to blow up."""

import random
import time
from itertools import chain, combinations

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


def test_past_the_limit_a_cheap_minimal_set_comes_first():
    """One hub in many conflicts: greedy takes it, not one leaf per conflict."""
    star = [frozenset(("hub", f"leaf{i}")) for i in range(30)]
    found = HittingSets(star, max_checks=0)
    assert next(found) == {"hub"} and not found.in_order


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


def test_the_answer_says_when_the_cheapest_is_not_proven(monkeypatch):
    monkeypatch.setattr(
        HittingSets.__init__,
        "__kwdefaults__",
        {
            **HittingSets.__init__.__kwdefaults__,
            "max_checks": 2_000,
        },
    )
    world = dense_world()
    found = localize(world.items, world.oracle)
    assert found.exhausted and is_maximal(world, found)
    assert not found.cheapest_proven
    assert "Another may drop less" in found.summary()


def test_trying_every_way_proves_the_cheapest_after_all():
    world = World(list("abcd"), interactions=[frozenset("ab"), frozenset("bc")])
    state = find_maximal_good_sets(world.items, world.oracle)
    assert state.exhausted and state.cheapest_proven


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


def test_all_conflicts_go_on_after_a_good_set_without_starting_again():
    world = World(list("abcdef"), interactions=[frozenset("ab"), frozenset("cd")])
    found = localize(world.items, world.oracle, all_conflicts=True)
    assert found.conflicts_complete and len(found.interactions) == 2
