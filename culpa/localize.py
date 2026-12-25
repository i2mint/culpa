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
many more as soon as several items are broken. ``'two-round'`` is for idle machines: more
runs than ``'split'``, but the culprits are found in two batches (:mod:`culpa.rounds`).
``'blocks'`` is between them: about the runs of ``'split'``, blocks of items split side by
side, one block to a machine (:mod:`culpa.blocks`).

Oracles of unequal cost compose with :func:`tiered`: cheap checks first, each a
*sound filter* (if the cheap check fails, the expensive one would too), so the
expensive tier only ever runs on sets the cheap ones passed. A cheap check that is not
sound fails good items with it; ``confirm=`` the expensive check alone finds them again,
and :attr:`Localization.tiers_disagree` names the sets it was wrong on.
"""

from __future__ import annotations

import math
import time
from functools import partial
from dataclasses import dataclass, field
from typing import (
    Callable,
    Dict,
    Iterable,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    Union,
)

from culpa.base import (
    Item,
    ItemSet,
    Outcome,
    OutcomeLike,
    Verdict,
    accepting_bools,
    accepting_bools_many,
    keeping_tiers,
    like_batch,
    runs_of,
    set_key,
    why_unanswered,
)
from culpa.clusters import cluster_groups, split_clusters
from culpa.evidence import Evidence
from culpa.pooling import PoolSize, as_pool_size
from culpa.prereq import (
    Dependencies,
    close_down,
    edges_within,
    largest_closed_subset,
)
from culpa.hitting import MAX_CHECKS
from culpa.search import (
    SHRINKS,
    Evaluate,
    find_maximal_good_sets,
    ordered,
    quickxplain,
)
from culpa.blocks import block_split
from culpa.rounds import EvaluateMany, ask_many, one_by_one, two_round_split
from culpa.split import Split, check_risk, split_culprits

#: The localisation strategies, by name.
STRATEGIES = ("split", "conflicts", "two-round", "blocks")


@dataclass
class Localization:
    """What a localisation found, and what it cost."""

    items: ItemSet
    #: Minimal failing sets of one item: each fails on its own.
    culprits: List[ItemSet] = field(default_factory=list)
    #: Minimal failing sets of two or more items: they fail only together.
    interactions: List[ItemSet] = field(default_factory=list)
    #: The largest good set found (the cheapest set of items to drop removed): it ran as
    #: a whole and passed.
    kept: ItemSet = frozenset()
    #: Real oracle runs (cache hits are free and not counted).
    runs: int = 0
    #: Batches of runs asked for together: as many as ``runs`` when each waits for the last.
    rounds: int = 0
    #: True when ``kept`` is a *maximal* good set: it was run as a whole and passed,
    #: and adding back any dropped item makes it fail. False when a budget or an
    #: ERROR cut the search short (``kept`` is then the best set that passed so far).
    exhausted: bool = False
    #: False when another set may drop less than ``kept``, which is maximal all the same:
    #: too many interactions overlap to compare every way of resolving them
    #: (``max_checks``), or prerequisites made ``kept`` drop more than the interactions ask
    #: for. It says something of a finished search only (``exhausted``).
    cheapest_proven: bool = True
    #: True when every minimal failing set was found (``all_conflicts=True`` and the
    #: search finished). By default the search stops at the first maximal good set,
    #: so further interactions among the dropped items may exist.
    conflicts_complete: bool = False
    stopped_because: str = ""
    #: Set when an evaluation could not be performed: the answer is unfinished.
    error: str = ""
    #: Failing sets that passed when run again: evidence of a flaky oracle. A set a
    #: cheaper tier of :func:`tiered` failed is in ``tiers_disagree`` instead.
    suspected_flakes: List[ItemSet] = field(default_factory=list)
    #: Sets a cheaper tier of :func:`tiered`, not its last, failed, and that the full check
    #: passed when run again: the tiers disagree on them. Either that tier is not a sound
    #: filter (it fails what the full check passes, always or now and then), or the full
    #: check passed them falsely (``until_sure`` guards against false failures only). It is
    #: ``confirm`` that runs them again, see :func:`tiered`; without a cache
    #: (``use_cache=False``) the oracle itself may too. The smallest of those seen (none
    #: holds another): a disagreement seen only inside a larger one is left out, and so is
    #: a cheaper tier that fails a set and passes it again within one call of ``confirm``.
    tiers_disagree: List[ItemSet] = field(default_factory=list)
    #: How sure each conflict is to be real, a probability: for those run again by a
    #: ``confirm`` that says so (:func:`culpa.confidence.until_sure`), and that never passed.
    confidence: Dict[ItemSet, float] = field(default_factory=dict)
    #: After a search cut short (a budget, an ERROR): items seen in a set that passed, and
    #: in no failure still to explain. ``kept | cleared`` is the next set worth running.
    #: Empty when the search finished.
    cleared: ItemSet = frozenset()
    #: After a search cut short: items no run settles, to run by another route (one at a
    #: time, a person). Never in a set that passed, or in a failing set of which it is
    #: not settled which member has to go. Empty when the search finished.
    undecided: ItemSet = frozenset()

    @property
    def conflicts(self) -> List[ItemSet]:
        """All minimal failing sets, culprits first."""
        return self.culprits + self.interactions

    @property
    def dropped(self) -> ItemSet:
        """The items to leave out (or fix): added back to ``kept``, each is known to fail.

        When the search finished, that is every item not kept. When it was cut short the
        rest may be ``cleared`` or ``undecided`` instead, so ``items - dropped`` is then
        *not* a set that passed: only ``kept`` is.
        """
        return self.items - self.kept - self.cleared - self.undecided

    def summary(self) -> str:
        """One paragraph for a person.

        >>> Localization(frozenset('ab'), culprits=[frozenset('a')], kept=frozenset('b'),
        ...              runs=3, exhausted=True).summary()
        'Kept 1 of 2 items in 3 runs. Culprits: a. The kept set is maximal.'

        A search cut short names what it did not settle:

        >>> print(localize('abcdefgh', lambda s: 'c' not in s, max_runs=3).summary())
        Kept 1 of 8 items in 3 runs. 0 cleared but not yet run with the kept set, 7 undecided. Stopped: aborted: max_runs (3) reached.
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
        if self.confidence:
            least = _percent(min(self.confidence.values()))
            parts.append(f"{len(self.confidence)} confirmed, at least {least} sure.")
        if self.cleared or self.undecided:
            parts.append(
                f"{len(self.cleared)} cleared but not yet run with the kept set, "
                f"{len(self.undecided)} undecided."
            )
        if self.suspected_flakes:
            parts.append(f"{len(self.suspected_flakes)} suspected flake(s).")
        if self.tiers_disagree:
            parts.append(
                f"{len(self.tiers_disagree)} set(s) the tiers disagree on: "
                "a cheaper tier failed what the full check passed."
            )
        if self.error:
            parts.append(f"Unfinished: {self.error}.")
        else:
            if self.conflicts_complete:
                parts.append("Complete: every failing set was found.")
            elif self.exhausted:
                parts.append("The kept set is maximal.")
                if not self.cheapest_proven:
                    parts.append("Another may drop less: not every way was compared.")
            else:
                parts.append(f"Stopped: {self.stopped_because}.")
        return " ".join(parts)


