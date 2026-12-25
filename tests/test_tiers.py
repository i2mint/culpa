"""Tiers that are not sound filters: a cheap check that fails what the full one passes."""

from importlib import import_module
from types import SimpleNamespace

import pytest

from culpa import World, in_threads, localize, tiered, until_sure
from culpa.base import Outcome, Verdict, as_oracle, keeping_tiers
from culpa.localize import STRATEGIES, _TierNotes, cached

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


@pytest.mark.parametrize("skipped_by", ["a tiered confirm", "max_seconds"])
def test_a_record_from_an_earlier_search_is_not_read_when_no_tier_runs_again(
    monkeypatch, skipped_by
):
    lint_is_strict, now = True, 0.0  # the lint is fixed between the two searches
    linted_late = []

    def lint(subset):
        if now:
            linted_late.append(subset)
        return not (lint_is_strict and "x" in subset)

    full = lambda s: lint_is_strict or "x" not in s  # then the full check fails x
    oracle = tiered(lint, full)
    assert localize("abx", oracle, confirm=lambda s: True).tiers_disagree
    lint_is_strict = False

    def passes(subset):
        nonlocal now
        now = 100.0
        return True

    clock = SimpleNamespace(monotonic=lambda: now)
    monkeypatch.setattr(import_module("culpa.localize"), "time", clock)
    if skipped_by == "max_seconds":
        found = localize("abx", oracle, confirm=passes, max_seconds=10)
        assert not linted_late
    else:
        found = localize("abx", oracle, confirm=tiered(lambda s: True, passes))
    assert not found.tiers_disagree
    if skipped_by == "a tiered confirm":
        assert found.suspected_flakes


@pytest.mark.parametrize("confirm", [None, lambda s: True])
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_set_a_cheap_tier_fails_once_is_named_without_a_cache(strategy, confirm):
    seen = 0
    for nth in range(1, 12):  # the cheap tier fails wrongly at its nth run only
        ran, passed = [], []

        def flaky(subset):
            ran.append(subset)
            return len(ran) != nth

        oracle = tiered(flaky, lambda s: passed.append(s) or True)
        found = localize(
            ITEMS, oracle, strategy=strategy, confirm=confirm, use_cache=False
        )
        if len(ran) >= nth and ran[nth - 1] in passed:
            seen += 1
            assert any(named <= ran[nth - 1] for named in found.tiers_disagree)
    assert seen or strategy == "conflicts"  # it asks for no set twice here


@pytest.mark.parametrize("wrap", [lambda confirm: confirm, until_sure])
def test_a_tier_that_a_tiered_confirm_leaves_out_is_still_blamed(wrap):
    lint, unit = lambda s: not s & {"m01", "m04"}, lambda s: True
    e2e = lambda s: BROKEN not in s
    for strategy in STRATEGIES:
        oracle, confirm = tiered(lint, unit, e2e), wrap(tiered(unit, e2e))
        found = localize(ITEMS, oracle, strategy=strategy, confirm=confirm)
        assert {frozenset(["m01"]), frozenset(["m04"])} == set(found.tiers_disagree)
        assert not found.suspected_flakes


@pytest.mark.parametrize("strategy", ["two-round", "blocks", "conflicts"])
def test_no_set_is_run_twice_by_a_cheap_tier_when_asked_in_batches(strategy):
    checked = 0
    for seed in range(5):
        w = World.random(40, p=0.05, false_fail=0.2, seed=seed)
        ran = []
        oracle = tiered(lambda s: ran.append(s) or True, w.oracle)
        many = in_threads(oracle, workers=1)
        localize(
            w.items, oracle, evaluate_many=many, strategy=strategy, confirm=w.oracle
        )
        assert len(ran) == len(set(ran))
        checked += len(ran)
    assert checked


def test_until_sure_says_that_its_oracle_is_tiered():
    asked, ran = [], []  # what the last tier was asked, what the cheap one ran on
    confirming = False
    full = lambda s: asked.append(s) or confirming or "x" not in s
    oracle = tiered(lambda s: ran.append(s) or True, full)
    sure = until_sure(oracle)

    def confirm(subset):
        nonlocal confirming
        confirming = True
        try:
            return sure(subset)
        finally:
            confirming = False

    confirm = keeping_tiers(sure, confirm)
    assert localize("abx", oracle, confirm=confirm).suspected_flakes
    assert ran == asked  # `confirm` runs the cheap tiers on its sets: never alone here
    assert not hasattr(until_sure(full), "failed_early")


def test_an_error_after_an_earlier_search_is_not_a_failure_of_a_cheap_tier():
    answers = iter(
        [Outcome(frozenset("x"), Verdict.FAIL), Outcome(frozenset("x"), Verdict.ERROR)]
    )
    oracle = tiered(lambda s: next(answers), lambda s: True)
    oracle(frozenset("x"))
    notes = _TierNotes(oracle)
    notes.noting(oracle)(frozenset("x"))
    assert oracle.failed_early and notes.asked and not notes.failed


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
