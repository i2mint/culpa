"""Splitting inside the conflict search, and splitting with prerequisites."""

import random
import time
from dataclasses import dataclass
from functools import partial
from itertools import combinations
from pathlib import Path

import pytest

from culpa import Outcome, Verdict, World, in_threads, localize, split_culprits
from culpa.base import as_oracle
from culpa.localize import cached
from culpa.prereq import ancestors, close_down, descendants
from culpa.search import SHRINKS, find_maximal_good_sets, quickxplain


def _stacked(seed, n=8, p=0.3, pair_rate=0.05, share=0.5):
    """A small world, and a random ``child -> parent`` forest over it."""
    w, rng = World.random(n, p, pair_rate=pair_rate, seed=seed), random.Random(seed)
    order = rng.sample(w.items, n)
    links = (i for i in range(1, n) if rng.random() < share)
    return w, {order[i]: order[rng.randrange(i)] for i in links}


def _growing_world():
    """Dropping i00 drops what needs it. Growing back needs several steps.

    Growing back all at once fails on a conflict not seen yet, which used to end the
    search with {i07}.
    """
    items = [f"i0{k}" for k in range(8)]
    pairs = [{f"i0{a}", f"i0{b}"} for a, b in "04 06 12 13 14 27 53 45 64".split()]
    w = World(items=items, culprits=frozenset(), interactions=[*map(frozenset, pairs)])
    return w, {"i05": "i00", "i01": "i00", "i06": "i02", "i04": "i05"}


def _maximal_closed_good_sets(w, parents):
    subsets = (
        frozenset(c)
        for k in range(len(w.items), -1, -1)
        for c in combinations(w.items, k)
    )
    out = []
    for s in subsets:
        if close_down(s, parents) == s and not w.truly_fails(s):
            if not any(s < bigger for bigger in out):
                out.append(s)
    return set(out)


@pytest.mark.parametrize("pool_size", ["estimated", "zigzag"])
@pytest.mark.parametrize("split_after", [0, 1])
@pytest.mark.parametrize("hinted", [False, True])
def test_the_search_finds_the_same_sets_when_it_splits(pool_size, split_after, hinted):
    split = partial(split_culprits, pool_size=pool_size)
    for seed in range(40):
        w, parents = _stacked(seed)
        rng = random.Random(seed)

        def ev(s):
            assert close_down(s, parents) == s  # never a set without what it needs
            return w.oracle(s)

        def some(outcome, s):  # a hint that may be wrong, empty or foreign
            return rng.sample(sorted(s), rng.randint(0, len(s))) + ["elsewhere"]

        state = find_maximal_good_sets(
            w.items,
            cached(ev),
            depends_on=parents,
            split=split,
            split_after=split_after,
            suspects=some if hinted else None,
        )
        assert state.exhausted
        assert set(state.maximal_good_sets) == _maximal_closed_good_sets(w, parents)


def _mean_runs(*, n, p, split, worlds=40, **kwargs):
    total = 0
    for seed in range(worlds):
        w = World.random(n, p, seed=seed)
        state = find_maximal_good_sets(
            w.items,
            cached(w.oracle),
            split=split,
            max_sets=1,
            **{name: make(w) for name, make in kwargs.items()},
        )
        total += state.evaluations
    return total / worlds


def test_splitting_pays_when_much_is_broken_and_costs_little_otherwise():
    many = {"n": 30, "p": 0.3}
    assert _mean_runs(split=split_culprits, **many) < 0.7 * _mean_runs(
        split=None, **many
    )
    few = {"n": 30, "p": 0.02}
    assert _mean_runs(split=split_culprits, **few) < 0.5 + _mean_runs(split=None, **few)


@pytest.mark.parametrize(
    "clue",
    [
        {"suspects": lambda w: lambda outcome, s: s & w.culprits},
        {"narrow": lambda w: lambda outcome, s: w.oracle},
    ],
)
def test_a_failure_that_gives_a_clue_is_not_split(clue):
    def refuse(*args, **kwargs):
        raise AssertionError("split")

    assert _mean_runs(n=30, p=0.1, split=refuse, worlds=15, **clue) > 1


