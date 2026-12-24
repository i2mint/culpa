"""A per-item tier that fails good items: the planner's estimate against simulated searches.

Run as a script to print the table the docs quote:
``python tests/test_tier_false_failures.py``.
"""

import random
import statistics

import pytest

from culpa import World, localize
from culpa.plan import Tier, funnel


def searched(n, p, *, catch, false_failures, worlds=100, seed=0, together=False):
    """Mean oracle runs to localise ``n`` items after a per-item check, on random worlds.

    The check fails each broken item with probability ``catch`` and each good one with
    probability ``false_failures``. What it passes is localised with the oracle. What
    it fails is searched again with the oracle, each item said to be broken with the
    share of broken ones among them, so that the good ones are kept: by a second search
    (``together=False``), or in the one search, with ``risk=`` (``together=True``).
    A sound check (``false_failures=0``) is believed: what it fails costs no run.
    """
    flagged_rate = p * catch + (1 - p) * false_failures
    q = p * catch / flagged_rate if flagged_rate else 0.0
    residual = p * (1 - catch) / (1 - flagged_rate)
    runs = []
    for k in range(worlds):
        w = World.random(n, p, seed=seed + 7919 * k)
        rng = random.Random(seed + 104729 * k)
        rate = {True: catch, False: false_failures}
        flagged = [i for i in w.items if rng.random() < rate[i in w.culprits]]
        passed = [i for i in w.items if i not in set(flagged)]
        if not false_failures:
            found = localize(w.items, w.oracle, known_culprits=flagged)
            assert set(found.dropped) == set(w.culprits)
        elif together:
            risk = {i: q for i in flagged} | {i: residual for i in passed}
            found = localize(w.items, w.oracle, risk=risk)
            assert set(found.dropped) == set(w.culprits)
        else:
            for part, rate_in in ((passed, residual), (flagged, q)):
                if part:
                    found = localize(part, w.oracle, p=rate_in)
                    assert set(found.dropped) == set(w.culprits) & set(part)
        runs.append(w.runs)
    return statistics.fmean(runs)


def estimated(n, p, *, catch, false_failures):
    tier = Tier("check", cost=0.0, catch=catch, false_failures=false_failures)
    options = {o.name: o for o in funnel(n, p, tiers=[tier]).options}
    return options["big bang, then localise"].oracle_runs


SETTINGS = [
    (200, 0.05, 0.9, 0.0),
    (200, 0.05, 0.9, 0.01),
    (200, 0.05, 0.9, 0.05),
    (200, 0.05, 0.9, 0.2),
    (200, 0.2, 0.8, 0.05),
    (500, 0.02, 0.7, 0.02),
]


# The sound check is left out: its estimate is the one of earlier versions, about three
# runs low at this size (the first run of everything and the confirmations).
@pytest.mark.parametrize("n, p, catch, false_failures", SETTINGS[1:])
def test_the_estimate_is_near_the_simulated_runs(n, p, catch, false_failures):
    measured = searched(
        n, p, catch=catch, false_failures=false_failures, worlds=30, seed=1
    )
    guess = estimated(n, p, catch=catch, false_failures=false_failures)
    assert abs(guess - measured) <= 0.2 * measured


def test_a_sound_tier_plans_as_before():
    sound = Tier("compile", cost=0.05, catch=0.9)
    assert funnel(500, 0.45, run_cost=60, tiers=[sound]) == funnel(
        500, 0.45, run_cost=60, tiers=[Tier("compile", 0.05, 0.9, false_failures=0.0)]
    )
    assert funnel(500, 0.45, run_cost=60, tiers=[sound]).residual_p == pytest.approx(
        0.045
    )


def test_wrong_failures_cost_runs_but_not_to_one_at_a_time():
    def plan(false_failures):
        tier = Tier("lint", cost=0.01, catch=0.9, false_failures=false_failures)
        return {o.name: o.oracle_runs for o in funnel(200, 0.05, tiers=[tier]).options}

    sound, unsound, worse = plan(0.0), plan(0.05), plan(0.2)
    assert sound["big bang, then localise"] < unsound["big bang, then localise"]
    assert unsound["big bang, then localise"] < worse["big bang, then localise"]
    assert sound["one at a time"] == unsound["one at a time"] == 200


def test_only_what_a_sound_tier_passed_is_searched_again():
    compile_ = Tier("compile", cost=0.05, catch=0.7)

    def big_bang(*tiers):
        return funnel(500, 0.45, tiers=[compile_, *tiers]).options[0].oracle_runs

    sound, nearly = big_bang(Tier("lint", 0.01, 0.3)), big_bang(
        Tier("lint", 0.01, 0.3, false_failures=0.01)
    )
    # The lint fails 0.45 * 0.3 * 0.3 * 500 broken and about 2.75 good items more.
    assert 0 < nearly - sound < 0.45 * 0.3 * 0.3 * 500 + 3
    assert nearly < big_bang()


def test_nothing_to_search_again_without_good_items_or_with_few():
    lint = Tier("lint", 0.01, 0.9, false_failures=0.05)
    assert funnel(200, 1.0, tiers=[lint]).options[0].oracle_runs == pytest.approx(
        funnel(200, 1.0, tiers=[Tier("lint", 0.01, 0.9)]).options[0].oracle_runs
    )
    rare = Tier("lint", 0.01, 0.9, false_failures=0.001)
    added = funnel(10, 0.01, tiers=[rare]).options[0].oracle_runs - funnel(
        10, 0.01, tiers=[Tier("lint", 0.01, 0.9)]
    ).options[0].oracle_runs
    assert 0 < added < 0.2  # about a tenth of an item flagged


def test_each_option_notes_the_runs_it_spends_searching_again():
    tier = Tier("lint", cost=0.01, catch=0.9, false_failures=0.2)
    for option in funnel(200, 0.05, tiers=[tier]).options:
        again = [note for note in option.notes if "searched again" in note]
        if option.name == "one at a time":
            assert not again
        else:
            assert len(again) == 1


def test_a_tier_without_a_rate_of_wrong_failures_is_sound():
    from collections import namedtuple

    OldTier = namedtuple("OldTier", "name cost catch")
    assert funnel(200, 0.05, tiers=[OldTier("lint", 0.01, 0.9)]) == funnel(
        200, 0.05, tiers=[Tier("lint", 0.01, 0.9)]
    )


def test_an_unsound_tier_that_catches_nothing_after_sound_ones():
    sound = [Tier(name, 0.0, 0.1) for name in "abc"]
    unsound = Tier("u", 0.0, 0.0, false_failures=0.1)
    plan = funnel(200, 0.05, tiers=[*sound, unsound])  # no rounding below zero
    assert plan.best.oracle_runs > funnel(200, 0.05, tiers=sound).best.oracle_runs


def test_a_rate_of_wrong_failures_is_a_probability():
    with pytest.raises(ValueError, match="between 0 and 1"):
        funnel(200, 0.05, tiers=[Tier("lint", 0.01, 0.9, false_failures=1.5)])


if __name__ == "__main__":
    print("n    p     catch  fails good  estimate  apart  together  no check")
    for n, p, catch, ff in SETTINGS:
        apart = searched(n, p, catch=catch, false_failures=ff)
        together = searched(n, p, catch=catch, false_failures=ff, together=True)
        none = searched(n, p, catch=0.0, false_failures=0.0)
        guess = estimated(n, p, catch=catch, false_failures=ff)
        print(
            f"{n:<5}{p:<6}{catch:<7}{ff:<12}{guess:>8.1f}{apart:>7.1f}"
            f"{together:>10.1f}{none:>10.1f}"
        )