def _refuse_several_prerequisites(depends_on: Dependencies, items: ItemSet) -> None:
    """An item needs one other at most; several would be ignored without a word.

    >>> _refuse_several_prerequisites({'c': ('a', 'b')}, frozenset('abc'))
    Traceback (most recent call last):
      ...
    ValueError: depends_on gives 'c' a collection, ('a', 'b'): an item needs one other at most, which may need another in turn.
    """

    def is_collection(needed) -> bool:
        if isinstance(needed, (list, set)):
            return True  # not hashable, so not an item
        if not isinstance(needed, (tuple, frozenset)) or needed in items:
            return False
        return bool(needed) and items.issuperset(needed)  # else an item not here

    for item, needed in depends_on.items():
        if item in items and is_collection(needed):
            raise ValueError(
                f"depends_on gives {item!r} a collection, {needed!r}: an item needs one "
                "other at most, which may need another in turn."
            )


def _percent(chance: float) -> str:
    """``chance`` as a percentage, rounded down: it never claims more than there is.

    >>> _percent(0.9987), _percent(0.5)
    ('99.8%', '50%')
    """
    return f"{math.floor(chance * 1000) / 10:g}%"


def _conflict_order(conflict: ItemSet) -> tuple:
    return (len(conflict), tuple(sorted(map(str, conflict))))


