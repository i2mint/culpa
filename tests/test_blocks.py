"""Blocks split side by side: the culprits of one-at-a-time splitting, in fewer waits."""

import contextvars
import random
import threading
from types import SimpleNamespace

import pytest

from culpa import Outcome, Verdict, World, find_maximal_good_sets, localize
from culpa.base import as_oracle
from culpa.blocks import (
    block_split,
    blocks_of,
    in_lockstep,
    shared_pool_size,
    split_in_blocks,
)
from culpa.pooling import PoolState, gallop
from culpa.rounds import one_by_one
from culpa.split import split_culprits


def _many(evaluate, *, at_once, batches=None):
    def evaluate_many(subsets):
        if batches is not None:
            batches.append(list(subsets))
        return [evaluate(subset) for subset in subsets]

    evaluate_many.at_once = at_once
    return evaluate_many


def _worlds(count, *, n=(1, 80), p=(0, 0.02, 0.1, 0.3)):
    for seed in range(count):
        rng = random.Random(seed)
        yield World.random(rng.randint(*n), rng.choice(p), seed=seed)


# --- in_lockstep ---------------------------------------------------------------


def _first_failing(*names):
    return lambda ask: next((n for n in names if not ask["run"]({n}).ok), None)


def test_each_batch_is_the_next_question_of_every_search_still_running():
    batches = []
    many = _many(as_oracle(lambda s: "x" not in s), at_once=9, batches=batches)
    answers = in_lockstep(
        [_first_failing("a", "b", "x"), _first_failing("x"), _first_failing("c", "d")],
        {"run": many},
    )
    assert answers == ["x", "x", None]
    assert [sorted("".join(s) for s in batch) for batch in batches] == [
        ["a", "c", "x"],
        ["b", "d"],
        ["x"],
    ]


def test_the_batches_do_not_depend_on_how_threads_are_scheduled():
    def record():
        batches = []
        many = _many(as_oracle(lambda s: not {"k", "q"} & s), at_once=9, batches=batches)
        searches = [_first_failing(*name) for name in ("abck", "defg", "hq", "ijklm")]
        return in_lockstep(searches, {"run": many}), batches

    first = record()
    assert all(record() == first for _ in range(20))


def test_an_error_in_one_search_ends_them_all_and_is_raised():
    before = threading.active_count()
    started = []

    def broken(ask):
        ask["run"]({"a"})
        raise RuntimeError("the search broke")

    def endless(ask):
        started.append(True)
        while True:
            ask["run"]({"b"})

    many = _many(as_oracle(lambda s: True), at_once=4)
    with pytest.raises(RuntimeError, match="the search broke"):
        in_lockstep([broken, endless], {"run": many})
    assert started and threading.active_count() == before


def test_an_error_in_a_batch_ends_every_search_and_is_raised():
    before = threading.active_count()

    def failing(subsets):
        raise OSError("no machine left")

    with pytest.raises(OSError, match="no machine left"):
        in_lockstep([_first_failing("a"), _first_failing("b")], {"run": failing})
    assert threading.active_count() == before


def test_a_search_asking_from_another_thread_is_refused():
    def from_elsewhere(ask):
        refused = []

        def asking():
            try:
                ask["run"](frozenset("a"))
            except RuntimeError as error:
                refused.append(str(error))

        thread = threading.Thread(target=asking)
        thread.start()
        thread.join()
        return refused

    [refused] = in_lockstep([from_elsewhere], {"run": _many(lambda s: True, at_once=2)})
    assert refused and "one question at a time" in refused[0]


def test_a_batch_owes_one_answer_for_each_set():
    def asks(ask):
        return ask["run"](frozenset("a"))

    with pytest.raises(ValueError, match="1 answers for 2 sets"):
        in_lockstep([asks, asks], {"run": None}, before_batch=lambda name, sets: [True])


def test_no_batch_is_run_after_a_search_failed_to_start():
    asked = []

    def boom(ask):
        raise KeyError("x")

    def asker(ask):
        return ask["run"](frozenset("a"))

    with pytest.raises(KeyError):
        in_lockstep([boom, asker], {"run": _many(lambda s: True, at_once=2, batches=asked)})
    assert asked == []


def test_the_searches_see_the_callers_context():
    flag = contextvars.ContextVar("flag", default="unset")
    flag.set("set")
    assert in_lockstep([lambda ask: flag.get()], {}) == ["set"]


def test_questions_to_two_oracles_go_to_each_in_one_batch():
    calls = []

    def oracle(name):
        def evaluate_many(subsets):
            calls.append((name, len(subsets)))
            return [Outcome(s, Verdict.PASS) for s in subsets]

        return evaluate_many

    def asks_both(ask):
        ask["run"]({"a"})
        ask["again"]({"a"})
        return True

    assert in_lockstep([asks_both] * 3, {"run": oracle("run"), "again": oracle("again")})
    assert calls == [("run", 3), ("again", 3)]


