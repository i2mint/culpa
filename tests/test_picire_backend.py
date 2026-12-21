"""The optional picire shrink backend: same answers as culpa's own shrinks, and a clear error when absent."""

import builtins
import random

import pytest

from culpa import Outcome, Verdict
from culpa.search import SHRINKS, find_maximal_good_sets, quickxplain


def _world(n, culprit_size, seed):
    rnd = random.Random(seed)
    culprit = frozenset(rnd.sample(range(n), culprit_size))

    def evaluate(subset):
        subset = frozenset(subset)
        return Outcome(subset, Verdict.FAIL if culprit <= subset else Verdict.PASS)

    return list(range(n)), culprit, evaluate


def test_picire_is_registered_by_name_without_importing_it():
    assert callable(SHRINKS["picire"])


def test_missing_picire_says_how_to_install(monkeypatch):
    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "picire":
            raise ImportError("no picire")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    from culpa.picire_backend import picire_shrink

    with pytest.raises(ImportError, match=r"culpa\[picire\]"):
        picire_shrink()


@pytest.mark.parametrize("seed", range(10))
@pytest.mark.parametrize("size", [1, 2, 3])
def test_finds_the_same_minimal_conflict_as_quickxplain(seed, size):
    pytest.importorskip("picire")
    items, culprit, evaluate = _world(24, size, seed)
    assert SHRINKS["picire"](evaluate, items) == culprit == quickxplain(evaluate, items)


def test_background_is_always_present():
    pytest.importorskip("picire")
    from culpa.picire_backend import picire_shrink

    seen = []

    def evaluate(subset):
        seen.append(frozenset(subset))
        return Outcome(frozenset(subset), Verdict.FAIL if {0, 9} <= set(subset) else Verdict.PASS)

    got = picire_shrink()(evaluate, [1, 2, 3, 9, 4], background=frozenset({0}))
    assert got == {9}
    assert all(0 in s for s in seen)


def test_plugs_into_the_search():
    pytest.importorskip("picire")
    from culpa.picire_backend import picire_shrink

    items, culprit, evaluate = _world(16, 2, 3)
    result = find_maximal_good_sets(items, evaluate, shrink=picire_shrink())
    assert culprit in result.conflicts


def test_empty_and_passing_candidates_behave_like_quickxplain():
    pytest.importorskip("picire")
    items, culprit, evaluate = _world(12, 2, 1)
    shrink = SHRINKS["picire"]
    assert shrink(evaluate, []) == frozenset() == quickxplain(evaluate, [])
    passing = [i for i in items if i not in culprit]
    assert shrink(evaluate, passing) == quickxplain(evaluate, passing)


def test_a_wrong_suspects_hint_still_finds_the_real_conflict():
    pytest.importorskip("picire")
    from culpa.picire_backend import picire_shrink

    items, culprit, evaluate = _world(12, 2, 4)
    wrong = frozenset(sorted(set(items) - culprit)[:2])
    result = find_maximal_good_sets(
        items, evaluate, shrink=picire_shrink(), suspects=lambda outcome, candidate: wrong
    )
    assert culprit in result.conflicts


def test_an_error_verdict_aborts_the_search_cleanly():
    pytest.importorskip("picire")
    from culpa.picire_backend import picire_shrink

    def evaluate(subset):
        subset = frozenset(subset)
        if {1, 2} <= subset:
            return Outcome(subset, Verdict.FAIL)
        return Outcome(subset, Verdict.ERROR if len(subset) == 1 else Verdict.PASS)

    for shrink in (quickxplain, picire_shrink()):
        result = find_maximal_good_sets([1, 2, 3, 4], evaluate, shrink=shrink)
        assert result.error  # the search reports it instead of raising


def test_parallel_mode_finds_the_same_conflict():
    pytest.importorskip("picire")
    from culpa.picire_backend import picire_shrink

    items, culprit, evaluate = _world(24, 2, 5)
    assert picire_shrink(parallel=True, proc_num=2)(evaluate, items) == culprit
    assert picire_shrink(parallel=True)(evaluate, items) == culprit


def test_parallel_mode_never_loses_an_error_next_to_a_failure():
    """A slow ERROR running beside a quick FAIL must still abort the search (picire drops such errors)."""
    pytest.importorskip("picire")
    import time

    from culpa.picire_backend import picire_shrink

    def evaluate(subset):
        subset = frozenset(subset)
        if len(subset) == 4:  # the whole start set: fails
            return Outcome(subset, Verdict.FAIL)
        if subset == {1, 2}:
            time.sleep(0.05)
            return Outcome(subset, Verdict.ERROR)
        return Outcome(subset, Verdict.FAIL if {3, 4} <= subset else Verdict.PASS)

    for _ in range(5):
        result = find_maximal_good_sets(
            [1, 2, 3, 4], evaluate, shrink=picire_shrink(parallel=True, proc_num=4)
        )
        assert result.error


def test_parallel_default_uses_pictires_worker_count(monkeypatch):
    pytest.importorskip("picire")
    import picire

    from culpa.picire_backend import picire_shrink

    seen = {}
    real = picire.ParallelDD

    def spy(test, **options):
        seen.update(options)
        return real(test, **options)

    monkeypatch.setattr(picire, "ParallelDD", spy)
    items, culprit, evaluate = _world(8, 1, 0)
    picire_shrink(parallel=True)(evaluate, items)
    assert "proc_num" not in seen
    picire_shrink(parallel=True, proc_num=3)(evaluate, items)
    assert seen["proc_num"] == 3
