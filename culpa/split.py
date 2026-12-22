"""Generalised binary splitting: find the items that fail on their own, near the bound.

Hwang's generalised binary splitting (1972) finds ``d`` defectives among ``n``
items in at most ``log2 C(n, d) + d - 1`` tests, within ``d - 1`` of the
information-theoretic bound. It alternates two moves:

1. **Pool**: test a pool of ``2**a`` items, with ``a = floor(log2((n - d + 1) / d))``
   (big pools while defectives are rare, single items once they are not). A pool
   that passes clears all its members at once.
2. **Halve**: a pool that fails holds at least one culprit; halve it, keeping the
   failing half (the passing half is cleared), until one item is left.

``d`` is unknown here, so the pool size is a strategy (:mod:`culpa.pooling`): by default
``d`` is re-estimated before every pool from the culprits found so far (a Laplace
estimate, or the prior rate ``p`` when given).

Halving *infers* that the second half fails when the first passes. That holds only
for items that fail on their own: when a pool fails because two of its items
interact, both halves can pass. So an item the halving only deduced is confirmed
with a run of its own, and a pool whose failure is not explained by a single item
is reported back as an **unexplained pool**, for :mod:`culpa.search` to shrink into
a minimal failing set of two or more.

>>> from culpa.base import as_oracle
>>> bad = {'c07', 'c31'}
>>> found = split_culprits([f'c{i:02d}' for i in range(40)], as_oracle(lambda s: not bad & s))
>>> sorted(found.culprits), found.runs < 40
(['c07', 'c31'], True)
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, List, Mapping, Optional, Union

from culpa.base import Item, ItemSet, Verdict, set_key
from culpa.pooling import PoolSize, PoolState, as_pool_size, next_pool_size
from culpa.search import Evaluate

#: An item at least this likely to be broken is tested alone: no pool pays above it
#: (Ungar 1960).
ALONE_FROM = (3 - math.sqrt(5)) / 2


@dataclass
class Split:
    """What generalised binary splitting found."""

    culprits: List[Item] = field(default_factory=list)
    cleared: List[Item] = field(default_factory=list)
    #: Failing sets no single item explains: interactions (or flakes) to shrink.
    unexplained: List[ItemSet] = field(default_factory=list)
    runs: int = 0
    #: Why the search stopped early (a budget or an ERROR); empty when it finished.
    error: str = ""
    #: True when ``error`` is an ERROR verdict, not a budget.
    errored: bool = False
    #: Culprits the ``confirm`` oracle did not reproduce: evidence of a flaky oracle.
    refuted: List[ItemSet] = field(default_factory=list)


class _Stop(Exception):
    def __init__(self, why: str, *, errored: bool = False):
        super().__init__(why)
        self.why = why
        self.errored = errored


def check_risk(risk: Optional[Mapping[Item, float]]) -> dict:
    """``risk`` as a dict of probabilities, or a ``ValueError`` naming the first bad one.

    A risk is a *probability* that the item is broken, because the search acts on its
    value (at :data:`ALONE_FROM` an item is tested alone). Scores of another scale
    (lines of code, a fault-localisation rank) must be calibrated first, for example
    with :meth:`culpa.spectrum.Spectrum.as_risk`.

    >>> check_risk({'a': 0.2})
    {'a': 0.2}
    >>> check_risk({'a': 12})
    Traceback (most recent call last):
    ...
    ValueError: risk['a'] is 12: a risk is a probability, between 0 and 1. Calibrate scores first (Spectrum.as_risk).
    """
    risk = dict(risk or {})
    for item, value in risk.items():
        if not 0 <= value <= 1:
            raise ValueError(
                f"risk[{item!r}] is {value!r}: a risk is a probability, between 0 and 1. "
                "Calibrate scores first (Spectrum.as_risk)."
            )
    return risk


def split_culprits(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    p: Optional[float] = None,
    pool_size: Union[None, str, PoolSize] = None,
    risk: Optional[Mapping[Item, float]] = None,
    background: ItemSet = frozenset(),
    confirm_singles: bool = True,
    confirm: Optional[Evaluate] = None,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Split:
    """Find the items of ``items`` that fail on their own, by generalised binary splitting.

    Args:
        items: The candidates.
        evaluate: The oracle. Each test is ``evaluate(background | pool)``.
        p: Prior probability that an item is broken. ``None``: estimated as it goes.
        pool_size: How big the next pool is, when ``p`` is not known: a name of
            :data:`culpa.pooling.POOL_SIZES` (``'estimated'``, the default;
            ``'zigzag'``; ``'gallop'``) or a function of a
            :class:`culpa.pooling.PoolState`.
        risk: ``item -> probability it is broken`` (see :func:`check_risk`). Items at
            or above :data:`ALONE_FROM` are tested alone; the rest are pooled, least
            risky first.
        background: Items always present (already known good).
        confirm_singles: Run an item the halving only *deduced* (its half was never
            seen failing on its own) before calling it a culprit (default True).
            Without it an interaction inside a pool is misreported as a culprit; with
            it, the last set seen failing is reported as unexplained.
        confirm: An oracle that really runs a set again (for flaky oracles). When
            given, every culprit, deduced or seen, is run alone once more through it
            before it is believed; one that passes there is reported as unexplained.
        max_runs, max_seconds: Budgets; the answer so far is returned when one trips.
        on_event: ``(event_name, payload)`` progress callback: ``'split_run'`` after
            each run, ``'culprit'`` and ``'unexplained'`` as they are found.

    >>> from culpa.base import as_oracle
    >>> pair = {'a', 'b'}                     # fail only together
    >>> s = split_culprits('abcdefgh', as_oracle(lambda x: not pair <= x), p=0.1)
    >>> s.culprits, [set_key(u) for u in s.unexplained]
    ([], [('a', 'b')])

    A culprit next to an interaction is still found:

    >>> s = split_culprits('abcdefgh', as_oracle(lambda x: not (pair <= x or 'g' in x)), p=0.01)
    >>> s.culprits
    ['g']
    """
    background = frozenset(background)
    rule = as_pool_size(pool_size, p=p)
    risk = check_risk(risk)
    pending: List[Item] = list(items)
    if risk:
        alone = [i for i in pending if risk.get(i, 0.0) >= ALONE_FROM]
        pooled = sorted(
            (i for i in pending if risk.get(i, 0.0) < ALONE_FROM),
            key=lambda i: (risk.get(i, 0.0), str(i)),
        )
        pending = alone + pooled
        n_alone = len(alone)
    else:
        n_alone = 0
    result = Split()
    n_pooled = len(pending) - n_alone
    pooled_culprits = 0
    failures: List[bool] = []  # one per pool, single risky items apart
    started = time.monotonic()

    def emit(name: str, payload: dict) -> None:
        if on_event is not None:
            on_event(name, payload)

    def run(oracle: Evaluate, pool: Iterable[Item]) -> bool:
        """True when ``background | pool`` fails."""
        if max_runs is not None and result.runs >= max_runs:
            raise _Stop(f"max_runs ({max_runs}) reached")
        if max_seconds is not None and time.monotonic() - started >= max_seconds:
            raise _Stop(f"max_seconds ({max_seconds}) reached")
        subset = background | frozenset(pool)
        outcome = oracle(subset)
        if not getattr(outcome, "cached", False):
            result.runs += 1
        emit(
            "split_run",
            {"subset": set_key(map(str, subset)), "verdict": outcome.verdict.value},
        )
        if outcome.verdict is Verdict.ERROR:
            raise _Stop(
                getattr(outcome, "note", "") or "an evaluation could not be performed",
                errored=True,
            )
        return outcome.verdict is Verdict.FAIL

    def fails(pool: Iterable[Item]) -> bool:
        return run(evaluate, pool)

    try:
        while pending:
            pooled_now = n_alone == 0
            if pooled_now:
                state = PoolState(
                    total=n_pooled,
                    remaining=len(pending),
                    culprits=pooled_culprits,
                    failures=tuple(failures),
                )
                size = next_pool_size(rule, state)
            else:
                size = 1
                n_alone -= 1
            pool, pending = pending[:size], pending[size:]
            pool_failed = fails(pool)
            if pooled_now:
                failures.append(pool_failed)
            if not pool_failed:
                result.cleared.extend(pool)
                continue
            # Halve inside the failing pool. ``witnessed`` is the last set seen failing.
            group, witnessed = list(pool), frozenset(pool)
            inferred = False  # is the group's failure seen, or only deduced?
            while len(group) > 1:
                half = group[: len(group) // 2]
                if fails(half):
                    pending = group[len(group) // 2 :] + pending  # not cleared: retest
                    group, witnessed, inferred = half, frozenset(half), False
                else:
                    result.cleared.extend(half)
                    group, inferred = group[len(group) // 2 :], True
            (suspect,) = group
            if confirm is not None:
                believed = run(confirm, [suspect])
            elif inferred and confirm_singles:
                believed = fails([suspect])
            else:
                believed = True
            if not believed and confirm is not None and not inferred:
                result.refuted.append(frozenset({suspect}))
            if not believed:
                # No single item explains the last failure seen: an interaction (or
                # a flake). Its members leave ``cleared``; items pushed back from
                # larger failing groups are outside it and stay pending.
                result.unexplained.append(witnessed)
                result.cleared = [c for c in result.cleared if c not in witnessed]
                emit("unexplained", {"subset": set_key(map(str, witnessed))})
                continue
            result.culprits.append(suspect)
            pooled_culprits += pooled_now
            emit("culprit", {"item": str(suspect)})
    except _Stop as stop:
        result.error = stop.why
        result.errored = stop.errored
    return result