def test_the_search_splits_once_and_after_as_many_culprits_as_asked():
    w = World.random(30, 0.3, seed=1)
    for after in (0, 1, 3):
        calls, conflicts = [], []

        def split(items, *args, **kwargs):
            calls.append(len(conflicts))
            return split_culprits(items, *args, **kwargs)

        find_maximal_good_sets(
            w.items,
            cached(w.oracle),
            split=split,
            split_after=after,
            max_sets=1,
            on_event=lambda name, e: name == "conflict" and conflicts.append(e),
        )
        assert calls == [after]
        assert len(conflicts) == len(w.culprits)


def test_an_error_while_splitting_loses_no_culprit():
    for stop in range(1, 40):
        w, ran = World.random(20, 0.3, seed=3), []

        def ev(s):
            ran.append(s)
            if len(ran) == stop:
                return Outcome(s, Verdict.ERROR, note="gone")
            return w.oracle(s)

        found = []
        state = find_maximal_good_sets(
            w.items,
            cached(ev),
            split=split_culprits,
            split_after=0,
            max_sets=1,
            on_event=lambda name, e: name == "conflict" and found.append(e["subset"]),
        )
        assert sorted(found) == sorted(tuple(c) for c in state.conflicts)
        assert all(w.truly_fails(c) for c in state.conflicts)
        alone = {s for s in ran[: stop - 1] if len(s) == 1 and w.truly_fails(s)}
        assert alone <= set(state.conflicts)
        assert state.error == ("gone" if len(ran) >= stop else "")


def test_a_split_keeps_to_the_budget_of_the_search():
    w = World.random(40, 0.3, seed=2)
    whole = find_maximal_good_sets(
        w.items, cached(w.oracle), split=split_culprits, split_after=0, max_sets=1
    )
    for budget in range(1, whole.evaluations, 5):
        state = find_maximal_good_sets(
            w.items,
            cached(w.oracle),
            split=split_culprits,
            split_after=0,
            max_sets=1,
            max_evaluations=budget,
        )
        assert state.evaluations == budget and not state.exhausted
        assert state.stopped_because == f"max_evaluations ({budget}) reached"
    late = find_maximal_good_sets(
        w.items, w.oracle, split=split_culprits, max_seconds=0
    )
    assert late.evaluations == 0 and "max_seconds" in late.stopped_because


def test_a_culprit_that_does_not_reproduce_is_a_suspected_flake():
    first = iter([False, False])  # the whole set, then 'a' alone; good ever after
    ev = as_oracle(lambda s: next(first, True))
    state = find_maximal_good_sets(
        "ab", cached(ev), split=split_culprits, split_after=0, confirm=ev
    )
    assert state.suspected_flakes == [frozenset("a")]
    assert state.maximal_good_sets == [frozenset("ab")]


# --- Prerequisites ------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs", [{}, {"p": 0.3}, {"pool_size": "gallop"}, {"risk": 1}]
)
def test_splitting_with_prerequisites_settles_every_item(kwargs):
    for seed in range(60):
        w, parents = _stacked(seed, n=14, pair_rate=0)
        if "risk" in kwargs:
            rng = random.Random(seed)
            kwargs = {"risk": {i: rng.random() for i in w.items}}
        ran = []

        def ev(s):
            assert close_down(s, parents) == s
            ran.append(s)
            return w.oracle(s)

        found = split_culprits(w.items, ev, depends_on=parents, **kwargs)
        above = {d for c in w.culprits for d in descendants(c, parents)}
        assert set(found.culprits) == w.culprits - above
        assert set(found.blocked) == above
        assert set(found.cleared) == set(w.items) - w.culprits - above
        assert not found.unexplained
        # What needs a culprit runs only in a pool that held them both.
        for s in ran:
            if len(s) == 1:
                assert not s & above


def test_an_interaction_with_a_prerequisite_is_reported_whole():
    pair = {"a", "c"}
    ev = as_oracle(lambda s: not pair <= s)
    found = split_culprits("abc", ev, depends_on={"b": "a"}, pool_size=lambda state: 3)
    assert not found.culprits
    assert found.unexplained and pair <= found.unexplained[0]


