"""A failure shrunk in batches: the same answer as one run at a time, for fewer waits."""

import random
from types import SimpleNamespace

import pytest

from culpa import find_maximal_good_sets, in_threads, localize
from culpa.ahead import ask_ahead
from culpa.base import Outcome, Verdict, as_oracle
from culpa.rounds import one_by_one
from culpa.search import halve_first, ordered, quickxplain, shrink_linear


class Machines:
    """An oracle over the sets that fail together, one at a time or a batch at a time."""

    def __init__(self, *conflicts, broken=()):
        self.conflicts = [frozenset(c) for c in conflicts]
        self.broken = {frozenset(b) for b in broken}  # the sets that cannot be run
        self.batches, self.ran = [], []

    def evaluate(self, subset):
        self.ran.append(subset)
        if subset in self.broken:
            return Outcome(subset, Verdict.ERROR, note="no machine")
        bad = any(c <= subset for c in self.conflicts)
        return Outcome(subset, Verdict.FAIL if bad else Verdict.PASS)

    def many(self, subsets):
        assert len(set(subsets)) == len(subsets)
        self.batches.append(len(subsets))
        return [self.evaluate(subset) for subset in subsets]


ITEMS = [f"c{i:02d}" for i in range(24)]


def _worlds(count):
    rng = random.Random(5)
    for _ in range(count):
        yield [rng.sample(ITEMS, rng.randint(1, 3)) for _ in range(rng.randint(1, 3))]


@pytest.mark.parametrize("shrink", [quickxplain, halve_first, shrink_linear])
@pytest.mark.parametrize("at_once", [2, 7, 15])
def test_batches_find_what_one_at_a_time_finds(shrink, at_once):
    waits = {"batches": 0, "alone": 0}
    for conflicts in _worlds(12):
        one, several = Machines(*conflicts), Machines(*conflicts)
        alone = find_maximal_good_sets(ITEMS, one.evaluate, shrink=shrink)
        state = find_maximal_good_sets(
            ITEMS,
            several.evaluate,
            evaluate_many=several.many,
            at_once=at_once,
            shrink=shrink,
        )
        assert state.conflicts == alone.conflicts and state.exhausted
        assert state.maximal_good_sets == alone.maximal_good_sets
        assert max(several.batches) <= at_once
        # Every run is counted, once, and every wait.
        assert state.evaluations == len(several.ran)
        single = len(several.ran) - sum(several.batches)
        assert state.rounds == len(several.batches) + single
        assert alone.rounds == alone.evaluations == len(one.ran)
        waits["batches"] += state.rounds
        waits["alone"] += alone.rounds
    assert waits["batches"] < waits["alone"]


def test_prerequisites_are_closed_in_a_batch_too():
    needs = {"b": "a", "c": "b", "e": "d"}
    one, several = Machines("ce"), Machines("ce")
    alone = find_maximal_good_sets("abcdef", one.evaluate, depends_on=needs)
    state = find_maximal_good_sets(
        "abcdef", several.evaluate, evaluate_many=several.many, depends_on=needs
    )
    assert state.conflicts == alone.conflicts == [frozenset("ce")]
    for subset in several.ran:
        assert all(needs[item] in subset for item in subset if item in needs)


@pytest.mark.parametrize("budget", range(1, 16))
@pytest.mark.parametrize("finish_shrink", [True, False])
def test_a_batch_never_takes_more_than_the_budget_leaves(budget, finish_shrink):
    machines = Machines(["c03", "c17"])
    state = find_maximal_good_sets(
        ITEMS,
        machines.evaluate,
        evaluate_many=machines.many,
        max_evaluations=budget,
        finish_shrink=finish_shrink,
    )
    assert state.evaluations == len(machines.ran)
    if not finish_shrink:
        assert state.evaluations <= budget
    else:  # past the budget, only what the shrink needs
        over = state.evaluations - budget
        assert over <= 0 or machines.batches[-over:] == [1] * over
        assert state.conflicts == [frozenset(["c03", "c17"])]