# --- blocks_of, shared_pool_size ---------------------------------------------------


def test_blocks_are_even_in_order_and_never_more_than_asked():
    assert blocks_of(range(10), 4) == [[0, 1, 2], [3, 4], [5, 6, 7], [8, 9]]
    assert blocks_of("ab", 5) == [["a"], ["b"]]
    with pytest.raises(ValueError):
        blocks_of("ab", 0)


def test_a_stack_stays_in_one_block():
    stacks = {"b": "a", "c": "b", "y": "x"}
    for count in range(1, 6):
        blocks = blocks_of("abcdefxy", count, depends_on=stacks)
        assert sorted(i for b in blocks for i in b) == list("abcdefxy")
        for block in blocks:
            assert {"a", "b", "c"} <= set(block) or not {"a", "b", "c"} & set(block)
            assert {"x", "y"} <= set(block) or not {"x", "y"} & set(block)


def test_small_blocks_start_whole_when_there_are_many_items():
    rules = shared_pool_size(gallop, [12] * 16)
    assert rules[0](PoolState(total=12, remaining=12)) >= 12


# --- split_in_blocks -------------------------------------------------------------


@pytest.mark.parametrize("at_once", [1, 3, 8])
def test_every_culprit_is_found_and_every_run_counted(at_once):
    for world in _worlds(60):
        found = split_in_blocks(world.items, _many(world.oracle, at_once=at_once))
        assert set(found.culprits) == world.culprits
        assert set(found.cleared) == set(world.items) - world.culprits
        assert found.runs == world.runs and not found.error


def test_the_blocks_take_fewer_waits_than_splitting_one_at_a_time():
    waits = alone = runs = alone_runs = 0
    for world in _worlds(40, n=(100, 200), p=(0.02, 0.1)):
        found = split_in_blocks(world.items, _many(world.oracle, at_once=8))
        waits, runs = waits + found.rounds, runs + found.runs
        world.runs = 0
        one = split_culprits(world.items, world.oracle)
        alone, alone_runs = alone + one.rounds, alone_runs + one.runs
    assert waits < alone / 3
    assert runs < alone_runs * 1.15


def test_no_batch_is_larger_than_the_machines():
    world = World.random(120, 0.1, seed=4)
    batches = []
    split_in_blocks(world.items, _many(world.oracle, at_once=8, batches=batches), blocks=20)
    assert batches and max(map(len, batches)) <= 8


def test_one_set_at_a_time_is_one_block_the_plain_split():
    world = World.random(60, 0.1, seed=2)
    found = split_in_blocks(world.items, one_by_one(world.oracle))
    plain = split_culprits(world.items, World.random(60, 0.1, seed=2).oracle)
    assert found.culprits == plain.culprits and found.runs == plain.runs
    assert found.rounds == found.runs


@pytest.mark.parametrize("budget", [0, 1, 5, 17, 40])
def test_a_budget_of_runs_is_never_passed(budget):
    for world in _worlds(30, n=(20, 80), p=(0.05, 0.2)):
        found = split_in_blocks(
            world.items, _many(world.oracle, at_once=6), max_runs=budget
        )
        assert found.runs == world.runs <= budget
        assert set(found.culprits) <= world.culprits
        assert not set(found.cleared) & world.culprits
        if found.error:
            assert found.error == f"max_runs ({budget}) reached" and not found.errored


def test_a_budget_counts_the_runs_an_answer_says_it_took():
    world = World.random(80, 0.1, seed=6)

    def thrice(subset):
        outcome = world.oracle(subset)
        return SimpleNamespace(subset=subset, verdict=outcome.verdict, runs=3)

    for budget in (5, 10, 30):
        found = split_in_blocks(world.items, _many(thrice, at_once=8), max_runs=budget)
        assert found.runs <= budget + 2 and found.error


def test_a_set_not_run_is_not_reported_as_run():
    events = []
    for budget in (3, 10):
        world = World.random(120, 0.05, seed=3)
        found = split_in_blocks(
            world.items,
            _many(world.oracle, at_once=8),
            max_runs=budget,
            on_event=lambda name, payload: events.append((name, payload)),
        )
        told = [payload for name, payload in events if name == "split_run"]
        assert len(told) == found.runs == world.runs and found.error
        assert all(payload["verdict"] != "error" for payload in told)
        events.clear()