def test_splitting_pays_with_prerequisites_too():
    def runs(strategy):
        total = 0
        for seed in range(15):
            w, parents = _stacked(seed, n=80, p=0.1, pair_rate=0)
            total += localize(
                w.items, w.oracle, depends_on=parents, strategy=strategy
            ).runs
        return total

    assert runs("split") < 0.8 * runs("conflicts")


def test_the_kept_set_is_maximal_with_prerequisites():
    w, parents = _growing_world()
    items = w.items
    for strategy in ("split", "conflicts"):
        found = localize(items, w.oracle, depends_on=parents, strategy=strategy)
        assert found.kept in _maximal_closed_good_sets(w, parents)
        for max_runs in range(found.runs):
            cut = localize(
                items,
                w.oracle,
                depends_on=parents,
                strategy=strategy,
                max_runs=max_runs,
            )
            if cut.exhausted:
                assert cut.kept in _maximal_closed_good_sets(w, parents)


# --- Suspects -----------------------------------------------------------------------


@pytest.mark.parametrize("named_by", ["outcome", "function"])
def test_splitting_tests_the_implicated_items_first(named_by):
    ran = []

    def ev(s):
        ran.append(s)
        failed = "g" in s
        named = {"g"} if named_by == "outcome" and failed else ()
        return Outcome(s, Verdict.FAIL if failed else Verdict.PASS, suspects=named)

    found = split_culprits(
        "abcdefgh",
        ev,
        pool_size=lambda state: state.remaining,
        suspects=(lambda outcome, s: "g") if named_by == "function" else None,
    )
    assert found.culprits == ["g"]
    assert ran == [frozenset("abcdefgh"), frozenset("g"), frozenset("abcdefh")]


def test_splitting_with_wrong_hints_and_prerequisites_blames_the_right_items():
    for seed in range(60):
        w, parents = _stacked(seed, n=14, pair_rate=0)
        rng = random.Random(seed)
        found = split_culprits(
            w.items,
            w.oracle,
            depends_on=parents,
            suspects=lambda outcome, s: rng.sample(sorted(s), 1),
            pool_size=lambda state: 5,
        )
        above = {d for c in w.culprits for d in descendants(c, parents)}
        assert set(found.culprits) == w.culprits - above


@pytest.mark.parametrize("items", ["abc", "abcde"])
def test_a_prerequisite_cleared_earlier_is_part_of_the_unexplained_set(items):
    pair = {"a", "c"}  # 'a' is cleared before the pool that fails because of it
    found = split_culprits(
        items,
        as_oracle(lambda s: not pair <= s),
        depends_on={"b": "a"},
        pool_size=lambda state: 1 if state.remaining == state.total else 4,
    )
    assert not found.culprits
    assert found.unexplained == [frozenset("abc")]
    assert not found.unexplained[0] & set(found.cleared)


def test_a_risky_item_is_tested_alone_after_what_it_needs():
    ran, states = [], []
    found = split_culprits(
        "cdhp",
        as_oracle(lambda s: ran.append("".join(sorted(s))) or "h" not in s),
        depends_on={"h": "p", "d": "h"},
        risk={"h": 0.9},
        pool_size=lambda state: states.append(state) or state.remaining,
    )
    assert ran == ["p", "hp", "c"]
    assert found.culprits == ["h"] and found.blocked == ["d"]
    # 'd' can no longer be tested: it leaves the count of items to settle.
    assert [(s.total, s.remaining) for s in states] == [(3, 3), (2, 1)]


def test_a_failing_half_can_point_further():
    ran = []

    def ev(s):
        ran.append("".join(sorted(s)))
        named = {8: "efgh", 4: "h"}.get(len(s), "")
        verdict = Verdict.FAIL if "h" in s else Verdict.PASS
        return Outcome(s, verdict, suspects=frozenset(named))

    split_culprits("abcdefgh", ev, pool_size=lambda state: state.remaining)
    assert ran[:3] == ["abcdefgh", "efgh", "h"]


