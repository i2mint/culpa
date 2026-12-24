"""Tiers that are not sound filters: a cheap check that fails what the full one passes."""

import pytest

from culpa import World, in_threads, localize, tiered
from culpa.base import Verdict, as_oracle
from culpa.localize import STRATEGIES, cached

ITEMS = [f"m{i:02}" for i in range(20)]
BROKEN = "m03"  # the full check fails every set with it
STRICT = "m11"  # the cheap check fails every set with it; the full check passes it


def cheap(subset):
    return STRICT not in subset


def full(subset):
    return BROKEN not in subset


def _batch(strategy, oracle):
    return None if strategy == "split" else in_threads(oracle, workers=4)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_without_confirm_a_good_item_a_cheap_tier_fails_is_a_culprit(strategy):
    oracle = tiered(cheap, full)
    found = localize(
        ITEMS, oracle, strategy=strategy, evaluate_many=_batch(strategy, oracle)
    )
    assert found.culprits == [frozenset({BROKEN}), frozenset({STRICT})]
    assert not found.suspected_flakes and not found.tiers_disagree


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_with_confirm_the_tiers_disagree_and_no_flake_is_reported(strategy):
    oracle = tiered(cheap, full)
    found = localize(
        ITEMS,
        oracle,
        strategy=strategy,
        evaluate_many=_batch(strategy, oracle),
        confirm=full,
    )
    assert found.culprits == [frozenset({BROKEN})]
    assert STRICT in found.kept and found.exhausted
    assert found.tiers_disagree == [frozenset({STRICT})]
    assert not found.suspected_flakes
    assert "the tiers disagree" in found.summary()
    assert "flake" not in found.summary()


def test_confirm_with_the_tiered_oracle_itself_confirms_the_cheap_tier():
    found = localize(ITEMS, tiered(cheap, full), confirm=tiered(cheap, full))
    assert frozenset({STRICT}) in found.culprits and not found.tiers_disagree


def test_a_flake_of_the_last_tier_stays_a_suspected_flake():
    flakes = kept = 0
    for seed in range(20):
        w = World.random(40, p=0.05, false_fail=0.1, seed=seed)
        strict = w.items[7]  # the cheap tier fails it; the full check passes it
        if strict in w.culprits:
            continue
        found = localize(
            w.items, tiered(lambda s: strict not in s, w.oracle), confirm=w.oracle
        )
        flakes += len(found.suspected_flakes)
        assert all(strict not in f for f in found.suspected_flakes)
        assert all(strict in s for s in found.tiers_disagree)
        # Unless a false failure of the full check confirmed it as a culprit:
        if strict in found.kept:
            kept += 1
            assert frozenset({strict}) in found.tiers_disagree
    assert flakes and kept


def test_a_cheap_tier_that_passes_too_much_changes_nothing_but_runs():
    lenient = lambda s: True  # passes sets the full check fails
    alone = localize(ITEMS, full)
    both = localize(ITEMS, tiered(lenient, full))
    assert (both.culprits, both.kept) == (alone.culprits, alone.kept)
    assert not both.tiers_disagree


@pytest.mark.parametrize("wrap", ["cached", "in_threads"])
def test_the_record_of_the_tiers_survives_the_package_wrappers(wrap):
    oracle = tiered(cheap, full)
    if wrap == "cached":
        found = localize(ITEMS, cached(oracle), confirm=full)
    else:
        found = localize(
            ITEMS,
            oracle,
            strategy="conflicts",
            evaluate_many=in_threads(cached(oracle), workers=2),
            confirm=full,
        )
    assert found.tiers_disagree == [frozenset({STRICT})] and not found.suspected_flakes


@pytest.mark.parametrize("strategy", ["split", "conflicts"])
def test_a_record_from_an_earlier_search_is_not_read_as_this_ones(strategy):
    lint_is_strict = True  # the lint is fixed between the two searches
    lint = lambda s: not (lint_is_strict and "x" in s)
    full = lambda s: lint_is_strict or "x" not in s  # then the full check fails x
    oracle = tiered(lint, full)
    first = localize("abx", oracle, confirm=lambda s: True, strategy=strategy)
    assert first.tiers_disagree == [frozenset("x")]
    lint_is_strict = False
    second = localize("abx", oracle, confirm=lambda s: True, strategy=strategy)
    assert not second.tiers_disagree and second.suspected_flakes


@pytest.mark.parametrize("use_cache", [True, False])
def test_the_cheaper_tiers_run_again_only_on_sets_the_oracle_was_not_asked(use_cache):
    checked = 0
    for seed in range(10):
        for tiered_confirm in (False, True):
            w = World.random(40, p=0.05, false_fail=0.2, seed=seed)
            oracle = tiered(lambda s: True, w.oracle)  # a sound cheap tier
            asked, again = [], []

            def spied(subset):
                asked.append(frozenset(subset))
                return oracle(subset)

            spied.failed_early = oracle.failed_early
            spied.cheaper_tiers = lambda s: again.append(s) or oracle.cheaper_tiers(s)
            confirm = spied if tiered_confirm else w.oracle
            localize(w.items, spied, confirm=confirm, use_cache=use_cache)
            assert not set(again) & set(asked)
            assert not (tiered_confirm and again)
            checked += len(again)
    assert checked  # deduced culprits `confirm` refuted were checked


def test_the_tier_that_failed_a_set_is_remembered_until_the_last_tier_answers():
    flaky_answers = iter([False, True])
    oracle = tiered(lambda s: next(flaky_answers), as_oracle(lambda s: False))
    s = frozenset("a")
    assert oracle(s).verdict is Verdict.FAIL and oracle.failed_early == {s: 0}
    assert oracle(s).verdict is Verdict.FAIL and oracle.failed_early == {}
