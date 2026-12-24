"""A splitter that asks about several sets at once, inside the conflict search."""

import random
from functools import partial, wraps
from types import SimpleNamespace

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


def _spy(given):
    """``two_round_split``, noting the size of each batch its ``evaluate_many`` is asked."""

    @wraps(two_round_split)
    def spy(items, evaluate, *, evaluate_many=None, **options):
        given.append([])
        if evaluate_many is not None:
            ask, sizes = evaluate_many, given[-1]

            def evaluate_many(subsets):
                sizes.append(len(subsets))
                return ask(subsets)

        return two_round_split(items, evaluate, evaluate_many=evaluate_many, **options)

    return spy


def _forwarding(items, evaluate, **options):
    """``two_round_split`` behind a wrapper that hides its signature: given no batch."""
    return two_round_split(items, evaluate, **options)


def _search(world, split, *, at_once=8, evaluate=None, **options):
    evaluate = evaluate or world.oracle
    return find_maximal_good_sets(
        world.items,
        evaluate,
        evaluate_many=_many(evaluate, at_once=at_once),
        split=split,
        max_sets=1,
        **options,
    )


def _worlds(count, *, n=(10, 60), p=(0.05, 0.1, 0.2, 0.3)):
    for seed in range(count):
        rng = random.Random(seed)
        yield World.random(rng.randint(*n), rng.choice(p), seed=seed)


def test_the_batched_splitter_finds_the_same_answer_as_the_default():
    for world in _worlds(40):
        alone = _search(world, split_culprits)
        world.runs = 0
        batched = _search(world, two_round_split)
        assert set(batched.conflicts) == set(alone.conflicts)
        assert set(batched.maximal_good_sets) == set(alone.maximal_good_sets)
        assert batched.evaluations == world.runs  # every run is counted


def test_the_splitter_is_given_the_batch_and_runs_its_rounds_in_it():
    world = World.random(60, 0.15, seed=3)
    assert len(world.culprits) >= 3
    given = []
    state = _search(world, _spy(given), at_once=8)
    assert given and given[0], "the splitter was given no batch oracle"
    assert max(given[0]) > 1  # a round of several sets, in one call
    assert {next(iter(c)) for c in state.conflicts} == world.culprits


def test_a_partial_of_the_splitter_is_given_the_batch_too():
    world = World.random(60, 0.15, seed=3)
    given = []
    _search(world, partial(_spy(given), p=0.15))
    assert given and max(given[0]) > 1


def test_the_batch_saves_waits_over_the_same_splitter_without_it():
    with_batch = without = 0
    for world in _worlds(30, n=(30, 60)):
        with_batch += _search(world, two_round_split).rounds
        without += _search(world, _forwarding).rounds
    assert with_batch < without / 2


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


@pytest.mark.parametrize("budget", [30, 45, 90])
def test_answers_of_several_runs_keep_to_the_budget_too(budget):
    def thrice(world):
        def evaluate(subset):
            outcome = world.oracle(subset)
            return SimpleNamespace(subset=subset, verdict=outcome.verdict, runs=3)

        return evaluate

    for world in _worlds(20, n=(30, 60)):
        state = _search(
            world,
            two_round_split,
            evaluate=thrice(world),
            max_evaluations=budget,
            finish_shrink=False,
        )
        # One set of three runs may start with a run or two left, as in a shrink.
        assert state.evaluations <= budget + 2


def test_a_round_cut_by_the_clock_between_batches_ends_the_split(monkeypatch):
    import culpa.search as search

    world = World.random(60, 0.2, seed=11)
    now, splitting = [0.0], []
    monkeypatch.setattr(search.time, "time", lambda: now[0])

    def slow(subset):  # inside the split, each run takes a second of the clock
        now[0] += bool(splitting)
        return world.oracle(subset)

    def split(items, evaluate, *, evaluate_many=None, **options):
        splitting.append(world.runs)
        return _spy(given)(items, evaluate, evaluate_many=evaluate_many, **options)

    given = []
    state = _search(
        world, split, at_once=4, evaluate=slow, max_seconds=3, finish_shrink=False
    )
    assert "max_seconds" in state.stopped_because
    # The first round was asked in one call; one batch of four ran, then the clock.
    assert len(given[0]) == 1 and given[0][0] > 4
    assert world.runs - splitting[0] == 4
    assert world.runs == state.evaluations


def test_an_error_in_a_batch_ends_the_search():
    world = World.random(40, 0.1, seed=5)
    victim = sorted(world.items)[7]

    def evaluate(subset):
        if subset == frozenset({victim}):
            return Outcome(subset, Verdict.ERROR, note="no machine")
        return world.oracle(subset)

    state = _search(world, partial(two_round_split, p=0.5), evaluate=evaluate)
    assert state.error == "no machine"
    assert world.runs + 1 == state.evaluations  # the ERROR was a run too


def test_a_serial_batch_oracle_gives_one_set_at_a_time_and_a_wait_for_each():
    world = World.random(40, 0.1, seed=5)
    sizes = []

    def evaluate_many(subsets):
        sizes.append(len(subsets))
        return [world.oracle(subset) for subset in subsets]

    evaluate_many.one_by_one = True

    def asks_all_at_once(items, evaluate, *, evaluate_many, **options):
        evaluate_many([frozenset({item}) for item in items])  # one call, every item
        return split_culprits(items, evaluate, **options)

    state = find_maximal_good_sets(
        world.items,
        world.oracle,
        evaluate_many=evaluate_many,
        split=asks_all_at_once,
        max_sets=1,
    )
    assert sizes and set(sizes) == {1}
    assert state.rounds == state.evaluations


def test_no_batch_is_asked_after_one_that_answered_error():
    world = World.random(60, 0.15, seed=3)
    given, broke, after = [], [], []

    def evaluate(subset):
        if broke:
            after.append(subset)
        elif given and given[0] is not None:  # the split's first run cannot be made
            broke.append(subset)
            return Outcome(subset, Verdict.ERROR, note="no machine")
        return world.oracle(subset)

    state = _search(world, _spy(given), at_once=4, evaluate=evaluate)
    assert state.error == "no machine" and broke
    # The rest of the batch of four that held the ERROR, and nothing after it.
    assert len(after) <= 3


def test_the_waits_of_answers_of_several_runs_are_counted():
    world = World.random(60, 0.15, seed=3)
    given = []

    def thrice(subset):
        outcome = world.oracle(subset)
        return SimpleNamespace(subset=subset, verdict=outcome.verdict, runs=3)

    state = _search(world, _spy(given), at_once=4, evaluate=thrice)
    assert state.rounds % 3 == 0 and state.evaluations == 3 * world.runs


def test_a_batched_split_runs_each_set_with_what_it_needs():
    world = World.random(40, 0.1, seed=5)
    needs = {world.items[k + 1]: world.items[k] for k in range(0, 40, 4)}
    asked = []

    def bare(items, evaluate, *, evaluate_many=None, **options):
        # Asks for single items, never closing them itself.
        options.pop("depends_on", None)
        if evaluate_many is not None:
            asked.extend(evaluate_many([frozenset({i}) for i in items]))
        return split_culprits(items, evaluate, **options)

    _search(world, bare, depends_on=needs)
    assert asked
    for outcome in asked:
        assert all(needs[i] in outcome.subset for i in outcome.subset if i in needs)