def test_guesses_leave_the_runs_that_a_pair_needs():
    pair = ["c03", "c17"]
    enough = find_maximal_good_sets(ITEMS, Machines(pair).evaluate, max_sets=1)
    waits = set()
    for budget in range(enough.evaluations, 60):
        machines = Machines(pair)
        state = find_maximal_good_sets(
            ITEMS,
            machines.evaluate,
            evaluate_many=machines.many,
            max_evaluations=budget,
            max_sets=1,
            finish_shrink=False,
        )
        assert state.maximal_good_sets == enough.maximal_good_sets
        waits.add(state.rounds)
    assert min(waits) < enough.rounds == max(waits)


@pytest.mark.parametrize("strategy", ["two-round", "conflicts"])
@pytest.mark.parametrize("passing, failing", [(3, 3), (1, 10)])
@pytest.mark.parametrize("at_once", [7, 64])
def test_dear_answers_overrun_a_budget_no_more_in_batches(
    strategy, passing, failing, at_once
):
    """An answer may take several runs, as when a failure is run again until it is sure.
    The first failure of the search may come from the memory of the rounds before it.
    """
    machines = Machines(["c03", "c17"])

    def dear(subset):
        verdict = machines.evaluate(subset).verdict
        runs = failing if verdict is Verdict.FAIL else passing
        return SimpleNamespace(verdict=verdict, runs=runs)

    def many(subsets):
        return [dear(subset) for subset in subsets]

    for budget in range(20, 160, 7):
        found = {}
        for many.at_once in (1, at_once):
            found[many.at_once] = localize(
                ITEMS, dear, strategy=strategy, evaluate_many=many, max_runs=budget
            )
        alone, batches = found[1], found[at_once]
        assert batches.runs <= max(alone.runs, budget + failing - 1)
        assert batches.exhausted or not alone.exhausted


def test_a_batch_of_dear_answers_keeps_to_the_budget():
    machines = Machines(["c03", "c17"])

    def dear(subset):
        return SimpleNamespace(verdict=machines.evaluate(subset).verdict, runs=3)

    for budget in (10, 30, 60, 90):
        state = find_maximal_good_sets(
            ITEMS,
            dear,
            evaluate_many=lambda subsets: [dear(s) for s in subsets],
            max_evaluations=budget,
            finish_shrink=False,
        )
        assert state.evaluations < budget + 3  # as one at a time: the last may pass it


def test_an_error_the_log_remembers_is_no_answer():
    plain = Machines("ah")
    alone = find_maximal_good_sets("abcdefgh", plain.evaluate)
    for subset in alone.conflicts + plain.ran[1:]:
        machines = Machines("ah", broken=[subset])
        states = []
        for options in ({}, dict(evaluate_many=machines.many)):

            def evaluate(s):
                return machines.evaluate(s)

            evaluate.remembers = lambda s: s == subset
            states.append(find_maximal_good_sets("abcdefgh", evaluate, **options))
        one, several = states
        assert several.conflicts == one.conflicts
        assert several.exhausted == one.exhausted is False


def test_a_guess_that_cannot_be_run_ends_nothing_and_a_needed_one_does():
    plain = Machines("ah")
    find_maximal_good_sets("abcdefgh", plain.evaluate)
    guessed = Machines("ah")
    find_maximal_good_sets("abcdefgh", guessed.evaluate, evaluate_many=guessed.many)
    only_guessed = [s for s in guessed.ran if s not in plain.ran]
    assert only_guessed
    broken = Machines("ah", broken=only_guessed)
    state = find_maximal_good_sets(
        "abcdefgh", broken.evaluate, evaluate_many=broken.many
    )
    assert state.conflicts == [frozenset("ah")] and state.exhausted
    for needed in plain.ran[1:]:  # whether first in its batch or guessed at before
        broken, alone = Machines("ah", broken=[needed]), Machines("ah", broken=[needed])
        state = find_maximal_good_sets(
            "abcdefgh", broken.evaluate, evaluate_many=broken.many
        )
        one = find_maximal_good_sets("abcdefgh", alone.evaluate)
        assert not state.exhausted and state.conflicts == one.conflicts
        assert "no machine" in state.stopped_because