def test_a_block_that_passed_whole_counts_as_settled():
    seen = []

    def halves(state):
        seen.append(state)
        return max(1, state.remaining // 2)

    items = [f"i{k:02d}" for k in range(64)]
    world = World(items, culprits=frozenset({items[0]}))  # in the first block
    split_in_blocks(world.items, _many(world.oracle, at_once=4), pool_size=halves)
    # after the three clean blocks passed whole, the rule sees their 48 items settled
    assert seen[-1].total - seen[-1].remaining >= 48


def test_a_known_rate_does_not_run_each_block_whole_first():
    world = World.random(64, 0.3, seed=1)
    batches = []
    split_in_blocks(world.items, _many(world.oracle, at_once=4, batches=batches), p=0.3)
    assert all(len(subset) < 16 for subset in batches[0])


def test_no_other_batch_is_run_after_a_search_raised():
    asked = []

    def raises_after_its_answer(ask):
        ask["run"](frozenset("a"))
        raise KeyError("x")

    def confirms(ask):
        return ask["confirm"](frozenset("b"))

    oracles = {
        "run": _many(lambda s: True, at_once=2, batches=asked),
        "confirm": _many(lambda s: True, at_once=2, batches=asked),
    }
    with pytest.raises(KeyError):
        in_lockstep([raises_after_its_answer, confirms], oracles)
    assert asked == [[frozenset("a")]]


def test_the_pool_size_rule_sees_its_own_block():
    seen = []

    def halves(state):
        seen.append(state)
        return max(1, state.remaining // 2)

    world = World.random(64, 0.05, seed=2)
    found = split_in_blocks(world.items, _many(world.oracle, at_once=4), pool_size=halves)
    assert set(found.culprits) == world.culprits
    assert seen and all(state.remaining <= 16 for state in seen)
    assert all(state.total >= state.remaining for state in seen)


def test_an_error_ends_every_block():
    world = World.random(60, 0.0, seed=1)
    victim = world.items[40]

    def evaluate(subset):
        if victim in subset:
            return Outcome(subset, Verdict.ERROR, note="cannot build")
        return world.oracle(subset)

    found = split_in_blocks(world.items, _many(evaluate, at_once=6))
    assert found.errored and found.error == "cannot build"
    assert victim not in found.cleared


def test_an_item_that_needs_a_culprit_is_not_run():
    items = [f"c{i:02d}" for i in range(30)]
    needs = {"c06": "c05", "c07": "c06"}
    asked = []

    def evaluate(subset):
        asked.append(subset)
        return Outcome(subset, Verdict.FAIL if "c05" in subset else Verdict.PASS)

    found = split_in_blocks(items, _many(evaluate, at_once=4), depends_on=needs)
    assert found.culprits == ["c05"] and sorted(found.blocked) == ["c06", "c07"]
    assert not any("c06" in s and "c05" not in s for s in asked)


def test_a_culprit_that_does_not_fail_again_is_not_believed():
    items = [f"c{i:02d}" for i in range(24)]
    again = one_by_one(as_oracle(lambda s: True))  # every rerun passes
    evaluate = as_oracle(lambda s: "c03" not in s)
    found = split_in_blocks(items, _many(evaluate, at_once=4), confirm_many=again)
    assert found.culprits == []
    assert any("c03" in doubted for doubted in found.refuted + found.unexplained)
    assert "c03" not in found.cleared


def test_a_pair_is_never_blamed_on_one_of_its_items():
    items = [f"c{i:02d}" for i in range(16)]
    for pair in ({"c01", "c02"}, {"c01", "c14"}):
        evaluate = as_oracle(lambda s, pair=pair: not pair <= s)
        found = split_in_blocks(items, _many(evaluate, at_once=4))
        assert not found.culprits and not found.error


# --- inside the search, and localize ---------------------------------------------


def test_the_search_hands_block_split_its_batch():
    world = World.random(120, 0.1, seed=8)
    batches = []
    state = find_maximal_good_sets(
        world.items,
        world.oracle,
        evaluate_many=_many(world.oracle, at_once=8, batches=batches),
        split=block_split,
        max_sets=1,
    )
    assert {next(iter(c)) for c in state.conflicts} == world.culprits
    assert state.rounds < state.evaluations / 3


def test_localize_finds_culprits_and_interactions_across_blocks():
    for world in _worlds(30, n=(10, 60), p=(0.05, 0.1)):
        world.interactions = [frozenset({world.items[0], world.items[-1]})]
        world.culprits -= world.interactions[0]
        found = localize(
            world.items,
            world.oracle,
            strategy="blocks",
            evaluate_many=_many(world.oracle, at_once=4),
        )
        assert set().union(*found.culprits or [set()]) == world.culprits
        assert found.interactions == world.interactions or not found.exhausted


def test_localize_refuses_clusters_with_blocks():
    with pytest.raises(ValueError, match="clusters"):
        localize("ab", as_oracle(lambda s: True), strategy="blocks", clusters=["ab"])