def test_an_outcome_that_names_every_item_leaves_the_question_to_suspects():
    ran = []

    def ev(s):
        ran.append(s)
        return Outcome(s, Verdict.FAIL if "g" in s else Verdict.PASS, suspects=s)

    everything = lambda state: state.remaining  # noqa: E731
    split_culprits("abcdefgh", ev, pool_size=everything, suspects=lambda o, s: "g")
    assert ran[1] == frozenset("g")


def test_a_split_happens_once_and_is_told_what_the_search_knows():
    calls = []

    def split(items, evaluate, **kwargs):
        calls.append(kwargs)
        return split_culprits(items, evaluate, **kwargs)

    def everything(outcome, s):  # names every item: no clue, so the search may split
        return s

    for seed in range(20):
        calls.clear()
        w, parents = _stacked(seed, pair_rate=0.2)
        find_maximal_good_sets(
            w.items,
            cached(w.oracle),
            depends_on=parents,
            split=split,
            split_after=0,
            suspects=everything,
        )
        assert len(calls) == (1 if w.culprits or w.interactions else 0)
        for kwargs in calls:
            assert kwargs["depends_on"] == parents
            assert kwargs["suspects"] is everything


def test_a_set_that_may_still_grow_is_not_called_maximal():
    w, parents = _growing_world()
    maximal = _maximal_closed_good_sets(w, parents)
    whole = find_maximal_good_sets(
        w.items, cached(w.oracle), depends_on=parents, max_sets=1
    )
    assert whole.maximality_proven and set(whole.maximal_good_sets) <= maximal
    unproven = {True: 0, False: 0}
    for stop in range(1, whole.evaluations + 1):
        for by_error in unproven:
            ran = []

            def ev(s):
                ran.append(s)
                if by_error and len(ran) == stop:
                    return Outcome(s, Verdict.ERROR)
                return w.oracle(s)

            state = find_maximal_good_sets(
                w.items,
                cached(ev),
                depends_on=parents,
                max_sets=1,
                max_evaluations=None if by_error else stop,
            )
            if state.maximality_proven:
                assert set(state.maximal_good_sets) <= maximal
            unproven[by_error] += not state.maximality_proven
    assert all(unproven.values())  # the case does occur, both ways


def test_a_growth_nothing_explains_ends_with_what_passed():
    w, parents = _growing_world()

    def shrink(evaluate, candidates, **kwargs):
        # Finds nothing once a good set was seen: as an oracle that wavers would.
        return frozenset() if good else quickxplain(evaluate, candidates, **kwargs)

    good = []

    def ev(s):
        outcome = w.oracle(s)
        if outcome.ok:
            good.extend([s] if s == {"i07"} else [])
        return outcome

    state = find_maximal_good_sets(
        w.items, cached(ev), depends_on=parents, max_sets=1, shrink=shrink
    )
    assert state.maximal_good_sets == [frozenset({"i07"})]
    assert not state.maximality_proven


def test_a_flake_next_to_a_culprit_is_reported_with_the_split_events():
    alone = iter([False])  # 'a' fails once; 'c' always; 'd' and 'e' only together
    events = []

    def fails(s):
        return "c" in s or {"d", "e"} <= s or (s == {"a"} and not next(alone, True))

    ev = as_oracle(lambda s: not fails(s))
    state = find_maximal_good_sets(
        "abcde",
        cached(ev),
        split=partial(
            split_culprits, pool_size=lambda state: 1 + 9 * bool(state.culprits)
        ),
        split_after=0,
        confirm=ev,
        max_sets=1,
        max_seconds=1000,
        on_event=lambda name, e: events.append((name, e.get("subset"))),
    )
    assert state.suspected_flakes == [frozenset("a")]
    assert events.count(("flake", ("a",))) == 1
    assert events.count(("conflict", ("c",))) == 1
    assert ("unexplained", ("d", "e")) in events
    assert not {name for name, _ in events} & {"split_run", "culprit"}


def test_a_split_gets_the_time_that_is_left():
    left = []

    def split(items, evaluate, **kwargs):
        left.append(kwargs["max_seconds"])
        return split_culprits(items, evaluate, **kwargs)

    # Longer than a tick of the coarsest clock (16 ms, on Windows).
    ev = as_oracle(lambda s: time.sleep(0.05) or "a" not in s)
    find_maximal_good_sets("ab", ev, split=split, split_after=0, max_seconds=1000)
    assert 0 < left[0] < 1000


