"""A probability for each item, and the next set chosen by what a run is expected to teach.

:func:`culpa.split.split_culprits` believes every pool that fails: a flake in a big pool
sends the halving after a culprit that is not there, and only ``confirm=`` catches it at the
end. :func:`split_by_information` keeps, instead, the probability that each item is broken
given every run so far, and lets the noise in:

- a set with nothing broken in it fails with probability ``flake_rate`` (a flaky check);
- a set with something broken in it passes with probability ``miss_rate`` (a culprit that
  sometimes passes; 0 by default, when one pass clears a set for good).

The next set is the one whose run is expected to tell the most (the information it gives,
:func:`information`, per run): among the items not yet settled, the least likely to be
broken first, as many as make the best pool, or the most likely to be broken alone. An
item is a culprit once it is ``confidence`` sure to be broken, and cleared once it is that
sure not to be. The probabilities are a factorised approximation of the posterior (each
item's, given the others' as they stand), recomputed after each run until they settle.

The flake rate is learned from the runs when it is not given, starting from what
:class:`culpa.confidence.FlakeRate` assumes, and from what ``confirm`` learned when it is
:func:`culpa.until_sure`.

>>> from culpa.sim import World
>>> world = World.random(40, p=0.05, false_fail=0.1, seed=4)
>>> found = split_by_information(world.items, world.oracle)
>>> sorted(found.culprits) == sorted(world.culprits), found.runs < 40
(True, True)
"""

from __future__ import annotations

import math
import time
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Tuple, Union

from culpa.base import (
    Evaluate,
    Item,
    ItemSet,
    OutcomeLike,
    Verdict,
    runs_of,
    set_key,
    why_unanswered,
)
from culpa.confidence import FlakeRate
from culpa.prereq import Dependencies, close_down, descendants, edges_within
from culpa.split import Split, check_risk

#: The rate of broken items assumed before anything is seen, when ``p`` is not given; it
#: is then estimated from the probabilities themselves (their mean, with Laplace's rule).
STARTING_RATE = 0.05

#: Sweeps of the probabilities after a run, at most, and the change that counts as settled.
SWEEPS, SETTLED = 50, 1e-6

#: The search ends when no run is expected to tell more than this, in bits: what is still
#: unsettled is left so (its failing sets in ``Split.unexplained``).
LEAST_INFORMATION = 0.01


def entropy(x: float) -> float:
    """Binary entropy in bits.

    >>> entropy(0.5), entropy(0.0)
    (1.0, 0.0)
    """
    if x <= 0 or x >= 1:
        return 0.0
    return -x * math.log2(x) - (1 - x) * math.log2(1 - x)


def information(broken: float, *, flake_rate: float, miss_rate: float = 0.0) -> float:
    """What one run of a set is expected to tell, in bits, given the chance it holds a culprit.

    The mutual information between the run's verdict and whether the set holds a culprit:
    ``h(P(fail)) - P(broken) h(miss_rate) - P(clean) h(flake_rate)``.

    >>> information(0.5, flake_rate=0.0), round(information(0.5, flake_rate=0.1), 3)
    (1.0, 0.758)
    """
    fails = broken * (1 - miss_rate) + (1 - broken) * flake_rate
    return (
        entropy(fails)
        - broken * entropy(miss_rate)
        - (1 - broken) * entropy(flake_rate)
    )


