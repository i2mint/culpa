"""Find what broke: integrate everything, test once, localise only on failure.

The facade for the common case. You have ``items`` (changes, migrated modules,
flags) and an expensive ``evaluate`` (integrate these items, run the tests). You
want the culprits: the items that fail on their own, the **interactions** (sets
that fail only together, such as two translated modules whose shared state now
disagrees), and the largest set you can keep.

>>> from culpa.base import as_oracle
>>> broken = {'m3'}                       # fails on its own
>>> clash = {'m5', 'm7'}                  # fail only together
>>> ev = as_oracle(lambda s: not (broken & s) and not clash <= s)
>>> found = localize([f'm{i}' for i in range(10)], ev)
>>> [sorted(c) for c in found.culprits], [sorted(c) for c in found.interactions]
([['m3']], [['m5', 'm7']])
>>> sorted(found.dropped)
['m3', 'm5']

The default strategy, ``'split'``, composes the two searches of this package:
:func:`culpa.split.split_culprits` (generalised binary splitting, near the
information bound) finds the items that fail on their own, then
:func:`culpa.search.find_maximal_good_sets` shrinks whatever still fails without
them into interactions, and only stops on a set that passed as a whole.
``'conflicts'`` skips the splitting: fewer runs when nearly everything passes,
many more as soon as several items are broken.

Oracles of unequal cost compose with :func:`tiered`: cheap checks first, each a
*sound filter* (if the cheap check fails, the expensive one would too), so the
expensive tier only ever runs on sets the cheap ones passed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from culpa.base import Item, ItemSet, Outcome, OutcomeLike, Verdict, set_key
from culpa.evidence import Evidence
from culpa.prereq import Dependencies, close_up
from culpa.search import (
    Evaluate,
    find_maximal_good_sets,
    ordered,
    quickxplain,
)
from culpa.split import check_risk, split_culprits

#: The localisation strategies, by name.
STRATEGIES = ("split", "conflicts")


@dataclass
class Localization:
    """What a localisation found, and what it cost."""

    items: ItemSet
    #: Minimal failing sets of one item: each fails on its own.
    culprits: List[ItemSet] = field(default_factory=list)
    #: Minimal failing sets of two or more items: they fail only together.
    interactions: List[ItemSet] = field(default_factory=list)
    #: The largest good set found (the cheapest set of items to drop removed).
    kept: ItemSet = frozenset()
    #: Real oracle runs (cache hits are free and not counted).
    runs: int = 0
    #: True when ``kept`` is a *maximal* good set: it was run as a whole and passed,
    #: and adding back any dropped item makes it fail. False when a budget or an
    #: ERROR cut the search short (``kept`` is then empty or not maximal).
    exhausted: bool = False
    #: True when every minimal failing set was found (``all_conflicts=True`` and the
    #: search finished). By default the search stops at the first maximal good set,
    #: so further interactions among the dropped items may exist.
    conflicts_complete: bool = False
    stopped_because: str = ""
    #: Set when an evaluation could not be performed: the answer is unfinished.
    error: str = ""
    #: Failing sets that passed when run again: evidence of a flaky oracle.
    suspected_flakes: List[ItemSet] = field(default_factory=list)
    #: Items a search cut short (a budget, an ERROR) saw in a set that passed: none
    #: fails on its own, and no failing set seen lies within them, but they never ran
    #: all together, so they are not ``kept``. Empty when the search finished.
    cleared: ItemSet = frozenset()
    #: Items a search cut short has no answer for: never seen in a passing set, or
    #: caught in a failing set nothing explains yet. Run them by another route (one at
    #: a time, a person). Empty when the search finished.
    undecided: ItemSet = frozenset()

    @property
    def conflicts(self) -> List[ItemSet]:
        """All minimal failing sets, culprits first."""
        return self.culprits + self.interactions

    @property
    def dropped(self) -> ItemSet:
        """The items to leave out (or fix) so that the rest passes.

        Only items some run spoke against: when the search was cut short, the ones it
        did not get to are in ``cleared`` or ``undecided``, not here.
        """
        return self.items - self.kept - self.cleared - self.undecided

    def summary(self) -> str:
        """One paragraph for a person.

        >>> Localization(frozenset('ab'), culprits=[frozenset('a')], kept=frozenset('b'),
        ...              runs=3, exhausted=True).summary()
        'Kept 1 of 2 items in 3 runs. Culprits: a. The kept set is maximal.'

        A search cut short names what it did not settle:

        >>> print(localize('abcdefgh', lambda s: 'c' not in s, max_runs=3).summary())
        Kept 0 of 8 items in 3 runs. 1 cleared (not yet run together), 7 undecided. Stopped: aborted: max_runs (3) reached.
        """
        parts = [
            f"Kept {len(self.kept)} of {len(self.items)} items in {self.runs} runs."
        ]
        if self.culprits:
            parts.append(
                "Culprits: "
                + ", ".join(str(next(iter(c))) for c in self.culprits)
                + "."
            )
        if self.interactions:
            parts.append(
                "Interactions: "
                + "; ".join("+".join(sorted(map(str, c))) for c in self.interactions)
                + "."
            )
        if self.cleared or self.undecided:
            parts.append(
                f"{len(self.cleared)} cleared (not yet run together), "
                f"{len(self.undecided)} undecided."
            )
        if self.suspected_flakes:
            parts.append(f"{len(self.suspected_flakes)} suspected flake(s).")
        if self.error:
            parts.append(f"Unfinished: {self.error}.")
        else:
            if self.conflicts_complete:
                parts.append("Complete: every failing set was found.")
            elif self.exhausted:
                parts.append("The kept set is maximal.")
            else:
                parts.append(f"Stopped: {self.stopped_because}.")
        return " ".join(parts)


def _conflict_order(conflict: ItemSet) -> tuple:
    return (len(conflict), tuple(sorted(map(str, conflict))))


class _Cached:
    """A logged outcome, seen again: same answer, no cost."""

    cached = True

    def __init__(self, outcome: OutcomeLike):
        self._outcome = outcome

    def __getattr__(self, name):
        return getattr(self._outcome, name)


def accepting_bools(evaluate: Callable[[ItemSet], object]) -> Evaluate:
    """``evaluate``, with a plain ``True``/``False`` answer read as PASS/FAIL.

    >>> accepting_bools(lambda s: False)(frozenset('a')).verdict
    <Verdict.FAIL: 'fail'>
    """

    def evaluate_any(subset: ItemSet) -> OutcomeLike:
        result = evaluate(subset)
        if isinstance(result, bool):
            return Outcome(frozenset(subset), Verdict.PASS if result else Verdict.FAIL)
        return result

    return evaluate_any


def cached(evaluate: Evaluate) -> Evaluate:
    """``evaluate`` with a memory: a set is never run twice.

    >>> from culpa.base import as_oracle
    >>> calls = []
    >>> ev = cached(as_oracle(lambda s: calls.append(s) or True))
    >>> _ = ev(frozenset('a')); again = ev(frozenset('a'))
    >>> len(calls), again.cached
    (1, True)
    """
    memo: Dict[ItemSet, OutcomeLike] = {}

    def evaluate_once(subset: ItemSet) -> OutcomeLike:
        subset = frozenset(subset)
        if subset in memo:
            return _Cached(memo[subset])
        result = evaluate(subset)
        if result.verdict in (Verdict.PASS, Verdict.FAIL):
            memo[subset] = result  # an ERROR is not an answer; it may be retried
        return result

    return evaluate_once


def tiered(
    *tiers: Evaluate,
    on_tier: Optional[Callable[[int, ItemSet, OutcomeLike], None]] = None,
) -> Evaluate:
    """One oracle from several, cheapest first: the first one that does not pass decides.

    Each tier must be a **sound filter** for the ones after it: if it fails on a
    set, the later tiers would fail on it too (a set that does not compile fails
    its end-to-end tests). Then the expensive tier runs only on sets every cheaper
    tier passed, and nothing is lost by stopping early.

    ``on_tier(index, subset, outcome)`` is called after every tier that runs, so
    a caller can price the tiers (see :mod:`culpa.cost`).

    >>> from culpa.base import as_oracle
    >>> ran = []
    >>> compiles = as_oracle(lambda s: ran.append('compile') or 'syntax_error' not in s)
    >>> e2e = as_oracle(lambda s: ran.append('e2e') or 'wrong_total' not in s)
    >>> ev = tiered(compiles, e2e)
    >>> ev(frozenset({'syntax_error'})).verdict, ran
    (<Verdict.FAIL: 'fail'>, ['compile'])
    """
    if not tiers:
        raise ValueError("tiered() needs at least one oracle.")

    def evaluate(subset: ItemSet) -> OutcomeLike:
        result = None
        for index, tier in enumerate(tiers):
            result = tier(subset)
            if on_tier is not None:
                on_tier(index, subset, result)
            if result.verdict is not Verdict.PASS:
                return result
        return result

    return evaluate


def localize(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    strategy: str = "split",
    p: Optional[float] = None,
    risk: Optional[Mapping[Item, float]] = None,
    shrink: Callable[..., ItemSet] = quickxplain,
    known_culprits: Iterable[Item] = (),
    known_conflicts: Iterable[Iterable[Item]] = (),
    depends_on: Optional[Dependencies] = None,
    weight: Optional[Callable[[Item], float]] = None,
    confirm: Optional[Evaluate] = None,
    all_conflicts: bool = False,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    use_cache: bool = True,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Localization:
    """Test all ``items`` together; when that fails, find the culprits and interactions.

    Args:
        items: What can be in or out (hashable ids; they are ordered by ``str``).
        evaluate: The oracle, ``set -> outcome`` (or ``set -> bool``, True meaning
            good). Compose tiers with :func:`tiered`.
        strategy: ``'split'`` (default) or ``'conflicts'``; see the module docstring.
        p: Prior probability that an item is broken (``'split'`` sizes its pools from
            it); estimated from the culprits found when ``None``.
        risk: ``item -> probability it is broken``, between 0 and 1 (a
            ``ValueError`` otherwise). Items at :data:`culpa.split.ALONE_FROM` or above
            are tested alone; the rest are pooled least risky first, and shrinking
            tries the riskiest first. A per-unit failure history fits as is; scores
            of another scale (a fault-localisation score, lines of code) must be
            calibrated first: :meth:`culpa.spectrum.Spectrum.as_risk`.
        shrink: How a failing set is shrunk to one minimal failing set:
            :func:`culpa.search.quickxplain` (default), ``halve_first`` (generalised
            binary splitting, as merge queues bisect), ``shrink_linear`` (one at a time).
        known_culprits: Items already known to fail on their own (a cheap per-item
            check, such as compiling each unit alone, found them): free conflicts.
        known_conflicts: Sets already known to fail together.
        depends_on: ``item -> the item it needs`` (prerequisites): only sets closed
            under it are tested, see :mod:`culpa.prereq`. Splitting tests arbitrary
            pools, so with prerequisites the ``'conflicts'`` search is used.
        weight: ``item -> cost of dropping it`` (higher means keep it).
        confirm: An oracle that really runs a set again, used to confirm each minimal
            failing set (culprits included) once before believing it (for flaky
            oracles). A plain bool oracle is accepted.
        all_conflicts: Find every minimal failing set, not only those that stand
            between the items and one maximal good set (default False: cheaper). Sets
            ``conflicts_complete`` when the search finishes.
        max_runs, max_seconds: Budgets; the answer so far is returned when one trips,
            with the items it does not settle in ``undecided``.
        use_cache: Never run the same set twice (default True).
        on_event: ``(event_name, payload)`` progress callback.

    Returns:
        A :class:`Localization`.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy is one of {STRATEGIES}, not {strategy!r}.")
    universe = frozenset(items)
    risk = check_risk(risk) if risk is not None else None
    evaluate = accepting_bools(evaluate)
    if confirm is not None:
        confirm = accepting_bools(confirm)
    oracle = cached(evaluate) if use_cache else evaluate
    parents = {
        child: parent
        for child, parent in (depends_on or {}).items()
        if child in universe and parent in universe
    }
    evidence = Evidence()
    oracle = evidence.recording(oracle)
    if confirm is not None:
        confirm = evidence.recording(confirm)
    known = [frozenset({c}) for c in known_culprits if c in universe]
    known += [k for k in (frozenset(c) & universe for c in known_conflicts) if k]
    split_runs = 0
    flakes: List[ItemSet] = []
    started = time.monotonic()

    def remaining_runs() -> Optional[int]:
        return None if max_runs is None else max(0, max_runs - split_runs)

    def remaining_seconds() -> Optional[float]:
        if max_seconds is None:
            return None
        return max(0.0, max_seconds - (time.monotonic() - started))

    def unsettled(conflicts: Sequence[ItemSet], kept: ItemSet = frozenset()) -> dict:
        """``cleared`` and ``undecided``, for an answer cut short."""
        # What needs a culprit goes with it, though no run could show that.
        lost = close_up((i for c in conflicts if len(c) == 1 for i in c), parents)
        cleared, undecided = evidence.sort_items(
            universe - kept - lost, conflicts=conflicts
        )
        return {"cleared": cleared, "undecided": undecided}

    def unfinished(why: str, *, errored: bool) -> Localization:
        conflicts = sorted(known, key=_conflict_order)
        return Localization(
            items=universe,
            **unsettled(conflicts),
            culprits=[c for c in conflicts if len(c) == 1],
            interactions=[c for c in conflicts if len(c) > 1],
            runs=split_runs,
            stopped_because=f"aborted: {why}",
            error=why if errored else "",
        )

    # Splitting tests arbitrary pools, which prerequisites forbid: search conflicts.
    if strategy == "split" and not depends_on:
        candidates = universe - frozenset().union(*known) if known else universe
        if max_runs is not None and max_runs < 1:
            return unfinished(f"max_runs ({max_runs}) reached", errored=False)
        first = oracle(candidates)
        if not getattr(first, "cached", False):
            split_runs += 1
        if first.verdict is Verdict.ERROR:
            why = getattr(first, "note", "") or "an evaluation could not be performed"
            return unfinished(why, errored=True)
        if first.verdict is Verdict.FAIL:
            found = split_culprits(
                sorted(candidates, key=str),
                oracle,
                p=p,
                risk=risk,
                confirm=confirm,
                max_runs=remaining_runs(),
                max_seconds=remaining_seconds(),
                on_event=on_event,
            )
            split_runs += found.runs
            known += [frozenset({c}) for c in found.culprits]
            flakes = list(found.refuted)
            if found.error:
                why = found.error
                if why.startswith("max_runs"):
                    why = f"max_runs ({max_runs}) reached"  # the caller's budget
                partial = unfinished(why, errored=found.errored)
                partial.suspected_flakes = flakes
                return partial
    if risk is not None:
        shrink = ordered(
            shrink, key=lambda item: (-float(risk.get(item, 0.0)), str(item))
        )
    state = find_maximal_good_sets(
        universe,
        oracle,
        known_conflicts=known,
        depends_on=depends_on,
        weight=weight,
        max_evaluations=remaining_runs(),
        max_seconds=remaining_seconds(),
        max_sets=None if all_conflicts else 1,
        shrink=shrink,
        confirm=confirm,
        on_event=on_event,
    )
    finished = bool(state.maximal_good_sets) and not state.error
    if all_conflicts:
        finished = finished and state.exhausted

    def drop_cost(good: ItemSet) -> tuple:
        dropped = universe - good
        cost = sum(weight(i) for i in dropped) if weight else len(dropped)
        return (cost, len(dropped), tuple(sorted(map(str, dropped))))

    goods = state.maximal_good_sets
    kept = min(goods, key=drop_cost) if goods else frozenset()
    conflicts = sorted(state.conflicts, key=_conflict_order)
    exhausted = bool(goods) and not state.error
    return Localization(
        items=universe,
        **({} if exhausted else unsettled(conflicts, kept)),
        culprits=[c for c in conflicts if len(c) == 1],
        interactions=[c for c in conflicts if len(c) > 1],
        kept=kept,
        runs=split_runs + state.evaluations,
        exhausted=exhausted,
        conflicts_complete=all_conflicts and finished,
        stopped_because=state.stopped_because,
        error=state.error,
        suspected_flakes=flakes + list(state.suspected_flakes),
    )
