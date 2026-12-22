"""Runs until a flake is unlikely: what is claimed is true, and what it costs is counted."""

from types import SimpleNamespace

import pytest

from culpa import Outcome, Verdict, World, localize, until_sure
from culpa.confidence import FlakeRate, chance_real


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
    def reruns_after(*verdicts):
        """Runs a suspect takes, once 50 good sets were asked about."""
        sure = until_sure(_scripted(*verdicts * 50, *["fail"] * 10), prior=0.5)
        for k in range(50):
            assert sure({f"good{k}"}).verdict is Verdict.PASS
        return sure({"suspect"}).runs

    assert reruns_after("pass") < reruns_after("fail", "pass")


def test_the_flakes_seen_can_be_carried_to_the_next_search():
    first = until_sure(_scripted(*["pass"] * 200))
    for k in range(200):
        answer = first({k})
    fresh = until_sure(_scripted(*["fail"] * 9))({"x"})
    told = until_sure(_scripted(*["fail"] * 9), flake_rate=answer.flakes)({"x"})
    assert told.runs < fresh.runs


def test_many_culprits_do_not_make_one_failure_a_proof():
    sure = until_sure(lambda s: False)
    for k in range(300):
        assert sure({k}).runs > 1


def test_many_good_suspects_make_it_more_careful():
    sure = until_sure(_scripted(*["pass"] * 50, *["fail"] * 9), flake_rate=0.1)
    for k in range(50):
        sure({k})
    fresh = until_sure(_scripted(*["fail"] * 9), flake_rate=0.1)
    assert sure({"x"}).runs > fresh({"x"}).runs


def test_what_passed_once_is_never_blamed():
    sure = until_sure(_scripted("fail", "pass", *["fail"] * 10))
    assert sure("ab").verdict is Verdict.PASS
    for subset in ("ab", "a", "b"):
        answer = sure(subset)
        assert answer.verdict is Verdict.PASS and answer.cached and answer.runs == 0
    assert sure("abc").verdict is Verdict.FAIL


def test_failures_add_up_when_a_set_is_asked_about_again():
    sure = until_sure(_scripted(*["fail"] * 9), flake_rate=0.15)
    first, again = sure("a"), sure("a")
    assert (first.runs, again.runs) == (3, 1) and again.confidence > first.confidence


def test_an_answer_from_a_log_is_no_new_evidence():
    logged = Outcome("a", Verdict.FAIL, cached=True, note="from the log")
    asked = []
    answer = until_sure(lambda s: asked.append(s) or logged)("a")
    assert len(asked) == 1 and answer.runs == 0 and answer.cached
    assert answer.confidence == 0.5 and answer.verdict is Verdict.FAIL


def test_the_wrapped_outcome_shows_through():
    class Host:
        verdict, suspects, duration, note = Verdict.FAIL, frozenset("a"), 2.0, "why"
        merge = "abc123"

    answer = until_sure(lambda s: Host(), flake_rate=0.15)("ab")
    assert (answer.merge, answer.note, answer.suspects) == ("abc123", "why", {"a"})
    assert answer.duration == 6.0 and not hasattr(answer, "nothing")


def test_an_error_is_passed_on():
    broken = Outcome("a", Verdict.ERROR, note="no disk")
    outcomes = [Outcome("a", Verdict.FAIL), broken]
    answer = until_sure(lambda s: outcomes.pop(0))("a")
    assert answer.verdict is Verdict.ERROR and answer.runs == 2
    assert answer.note == "no disk" and answer.confidence is None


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
        assert set(found.confidence) <= set(found.conflicts)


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
    assert chance_real(0.5, 0) == 1 and chance_real(0, 0) == 0


def test_a_plain_bool_check_is_accepted():
    def evaluate(subset):
        return "b" not in subset

    found = localize("abcd", evaluate, confirm=until_sure(evaluate))
    assert found.dropped == {"b"} and found.confidence[frozenset("b")] > 0.99


@pytest.mark.parametrize("runs", [None, [1], {"a": 1}, -3, True, "2"])
@pytest.mark.parametrize("confidence", [None, "high", {}, 87, -1, True])
def test_attributes_of_the_caller_with_the_same_names_do_no_harm(runs, confidence):
    def evaluate(subset):
        verdict = Verdict.FAIL if "b" in subset else Verdict.PASS
        return SimpleNamespace(verdict=verdict, runs=runs, confidence=confidence)

    plain = localize("abcd", lambda s: "b" not in s, confirm=lambda s: "b" not in s)
    found = localize("abcd", evaluate, confirm=evaluate)
    assert found.runs == plain.runs and not found.confidence
    assert found.summary() == plain.summary()


def test_only_a_confirmation_gives_confidence():
    def evaluate(subset):
        verdict = Verdict.FAIL if "b" in subset else Verdict.PASS
        return SimpleNamespace(verdict=verdict, confidence=0.9)

    assert not localize("abcd", evaluate).confidence
    assert localize("abcd", evaluate, confirm=evaluate).confidence


def test_a_conflict_that_passed_once_has_no_confidence():
    for seed in range(300):
        world = World.random(12, 0.1, pair_rate=0.02, false_fail=0.3, seed=seed)
        passed = set()

        def evaluate(subset):
            outcome = world.oracle(subset)
            if outcome.verdict is Verdict.PASS:
                passed.add(frozenset(subset))
            return outcome

        found = localize(world.items, evaluate, confirm=until_sure(evaluate))
        for conflict in found.confidence:
            assert not any(conflict <= good for good in passed)


def test_the_summary_never_rounds_a_probability_up():
    sure = SimpleNamespace(verdict=Verdict.FAIL, confidence=0.99999)
    found = localize("ab", lambda s: "b" not in s, confirm=lambda s: sure)
    assert "at least 99.9% sure" in found.summary()


def test_a_set_that_passes_clears_the_failures_of_its_subsets():
    def last_flakes(*verdicts):
        sure = until_sure(_scripted(*verdicts), max_reruns=2)
        assert sure("a").verdict is Verdict.FAIL
        return sure("ab").flakes

    assert last_flakes("fail", "fail", "pass") == FlakeRate().seen(flakes=2, passes=1)


@pytest.mark.parametrize("counts", [(0, 0), (-1, 4), (1, 0)])
def test_an_impossible_flake_rate_is_refused(counts):
    with pytest.raises(ValueError, match="above 0"):
        FlakeRate(*counts)


def test_private_names_are_not_asked_of_the_wrapped_outcome():
    host = SimpleNamespace(verdict=Verdict.PASS, _secret=1, shown=2)
    answer = until_sure(lambda s: host)("a")
    assert answer.shown == 2 and not hasattr(answer, "_secret")