def test_what_the_log_remembers_costs_nothing():
    machines = Machines(["c03", "c17"])
    log = {}

    def evaluate(subset):
        if subset not in log:
            log[subset] = machines.evaluate(subset)
            return log[subset]
        return Outcome(subset, log[subset].verdict, cached=True)

    evaluate.remembers = log.__contains__
    many = in_threads(evaluate, workers=1)
    many.one_by_one = False
    options = dict(evaluate_many=many, at_once=7)
    first = find_maximal_good_sets(ITEMS, evaluate, **options)
    assert first.evaluations == len(machines.ran) == len(set(machines.ran))
    again = find_maximal_good_sets(ITEMS, evaluate, **options)
    assert again.conflicts == first.conflicts
    assert (again.evaluations, again.rounds) == (0, 0)


def test_a_shrink_that_does_not_say_how_it_asks_is_run_one_set_at_a_time():
    def own(evaluate, candidates, *, background=frozenset()):
        return quickxplain(evaluate, candidates, background=background)

    machines = Machines("ah")
    options = dict(evaluate_many=machines.many)
    state = find_maximal_good_sets("abcdefgh", machines.evaluate, shrink=own, **options)
    assert not machines.batches and state.conflicts == [frozenset("ah")]
    assert not ordered(own, key=str).asks_in_turn
    own.asks_in_turn = True
    find_maximal_good_sets("abcdefgh", machines.evaluate, shrink=own, **options)
    assert machines.batches and ordered(own, key=str).asks_in_turn


def test_in_threads_says_how_many_it_runs_at_once():
    machines = Machines("ah")
    sizes = []
    pool = in_threads(machines.evaluate, workers=3)

    def many(subsets):
        sizes.append(len(subsets))
        return pool(subsets)

    many.at_once = pool.at_once
    find_maximal_good_sets("abcdefgh", machines.evaluate, evaluate_many=many)
    assert max(sizes) == 3
    with pytest.raises(ValueError, match="at_once is at least 1"):
        find_maximal_good_sets("ab", machines.evaluate, evaluate_many=many, at_once=0)


@pytest.mark.parametrize("strategy", ["two-round", "conflicts"])
def test_localize_batches_the_search_for_interactions(strategy):
    one, several = Machines(["c03", "c17"]), Machines(["c03", "c17"])
    alone = localize(ITEMS, one.evaluate, strategy=strategy)
    found = localize(
        ITEMS, several.evaluate, strategy=strategy, evaluate_many=several.many
    )
    assert found.conflicts == alone.conflicts == [frozenset(["c03", "c17"])]
    assert found.kept == alone.kept and found.exhausted
    assert found.runs == len(several.ran) and found.rounds < alone.rounds


def test_localize_runs_as_many_at_once_as_the_batch_oracle_says():
    machines = Machines(["c03", "c17"])
    options = dict(strategy="conflicts", evaluate_many=machines.many)
    Machines.many.at_once = 2
    try:
        localize(ITEMS, machines.evaluate, **options)
    finally:
        del Machines.many.at_once
    assert max(machines.batches) == 2


def test_an_oracle_that_runs_one_by_one_is_guessed_nothing():
    plain, machines = Machines("ah"), Machines("ah")
    alone = find_maximal_good_sets("abcdefgh", plain.evaluate)
    state = find_maximal_good_sets(
        "abcdefgh", machines.evaluate, evaluate_many=one_by_one(machines.evaluate)
    )
    assert state.evaluations == alone.evaluations and machines.ran == plain.ran


def test_ask_ahead_refuses_what_would_never_end():
    ask = lambda evaluate: evaluate("a")  # noqa: E731
    with pytest.raises(ValueError, match="answered nothing"):
        ask_ahead(ask, lambda sets: [])
    with pytest.raises(ValueError, match="at_once"):
        ask_ahead(ask, lambda sets: sets, at_once=0)


def test_a_function_that_asks_nothing_runs_nothing():
    assert ask_ahead(lambda evaluate: 5, lambda sets: 1 / 0) == 5
    run = as_oracle(lambda s: True)
    assert ask_ahead(lambda evaluate: evaluate("a").verdict, lambda s: map(run, s))