class _Cached:
    """A logged outcome, seen again: same answer, no cost."""

    cached = True

    def __init__(self, outcome: OutcomeLike):
        self._outcome = outcome

    def __getattr__(self, name):
        return getattr(self._outcome, name)


def cached(evaluate: Evaluate) -> Evaluate:
    """``evaluate`` with a memory: a set is never run twice.

    >>> from culpa.base import as_oracle
    >>> calls = []
    >>> ev = cached(as_oracle(lambda s: calls.append(s) or True))
    >>> _ = ev(frozenset('a')); again = ev(frozenset('a'))
    >>> len(calls), again.cached
    (1, True)
    """
    once = _single(_cached_many(one_by_one(accepting_bools(evaluate)), {}))
    return keeping_tiers(evaluate, once)


class _TierNotes:
    """What one search saw of the tiers of its oracle: the oracle's own record lives on.

    ``failed`` are the sets a cheaper tier failed in this search, even once: a tier that
    fails now and then may pass the same set when it runs again.

    >>> oracle = tiered(lambda s: 'x' not in s, lambda s: True)
    >>> notes = _TierNotes(oracle)
    >>> _ = notes.noting(oracle)(frozenset('x')), notes.noting(oracle)(frozenset('a'))
    >>> notes.failed == {frozenset('x')}, len(notes.asked)
    (True, 2)
    """

    def __init__(self, *oracles: Optional[Callable]):
        given = [oracle for oracle in oracles if hasattr(oracle, "failed_early")]
        self._records = [oracle.failed_early for oracle in given]
        self._cheaper_tiers = next(
            (g.cheaper_tiers for g in given if hasattr(g, "cheaper_tiers")), None
        )
        self.asked: Set[ItemSet] = set()
        self.failed: Set[ItemSet] = set()
        self.passed: Set[ItemSet] = (
            set()
        )  # by every tier, before or after such a failure

    def _note(self, subset: ItemSet, outcome: OutcomeLike) -> None:
        # After an ERROR, what the record says of the set is from an earlier run.
        if outcome.verdict is Verdict.FAIL:
            if any(subset in record for record in self._records):
                self.failed.add(subset)
        elif outcome.verdict is Verdict.PASS:
            self.passed.add(subset)

    def noting(self, evaluate: Evaluate) -> Evaluate:
        """``evaluate``, noting each set it is asked and whether a cheaper tier failed it."""

        def evaluate_noted(subset: ItemSet) -> OutcomeLike:
            subset = frozenset(subset)
            self.asked.add(subset)
            outcome = evaluate(subset)
            self._note(subset, outcome)
            return outcome

        return evaluate_noted

    def noting_many(self, evaluate_many: EvaluateMany) -> EvaluateMany:
        """:meth:`noting`, for a batch oracle."""

        def evaluate_noted(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
            asked = [frozenset(subset) for subset in subsets]
            self.asked.update(asked)
            outcomes = evaluate_many(subsets)
            for subset, outcome in zip(asked, outcomes):
                self._note(subset, outcome)
            return outcomes

        return like_batch(evaluate_many, evaluate_noted)

    def are_run_by(self, oracle: Optional[Callable]) -> bool:
        """Whether ``oracle`` keeps the same record: it then runs these very tiers."""
        record = getattr(oracle, "failed_early", None)
        return any(record is known for known in self._records)

    def ask_cheaper_tiers(self, subset: ItemSet) -> None:
        """Run the cheaper tiers alone on a set this search did not ask the oracle."""
        if self._cheaper_tiers is not None and subset not in self.asked:
            self.asked.add(subset)  # once is enough
            if self._cheaper_tiers(subset) is not None:
                self.failed.add(subset)


def _single(evaluate_many: EvaluateMany) -> Evaluate:
    """An oracle for one set, from one for a batch."""

    def evaluate(subset: ItemSet) -> OutcomeLike:
        return evaluate_many([frozenset(subset)])[0]

    return evaluate


def _cached_many(
    evaluate_many: EvaluateMany, memo: Dict[ItemSet, OutcomeLike]
) -> EvaluateMany:
    """``evaluate_many``, running only the sets not in ``memo``, where it adds its answers.

    >>> from culpa.base import as_oracle
    >>> batches = []
    >>> run = one_by_one(as_oracle(lambda s: True))
    >>> many = _cached_many(lambda sets: batches.append(len(sets)) or run(sets), {})
    >>> _ = many([frozenset('a')]); again = many([frozenset('a'), frozenset('b')])
    >>> batches, [getattr(outcome, 'cached', False) for outcome in again]
    ([1, 1], [True, False])
    """

    def evaluate_new(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
        answers = {s: _Cached(memo[s]) for s in subsets if s in memo}
        new = [s for s in subsets if s not in answers]
        for subset, outcome in zip(new, ask_many(evaluate_many, new) if new else ()):
            answers[subset] = outcome
            if outcome.verdict in (Verdict.PASS, Verdict.FAIL):
                memo[subset] = outcome  # an ERROR is not an answer; it may be retried
        return [answers[s] for s in subsets]

    return evaluate_new


def tiered(
    *tiers: Evaluate,
    on_tier: Optional[Callable[[int, ItemSet, OutcomeLike], None]] = None,
) -> Evaluate:
    """One oracle from several, cheapest first: the first one that does not pass decides.

    Each tier should be a **sound filter** for the ones after it: if it fails on a
    set, the later tiers would fail on it too (a set that does not compile fails
    its end-to-end tests). Then the expensive tier runs only on sets every cheaper
    tier passed, and nothing is lost by stopping early.

    ``on_tier(index, subset, outcome)`` is called after every tier that runs, so
    a caller can price the tiers (see :mod:`culpa.cost`). A tier may answer with a bool.

    >>> ran = []
    >>> compiles = lambda s: ran.append('compile') or 'syntax_error' not in s
    >>> e2e = lambda s: ran.append('e2e') or 'wrong_total' not in s
    >>> ev = tiered(compiles, e2e)
    >>> ev(frozenset({'syntax_error'})).verdict, ran
    (<Verdict.FAIL: 'fail'>, ['compile'])

    **A tier that is not sound.** One that *passes* a set a later tier fails costs
    nothing but runs: the later tier runs and decides. One that *fails* a set the
    last tier passes (a linter stricter than the tests, a check that fails now and
    then) decides wrongly, and the search believes it: the good items it fails are
    reported as culprits, with nothing to tell them from the real ones. Give
    ``confirm=`` the last tier alone (``culpa.until_sure(last)`` if it is flaky too),
    not the tiered oracle, which would fail them again: each culprit and
    interaction is then run again by the full check before it is believed, and a
    set the full check passes is kept. :func:`localize` reports such sets in
    ``tiers_disagree``, apart from the ``suspected_flakes`` of the full check.

    >>> lint = lambda s: 'long_line' not in s     # stricter than the tests
    >>> tests = lambda s: 'wrong_total' not in s
    >>> items = ['long_line', 'wrong_total', 'ok']
    >>> [sorted(c) for c in localize(items, tiered(lint, tests)).culprits]
    [['long_line'], ['wrong_total']]
    >>> found = localize(items, tiered(lint, tests), confirm=tests)
    >>> [sorted(c) for c in found.culprits], sorted(found.kept)
    ([['wrong_total']], ['long_line', 'ok'])
    >>> [sorted(s) for s in found.tiers_disagree], found.suspected_flakes
    ([['long_line']], [])

    The returned oracle remembers, in ``failed_early``, each set a tier before the
    last failed (set -> that tier's index), until it is run again and no tier before
    the last fails it, or the last fails it too. An entry stays when the last tier
    answers ERROR, and the record never shrinks on its own: :func:`localize` reads of
    it only the sets asked in its own search. ``cheaper_tiers(subset)`` runs every
    tier but the last on a set, and records it there if one fails it: when ``confirm``
    passes a set this oracle did not run in the search (a culprit the splitting only
    deduced), :func:`localize` asks it, so that the smallest set is named; not when
    ``confirm`` is made from this same oracle, nor once ``max_seconds`` is spent. Those
    runs are of the cheaper tiers only, not counted in ``runs`` (``on_tier`` sees
    them), and happen with sound tiers too.
    :func:`cached`, :func:`culpa.in_threads` and :func:`culpa.until_sure` keep both,
    so give them this same oracle; another wrapper of yours drops them (give it both
    attributes to keep them), and the disagreements are then reported as
    ``suspected_flakes``.
    """
    if not tiers:
        raise ValueError("tiered() needs at least one oracle.")
    tiers = tuple(map(accepting_bools, tiers))
    last = len(tiers) - 1
    failed_early: Dict[ItemSet, int] = {}

    def evaluate(subset: ItemSet) -> OutcomeLike:
        result = None
        for index, tier in enumerate(tiers):
            result = tier(subset)
            if on_tier is not None:
                on_tier(index, subset, result)
            if result.verdict is not Verdict.PASS:
                break
        if result.verdict is Verdict.FAIL and index < last:
            failed_early[frozenset(subset)] = index
        elif result.verdict in (Verdict.PASS, Verdict.FAIL):
            # Every cheaper tier passed it now, or the full check fails it too.
            failed_early.pop(frozenset(subset), None)
        return result

    def cheaper_tiers(subset: ItemSet) -> Optional[int]:
        """Every tier but the last on ``subset``: the index of the one that fails it."""
        for index, tier in enumerate(tiers[:-1]):
            result = tier(subset)
            if on_tier is not None:
                on_tier(index, subset, result)
            if result.verdict is Verdict.FAIL:
                failed_early[frozenset(subset)] = index
                return index
            if result.verdict is not Verdict.PASS:
                return None
        failed_early.pop(frozenset(subset), None)
        return None

    evaluate.failed_early = failed_early
    evaluate.cheaper_tiers = cheaper_tiers
    return evaluate


def localize(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    strategy: str = "split",
    evaluate_many: Optional[EvaluateMany] = None,
    p: Optional[float] = None,
    pool_size: Union[None, str, PoolSize] = None,
    risk: Optional[Mapping[Item, float]] = None,
    clusters: Optional[Iterable[Iterable[Item]]] = None,
    shrink: Union[str, Callable[..., ItemSet]] = quickxplain,
    known_culprits: Iterable[Item] = (),
    known_conflicts: Iterable[Iterable[Item]] = (),
    depends_on: Optional[Dependencies] = None,
    weight: Optional[Callable[[Item], float]] = None,
    confirm: Optional[Evaluate] = None,
    all_conflicts: bool = False,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    max_checks: Optional[int] = MAX_CHECKS,
    use_cache: bool = True,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Localization:
    """Test all ``items`` together; when that fails, find the culprits and interactions.

    Args:
        items: What can be in or out (hashable ids; they are ordered by ``str``).
        evaluate: The oracle, ``set -> outcome`` (or ``set -> bool``, True meaning
            good). Compose tiers with :func:`tiered`.
        strategy: ``'split'`` (default), ``'conflicts'``, ``'two-round'`` or
            ``'blocks'``; see the module docstring.
        evaluate_many: For every strategy but ``'split'``: the oracle for a batch of
            sets, ``[set, ...] -> [outcome, ...]``, such as
            ``culpa.in_threads(evaluate, workers=8)``. Default: ``evaluate``, one set
            after the other. The two rounds and the blocks use it (as many blocks as
            its ``at_once`` says), and the search for interactions
            (see :func:`culpa.search.find_maximal_good_sets`, also for what a budget
            does to it). A run nothing can be
            batched with (everything together, the kept set) goes through ``evaluate``,
            and ``confirm`` reruns the culprits one after the other.
        p: Prior probability that an item is broken (``'split'`` sizes its pools from
            it); estimated from the culprits found when ``None``. ``'two-round'`` cannot
            estimate it, and assumes :data:`culpa.rounds.ASSUMED_RATE`.
        pool_size: How ``'split'`` and ``'blocks'`` size their pools when ``p`` is not
            known:
            ``'gallop'`` (default: fewer runs when at most about one item in ten is
            broken, a few percent more otherwise), ``'estimated'`` (the default up
            to 0.0.17), ``'zigzag'`` (when only a handful are), or a function; see
            :mod:`culpa.pooling`.
        risk: ``item -> probability it is broken``, between 0 and 1 (a
            ``ValueError`` otherwise). Items at :data:`culpa.split.ALONE_FROM` or above
            are tested alone; the rest are pooled (least risky first by ``'split'``), and
            shrinking tries the riskiest first. A per-unit failure history fits as is; scores
            of another scale (a fault-localisation score, lines of code) must be
            calibrated first: :meth:`culpa.spectrum.Spectrum.as_risk`.
        clusters: Groups of items that tend to break together (the modules of a package,
            the flags of a feature): ``'split'`` looks for the failing groups first,
            then inside each. Items in no group stand alone. Not used by the
            ``'conflicts'`` search, nor with ``depends_on``. With loose groups leave
            ``p`` out; see :mod:`culpa.clusters`.
        shrink: How a failing set is shrunk to one minimal failing set:
            :func:`culpa.search.quickxplain` (default), ``halve_first`` (generalised
            binary splitting, as merge queues bisect), ``shrink_linear`` (one at a time);
            or the name of one in :data:`culpa.search.SHRINKS`.
        known_culprits: Items already known to fail on their own (a cheap per-item
            check, such as compiling each unit alone, found them): free conflicts.
        known_conflicts: Sets already known to fail together. One with a member that is
            not in ``items`` cannot fail here, and is left out.
        depends_on: ``item -> the item it needs`` (prerequisites): only sets closed
            under it are tested, see :mod:`culpa.prereq`. What needs a culprit goes with
            it, unrun.
        weight: ``item -> cost of dropping it`` (higher means keep it).
        confirm: An oracle that really runs a set again, used to confirm each minimal
            failing set (culprits included) once before believing it (for flaky
            oracles). A plain bool oracle is accepted. For more than one run, and a
            confidence: ``culpa.until_sure(evaluate)``. Its runs are counted, but a
            budget is not looked at between them.
        all_conflicts: Find every minimal failing set, not only those that stand
            between the items and one maximal good set (default False: cheaper). Sets
            ``conflicts_complete`` when the search finishes.
        max_runs, max_seconds: Budgets; the answer so far is returned when one trips,
            with the items it does not settle in ``undecided``. A run, or a batch given
            to ``evaluate_many``, is not interrupted: seconds are checked before each.
        max_checks: Work spent on choosing the cheapest items to drop when interactions
            overlap (see :func:`culpa.search.find_maximal_good_sets`): no runs, only
            time. ``None``: until the cheapest is proven.
        use_cache: Never run the same set twice (default True).
        on_event: ``(event_name, payload)`` progress callback.

    Returns:
        A :class:`Localization`.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy is one of {STRATEGIES}, not {strategy!r}.")
    in_rounds = strategy == "two-round"
    if evaluate_many is not None and strategy == "split":
        raise ValueError(
            "evaluate_many is for strategy='two-round', 'blocks' or 'conflicts': "
            "'split' runs one set at a time."
        )
    if strategy == "blocks" and clusters is not None:
        raise ValueError(
            "clusters are for strategy='split': 'blocks' splits blocks of neighbours."
        )
    if in_rounds and (pool_size is not None or clusters is not None):
        raise ValueError(
            "pool_size and clusters are for strategy='split': 'two-round' sizes its "
            "pools from p."
        )
    # Whatever is wrong with an argument is said before anything runs.
    if p is not None and not 0 <= p <= 1:
        raise ValueError(f"p is a probability, between 0 and 1, not {p!r}.")
    as_pool_size(pool_size, p=p)
    if isinstance(shrink, str):
        if shrink not in SHRINKS:
            raise ValueError(f"shrink is one of {sorted(SHRINKS)}, not {shrink!r}.")
        shrink = SHRINKS[shrink]
    # Sets a cheaper tier of `tiered` failed: a refuted one is not a flake of the oracle.
    tiers = _TierNotes(evaluate, evaluate_many)
    passed_again: List[ItemSet] = []  # what `confirm` passed
    confirm_runs_tiers = tiers.are_run_by(confirm)  # on each set it passes
    universe = frozenset(items)
    _refuse_several_prerequisites(depends_on or {}, universe)
    risk = check_risk(risk) if risk is not None else None
    evaluate = tiers.noting(accepting_bools(evaluate))
    if confirm is not None:
        confirm = accepting_bools(confirm)
    parents = edges_within(depends_on or {}, universe)
    evidence = Evidence()
    memo: Dict[ItemSet, OutcomeLike] = {}

    def prepared(many: EvaluateMany) -> EvaluateMany:
        """A batch oracle on the one memory and the one evidence of this search."""
        run = evidence.recording_many(_cached_many(many, memo) if use_cache else many)
        return like_batch(many, run)

    oracle = _single(prepared(one_by_one(evaluate)))
    oracle.remembers = memo.__contains__  # empty without `use_cache`, but see `confirm`
    if evaluate_many is not None:
        evaluate_many = prepared(tiers.noting_many(accepting_bools_many(evaluate_many)))
    if confirm is not None:
        run_again = evidence.recording(confirm, confirming=True)

        def confirm(subset: ItemSet) -> OutcomeLike:
            """A set that passes when run again is no longer remembered as failing."""
            # It runs even inside a set that passed before. Answering PASS there would trust
            # one lucky pass of a broken set. In 6,000 simulated searches each (40 items, 5%
            # broken): with 5% false passes the kept set was broken 515 times, not 414, for
            # 24.8 runs, not 21.7. It would pay where items interact and tests only ever fail
            # falsely: with 15% false failures, 4,951 false conflicts, not 7,575.
            outcome = run_again(subset)
            if outcome.verdict is Verdict.PASS:
                ran = frozenset(subset)
                if not confirm_runs_tiers and remaining_seconds() != 0:
                    tiers.ask_cheaper_tiers(ran)  # did one fail it? It is named
                passed_again.append(ran)
                memo[ran] = outcome
            return outcome

    def confidence_in(conflicts: Iterable[ItemSet]) -> Dict[ItemSet, float]:
        """What ``confirm`` said of ``conflicts``, each run with all it needs."""
        sure = {c: evidence.confidence_in(close_down(c, parents)) for c in conflicts}
        return {c: chance for c, chance in sure.items() if chance is not None}

    known = [frozenset({c}) for c in known_culprits if c in universe]
    known += [k for k in map(frozenset, known_conflicts) if k and k <= universe]
    split = split_culprits
    if parents:
        split = partial(split_culprits, depends_on=parents)
    if clusters is not None:
        groups = cluster_groups(universe, clusters)  # refuses overlaps before any run
        if not parents:
            split = partial(split_clusters, clusters=groups)
    if in_rounds:

        def split(items, oracle, *, pool_size, **options) -> Split:
            return two_round_split(
                items,
                oracle,
                evaluate_many=evaluate_many,
                depends_on=parents,
                **options,
            )

    if strategy == "blocks":
        split = partial(block_split, evaluate_many=evaluate_many, depends_on=parents)

    split_runs = split_rounds = 0
    flakes: List[ItemSet] = []
    started = time.monotonic()

    def remaining_runs() -> Optional[int]:
        return None if max_runs is None else max(0, max_runs - split_runs)

    def remaining_seconds() -> Optional[float]:
        if max_seconds is None:
            return None
        return max(0.0, max_seconds - (time.monotonic() - started))

    def drop_cost(good: ItemSet) -> tuple:
        dropped = universe - good
        cost = sum(weight(i) for i in dropped) if weight else len(dropped)
        return (cost, len(dropped), tuple(sorted(map(str, dropped))))

    def unfinished(
        why: str,
        *,
        error: str = "",
        conflicts: Optional[Sequence[ItemSet]] = None,
        runs: int = 0,
        rounds: int = 0,
        flakes: Sequence[ItemSet] = (),
    ) -> Localization:
        """The answer of a search cut short: what the runs so far say, and no more."""
        conflicts = evidence.believed(known if conflicts is None else conflicts)
        verdicts = evidence.sort_items(
            universe, conflicts=conflicts, parents=parents, preference=drop_cost
        )
        conflicts = sorted(conflicts, key=_conflict_order)
        return Localization(
            items=universe,
            culprits=[c for c in conflicts if len(c) == 1],
            interactions=[c for c in conflicts if len(c) > 1],
            kept=verdicts.kept,
            cleared=verdicts.cleared,
            undecided=verdicts.undecided,
            runs=runs,
            rounds=rounds,
            stopped_because=why,
            error=error,
            confidence=confidence_in(conflicts),
            **refuted(flakes),
        )

    def refuted(flakes: Sequence[ItemSet]) -> Dict[str, List[ItemSet]]:
        """The failing sets ``confirm`` passed, by who failed them: the tiers or a flake."""

        def tiers_failed(flaky: ItemSet) -> bool:
            return bool(tiers.failed & {flaky, close_down(flaky, parents)})

        disagree = {s for s in (*flakes, *passed_again) if tiers_failed(s)}
        disagree |= tiers.failed & tiers.passed
        # Only the smallest seen: a larger one adds nothing the list must say.
        smallest = [s for s in disagree if not any(d < s for d in disagree)]
        return {
            "suspected_flakes": [f for f in flakes if not tiers_failed(f)],
            "tiers_disagree": sorted(smallest, key=_conflict_order),
        }

    def callers_budget(reason: str) -> str:
        """``reason``, a budget spent, with the figure the caller gave: each part of the
        search is given what is left of it."""
        if reason.startswith(("max_runs (", "max_evaluations (")):
            return f"max_runs ({max_runs}) reached"
        if reason.startswith("max_seconds ("):
            return f"max_seconds ({max_seconds}) reached"
        return reason

    if strategy != "conflicts":
        candidates = largest_closed_subset(universe.difference(*known), parents)
        if max_runs is not None and max_runs < 1:
            return unfinished(f"aborted: max_runs ({max_runs}) reached")
        if max_seconds is not None and remaining_seconds() <= 0:
            return unfinished(f"aborted: max_seconds ({max_seconds}) reached")
        first = oracle(candidates)
        split_runs += runs_of(first)
        split_rounds += runs_of(first)
        if on_event is not None:
            named = set_key(map(str, candidates))
            on_event("split_run", {"subset": named, "verdict": first.verdict.value})
        if (why := why_unanswered(first)) is not None:
            return unfinished(
                f"aborted: {why}", error=why, runs=split_runs, rounds=split_rounds
            )
        if first.verdict is Verdict.FAIL:
            found = split(
                sorted(candidates, key=str),
                oracle,
                p=p,
                pool_size=pool_size,
                risk=risk,
                confirm=confirm,
                max_runs=remaining_runs(),
                max_seconds=remaining_seconds(),
                on_event=on_event,
            )
            split_runs += found.runs
            split_rounds += found.rounds
            known += [frozenset({c}) for c in found.culprits]
            flakes = list(found.refuted)
            if found.error:
                why = found.error if found.errored else callers_budget(found.error)
                return unfinished(
                    f"aborted: {why}",
                    error=why if found.errored else "",
                    runs=split_runs,
                    rounds=split_rounds,
                    flakes=flakes,
                )
    if risk is not None:
        shrink = ordered(
            shrink,
            key=lambda item: (-float(risk.get(item, 0.0)), str(item)),
            depends_on=parents,
        )
    state = find_maximal_good_sets(
        universe,
        oracle,
        evaluate_many=evaluate_many,
        known_conflicts=known,
        depends_on=depends_on,
        weight=weight,
        max_evaluations=remaining_runs(),
        max_seconds=remaining_seconds(),
        max_sets=None if all_conflicts else 1,
        finish_shrink=False,  # `evidence` remembers the failure left unexplained
        max_checks=max_checks,
        shrink=shrink,
        confirm=confirm,
        on_event=on_event,
    )
    runs = split_runs + state.evaluations
    rounds = split_rounds + state.rounds
    flakes += state.suspected_flakes
    if not state.error and evidence.fails_empty() and confirm is not None:
        spent = max_runs is not None and runs >= max_runs
        if not spent and remaining_seconds() != 0:
            again = runs_of(confirm(frozenset()))
            runs, rounds = runs + again, rounds + again
    if not state.error and evidence.fails_empty():
        why = "the check fails with no item at all, so it says nothing of any item"
        return unfinished(
            why, error=why, conflicts=(), runs=runs, rounds=rounds, flakes=flakes
        )
    if state.error or not (state.maximal_good_sets and state.maximality_proven):
        why = state.stopped_because
        return unfinished(
            why if state.error else callers_budget(why),
            error=state.error,
            conflicts=state.conflicts,
            runs=runs,
            rounds=rounds,
            flakes=flakes,
        )
    conflicts = sorted(state.conflicts, key=_conflict_order)
    return Localization(
        items=universe,
        culprits=[c for c in conflicts if len(c) == 1],
        interactions=[c for c in conflicts if len(c) > 1],
        kept=min(state.maximal_good_sets, key=drop_cost),
        runs=runs,
        rounds=rounds,
        exhausted=True,
        cheapest_proven=state.cheapest_proven,
        conflicts_complete=all_conflicts and state.exhausted,
        stopped_because=callers_budget(state.stopped_because),
        confidence=confidence_in(conflicts),
        **refuted(flakes),
    )