@pytest.mark.parametrize("extra", [{}, {"clusters": ["abc", "de"]}])
def test_localize_runs_only_closed_sets_and_nothing_known_to_fail(extra):
    parents, ran = {"b": "a", "e": "d", "c": "b"}, []

    def ev(s):
        assert close_down(s, parents) == s
        ran.append(s)
        return not s & {"a", "e"}

    found = localize("abcdef", ev, depends_on=parents, known_culprits=["a"], **extra)
    assert found.kept == {"d", "f"}
    assert ran and not any("a" in s for s in ran)


@dataclass(frozen=True, order=True)
class _Change:
    repo: str
    number: int

    def __str__(self):  # not unique
        return f"#{self.number}"


def test_items_that_print_alike_are_told_apart():
    items = [_Change(repo, n) for repo in "ab" for n in range(4)]
    broken = {_Change("a", 2), _Change("a", 3)}
    state = find_maximal_good_sets(
        items,
        cached(as_oracle(lambda s: not s & broken)),
        split=split_culprits,
        split_after=0,
    )
    assert state.maximal_good_sets == [frozenset(items) - broken]


def test_a_split_needs_no_events_to_be_heard():
    def quiet(items, evaluate, *, on_event, **kwargs):
        return split_culprits(items, evaluate, **kwargs)

    w = World.random(20, 0.3, seed=3)
    runs = [
        find_maximal_good_sets(
            w.items, cached(w.oracle), split=split, split_after=0, max_sets=1
        ).evaluations
        for split in (quiet, split_culprits)
    ]
    assert runs[0] == runs[1]


def test_an_error_while_splitting_loses_no_suspected_flake():
    ran = []

    def ev(s):
        ran.append(s)
        if len(ran) == 6:
            return Outcome(s, Verdict.ERROR, note="gone")
        failed = "c" in s or (s == {"a"} and ran.count(s) == 1)
        return Outcome(s, Verdict.FAIL if failed else Verdict.PASS)

    state = find_maximal_good_sets(
        "abcdef",
        cached(ev),
        split=partial(split_culprits, pool_size=lambda state: 1),
        split_after=0,
        confirm=ev,
    )
    assert state.error == "gone" and state.suspected_flakes == [frozenset("a")]


def test_only_items_found_failing_alone_count_towards_a_split():
    calls = []

    def split(items, evaluate, **kwargs):
        calls.append(items)
        return split_culprits(items, evaluate, **kwargs)

    pairs = [{"a", "b"}, {"c", "d"}, {"e", "f"}]
    ev = as_oracle(lambda s: not any(pair <= s for pair in pairs) and "z" not in s)
    find_maximal_good_sets(
        "abcdefz", cached(ev), split=split, known_conflicts=[frozenset("z")]
    )
    assert not calls


def test_growing_back_survives_an_error_a_flake_and_a_spent_budget():
    w, parents = _growing_world()
    maximal = _maximal_closed_good_sets(w, parents)
    search = partial(find_maximal_good_sets, w.items, depends_on=parents, max_sets=1)
    grown = []  # the sets run after {i07} passed: attempts to grow it

    def ev(s, spoil=None):
        if passed and len(s) > 1:
            grown.append(s)
            if spoil is not None and len(grown) == 1:
                return Outcome(s, spoil, note="gone")
        if s == {"i07"}:
            passed.append(s)
        return w.oracle(s)

    passed = []
    state = search(cached(partial(ev, spoil=Verdict.ERROR)))
    assert state.error and state.maximal_good_sets == [frozenset({"i07"})]

    # Every failure is confirmed; one that passes the second time was a flake.
    once = set()

    def flaky(s):
        failed = w.truly_fails(s) or (
            s not in once and s == {"i00", "i01", "i05", "i07"}
        )
        once.add(s)
        return Outcome(s, Verdict.FAIL if failed else Verdict.PASS)

    whole = search(cached(flaky), confirm=flaky)
    assert set(whole.maximal_good_sets) <= maximal and whole.suspected_flakes
    for budget in range(whole.evaluations):
        once.clear()
        cut = search(cached(flaky), confirm=flaky, max_evaluations=budget)
        assert not cut.maximality_proven or set(cut.maximal_good_sets) <= maximal


