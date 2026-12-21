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
    assert "picire" in SHRINKS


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