class Posterior:
    """The probability that each item is broken, given runs of sets of them.

    >>> belief = Posterior({'a': 0.1, 'b': 0.1, 'c': 0.1}, flake_rate=0.0)
    >>> belief.observe(frozenset('ab'), failed=True)
    >>> belief.observe(frozenset('a'), failed=False)
    >>> [round(belief.chance[i], 3) for i in 'abc']
    [0.0, 1.0, 0.1]
    """

    def __init__(
        self,
        prior: Mapping[Item, float],
        *,
        flake_rate: float,
        miss_rate: float = 0.0,
    ):
        self.prior = dict(prior)
        self.flake_rate, self.miss_rate = flake_rate, miss_rate
        self.chance: Dict[Item, float] = dict(prior)
        self.runs: List[Tuple[ItemSet, bool]] = []

    def observe(self, subset: ItemSet, *, failed: bool) -> None:
        """Take one more run into account, and recompute every probability."""
        self.runs.append((frozenset(subset), failed))
        self.settle()

    def settle(self) -> None:
        """Recompute the probabilities from the prior and every run, until they settle.

        Items are updated one at a time, each from the others as they stand (updating
        all from the sweep before swings between two answers). The chance that a run's
        items are clean is kept as one product per run, from which an item's own share
        is divided out.
        """
        runs_of_item: Dict[Item, List[int]] = {}
        for k, (subset, _) in enumerate(self.runs):
            for item in subset:
                runs_of_item.setdefault(item, []).append(k)
        for item in self.chance:
            if item not in runs_of_item:
                self.chance[item] = self.prior[item]
        products = [list(_clean_product(s, self.chance)) for s, _ in self.runs]
        for _ in range(SWEEPS):
            change = 0.0
            for item, ks in runs_of_item.items():
                if item not in self.chance:
                    continue
                old = self.chance[item]
                new = self._given_the_others(item, ks, products)
                for k in ks:  # this item's share of each of its runs, replaced
                    _share(products[k], old, sign=-1)
                    _share(products[k], new, sign=+1)
                self.chance[item] = new
                change = max(change, abs(new - old))
            if change < SETTLED:
                break

    def clean_chance(self, subset: Iterable[Item]) -> float:
        """The probability that nothing in ``subset`` is broken (items as independent)."""
        return math.prod(1 - self.chance.get(i, 0.0) for i in subset)

    def _given_the_others(
        self, item: Item, ks: List[int], products: List[List]
    ) -> float:
        """``item``'s probability, the others' taken as they stand (one mean-field step)."""
        q, f = self.miss_rate, self.flake_rate
        broken, clean = self.prior[item], 1 - self.prior[item]
        own = 1 - self.chance[item]
        for k in ks:
            failed = self.runs[k][1]
            log_clean, certain = products[k]
            if own <= 0:  # the item is certainly broken: the others' share is all
                certain -= 1
            else:
                log_clean -= math.log(own)
            rest = 0.0 if certain else math.exp(log_clean)
            fails_if_clean = 1 - rest * (1 - f) - (1 - rest) * q
            if failed:
                broken *= 1 - q
                clean *= fails_if_clean
            else:
                broken *= q
                clean *= 1 - fails_if_clean
            total = broken + clean
            if total == 0:  # the runs contradict each other: the prior is all there is
                return self.prior[item]
            broken, clean = broken / total, clean / total
        return broken


def _clean_product(subset: ItemSet, chance: Mapping[Item, float]) -> Tuple[float, int]:
    """``log`` of the chance that the items of ``subset`` not certainly broken are clean,
    and how many are certainly broken."""
    product = [0.0, 0]
    for item in subset:
        _share(product, chance.get(item, 0.0), sign=+1)
    return product[0], product[1]


def _share(product: List, chance: float, *, sign: int) -> None:
    """Add (``sign=1``) or take out (``-1``) an item of this ``chance`` from ``product``."""
    if chance >= 1:
        product[1] += sign
    else:
        product[0] += sign * math.log(1 - chance)


