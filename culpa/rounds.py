"""Many runs at once: find the culprits in two rounds, when machines are idle.

:func:`culpa.split.split_culprits` spends the fewest runs, but each run waits for the one
before it. With several machines the wait matters more than the count. A **round** is a
batch of runs started together, and :func:`split_in_two_rounds` needs two:

1. **Pools**: every item goes into a few pools, each shuffled differently. One pool that
   passes clears all its members.
2. **Singles**: every item that no passing pool cleared is run alone.

This is conservative two-stage group testing: every culprit was seen failing on its own,
so nothing is only deduced. With one pool per item it is Dorfman's scheme; with two to
four it needs fewer runs when few items are broken
(:func:`culpa.plan.two_round_design` chooses).

The seam is ``evaluate_many``: a list of sets in, their outcomes out, in the same order.
:func:`in_threads` makes one from an ordinary oracle; a CI that takes many jobs at once is
another.

>>> from culpa.base import as_oracle
>>> broken = {'c07', 'c31'}
>>> many = in_threads(as_oracle(lambda s: not broken & s), workers=4)
>>> found = split_in_two_rounds([f'c{i:02d}' for i in range(60)], many, p=0.03)
>>> sorted(found.culprits), found.rounds, found.runs < 60
(['c07', 'c31'], 2, True)
"""

from __future__ import annotations

import random
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from culpa.base import (
    Evaluate,
    EvaluateMany,
    Item,
    ItemSet,
    OutcomeLike,
    Verdict,
    ask_many,
    runs_of,
    set_key,
    why_unanswered,
)
from culpa.plan import two_round_design
from culpa.prereq import (
    Dependencies,
    close_down,
    edges_within,
    prerequisites_first,
)
from culpa.split import ALONE_FROM, Split, _Stop, check_risk

#: The rate of broken items the pools are sized for when nobody gives one.
ASSUMED_RATE = 0.02


