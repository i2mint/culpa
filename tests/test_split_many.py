"""A splitter that asks about several sets at once, inside the conflict search."""

import random
from functools import partial

import pytest

from culpa import Outcome, Verdict, World, find_maximal_good_sets, split_culprits
from culpa.rounds import two_round_split


def _many(evaluate, *, at_once, sizes=None):
    """A batch oracle that says how many sets it runs at once, and notes each batch."""

    def evaluate_many(subsets):
        if sizes is not None:
            sizes.append(len(subsets))
        return [evaluate(subset) for subset in subsets]

    evaluate_many.at_once = at_once
    return evaluate_many


def _search(world, split, *, at_once=8, sizes=None, **options):
    return find_maximal_good_sets(
        world.items,
        world.oracle,
        evaluate_many=_many(world.oracle, at_once=at_once, sizes=sizes),
        split=split,
        max_sets=1,
        **options,
    )


def _worlds(count, *, n=(10, 60), p=(0.05, 0.1, 0.2, 0.3)):
    for seed in range(count):
        rng = random.Random(seed)
        yield World.random(rng.randint(*n), rng.choice(p), seed=seed)


def test_the_batched_splitter_finds_the_same_culprits_as_the_default():
    for world in _worlds(40):
        alone = _search(world, split_culprits)
        world.runs = 0
        sizes = []
        batched = _search(world, two_round_split, sizes=sizes)
        assert set(batched.conflicts) == set(alone.conflicts)
        assert set(map(frozenset, batched.maximal_good_sets)) == set(
            map(frozenset, alone.maximal_good_sets)
        )
        assert batched.evaluations == world.runs  # every run is counted


def test_a_batch_is_given_to_the_splitter_and_waits_are_fewer_than_runs():
    world = World.random(60, 0.15, seed=3)
    assert len(world.culprits) >= 3
    sizes = []
    state = _search(world, two_round_split, at_once=8, sizes=sizes)
    assert any(size > 1 for size in sizes)
    assert max(sizes) <= 8  # the search hands out at most `at_once` at a time
    assert state.rounds < state.evaluations
    assert {next(iter(c)) for c in state.conflicts} == world.culprits


def test_a_partial_of_the_splitter_is_given_the_batch_too():
    world = World.random(60, 0.15, seed=3)
    sizes = []
    _search(world, partial(two_round_split, p=0.15), sizes=sizes)
    assert any(size > 1 for size in sizes)


def test_a_splitter_that_takes_no_batch_runs_one_set_at_a_time():
    world = World.random(60, 0.15, seed=3)
    sizes = []
    state = _search(world, split_culprits, sizes=sizes)
    # split_culprits runs through `evaluate`; only the shrink's look-ahead batches.
    assert state.conflicts
    world.runs = 0
    without = find_maximal_good_sets(
        world.items, world.oracle, split=split_culprits, max_sets=1
    )
    assert set(without.conflicts) == set(state.conflicts)


def test_without_a_batch_oracle_the_two_rounds_run_one_set_at_a_time():
    world = World.random(40, 0.1, seed=5)
    state = find_maximal_good_sets(
        world.items, world.oracle, split=two_round_split, max_sets=1
    )
    assert state.rounds == state.evaluations
    assert {next(iter(c)) for c in state.conflicts} == world.culprits


@pytest.mark.parametrize("budget", [3, 8, 15, 30])
def test_the_runs_of_a_batched_split_keep_to_the_budget(budget):
    for world in _worlds(20, n=(30, 60)):
        state = _search(
            world, two_round_split, max_evaluations=budget, finish_shrink=False
        )
        assert state.evaluations <= budget
        assert world.runs == state.evaluations


def test_a_batch_cut_by_the_clock_ends_the_split_with_what_it_found(monkeypatch):
    world = World.random(60, 0.2, seed=11)
    clock = iter(range(10_000))
    import culpa.search as search

    monkeypatch.setattr(search.time, "time", lambda: next(clock) * 1.0)
    sizes = []
    state = _search(world, two_round_split, at_once=4, sizes=sizes, max_seconds=40)
    assert not state.exhausted
    assert "max_seconds" in state.stopped_because
    assert world.runs == state.evaluations


def test_an_error_in_a_batch_ends_the_search():
    world = World.random(40, 0.1, seed=5)
    victim = sorted(world.items)[7]

    def evaluate(subset):
        if subset == frozenset({victim}):
            return Outcome(subset, Verdict.ERROR, note="no machine")
        return world.oracle(subset)

    state = find_maximal_good_sets(
        world.items,
        evaluate,
        evaluate_many=_many(evaluate, at_once=8),
        split=partial(two_round_split, p=0.5),  # every item alone: the victim is run
        max_sets=1,
    )
    assert state.error == "no machine"


def test_a_serial_batch_oracle_counts_a_wait_for_each_run():
    world = World.random(40, 0.1, seed=5)

    def evaluate_many(subsets):
        return [world.oracle(subset) for subset in subsets]

    evaluate_many.one_by_one = True
    state = find_maximal_good_sets(
        world.items,
        world.oracle,
        evaluate_many=evaluate_many,
        split=two_round_split,
        max_sets=1,
    )
    assert state.rounds == state.evaluations