def test_a_hint_that_needs_the_whole_pool_falls_back_to_halving():
    found = split_culprits(
        "ab",
        as_oracle(lambda s: "b" not in s),
        depends_on={"b": "a"},
        suspects=lambda outcome, s: "b",  # and 'b' cannot run without 'a'
        pool_size=lambda state: 2,
        max_runs=9,
    )
    assert found.culprits == ["b"] and found.cleared == ["a"] and not found.error


@pytest.mark.parametrize("spoilt", ["narrowed", "confirming"])
def test_an_error_met_only_by_narrowing_does_not_end_the_search(spoilt):
    """Narrowing tries sets the plain search never runs; one may not be runnable."""
    items, bad, events = "abcdefgh", {"b", "g"}, []

    def verdict(subset):
        return Outcome(subset, Verdict.FAIL if bad <= subset else Verdict.PASS)

    def gone(subset):
        return Outcome(subset, Verdict.ERROR, note="gone")

    plain = set()

    def recorded(subset):
        plain.add(subset)
        return verdict(subset)

    truth = find_maximal_good_sets(items, recorded)
    assert truth.exhausted

    def narrowed(subset):
        if spoilt == "narrowed" and 0 < len(subset) < len(items):
            return gone(subset)
        # A check that takes "a" for a culprit leads to sets of its own to confirm.
        return Outcome(subset, Verdict.FAIL if bad | {"a"} <= subset else Verdict.PASS)

    def full(subset):
        return verdict(subset) if subset in plain else gone(subset)

    state = find_maximal_good_sets(
        items,
        full if spoilt == "confirming" else verdict,
        narrow=lambda outcome, subset: narrowed,
        on_event=lambda name, payload: events.append(name),
    )
    assert "narrowing_aborted" in events
    assert not state.error and state.exhausted
    assert state.conflicts == truth.conflicts
    assert set(state.maximal_good_sets) == set(truth.maximal_good_sets)


def test_an_error_the_full_check_meets_too_still_ends_the_search():
    def broken(subset):
        failed = len(subset) in (0, 8)
        return Outcome(
            subset, Verdict.ERROR if not failed else Verdict.FAIL, note="gone"
        )

    state = find_maximal_good_sets(
        "abcdefgh", broken, narrow=lambda outcome, subset: broken
    )
    assert state.error == "gone" and not state.conflicts and not state.exhausted


# --- blame with prerequisites, items of mixed types ---------------------------------


@pytest.mark.parametrize("risk", [None, {"c": 0.2}])
@pytest.mark.parametrize("strategy", ["conflicts", "split", "two-round"])
def test_an_item_is_not_blamed_for_the_one_it_needs(strategy, risk):
    """i2mint/culpa#17: ``c`` is run with ``b``, which fails alone."""

    def without_b(subset):
        return "b" not in subset

    needs = {"c": "b"}
    asked = dict(depends_on=needs, strategy=strategy, risk=risk)
    assert localize("abc", without_b, **asked).culprits == [frozenset("b")]
    found = localize("abcd", without_b, known_conflicts=["ad"], **asked)
    assert found.culprits == [frozenset("b")]


@pytest.mark.parametrize("hinted", [False, True])
@pytest.mark.parametrize("shrink", ["quickxplain", "halve", "linear"])
def test_every_blamed_item_fails_where_its_prerequisites_pass(shrink, hinted):
    rng = random.Random(4)
    items = "abcdefgh"
    for _ in range(150):
        needs = {
            item: rng.choice(items[:k])
            for k, item in enumerate(items)
            if k and rng.random() < 0.5
        }
        world = World(
            items,
            interactions=[
                frozenset(rng.sample(items, rng.choice([1, 1, 2, 3]))) for _ in "123"
            ],
        )

        def last_ones(outcome, subset):  # a clue that names no prerequisite
            return frozenset(sorted(subset)[-3:])

        state = find_maximal_good_sets(
            items,
            world.oracle,
            depends_on=needs,
            shrink=SHRINKS[shrink],
            suspects=last_ones if hinted else None,
        )
        for conflict in state.conflicts:
            for item in conflict:
                rest = close_down(conflict - {item} | ancestors(item, needs), needs)
                assert item in rest or not world.truly_fails(rest)