def one_by_one(evaluate: Evaluate) -> EvaluateMany:
    """``evaluate`` as a batch oracle that runs the sets in turn: the default, no faster.

    :func:`split_in_two_rounds` gives it one set at a time, so that a budget in seconds is
    looked at before each run, and each run counts as a round.

    >>> from culpa.base import as_oracle
    >>> many = one_by_one(as_oracle(lambda s: 'b' not in s))
    >>> [outcome.verdict.value for outcome in many([frozenset('a'), frozenset('ab')])]
    ['pass', 'fail']
    """

    def evaluate_many(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
        return [evaluate(subset) for subset in subsets]

    evaluate_many.one_by_one = (
        True  # each run waits for the last: see ``split_in_two_rounds``
    )
    return evaluate_many


def in_threads(evaluate: Evaluate, *, workers: int) -> EvaluateMany:
    """``evaluate`` as a batch oracle that runs up to ``workers`` sets at the same time.

    ``evaluate`` must be safe to call from several threads: each call needs its own
    working copy of whatever it integrates the items into. What a
    :func:`culpa.tiered` oracle remembers of its tiers is kept (``failed_early``).
    """
    if workers < 1:
        raise ValueError(f"workers is at least 1, not {workers!r}.")

    def evaluate_many(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(evaluate, subsets))

    evaluate_many.at_once = workers
    if hasattr(evaluate, "failed_early"):
        evaluate_many.failed_early = evaluate.failed_early
    return evaluate_many


def shuffled_pools(
    items: Sequence[Item], *, size: int, copies: int, seed: int = 0
) -> List[List[Item]]:
    """Pools of at most ``size``, with every item in ``copies`` of them.

    The first copy keeps the order of ``items``, so neighbours that break together share
    a pool; the others are shuffled, so an item shares its pools with different ones.

    >>> shuffled_pools('abcdef', size=3, copies=1)
    [['a', 'b', 'c'], ['d', 'e', 'f']]
    >>> pools = shuffled_pools('abcdef', size=3, copies=2)
    >>> len(pools), sorted(pools[2] + pools[3])
    (4, ['a', 'b', 'c', 'd', 'e', 'f'])
    """
    if not items:
        return []
    rng = random.Random(seed)
    pools: List[List[Item]] = []
    order = list(items)
    for _ in range(copies):
        n_pools = -(-len(order) // size)
        # Dealt evenly: sizes differ by one at most, and no pool is left with a stray item.
        cuts = [round(k * len(order) / n_pools) for k in range(n_pools + 1)]
        pools.extend(order[a:b] for a, b in zip(cuts, cuts[1:]))
        order = rng.sample(order, len(order))
    return pools


def split_in_two_rounds(
    items: Iterable[Item],
    evaluate_many: EvaluateMany,
    *,
    p: Optional[float] = None,
    risk: Optional[Mapping[Item, float]] = None,
    depends_on: Optional[Dependencies] = None,
    confirm_many: Optional[EvaluateMany] = None,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    seed: int = 0,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Split:
    """Find the items of ``items`` that fail on their own, in two rounds of runs.

    Args:
        items: The candidates.
        evaluate_many: The batch oracle: ``[set, ...] -> [outcome, ...]``.
        p: Prior probability that an item is broken; it sizes the pools
            (:data:`ASSUMED_RATE` when ``None``). A wrong rate costs runs, never a
            wrong answer.
        risk: ``item -> probability it is broken``. Items at
            :data:`culpa.split.ALONE_FROM` or above are run alone in the first round.
        depends_on: ``item -> the item it needs``. A set is run with everything it
            needs, and an item that needs a culprit goes to ``Split.blocked``.
        confirm_many: A batch oracle that really runs a set again (for flaky ones): a
            third round, in which each culprit must fail once more to be believed.
        max_runs: Budget. A round that would pass it is cut short, and is the last.
        max_seconds: Budget, looked at before each batch (a batch is not interrupted).
        seed: Which shuffle the pools are drawn with.
        on_event: ``(event_name, payload)`` progress callback: ``'round'`` (how many
            sets) before each round, ``'split_run'`` for each of its runs, then ``'culprit'`` and
            ``'unexplained'``.

    Returns:
        A :class:`culpa.split.Split`, with its ``rounds`` counted. A failing set that no
        single item explains is in ``unexplained``, for :mod:`culpa.search` to shrink.

    >>> from culpa.base import as_oracle
    >>> pair = {'a', 'b'}                     # fail only together
    >>> many = one_by_one(as_oracle(lambda s: not (pair <= s or 'g' in s)))
    >>> s = split_in_two_rounds('abcdefgh', many, p=0.1)
    >>> s.culprits, [set_key(u) for u in s.unexplained]
    (['g'], [('a', 'b', 'c', 'd')])
    """
    pending = list(items)
    risk = check_risk(risk)
    parents = edges_within(depends_on or {}, pending)
    pending = prerequisites_first(pending, parents)
    result = Split()
    started = time.monotonic()

    def emit(name: str, payload: dict) -> None:
        if on_event is not None:
            on_event(name, payload)

    def closed(pool: Iterable[Item]) -> ItemSet:
        return close_down(pool, parents) if parents else frozenset(pool)

    def run_round(
        oracle: EvaluateMany, pools: Iterable[Iterable[Item]], seen: Dict[ItemSet, bool]
    ) -> None:
        """Run ``pools`` together, and note in ``seen`` which of them failed."""
        subsets = list(dict.fromkeys(closed(pool) for pool in pools))
        subsets = [subset for subset in subsets if subset not in seen]
        serial = getattr(oracle, "one_by_one", False)
        while subsets:
            if max_seconds is not None and time.monotonic() - started >= max_seconds:
                raise _Stop(f"max_seconds ({max_seconds}) reached")
            left = len(subsets) if max_runs is None else max_runs - result.runs
            if left < 1:
                raise _Stop(f"max_runs ({max_runs}) reached")
            # Answers the oracle had already are free, so a cut batch can leave budget.
            batch = 1 if serial else left
            ask(oracle, subsets[:batch], seen)
            del subsets[:batch]

    def ask(
        oracle: EvaluateMany, subsets: List[ItemSet], seen: Dict[ItemSet, bool]
    ) -> None:
        emit("round", {"sets": len(subsets)})
        outcomes = ask_many(oracle, subsets)
        paid = [runs_of(outcome) for outcome in outcomes]
        result.runs += sum(paid)
        result.rounds += max(paid)  # the runs of one set wait for each other
        errors: List[str] = []
        for subset, outcome in zip(subsets, outcomes):
            named = set_key(map(str, subset))
            emit("split_run", {"subset": named, "verdict": outcome.verdict.value})
            if (why := why_unanswered(outcome)) is not None:
                errors.append(why)
            else:
                seen[subset] = outcome.verdict is Verdict.FAIL
        if errors:
            raise _Stop(errors[0], errored=True)

    def passed(seen: Dict[ItemSet, bool]) -> ItemSet:
        return frozenset().union(*(s for s, failed in seen.items() if not failed))

    def fail_alone(seen: Dict[ItemSet, bool]) -> List[Item]:
        """The items whose own run failed, unless something they need is in doubt."""
        good = passed(seen)
        return [
            i
            for i in pending
            if seen.get(closed([i])) and closed([i]) - {i} <= good and i not in good
        ]

    alone = frozenset(i for i in pending if risk.get(i, 0.0) >= ALONE_FROM)
    pooled = [i for i in pending if i not in alone]
    size, copies = two_round_design(len(pooled), ASSUMED_RATE if p is None else p)
    pools = shuffled_pools(pooled, size=size, copies=copies, seed=seed)
    pools += [[i] for i in pending if i in alone]
    seen: Dict[ItemSet, bool] = {}
    again: Dict[ItemSet, bool] = {}
    try:
        run_round(evaluate_many, pools, seen)
        good = passed(seen)
        run_round(evaluate_many, ([i] for i in pending if i not in good), seen)
        if confirm_many is not None:
            run_round(confirm_many, ([i] for i in fail_alone(seen)), again)
    except _Stop as stop:
        result.error = stop.why
        result.errored = stop.errored

    culprits = fail_alone(seen)
    if confirm_many is not None:
        verdicts = {i: again.get(closed([i])) for i in culprits}  # None: not run again
        result.refuted = [frozenset({i}) for i in culprits if verdicts[i] is False]
        culprits = [i for i in culprits if verdicts[i]]
    result.culprits = culprits
    for item in culprits:
        emit("culprit", {"item": str(item)})
    broken = frozenset(culprits)
    result.blocked = [i for i in pending if (closed([i]) - {i}) & broken]
    if not result.error:  # else a member not run yet may explain the failure
        result.unexplained = [
            subset for subset, failed in seen.items() if failed and not subset & broken
        ]
    for subset in result.unexplained:
        emit("unexplained", {"subset": set_key(map(str, subset))})
    good = passed(seen).difference(broken, result.blocked, *result.unexplained)
    result.cleared = [i for i in pending if i in good]
    return result


def two_round_split(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    evaluate_many: Optional[EvaluateMany] = None,
    p: Optional[float] = None,
    risk: Optional[Mapping[Item, float]] = None,
    depends_on: Optional[Dependencies] = None,
    suspects: object = None,
    confirm: Optional[Evaluate] = None,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    seed: int = 0,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Split:
    """:func:`split_in_two_rounds`, called like :func:`culpa.split.split_culprits`.

    So it can be the ``split=`` of :func:`culpa.search.find_maximal_good_sets`, which
    hands a splitter that takes ``evaluate_many`` its own batch oracle, counted and
    budgeted. Without one, ``evaluate`` runs the sets one after the other: more runs than
    ``split_culprits``, for nothing. ``suspects`` is not used: every set of a round is
    chosen before any answer. ``confirm`` runs each culprit again, one after the other.

    >>> from culpa.base import as_oracle
    >>> broken = {'c07', 'c31'}
    >>> check = as_oracle(lambda s: not broken & s)
    >>> found = two_round_split([f'c{i:02d}' for i in range(60)], check,
    ...                         evaluate_many=in_threads(check, workers=4), p=0.03)
    >>> sorted(found.culprits), found.rounds
    (['c07', 'c31'], 2)
    """
    return split_in_two_rounds(
        items,
        one_by_one(evaluate) if evaluate_many is None else evaluate_many,
        p=p,
        risk=risk,
        depends_on=depends_on,
        confirm_many=None if confirm is None else one_by_one(confirm),
        max_runs=max_runs,
        max_seconds=max_seconds,
        seed=seed,
        on_event=on_event,
    )