def split_by_information(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    p: Optional[float] = None,
    risk: Optional[Mapping[Item, float]] = None,
    flake_rate: Union[None, float, FlakeRate] = None,
    miss_rate: float = 0.0,
    confidence: float = 0.99,
    background: ItemSet = frozenset(),
    depends_on: Optional[Dependencies] = None,
    suspects: object = None,
    confirm: Optional[Evaluate] = None,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
    pool_size: object = None,
) -> Split:
    """Find the items that fail on their own, each run the one expected to tell the most.

    Args:
        items: The candidates.
        evaluate: The oracle. Each run is ``evaluate(background | set)``.
        p: Prior probability that an item is broken. ``None``: estimated as it goes,
            from :data:`STARTING_RATE`.
        risk: ``item -> probability it is broken``, in place of ``p`` for those items.
        flake_rate: How often a set with nothing broken in it fails: a number, or a
            :class:`culpa.confidence.FlakeRate` to learn it from (the default, which
            starts at 1 in 5 and learns fast). Learned from the runs unless a number.
        miss_rate: How often a set with a broken item in it passes (default 0: a pass
            clears its items for good).
        confidence: How sure an item must be to be called a culprit, or cleared.
        background: Items always present.
        depends_on: ``item -> the item it needs``: a set is run with what it needs, and
            an item that needs a culprit goes to ``Split.blocked``.
        suspects, pool_size: Not used (the run is chosen from the probabilities); taken
            so that this is called like :func:`culpa.split.split_culprits`.
        confirm: An oracle that really runs a set again: each culprit is run alone
            through it before it is believed, and one that passes there is
            ``Split.refuted``. When it says what it learned of the flakes
            (:func:`culpa.until_sure` does), that is used from then on.
        max_runs, max_seconds: Budgets; the answer so far is returned when one trips.
        on_event: ``(event_name, payload)`` progress callback: ``'split_run'``,
            ``'culprit'``, ``'unexplained'``.

    Returns:
        A :class:`culpa.split.Split`. A failing set that the culprits found do not
        explain, and that is not likely a flake, is in ``unexplained``: for
        :mod:`culpa.search` to shrink.
    """
    if not 0.5 < confidence < 1:
        raise ValueError(f"confidence is above 0.5 and below 1, not {confidence!r}.")
    if not 0 <= miss_rate < 1:
        raise ValueError(f"miss_rate is at least 0 and below 1, not {miss_rate!r}.")
    if p is not None and not 0 <= p <= 1:
        raise ValueError(f"p is a probability, between 0 and 1, not {p!r}.")
    background = frozenset(background)
    risk = check_risk(risk)
    pending = list(dict.fromkeys(items))
    parents = edges_within(depends_on or {}, pending)
    learned = flake_rate if isinstance(flake_rate, FlakeRate) else FlakeRate()
    fixed_rate = None if isinstance(flake_rate, FlakeRate) else flake_rate
    if fixed_rate is not None and not 0 <= fixed_rate < 1:
        raise ValueError(f"flake_rate is at least 0 and below 1, not {flake_rate!r}.")
    rate = STARTING_RATE if p is None else p
    belief = Posterior(
        {i: risk.get(i, rate) for i in pending},
        flake_rate=learned.mean if fixed_rate is None else fixed_rate,
        miss_rate=miss_rate,
    )
    result = Split()
    started = time.monotonic()
    doubt = 1 - confidence
    settled: Dict[Item, bool] = {}  # item -> broken?

    def emit(name: str, payload: dict) -> None:
        if on_event is not None:
            on_event(name, payload)

    def closed(subset: Iterable[Item]) -> ItemSet:
        return close_down(subset, parents) if parents else frozenset(subset)

    def budget_spent() -> Optional[str]:
        if max_runs is not None and result.runs >= max_runs:
            return f"max_runs ({max_runs}) reached"
        if max_seconds is not None and time.monotonic() - started >= max_seconds:
            return f"max_seconds ({max_seconds}) reached"
        return None

    def run(oracle: Evaluate, subset: ItemSet) -> OutcomeLike:
        outcome = oracle(background | subset)
        result.runs += runs_of(outcome)
        result.rounds += runs_of(outcome)
        emit("split_run", {"subset": set_key(map(str, subset)), "verdict": outcome.verdict.value})
        return outcome

    def relearn() -> None:
        """The rates as the runs now say: items' (unless given), and the flakes'.

        The flake rate is the share of failures among the runs of sets likely clean,
        counted with the weight of that likelihood, and ``learned`` as the prior counts.
        """
        if p is None:
            free = [i for i in pending if i not in risk]
            if free:
                rate = (sum(belief.chance[i] for i in free) + 1) / (len(free) + 2)
                for i in free:
                    belief.prior[i] = rate
        if fixed_rate is None:
            clean_runs = flaky = 0.0
            for subset, failed in belief.runs:
                clean = belief.clean_chance(subset)
                clean_runs += clean
                flaky += clean if failed else 0.0
            belief.flake_rate = (learned.flakes + flaky) / (
                learned.flakes + learned.passes + clean_runs
            )
        belief.settle()

    def open_items() -> List[Item]:
        return [i for i in pending if i not in settled]

    def next_set(candidates: List[Item]) -> Tuple[ItemSet, float]:
        """The set expected to tell the most, a pool of the least suspect or one alone,
        and what it is expected to tell."""
        best, best_gain = frozenset(candidates[:1]), -1.0
        ascending = sorted(candidates, key=lambda i: (belief.chance[i], str(i)))
        pool: List[Item] = []
        for item in ascending:
            pool.append(item)
            gain = information(
                1 - belief.clean_chance(closed(pool)),
                flake_rate=belief.flake_rate,
                miss_rate=miss_rate,
            )  # every run costs one
            if gain > best_gain:
                best, best_gain = frozenset(pool), gain
        likeliest = max(candidates, key=lambda i: (belief.chance[i], str(i)))
        alone = information(
            1 - belief.clean_chance(closed([likeliest])),
            flake_rate=belief.flake_rate,
            miss_rate=miss_rate,
        )
        if alone > best_gain:
            best, best_gain = frozenset({likeliest}), alone
        return best, best_gain

    def settle_items() -> List[Item]:
        """Items now sure enough either way; the culprits among them."""
        found = []
        # only a pass is evidence that an item is clean; a failure explained away is not
        passed = set().union(*(subset for subset, failed in belief.runs if not failed))
        for item in open_items():
            chance = belief.chance[item]
            if chance <= doubt and item in passed:
                settled[item] = False
                result.cleared.append(item)
            elif chance >= confidence:
                found.append(item)
        return found

    def blame(item: Item) -> None:
        if confirm is not None:
            if (why := budget_spent()) is not None:
                raise _Stop(why)
            again = run(confirm, closed([item]))
            if (why := why_unanswered(again)) is not None:
                raise _Stop(why, errored=True)
            known = getattr(again, "flakes", None)
            if fixed_rate is None and isinstance(known, FlakeRate):
                learned_from(known)
            if again.verdict is Verdict.PASS:
                settled[item] = False
                belief.observe(closed([item]), failed=False)
                result.refuted.append(frozenset({item}))
                return
        settled[item] = True
        result.culprits.append(item)
        emit("culprit", {"item": str(item)})
        if parents:
            above = descendants(item, parents)
            for other in open_items():
                if other in above:
                    settled[other] = True
                    result.blocked.append(other)

    def learned_from(known: FlakeRate) -> None:
        nonlocal learned
        learned = known

    try:
        while True:
            for item in settle_items():
                blame(item)
            candidates = open_items()
            if not candidates:
                break
            if (why := budget_spent()) is not None:
                raise _Stop(why)
            subset, expected = next_set(candidates)
            if expected < LEAST_INFORMATION:
                break
            outcome = run(evaluate, closed(subset))
            if (why := why_unanswered(outcome)) is not None:
                raise _Stop(why, errored=True)
            belief.observe(closed(subset), failed=outcome.verdict is Verdict.FAIL)
            relearn()
    except _Stop as stop:
        result.error, result.errored = stop.why, stop.errored
    culprits = frozenset(result.culprits)
    if not result.error:
        failing = [
            s
            for s, failed in belief.runs
            if failed and not s & culprits
        ]
        result.unexplained = [
            s for s in dict.fromkeys(failing) if not any(o < s for o in failing)
        ]
        for subset in result.unexplained:
            emit("unexplained", {"subset": set_key(map(str, subset))})
    return result


class _Stop(Exception):
    def __init__(self, why: str, *, errored: bool = False):
        super().__init__(why)
        self.why, self.errored = why, errored