@pytest.mark.parametrize("shrink", sorted(set(SHRINKS) - {"picire"}))
def test_a_narrowed_check_does_not_blame_an_item_for_the_one_it_needs(shrink):
    """The run stops at the test ``c`` adds, so the narrowed check runs only that one."""

    def full(subset):
        return Outcome(subset, _verdict("b" not in subset))

    def only_the_test_of_c(subset):
        return Outcome(subset, _verdict(not {"b", "c"} <= subset))

    state = find_maximal_good_sets(
        "abcd",
        full,
        depends_on={"c": "b"},
        shrink=SHRINKS[shrink],
        narrow=lambda *_: only_the_test_of_c,
    )
    assert state.conflicts == [frozenset("b")] and state.exhausted


def test_a_shrink_by_risk_costs_nothing_more_with_prerequisites():
    """It puts prerequisites first by itself: its answer is not shrunk again."""
    items = [f"i{k:02}" for k in range(24)]
    needs = dict(zip(items[1:], items))
    seen = []

    def without_the_last(subset):
        seen.append(subset)
        return items[-1] not in subset

    asked = dict(depends_on=needs, strategy="conflicts", use_cache=False)
    localize(items, without_the_last, **asked)
    plain, seen[:] = len(seen), []
    localize(items, without_the_last, risk={items[3]: 0.1}, **asked)
    assert len(seen) == plain


@pytest.mark.parametrize("bad", [{None, "c"}, {None}])
def test_none_is_an_item_like_any_other(bad):
    items = [None, "a", "b", "c"]
    for strategy in ("conflicts", "split", "two-round"):
        found = localize(
            items,
            lambda s: not bad <= s,
            depends_on={"b": "a"},
            strategy=strategy,
        )
        assert found.conflicts == [frozenset(bad)], strategy


def test_items_of_mixed_types_are_searched():
    """i2mint/culpa#15: the shrink sorted them as they are."""
    items = [1, "a", 2, "b", (3, "c")]
    bad = [frozenset({1, "a"}), frozenset({"b"})]

    def verdict(subset):
        return not any(conflict <= subset for conflict in bad)

    for needs in (None, {"b": 2}):
        found = localize(items, verdict, all_conflicts=True, depends_on=needs)
        assert found.culprits == [frozenset("b")] and found.interactions == bad[:1]
        assert found.conflicts_complete
    everything = find_maximal_good_sets(
        items, lambda s: Outcome(s, _verdict(verdict(s)))
    )
    assert len(everything.maximal_good_sets) == 2


def test_a_narrowed_check_that_cannot_run_does_not_stop_the_split():
    """i2mint/culpa#15: it counted as a clue at each failure."""
    items = [f"i{k:02}" for k in range(30)]
    bad = frozenset(items[::5] + items[1::5])

    def full(subset):
        return Outcome(subset, _verdict(not subset & bad))

    def gone(subset):
        return Outcome(subset, Verdict.ERROR, note="gone")

    asked = dict(split=split_culprits, max_sets=1)
    plain = find_maximal_good_sets(items, full, **asked)
    state = find_maximal_good_sets(items, full, narrow=lambda *_: gone, **asked)
    assert state.conflicts and set(state.conflicts) == set(plain.conflicts)
    assert state.evaluations - state.narrowed_evaluations <= plain.evaluations + 2


def test_a_narrowed_check_that_fails_to_run_once_is_tried_again():
    """Splitting costs full runs: one broken narrowed run is no reason for it."""
    items = [f"i{k:02}" for k in range(60)]
    bad = frozenset(items[7::15])
    calls = []

    def full(subset):
        return Outcome(subset, _verdict(not subset & bad))

    def narrowed(subset):
        calls.append(subset)
        if len(calls) == 1:
            return Outcome(subset, Verdict.ERROR, note="gone")
        return full(subset)

    def full_runs(**options):
        state = find_maximal_good_sets(
            items, full, narrow=lambda *_: narrowed, max_sets=1, **options
        )
        assert set(state.conflicts) == {frozenset({i}) for i in bad}
        return state.evaluations - state.narrowed_evaluations

    alone = full_runs()
    calls.clear()
    assert full_runs(split=split_culprits) == alone


