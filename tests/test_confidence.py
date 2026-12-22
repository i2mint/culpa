"""Runs until a flake is unlikely: what is claimed is true, and what it costs is counted."""

import pytest

from culpa import Outcome, Verdict, World, localize, until_sure
from culpa.confidence import FlakeRate, is_real


def _scripted(*verdicts):
    """An oracle that gives these verdicts in turn, and says how many it gave."""
    left = list(verdicts)

    def evaluate(subset):
        return Outcome(subset, Verdict(left.pop(0)))

    evaluate.left = left
    return evaluate


def test_one_pass_settles_it():
    oracle = _scripted("fail", "pass", "fail")
    answer = until_sure(oracle)("a")
    assert answer.verdict is Verdict.PASS and (answer.runs, answer.confidence) == (2, 0)
    assert len(oracle.left) == 1


@pytest.mark.parametrize("rate, runs", [(0.0, 1), (0.009, 1), (0.05, 2), (0.15, 3)])
def test_a_known_rate_takes_as_many_failures_as_the_formula_says(rate, runs):
    answer = until_sure(_scripted(*["fail"] * 10), flake_rate=rate)("a")
    assert answer.runs == runs and answer.confidence >= 0.99
    assert answer.confidence == pytest.approx(1 / (1 + rate**runs))


def test_when_the_reruns_are_used_up_the_answer_says_how_little_is_known():
    answer = until_sure(_scripted(*["fail"] * 3), flake_rate=0.6, max_reruns=3)("a")
    assert answer.verdict is Verdict.FAIL and answer.runs == 3
    assert answer.confidence == pytest.approx(1 / (1 + 0.6**3))


def test_flakes_seen_make_it_ask_for_more():
    calm = until_sure(_scripted(*["pass"] * 200, *["fail"] * 10))
    flaky = until_sure(_scripted(*["fail", "pass"] * 100, *["fail"] * 10))
    for _ in range(200):
        calm("a")
    for _ in range(100):
        flaky("a")
    assert calm("b").runs < flaky("b").runs


def test_an_error_is_passed_on():
    answer = until_sure(_scripted("fail", "error"))("a")
    assert answer.verdict is Verdict.ERROR and answer.runs == 2


@pytest.mark.parametrize(
    "options",
    [
        dict(confidence=1),
        dict(prior=0),
        dict(flake_rate=1),
        dict(flake_rate=-0.1),
        dict(max_reruns=0),
    ],
)
def test_impossible_options_are_refused(options):
    with pytest.raises(ValueError):
        until_sure(_scripted(), **options)


@pytest.mark.parametrize("strategy", ["split", "conflicts", "two-round"])
def test_every_run_is_counted(strategy):
    for seed in range(40):
        world = World.random(20, 0.1, pair_rate=0.005, false_fail=0.15, seed=seed)
        sure = until_sure(world.oracle)
        found = localize(world.items, world.oracle, strategy=strategy, confirm=sure)
        assert found.runs == found.rounds == world.runs
        assert set(found.confidence) == set(found.conflicts)


@pytest.mark.parametrize("false_fail", [0.05, 0.15, 0.3])
def test_what_is_claimed_is_true(false_fail):
    """Of the conflicts said to be 99% sure, about one in a hundred may be wrong."""
    named = wrong = 0
    for seed in range(600):
        world = World.random(30, 0.07, false_fail=false_fail, seed=seed)
        found = localize(world.items, world.oracle, confirm=until_sure(world.oracle))
        assert world.culprits <= frozenset().union(*found.conflicts)
        named += len(found.conflicts)
        wrong += sum(not world.truly_fails(c) for c in found.conflicts)
    assert named > 1000 and wrong / named < 0.02


def test_an_item_run_with_what_it_needs_keeps_its_confidence():
    def evaluate(subset):
        return "b" not in subset

    sure = until_sure(lambda s: Outcome(s, Verdict.FAIL if "b" in s else Verdict.PASS))
    found = localize("abc", evaluate, depends_on={"b": "a"}, confirm=sure)
    assert list(found.confidence) == [frozenset("b")]
    assert "1 confirmed, at least 99" in found.summary()


def test_a_plain_confirmation_claims_nothing():
    found = localize("abc", lambda s: "b" not in s, confirm=lambda s: "b" not in s)
    assert found.culprits and not found.confidence and "sure" not in found.summary()


def test_two_failures_in_a_row_say_more_than_one_twice():
    rate = FlakeRate()
    assert rate.all_fail(0) == 1 and rate.all_fail(2) > rate.mean**2
    assert is_real(0.5, 0) == 1 and is_real(0, 0) == 0
