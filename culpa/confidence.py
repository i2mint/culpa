"""How sure a failure is: run a set again until flakes are an unlikely explanation.

A flaky check fails now and then on a set with nothing wrong in it. Running a suspect once
more catches most of these, not all. :func:`until_sure` wraps an oracle into one that runs
the set again until it knows, for the ``confirm=`` argument of the searches:

- **a PASS is trusted**, and remembered: whatever is broken fails every time, so one pass
  settles a set and its subsets. Where broken items sometimes pass, this is the wrong tool:
  each run is one more chance of a lucky pass, and more of them are kept;
- **each FAIL makes a flake less likely**. With a share ``f`` of flaky failures, ``k``
  failures in a row happen to a good set with probability ``f**k``, so the odds that the
  failure is real are multiplied by ``1 / f`` each time (Bayes' rule; Henderson et al.,
  ICST 2023, for culprit finding);
- **it stops** when the probability that the failure is real reaches ``confidence``.

The share of flaky failures is seldom known. It is learned: a set that failed and then
passed has shown its flakes, and :class:`FlakeRate` keeps the count. In simulations the
confidence holds up to about 20% flaky failures. Of the "99% sure" ones up to 2% were wrong
at 30%, and 7% at 50% (more with fewer than 30 items): ask for more confidence there, and
at 50% give ``flake_rate=`` too.

>>> from culpa import localize
>>> from culpa.sim import World
>>> world = World.random(40, p=0.05, false_fail=0.15, seed=1)
>>> found = localize(world.items, world.oracle, confirm=until_sure(world.oracle))
>>> found.dropped == world.culprits, min(found.confidence.values()) > 0.99
(True, True)
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Optional, Set, Union

from culpa.base import (
    Evaluate,
    ItemSet,
    Outcome,
    OutcomeLike,
    Verdict,
    accepting_bools,
    keeping_tiers,
    runs_of,
)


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

    def __post_init__(self):
        if not (self.flakes >= 0 and self.passes > 0):
            raise ValueError(
                f"flakes is at least 0 and passes above 0, not {self.flakes!r} and "
                f"{self.passes!r}."
            )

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


def chance_real(prior: float, all_fail: float) -> float:
    """The probability that a failure is real, when a good set shows it with ``all_fail``.

    >>> round(chance_real(0.5, 0.15 ** 2), 3)
    0.978
    """
    return prior / (prior + (1 - prior) * all_fail) if prior else 0.0


@dataclass(frozen=True)
class Confirmed(Outcome):
    """The answer of :func:`until_sure`: a verdict, how sure it is, and what it took.

    Anything else asked of it is asked of ``last``, the wrapped oracle's own outcome.
    """

    #: The probability that the set really fails, given its runs.
    confidence: Optional[float] = None
    #: How many runs of the oracle it took.
    runs: int = 1
    #: What is known of the flakes after it.
    flakes: Optional[FlakeRate] = None
    #: The outcome of the last run, or ``None`` when the set was known to pass.
    last: Optional[OutcomeLike] = None

    def __getattr__(self, name: str):
        if name.startswith("_") or self.last is None:
            raise AttributeError(name)
        return getattr(self.last, name)


#: The prior learned is never above this: a population of culprits must not make one
#: failure proof enough for the next, healthy, one.
_HIGHEST_PRIOR = 0.5


def until_sure(
    evaluate: Evaluate,
    *,
    confidence: float = 0.99,
    flake_rate: Union[None, float, FlakeRate] = None,
    prior: Optional[float] = None,
    max_reruns: int = 10,
) -> Evaluate:
    """An oracle that runs a set until a failure is ``confidence`` sure to be real.

    Make one for each search: it remembers what passed, and is not for several threads.

    Args:
        evaluate: The oracle (``set -> outcome``, or ``set -> bool``). It should really run
            each time: an answer from a log (``cached``) is no new evidence, and ends the
            reruns of that set.
        confidence: Stop, and answer FAIL, at this probability that the set really fails.
        flake_rate: The share of runs of a good set that fail, when it is known.
            ``None``: learned from the sets that passed after failing. A
            :class:`FlakeRate`: learned from there on (``answer.flakes`` is one).
        prior: The probability that a set asked about really fails, before it is run.
            ``None``: even at first, then lower when many of the sets asked about pass.
        max_reruns: Runs of one set at most, each time it is asked about. When they are
            used up the answer is still FAIL, with the confidence reached, which is then
            lower than asked.

    Returns:
        An oracle for the ``confirm=`` of :func:`culpa.localize.localize`. It answers
        a :class:`Confirmed`, whose ``runs`` the searches count.

    >>> sure = until_sure(lambda s: 'x' not in s, flake_rate=0.15)
    >>> answer = sure(frozenset('x'))
    >>> answer.verdict.value, answer.runs, round(answer.confidence, 3)
    ('fail', 3, 0.997)
    >>> [sure(frozenset('ab')).runs, sure(frozenset('a')).runs]
    [1, 0]
    """
    if not 0 < confidence < 1:
        raise ValueError(f"confidence is between 0 and 1, not {confidence!r}.")
    if prior is not None and not 0 < prior < 1:
        raise ValueError(f"prior is between 0 and 1, not {prior!r}.")
    known_rate = None if isinstance(flake_rate, FlakeRate) else flake_rate
    if known_rate is not None and not 0 <= known_rate < 1:
        raise ValueError(f"flake_rate is at least 0 and below 1, not {flake_rate!r}.")
    if max_reruns < 1:
        raise ValueError(f"max_reruns is at least 1, not {max_reruns!r}.")
    run = accepting_bools(evaluate)
    flakes = flake_rate if isinstance(flake_rate, FlakeRate) else FlakeRate()
    passed: Set[ItemSet] = set()
    failures: Dict[ItemSet, int] = {}  # of the sets that never passed

    def evaluate_until_sure(subset: ItemSet) -> OutcomeLike:
        nonlocal flakes
        subset = frozenset(subset)
        likely = prior
        if prior is None:
            others = [s for s in failures if s != subset]
            likely = (len(others) + 1) / (len(others) + len(passed) + 2)
            likely = min(likely, _HIGHEST_PRIOR)

        def chance() -> float:
            """How likely the failures of ``subset``, so far, are to be real."""
            k = failures.get(subset, 0)
            all_fail = flakes.all_fail(k) if known_rate is None else known_rate**k
            return chance_real(likely, all_fail)

        def answer(verdict: Verdict, sure: Optional[float]) -> Confirmed:
            return Confirmed(
                subset,
                verdict,
                duration=duration,
                note=getattr(last, "note", ""),
                suspects=getattr(last, "suspects", None),
                cached=not runs,
                confidence=sure,
                runs=runs,
                flakes=flakes,
                last=last,
            )

        runs, duration, last = 0, 0.0, None
        if any(subset <= good for good in passed):
            return answer(Verdict.PASS, 0.0)
        for _ in range(max_reruns):
            last = run(subset)
            runs += runs_of(last)
            duration += getattr(last, "duration", 0.0) or 0.0
            if last.verdict is Verdict.PASS:
                flaked = [s for s in failures if s <= subset]  # it, and its subsets
                flakes = flakes.seen(flakes=sum(map(failures.pop, flaked)), passes=1)
                passed.add(subset)
                return answer(Verdict.PASS, 0.0)
            if last.verdict is not Verdict.FAIL:
                return answer(last.verdict, None)
            if not runs_of(last):
                break
            failures[subset] = failures.get(subset, 0) + 1
            if chance() >= confidence:
                break
        return answer(Verdict.FAIL, chance())

    return keeping_tiers(evaluate, evaluate_until_sure)