def _verdict(passed):
    return Verdict.PASS if passed else Verdict.FAIL


def test_the_search_takes_true_and_false_for_answers():
    """As ``localize`` does, for every oracle it is given: the README's example."""
    w = World(items=list("abcdef"), interactions=[frozenset("ac"), frozenset("bef")])
    asked = {}

    def says(name):
        def answer(s):
            asked[name] = asked.get(name, 0) + 1
            return not w.truly_fails(s)

        return answer

    given = {
        "evaluate_many": lambda sets: [says("many")(s) for s in sets],
        "at_once": 3,
        "confirm": says("confirm"),
        "split": split_culprits,
        "split_after": 0,
    }
    state = find_maximal_good_sets(w.items, says("one"), **given)
    assert state.exhausted and set(asked) == {"one", "many", "confirm"}
    assert set(state.maximal_good_sets) == _maximal_closed_good_sets(w, {})
    narrowed = find_maximal_good_sets(
        w.items, says("one"), narrow=lambda result, candidate: says("narrow")
    )
    assert asked["narrow"] and narrowed.maximal_good_sets == state.maximal_good_sets

    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    (example,) = (
        block.split("```")[0]
        for block in readme.split("```python\n")[1:]
        if "import find_maximal_good_sets" in block
    )
    names = {"items": w.items, "evaluate": says("one"), "in_threads": in_threads}
    exec(example, names)
    assert set(names["state"].maximal_good_sets) == set(state.maximal_good_sets)


def test_a_search_cut_while_it_grows_a_good_set_does_not_call_it_the_cheapest():
    """Dropping "a" drops "x" too, which costs more than the conflicts asked for."""
    w = World(items=list("aqsx"), interactions=[*map(frozenset, ["aq", "sx", "qs"])])
    cost = {"a": 1, "s": 1, "q": 3, "x": 5}
    search = partial(
        find_maximal_good_sets,
        w.items,
        w.oracle,
        depends_on={"x": "a"},
        weight=cost.get,
        known_conflicts=w.interactions[:2],
        finish_shrink=False,
    )
    whole = search()
    assert whole.exhausted and frozenset("ax") in whole.maximal_good_sets  # drops 4
    proven = {}
    for stop in range(1, whole.evaluations + 1):
        cut = search(max_evaluations=stop)
        if cut.maximal_good_sets:
            proven[stop] = cut.cheapest_proven
            found = frozenset("ax") in cut.maximal_good_sets
            assert found or not cut.cheapest_proven, stop
    assert proven[2] is False  # {"q"} passed, {"q", "s"} failed, and no run was left


def test_an_oracle_handed_back_by_narrow_is_not_counted_as_a_cheaper_one():
    w = World(items=list("abcdefgh"), interactions=[frozenset("ag")])

    def evaluate(s):
        return not w.truly_fails(s)

    def confirm(s):
        return not w.truly_fails(s)

    search = partial(find_maximal_good_sets, w.items, evaluate, confirm=confirm)
    for oracle, is_cheaper in [(evaluate, 0), (confirm, 0), (lambda s: evaluate(s), 1)]:
        state = search(narrow=lambda result, candidate: oracle)
        assert state.exhausted and bool(state.narrowed_evaluations) == is_cheaper


def test_the_cheapest_stays_proven_when_a_dearer_set_is_found_after_it():
    w = World(items=list("aqsx"), interactions=[*map(frozenset, ["aq", "sx", "qs"])])
    state = find_maximal_good_sets(
        w.items,
        w.oracle,
        depends_on={"x": "a"},  # dropping "a" and "s" drops "x" too
        weight={"a": 2, "s": 1, "q": 1, "x": 5}.get,
        known_conflicts=w.interactions,
        max_evaluations=2,
    )
    assert state.maximal_good_sets == [frozenset("ax"), frozenset("q")]
    assert state.cheapest_proven and not state.exhausted
