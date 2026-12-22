"""How sure a failure is: run a set again until flakes are an unlikely explanation.

A flaky check fails now and then on a set with nothing wrong in it. Running a suspect once
more catches most of these, not all. :func:`until_sure` wraps an oracle into one that runs
the set again until it knows, for the ``confirm=`` argument of the searches:

- **a PASS is trusted**: whatever is broken fails every time, so one pass settles it;
- **each FAIL makes a flake less likely**. With a share ``f`` of flaky failures, ``k``
  failures in a row happen to a good set with probability ``f**k``, so the odds that the
  failure is real are multiplied by ``1 / f`` each time (Bayes' rule; Henderson et al.,
  ICST 2023, for culprit finding);
- **it stops** when the probability that the failure is real reaches ``confidence``.

The share of flaky failures is seldom known. It is learned: a set that failed and then
passed has shown its flakes, and :class:`FlakeRate` keeps the count.

>>> from culpa import localize
>>> from culpa.sim import World
>>> world = World.random(40, p=0.05, false_fail=0.15, seed=1)
>>> found = localize(world.items, world.oracle, confirm=until_sure(world.oracle))
>>> found.dropped == world.culprits, min(found.confidence.values()) > 0.99
(True, True)
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Optional

from culpa.base import Evaluate, ItemSet, Outcome, OutcomeLike, Verdict, runs_of


@dataclass(frozen=True)
class FlakeRate:
    """What is known of how often a good set fails: a Beta distribution.

    ``flakes`` and ``passes`` are counts of runs of good sets, imagined ones at first: the
    default, 1 in 5, is a cautious guess that a few dozen real runs outweigh.

    >>> rate = FlakeRate()
    >>> rate.mean, round(rate.all_fail(2), 4)
    (0.2, 0.0667)
    >>> rate.seen(flakes=0, passes=45).mean
    0.02
    """

    flakes: float = 1.0
    passes: float = 4.0

    @property
    def mean(self) -> float:
        """The expected share of runs of a good set that fail."""
        return self.flakes / (self.flakes + self.passes)

    def all_fail(self, runs: int) -> float:
        """The probability that a good set fails ``runs`` times in a row.

        More than ``mean ** runs``: failing twice also says that flakes may be common.
        """
        chance = 1.0
        for k in range(runs):
            chance *= (self.flakes + k) / (self.flakes + self.passes + k)
        return chance

    def seen(self, *, flakes: int, passes: int) -> "FlakeRate":
        """This, after so many more runs of good sets."""
        return replace(self, flakes=self.flakes + flakes, passes=self.passes + passes)


def is_real(prior: float, all_fail: float) -> float:
    """The probability that a failure is real, when a good set shows it with ``all_fail``.

    >>> round(is_real(0.5, 0.15 ** 2), 3)
    0.978
    """
    return prior / (prior + (1 - prior) * all_fail) if prior else 0.0


@dataclass(frozen=True)
class Confirmed(Outcome):
    """The answer of :func:`until_sure`: a verdict, how sure it is, and what it took."""

    #: The probability that the set really fails, given its runs.
    confidence: Optional[float] = None
    #: How many runs of the oracle it took.
    runs: int = 1


def until_sure(
    evaluate: Evaluate,
    *,
    confidence: float = 0.99,
    flake_rate: Optional[float] = None,
    prior: Optional[float] = None,
    max_reruns: int = 10,
) -> Evaluate:
    """An oracle that runs a set until a failure is ``confidence`` sure to be real.

    Args:
        evaluate: The oracle, really run each time (never answered from a log).
        confidence: Stop, and answer FAIL, at this probability that the set really fails.
        flake_rate: The share of runs of a good set that fail, when it is known.
            ``None``: learned from the sets that passed after failing, over all calls.
        prior: The probability that a set asked about really fails, before it is run.
            ``None``: even at first, then learned from the share of sets that proved real
            (with many flakes, the searches suspect many good sets).
        max_reruns: Runs of one set at most. When they are used up the answer is still
            FAIL, with the confidence reached, which is then lower than asked.

    Returns:
        An oracle for the ``confirm=`` of :func:`culpa.localize.localize`. It answers
        a :class:`Confirmed`, whose ``runs`` the searches count.

    >>> from culpa.base import as_oracle
    >>> sure = until_sure(as_oracle(lambda s: 'x' not in s), flake_rate=0.15)
    >>> answer = sure(frozenset('x'))
    >>> answer.verdict.value, answer.runs, round(answer.confidence, 3)
    ('fail', 3, 0.997)
    >>> sure(frozenset('a')).runs
    1
    """
    if not 0 < confidence < 1:
        raise ValueError(f"confidence is between 0 and 1, not {confidence!r}.")
    if prior is not None and not 0 < prior < 1:
        raise ValueError(f"prior is between 0 and 1, not {prior!r}.")
    if flake_rate is not None and not 0 <= flake_rate < 1:
        raise ValueError(f"flake_rate is at least 0 and below 1, not {flake_rate!r}.")
    if max_reruns < 1:
        raise ValueError(f"max_reruns is at least 1, not {max_reruns!r}.")
    learned = FlakeRate()
    real, asked = 0, 0  # sets answered FAIL, and all sets asked about

    def evaluate_until_sure(subset: ItemSet) -> OutcomeLike:
        nonlocal learned, real, asked
        subset = frozenset(subset)
        likely = (real + 1) / (asked + 2) if prior is None else prior
        runs, sure = 0, 0.0
        for failures in range(1, max_reruns + 1):
            outcome = evaluate(subset)
            runs += runs_of(outcome)
            note = getattr(outcome, "note", "")
            if outcome.verdict is Verdict.PASS:
                learned = learned.seen(flakes=failures - 1, passes=1)
                asked += 1
                return Confirmed(
                    subset, Verdict.PASS, note=note, confidence=0.0, runs=runs
                )
            if outcome.verdict is not Verdict.FAIL:
                return Confirmed(subset, outcome.verdict, note=note, runs=runs)
            all_fail = (
                learned.all_fail(failures)
                if flake_rate is None
                else flake_rate**failures
            )
            sure = is_real(likely, all_fail)
            if sure >= confidence:
                break
        real, asked = real + 1, asked + 1
        return Confirmed(subset, Verdict.FAIL, note=note, confidence=sure, runs=runs)

    return evaluate_until_sure
