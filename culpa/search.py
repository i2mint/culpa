"""The search: from expensive yes/no evaluations to maximal good sets.

Vocabulary (standard in the MUS/MSS literature):

- a **conflict** is a minimal *bad* set (an MUS): remove any member and it stops
  being bad;
- a **maximal good set** is a good set that cannot be grown (an MSS);
- by Reiter's hitting-set duality, the complement of a maximal good set is
  exactly a minimal hitting set of the conflicts.

So the loop is: propose the complement of the cheapest minimal hitting set of
the conflicts known so far; evaluate it; if it fails, shrink the failure to a
new conflict (QuickXplain) and propose again; if it passes, it is a maximal good
set — record it and ask for the next-cheapest hitting set.

Nothing here knows what an item is. The only thing it needs is
``evaluate(subset) -> outcome`` (anything with a ``verdict``, see :mod:`culpa.base`),
which is why it is testable without a repository, a build or a test suite.

Extracted from ``mergeset.solve`` (i2mint/mergeset), whose issue numbers the
docstrings below still cite as the record of why each choice was made.
"""

from __future__ import annotations

import inspect
import math
import time
from dataclasses import dataclass, field
from typing import (
    Callable,
    Dict,
    Iterable,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    TypeVar,
)

from culpa.ahead import AT_ONCE, ask_ahead
from culpa.base import (
    Evaluate,
    EvaluateMany,
    Item,
    ItemSet,
    Outcome,
    OutcomeLike,
    Verdict,
    accepting_bools,
    accepting_bools_many,
    ask_many,
    like_batch,
    sort_sets,
    runs_of,
    runs_taken,
    set_key,
    why_unanswered,
)
from culpa.hitting import LEAST_SHARE, MAX_CHECKS, HittingSets
from culpa.hitting import minimal_hitting_sets  # noqa: F401 (re-exported)
from culpa.prereq import (
    Dependencies,
    ancestors,
    close_down,
    close_up,
    edges_within,
    largest_closed_subset,
    prerequisites_first,
)
from culpa.split import Split, implicated

T = TypeVar("T")


# --------------------------------------------------------------------------
# Conflict extraction
# --------------------------------------------------------------------------


def quickxplain(
    evaluate: Evaluate,
    candidates: Sequence[Item],
    *,
    background: ItemSet = frozenset(),
) -> ItemSet:
    """Shrink a known-bad set to one minimal conflict, in O(k log n) evaluations.

    Junker's QuickXplain: recursive halving that costs ``O(k log(n/k))``
    evaluations for a conflict of size ``k`` among ``n`` candidates, rather than
    the ``O(n)`` of naive one-at-a-time removal.

    Args:
        evaluate: The (cached) oracle.
        candidates: Members that may be part of the conflict.
        background: Members always present and assumed not, on their own, bad.

    Returns:
        A minimal subset ``C`` of ``candidates`` with ``background | C`` bad.

    >>> bad_pairs = [{'a', 'c'}]
    >>> def ev(s):
    ...     ok = not any(p <= set(s) for p in bad_pairs)
    ...     return Outcome(s, Verdict.PASS if ok else Verdict.FAIL)
    >>> sorted(quickxplain(ev, ['a', 'b', 'c', 'd']))
    ['a', 'c']
    """
    candidates = list(candidates)
    if not candidates:
        return frozenset()

    def bad(subset: ItemSet) -> bool:
        return evaluate(frozenset(subset)).verdict is Verdict.FAIL

    def _qx(bg: ItemSet, delta: bool, cands: List[Item]) -> ItemSet:
        if delta and bad(bg):
            return frozenset()
        if len(cands) == 1:
            return frozenset(cands)
        mid = len(cands) // 2
        left, right = cands[:mid], cands[mid:]
        d1 = _qx(bg | frozenset(left), bool(left), right)
        d2 = _qx(bg | d1, bool(d1), left)
        return d1 | d2

    return _qx(frozenset(background), False, candidates)


def shrink_linear(
    evaluate: Evaluate,
    candidates: Sequence[Item],
    *,
    background: ItemSet = frozenset(),
) -> ItemSet:
    """One-at-a-time conflict shrinking: ``n`` evaluations, dead simple.

    Kept because it is the obviously-correct reference that
    :func:`quickxplain` is checked against, and because for very small ``n`` it
    is not actually slower.
    """
    current = list(candidates)
    for member in list(candidates):
        trial = frozenset(background) | (frozenset(current) - {member})
        if evaluate(trial).verdict is Verdict.FAIL:
            current.remove(member)
    return frozenset(current)


def halve_first(
    evaluate: Evaluate,
    candidates: Sequence[Item],
    *,
    background: ItemSet = frozenset(),
    key: Optional[Callable[[Item], object]] = None,
) -> ItemSet:
    """Shrink a known-bad set by halving; QuickXplain only for a failure across the halves.

    Bisection as a merge queue does it (generalized binary splitting, Hwang 1972): run
    one half; if it fails, keep halving inside it; if it passes, run the other half
    and keep halving there. When both halves pass, the failure needs members of both
    (an interaction), and :func:`quickxplain` finds it (i2mint/mergeset#74).

    ``key`` orders the candidates before they are split (see :func:`ordered`).

    Measured against :func:`quickxplain`: for one culprit the two cost the same runs
    (a mean of 4.5, 6 and 7.5 at n = 8, 16, 32; QuickXplain is recursive halving
    too), and inside the search, with the log answering repeated sets, halving costs
    a few percent more with several culprits or interactions. It is kept as the
    strategy a merge queue names, so the two can be compared on one log; what pays
    is the order of the split (:func:`ordered`).

    >>> bad = {'c'}
    >>> runs = []
    >>> def ev(s):
    ...     runs.append(set_key(s))
    ...     return Outcome(s, Verdict.FAIL if bad & set(s) else Verdict.PASS)
    >>> sorted(halve_first(ev, 'abcdefgh')), len(runs)
    (['c'], 4)
    >>> bad_pair = [{'a', 'h'}]
    >>> def ev2(s):
    ...     return Outcome(s, Verdict.FAIL if any(p <= set(s) for p in bad_pair) else Verdict.PASS)
    >>> sorted(halve_first(ev2, 'abcdefgh'))
    ['a', 'h']
    """
    cands = sorted(candidates, key=key) if key is not None else list(candidates)
    background = frozenset(background)

    def bad(subset) -> bool:
        return evaluate(background | frozenset(subset)).verdict is Verdict.FAIL

    while len(cands) > 1:
        mid = len(cands) // 2
        left, right = cands[:mid], cands[mid:]
        if bad(left):
            cands = left
        elif bad(right):
            cands = right
        else:
            return quickxplain(evaluate, cands, background=background)
    return frozenset(cands)


def ordered(
    shrink: Callable[..., ItemSet],
    key: Callable[[Item], object],
    *,
    depends_on: Optional[Dependencies] = None,
) -> Callable[..., ItemSet]:
    """``shrink`` with its candidates sorted by ``key`` first: the order seam.

    Every shrink here splits its candidates in the order given, so the order decides
    which changes share a half. Riskiest first (a per-item risk score)
    keeps the likely culprits together, and the half that holds them is usually the
    one that fails: measured on random worlds, about a third fewer runs when the
    risks are informative, whichever shrink is used (i2mint/mergeset#75).

    With ``depends_on`` (``child -> parent``) an item still comes after the ones it needs:
    before them, :func:`quickxplain` would blame it for one that fails alone.

    >>> runs = []
    >>> def ev(s):
    ...     runs.append(set_key(s))
    ...     return Outcome(s, Verdict.FAIL if 'p' in s else Verdict.PASS)
    >>> sorted(ordered(quickxplain, key=lambda c: (c != 'p', c))(ev, 'abcdefghijklmnop'))
    ['p']
    >>> 'p' in runs[0]  # the first half tried holds the risky change
    True
    """

    def shrink_ordered(evaluate, candidates, *, background=frozenset()):
        arranged = prerequisites_first(sorted(candidates, key=key), depends_on or {})
        return shrink(evaluate, arranged, background=background)

    shrink_ordered.__name__ = getattr(shrink, "__name__", "shrink")
    shrink_ordered.stops_at_prerequisites = (
        shrink is quickxplain and depends_on is not None
    )
    shrink_ordered.asks_in_turn = getattr(shrink, "asks_in_turn", False)
    return shrink_ordered


#: These ask for one set at a time and choose by the answers alone, so what they will ask
#: can be worked out in advance (:mod:`culpa.ahead`). Another shrink says so itself.
for _own in (quickxplain, halve_first, shrink_linear):
    _own.asks_in_turn = True


#: The conflict-shrinking strategies, by the name a CLI or a config gives them.
SHRINKS = {
    "quickxplain": quickxplain,
    "halve": halve_first,
    "linear": shrink_linear,
}


def _register_optional_shrinks() -> None:
    """Add the optional backends; each imports its third-party package only when used."""
    from culpa.picire_backend import lazy_picire_shrink

    SHRINKS["picire"] = lazy_picire_shrink


_register_optional_shrinks()


# --------------------------------------------------------------------------
# The main loop
# --------------------------------------------------------------------------


@dataclass
class SearchState:
    """Everything the search accumulated. Derived entirely from the log."""

    conflicts: List[ItemSet] = field(default_factory=list)
    maximal_good_sets: List[ItemSet] = field(default_factory=list)
    evaluations: int = 0
    #: Of ``evaluations``, how many ran a narrowed check (only the failing
    #: tests, #72) rather than the full validation.
    narrowed_evaluations: int = 0
    elapsed: float = 0.0
    exhausted: bool = False  # search space fully covered (not budget-truncated)
    #: False when the search stopped before it knew whether its last good set could
    #: still grow (possible with ``depends_on`` only).
    maximality_proven: bool = True
    #: Whether no other good set can drop less than the cheapest one found. False when so
    #: many conflicts overlap that the ways to resolve them were no longer tried cheapest
    #: first (``max_checks``), or when prerequisites (``depends_on``) made the last set
    #: found drop more than its conflicts ask for. True once every way was tried
    #: (``exhausted``).
    cheapest_proven: bool = True
    stopped_because: str = ""
    #: Set when an evaluation could not be performed at all. The results below
    #: are not wrong so much as unfinished, and must not be presented as an
    #: answer: "we could not run the experiment" is not "the experiment failed".
    error: str = ""
    #: Failing sets that did not fail when run again (``confirm``): the
    #: evidence of a flake, which a conflict recorded on a single failure would
    #: have hidden. Each is also in the log as a pass after a fail.
    suspected_flakes: List[ItemSet] = field(default_factory=list)
    #: How many times the search waited for runs: the ``evaluations``, or fewer when
    #: ``evaluate_many`` ran several of them together.
    rounds: int = 0

    def add_conflict(self, conflict: ItemSet) -> None:
        """Add ``conflict``, keeping the list free of non-minimal members."""
        if not conflict or any(c <= conflict for c in self.conflicts):
            return
        self.conflicts = [c for c in self.conflicts if not conflict < c]
        self.conflicts.append(conflict)


def find_maximal_good_sets(
    changes: Iterable[Item],
    evaluate: Evaluate,
    *,
    evaluate_many: Optional[EvaluateMany] = None,
    at_once: Optional[int] = None,
    known_conflicts: Iterable[ItemSet] = (),
    depends_on: Optional[Dependencies] = None,
    weight: Optional[Callable[[Item], float]] = None,
    max_evaluations: Optional[int] = None,
    max_seconds: Optional[float] = None,
    max_sets: Optional[int] = None,
    finish_shrink: bool = True,
    max_checks: Optional[int] = MAX_CHECKS,
    shrink: Callable[..., ItemSet] = quickxplain,
    suspects: Optional[Callable[[Outcome, ItemSet], ItemSet]] = None,
    narrow: Optional[Callable[[Outcome, ItemSet], Optional[Evaluate]]] = None,
    confirm: Optional[Evaluate] = None,
    split: Optional[Callable[..., Split]] = None,
    split_after: int = 1,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> SearchState:
    """Enumerate maximal good subsets of ``changes``, cheapest-dropped first.

    Args:
        changes: The change ids in play.
        evaluate: The (cached, log-backed) oracle: a set in, an outcome or a plain
            ``True``/``False`` out.
        evaluate_many: The same oracle for a batch of sets, ``[set, ...] -> [outcome,
            ...]``, for machines that are idle (``culpa.in_threads(evaluate,
            workers=8)``). A failure is then shrunk with the sets it may need next run
            together (:mod:`culpa.ahead`): the same conflict, for fewer waits
            (``SearchState.rounds``) and more runs. A ``split`` that takes an
            ``evaluate_many`` is given it too: every set of its batches is needed,
            where only the first of a shrink's is (the others are guesses). Sets the
            search has already run are asked again: the oracle answers them from its
            own memory (``localize``'s and mergeset's do). Everything else goes through
            ``evaluate``: the next set to try, a ``narrow`` check, ``confirm``. Every run
            counts against the budgets. Under ``max_evaluations``, sets are guessed at
            only with the runs left beyond what a pair may still take (``4 log2(n)``). The
            answer can still be less than one set at a time finds: with 16 at once, it was
            in 87 of 750 random searches with 5 to 90 runs (55 with 7 at once).
            An oracle whose passes take more ``runs`` than its failures can also pass the
            budget by most of a batch: what a pass costs is not known until the first one.
            An ``ERROR`` for a set only guessed at ends nothing (an exception does). Not
            used with a ``shrink`` that is not known to choose by the answers alone
            (picire's): one of yours that does says ``shrink.asks_in_turn = True``.
            Choosing a batch replays the shrink from its start, which is nothing beside a
            run, but for :func:`shrink_linear` on many hundreds of changes: minutes in all.
        at_once: The most sets in one batch. Default: what ``evaluate_many.at_once`` says
            (``in_threads`` says its ``workers``), else :data:`culpa.ahead.AT_ONCE`.
        known_conflicts: Conflicts already known for free — e.g. textual
            ``git merge-tree`` conflicts and singletons whose own CI is red.
            These cost zero evaluations and prune enormously.
        depends_on: ``child -> parent`` for stacked changes. When given, only
            downward-closed sets are ever proposed (a change is never evaluated
            without the changes it is built on) and dropping a change implicitly
            drops everything stacked on it. See :mod:`culpa.prereq`.
        weight: ``id -> cost of dropping it``. Higher means "keep me".
        max_evaluations, max_seconds, max_sets: Budgets. Whichever trips first
            stops the search; partial results are always returned. Seconds are also
            looked at while choosing the next set to run, never during a run.
        finish_shrink: Whether a failure being shrunk to a conflict when a budget runs
            out is shrunk to the end (default), which takes a few runs more: about
            ``2 log2(n)`` for each change in the conflict. ``False`` stops before the
            next run (a set for which ``evaluate.remembers(set)`` is true, when it has
            that attribute, takes none), and that failure is in no conflict: a caller must then not take
            the set it was seen in for a good one.
        max_checks: Work the whole search may spend on comparing ways to resolve the
            conflicts, to try the cheapest first (:mod:`culpa.hitting`); past it, a cheap
            one is tried and ``cheapest_proven`` is ``False``. ``None``: no limit.
        shrink: Conflict-minimization strategy (:func:`quickxplain` by default).
        suspects: ``(failed evaluation, the set) -> the changes it implicates``.
            Lets the search shrink within the implicated changes instead of
            halving the whole set. A wrong hint costs one wasted check and then
            falls back. An outcome's own ``suspects`` attribute, when
            present, is tried first.
        narrow: ``(failed evaluation, the set) -> a cheaper oracle, or None``.
            The cheaper oracle checks only what reproduces that failure (the
            failing tests); the failure is shrunk with it, and the conflict it
            finds is recorded only once ``evaluate`` confirms it is a minimal
            conflict (it fails, and every set one change smaller passes). The
            narrowed check is used only if it fails on the set and passes on
            the base; otherwise, or if the confirmation fails, the failure is
            shrunk with ``evaluate`` (i2mint/mergeset#72). So it is after an
            ``ERROR`` in any of these runs: narrowing tries sets the plain search
            may never need, so one that cannot be run ends the shortcut, not the
            search. Sets of two changes or fewer are never narrowed: there is
            nothing to save.
        confirm: An oracle that really runs the set (never answered from the
            log), used to confirm each minimal conflict once before it is
            recorded (i2mint/mergeset#76). Only a FAIL can be a flake under
            monotone validation, and only a conflict decides anything, so one
            extra run per conflict does what retrying every failure does at a
            fraction of the cost. A conflict that passes the second time is
            *not* recorded: it goes to ``SearchState.suspected_flakes``, and the
            failing set it came from is run again, so the supersets are
            searched afresh (if that passes too, it is a good set; if it fails
            again the failure was real and is shrunk with fresh runs). ``None``
            (the default here) records a conflict on its first failure.
        split: How to look for several broken changes at once:
            :func:`culpa.split.split_culprits`, a ``partial`` of it with another
            ``pool_size=``, or any function that takes the items, the oracle, and
            ``depends_on``, ``suspects``, ``confirm``, ``max_runs``, ``max_seconds`` and
            ``on_event`` by name, and returns a :class:`culpa.split.Split`. The first failure after
            ``split_after`` changes were found failing on their own is split, once, and
            what is left is searched as usual. A failure that ``suspects`` or ``narrow``
            has a clue for is not: following the clue is cheaper (unless a narrowed
            check could not be run). A splitter whose signature names ``evaluate_many``
            (:func:`culpa.rounds.two_round_split`, a ``partial`` of it, or a wrapper
            made with :func:`functools.wraps`, which shows the wrapped signature) is
            given this search's, when it has one: its runs are counted and budgeted as
            the others are, and a batch of up to ``at_once`` sets is one wait
            (``SearchState.rounds``). A wrapper that only takes ``**options`` is not. ``None``
            (default): one conflict at a time.
        split_after: How many changes the search must have found failing on their own
            before it splits (default 1, so one broken change costs what it did).
        on_event: ``(event_name, payload)`` progress callback.

    Returns:
        A :class:`SearchState`. ``exhausted`` says whether the answer is
        complete or merely the best found within budget.

    >>> bad = [{'a', 'c'}]
    >>> def ev(s):
    ...     ok = not any(p <= set(s) for p in bad)
    ...     return Outcome(s, Verdict.PASS if ok else Verdict.FAIL)
    >>> state = find_maximal_good_sets(['a', 'b', 'c'], ev)
    >>> [set_key(s) for s in state.maximal_good_sets]
    [('a', 'b'), ('b', 'c')]
    >>> [set_key(c) for c in state.conflicts]
    [('a', 'c')]
    """
    all_changes = frozenset(changes)
    parents = edges_within(depends_on or {}, all_changes)
    state = SearchState()
    for c in known_conflicts:
        state.add_conflict(frozenset(c))
    started = time.time()
    emit = on_event or (lambda name, payload: None)
    remembers = getattr(evaluate, "remembers", lambda subset: False)
    accepted: List[Tuple[Evaluate, Evaluate]] = []

    def taking_bools(oracle: Evaluate) -> Evaluate:
        """:func:`accepting_bools`; ``evaluate`` and ``confirm`` stay themselves."""
        for given, wrapped in accepted:
            if given is oracle:
                return wrapped
        return accepting_bools(oracle)

    for given in (evaluate, confirm):
        if given is not None:
            accepted.append((given, taking_bools(given)))
    evaluate = taking_bools(evaluate)
    if confirm is not None:
        confirm = taking_bools(confirm)
    if evaluate_many is not None:
        evaluate_many = accepting_bools_many(evaluate_many)
    if at_once is None:
        at_once = getattr(evaluate_many, "at_once", AT_ONCE)
    if at_once < 1:
        raise ValueError(f"at_once is at least 1, not {at_once!r}.")
    in_batches = (
        evaluate_many is not None
        and at_once > 1
        and getattr(shrink, "asks_in_turn", False)
        and not getattr(evaluate_many, "one_by_one", False)
    )

    #: The answers a shrink to a pair may take, whose runs guesses leave alone.
    kept_for_a_pair = 4 * math.ceil(math.log2(max(2, len(all_changes))))
    dearest = 1  # the most runs that one answer took

    def run_budget_spent() -> Optional[str]:
        if max_evaluations is not None and state.evaluations >= max_evaluations:
            return f"max_evaluations ({max_evaluations}) reached"
        if max_seconds is not None and time.time() - started >= max_seconds:
            return f"max_seconds ({max_seconds}) reached"
        return None

    def budget_exceeded() -> Optional[str]:
        if (spent := run_budget_spent()) is not None:
            return spent
        if max_sets is not None and len(state.maximal_good_sets) >= max_sets:
            return f"max_sets ({max_sets}) reached"
        return None

    def counted_evaluate(subset: ItemSet, oracle: Evaluate = evaluate) -> Outcome:
        # Shrinking proposes arbitrary subsets, and an arbitrary subset of a
        # stack is a fiction: merging a tip brings its ancestors whether or not
        # they were named. Evaluating the closure means the log records what was
        # actually merged, and it collapses sets that differ only in labels onto
        # one cache entry -- two of eleven evaluations in one real run were
        # duplicates for exactly this reason.
        if parents:
            subset = close_down(subset, parents)
        if not finish_shrink and not (oracle is evaluate and remembers(subset)):
            if (spent := run_budget_spent()) is not None:
                raise _OutOfBudget(spent)
        result = oracle(subset)
        state.rounds += runs_of(result)
        if oracle is not evaluate and oracle is not confirm:
            state.narrowed_evaluations += runs_of(result)
        return counted(subset, result)

    def counted(subset: ItemSet, result: OutcomeLike) -> OutcomeLike:
        nonlocal dearest
        dearest = max(dearest, runs_taken(result))
        state.evaluations += runs_of(result)  # only real runs cost anything
        emit(
            "evaluated",
            {
                "subset": set_key(subset),
                "verdict": result.verdict.value,
                # A cache hit costs nothing, and a caller watching the stream
                # otherwise sees the same set "evaluated" repeatedly as the
                # shrink walks over it.
                "cached": getattr(result, "cached", False),
            },
        )
        if (why := why_unanswered(result)) is not None:
            # ERROR carries no information about the changes at all, and a run
            # that keeps going past one reports confident nonsense: every
            # untestable set looks bad (or, inside a shrink, not bad, which
            # records a wrong conflict), and "0 of 15 mergeable, complete" is
            # the result. Stop, wherever in the search it happened (in a narrowing,
            # that one only: the full check then decides).
            raise _Aborted(subset, why)
        return result

    def run_batch(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
        """The outcomes of ``subsets``, or of the first of them when the budget is short.
        Only the first is certainly needed: another that could not be run says nothing.
        """
        spent = run_budget_spent()
        if spent is not None and not finish_shrink:
            raise _OutOfBudget(spent)
        if spent is not None:  # finish the shrink, and guess at nothing more
            subsets = subsets[:1]
        elif max_evaluations is not None:
            left = max_evaluations - state.evaluations - kept_for_a_pair * dearest
            subsets = subsets[: max(1, left // dearest)]
        outcomes = ask_many(evaluate_many, subsets)
        runs = [runs_of(outcome) for outcome in outcomes]
        state.rounds += max(runs)
        first, *others = zip(subsets, outcomes)
        for subset, outcome in others:
            try:
                counted(subset, outcome)
            except _Aborted:
                pass
        counted(*first)
        return outcomes

    def from_log(subset: ItemSet) -> Optional[OutcomeLike]:
        if not remembers(subset):
            return None
        outcome = evaluate(subset)
        # A remembered ERROR is no answer: it ends the search if the set is needed.
        return outcome if why_unanswered(outcome) is None else None

    def fully_checked(ask: Callable[[Evaluate], T]) -> T:
        """``ask(the full check)``, in batches when there is an ``evaluate_many``."""
        if not in_batches:
            return ask(counted_evaluate)

        def ask_closed(oracle: Evaluate) -> T:
            return ask(lambda subset: oracle(close_down(subset, parents)))

        return ask_ahead(ask_closed, run_batch, at_once=at_once, known=from_log)

    def shrink_closed(oracle: Evaluate, candidate: Iterable[Item]) -> ItemSet:
        """``shrink``, blaming no item for a prerequisite that fails without it.

        An item is run with its prerequisites, so they must be candidates too, and come
        before it: :func:`quickxplain` then stops at them. Another ``shrink`` may split
        otherwise: when it leaves out a prerequisite, what it found is shrunk again.
        """

        def arranged(items: Iterable[Item]) -> List[Item]:
            return prerequisites_first(set_key(close_down(items, parents)), parents)

        conflict = shrink(oracle, arranged(candidate))
        stops = getattr(shrink, "stops_at_prerequisites", shrink is quickxplain)
        if stops or close_down(conflict, parents) == conflict:
            return conflict
        return quickxplain(oracle, arranged(conflict))

    def explain(oracle: Evaluate, candidate: ItemSet, hint) -> ItemSet:
        """A minimal conflict inside the failing ``candidate``, looked for in ``hint`` first."""
        conflict = shrink_closed(oracle, hint or candidate)
        if hint and conflict and not _is_bad(oracle, conflict):
            # The hint was wrong; fall back to the whole candidate.
            conflict = shrink_closed(oracle, candidate)
        return conflict

    def is_minimal_conflict(oracle: Evaluate, conflict: ItemSet) -> bool:
        """The full check fails on ``conflict`` and passes on every set one change smaller.

        One full run per change in the conflict (fewer when the log already
        holds them): the price of believing a conflict a cheaper check found.
        What the change needs stays: without it, a prerequisite that fails alone would
        not be seen. A change that another one of the conflict needs is one too many.
        """
        if not _is_bad(oracle, conflict):
            return False
        for change in conflict:
            smaller = conflict - {change}
            if parents:
                smaller = close_down(smaller | ancestors(change, parents), parents)
                if change in smaller:
                    return False
            if _is_bad(oracle, smaller):
                return False
        return True

    def _explain_narrowed(
        narrowed: Evaluate, candidate: ItemSet, hint
    ) -> Tuple[Optional[ItemSet], bool]:
        """The conflict a narrowed check finds, once the full check confirms it, else
        ``None``; and whether the narrowed check could be run.

        The narrowed check is used only when it reproduces the failure on
        ``candidate`` and passes on the base: a check that cannot tell the
        failing set from the base would steer the shrink anywhere. What it
        finds must then be a *minimal* conflict for the full check -- failing
        is not enough, since a narrowed false PASS makes the shrink keep
        innocent changes. A conflict that fails but is not minimal is shrunk
        again with the full check, inside that (small) set.
        """

        def check(subset: ItemSet) -> Outcome:
            return counted_evaluate(subset, narrowed)

        try:
            return _narrowed_conflict(check, candidate, hint), True
        except _Aborted as stop:
            # Narrowing tries sets the plain search may never need. One that cannot
            # be run says nothing about those, so it costs this shortcut only.
            emit(
                "narrowing_aborted", {"subset": set_key(stop.subset), "error": stop.why}
            )
            return None, False

    def _narrowed_conflict(check: Evaluate, candidate: ItemSet, hint):
        """:func:`_explain_narrowed`, for a check whose runs are counted; may abort."""
        if not _is_bad(check, candidate) or _is_bad(check, frozenset()):
            emit("narrowing_unreproduced", {"candidate": set_key(candidate)})
            return None
        found = explain(check, candidate, hint)
        if found and fully_checked(lambda full: is_minimal_conflict(full, found)):
            emit("narrowed", {"subset": set_key(found)})
            return found
        emit(
            "narrowing_unconfirmed",
            {"subset": set_key(found), "candidate": set_key(candidate)},
        )
        if found and _is_bad(counted_evaluate, found):
            return fully_checked(lambda full: shrink_closed(full, found))
        return None

    def record_good(candidate: ItemSet) -> None:
        """``candidate`` passed: grow it as far as nothing objects, and keep it.

        Only prerequisites leave room to grow: dropping an item drops all that needs it,
        whether or not a conflict names it. A growth that fails hides a conflict not seen
        yet, so it is explained, and what is left is tried again.
        """
        try:
            while (
                grown := _grow_within_known(candidate, all_changes, state, parents)
            ) != candidate:
                if run_budget_spent() is not None:
                    state.maximality_proven = False
                    break
                result = counted_evaluate(grown)
                if result.verdict is not Verdict.PASS:
                    conflict = explain_failure(grown, *clues(result, grown))
                    if conflict:
                        record_conflict(conflict)
                        if confirm is None or run_budget_spent() is None:
                            continue
                        # Perhaps recorded unconfirmed, for want of runs.
                        state.maximality_proven = False
                        break
                    if conflict is not None:  # nothing explains it: keep what passed
                        state.maximality_proven = False
                        break
                candidate = grown
                tried.add(grown)
                break
        except (_Aborted, _OutOfBudget):
            # `candidate` itself passed: keep it in the partial answer.
            state.maximality_proven = False
            state.maximal_good_sets.append(candidate)
            emit("maximal_good_set", {"subset": set_key(candidate)})
            raise
        state.maximal_good_sets.append(candidate)
        emit("maximal_good_set", {"subset": set_key(candidate)})

    def clues(result: OutcomeLike, candidate: ItemSet) -> tuple:
        """What the failure itself says: the items it implicates, a cheaper check."""
        cheaper = narrow(result, candidate) if narrow and len(candidate) > 2 else None
        return (
            implicated(result, candidate, suspects),
            None if cheaper is None else taking_bools(cheaper),
        )

    def explain_failure(
        candidate: ItemSet,
        hint: Optional[ItemSet],
        narrowed: Optional[Evaluate] = None,
        *,
        conflict: Optional[ItemSet] = None,
    ) -> Optional[ItemSet]:
        """A minimal conflict in the failing ``candidate``; ``None`` if it was a flake.

        ``conflict``: the one a narrowed check has found already.
        """
        if narrowed is not None:
            conflict, _ = _explain_narrowed(narrowed, candidate, hint)
        if conflict is None:
            conflict = fully_checked(lambda full: explain(full, candidate, hint))
        return confirmed(conflict, candidate)

    def suspect_flake(flaky: ItemSet, candidate: ItemSet) -> None:
        if (
            flaky not in state.suspected_flakes
        ):  # splitting and shrinking can both see it
            state.suspected_flakes.append(flaky)
            emit("flake", {"subset": set_key(flaky), "candidate": set_key(candidate)})

    def confirmed(conflict: ItemSet, candidate: ItemSet) -> Optional[ItemSet]:
        """:func:`confirm_conflict` with this search's counted runs and budget."""
        if confirm is None:
            return conflict
        return confirm_conflict(
            conflict,
            candidate,
            run=lambda subset: counted_evaluate(subset, confirm),
            shrink=shrink_closed,
            out_of_budget=lambda: run_budget_spent() is not None,
            on_flake=lambda flaky: suspect_flake(flaky, candidate),
            closed=lambda subset: close_down(subset, parents),
        )

    def record_conflict(conflict: ItemSet) -> None:
        state.add_conflict(conflict)
        found_here.append(conflict)
        emit("conflict", {"subset": set_key(conflict)})

    def split_candidate(candidate: ItemSet) -> bool:
        """Record the items of ``candidate`` that fail alone; False when there are none."""
        aborted: List[Exception] = []

        def counting(oracle: Evaluate) -> Evaluate:
            def run(subset: ItemSet) -> OutcomeLike:
                # What ends the split does not end this function: what it found is kept.
                try:
                    return counted_evaluate(subset, oracle)
                except (_Aborted, _OutOfBudget) as stop:
                    aborted.append(stop)
                    return Outcome(subset, Verdict.ERROR, note=str(stop))

            return run

        def counted_many(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
            """``evaluate_many``, a batch of at most ``at_once`` at a time, each a wait.

            A batch asks for no more sets than the runs left pay for, at what the
            dearest answer so far took. What ends the split (a budget spent, an ERROR)
            ends the batches too, and is kept: a set not run is answered from the
            oracle's memory when it remembers it, else ERROR, which stops the split.
            """
            sets = [
                close_down(s, parents) if parents else frozenset(s) for s in subsets
            ]
            outcomes: List[OutcomeLike] = []
            while len(outcomes) < len(sets):
                spent = run_budget_spent()
                if spent is not None and not aborted:
                    aborted.append(_OutOfBudget(spent))
                if aborted:
                    why = getattr(aborted[0], "why", str(aborted[0]))
                    for subset in sets[len(outcomes) :]:
                        known = from_log(subset)
                        if known is None:
                            known = Outcome(subset, Verdict.ERROR, note=why)
                        else:
                            counted(subset, known)
                        outcomes.append(known)
                    return outcomes
                size = batch_size
                if max_evaluations is not None:
                    left = max_evaluations - state.evaluations
                    size = min(size, max(1, left // dearest))
                chunk = sets[len(outcomes) : len(outcomes) + size]
                answers = ask_many(evaluate_many, chunk)
                state.rounds += max(runs_of(outcome) for outcome in answers)
                for subset, outcome in zip(chunk, answers):
                    try:
                        counted(subset, outcome)
                    except _Aborted as stop:
                        aborted.append(stop)
                outcomes.extend(answers)
            return outcomes

        def tell(name: str, payload: dict) -> None:
            if name not in ("split_run", "culprit"):  # told as evaluated, conflict
                emit(name, payload)

        batch_size = 1 if getattr(evaluate_many, "one_by_one", False) else at_once
        many = {}
        if evaluate_many is not None and _takes_keyword(split, "evaluate_many"):
            many["evaluate_many"] = like_batch(evaluate_many, counted_many)
        found = split(
            sorted(candidate, key=str),
            counting(evaluate),
            depends_on=parents,
            suspects=suspects,
            confirm=counting(confirm) if confirm is not None else None,
            max_runs=(
                None if max_evaluations is None else max_evaluations - state.evaluations
            ),
            max_seconds=(
                None
                if max_seconds is None
                else max(0.0, max_seconds - (time.time() - started))
            ),
            on_event=tell,
            **many,
        )
        for culprit in found.culprits:
            record_conflict(frozenset({culprit}))
        for flaky in found.refuted:
            suspect_flake(flaky, candidate)
        if aborted:
            raise aborted[0]
        return bool(found.culprits)

    found_here: List[ItemSet] = []  # `known_conflicts` apart
    has_split = False

    def check_time() -> None:
        if max_seconds is not None and time.time() - started >= max_seconds:
            raise _OutOfBudget(f"max_seconds ({max_seconds}) reached")

    # Complements of minimal hitting sets are the only candidates worth trying.
    # The conflict list grows as we go, so the enumeration is restarted each
    # time it changes; `tried` keeps the restarts from re-proposing old ideas.
    tried: Set[ItemSet] = set()
    hitting_sets, hitting = None, []  # the enumeration, and the conflicts it hits
    checks = 0  # spent on the enumerations before this one
    while True:
        reason = budget_exceeded()
        if reason:
            state.stopped_because = reason
            break
        try:
            if hitting_sets is None or hitting != state.conflicts:
                hitting = list(state.conflicts)
                checks += hitting_sets.checks if hitting_sets else 0
                hitting_sets = HittingSets(
                    hitting,
                    weight=weight,
                    max_checks=_checks_left(max_checks, checks),
                    on_step=check_time,
                )
            candidate, dropped = _next_candidate(
                hitting_sets, all_changes, state, tried, parents
            )
        except _OutOfBudget as stop:
            state.stopped_because = str(stop)
            break
        if candidate is None:
            state.exhausted = state.cheapest_proven = True  # nothing left untried
            state.stopped_because = "search space exhausted"
            break
        tried.add(candidate)
        # What comes later costs at least `dropped`: if this candidate is good, none is
        # cheaper, unless prerequisites made it drop more than that.
        exact = hitting_sets.in_order and candidate == all_changes - dropped
        n_good = len(state.maximal_good_sets)
        try:
            result = counted_evaluate(candidate)
            if result.verdict is Verdict.PASS:
                record_good(candidate)
            elif result.verdict is Verdict.FAIL:
                hint, narrowed = clues(result, candidate)
                conflict, blind = None, hint is None
                if narrowed is not None:
                    conflict, could_run = _explain_narrowed(narrowed, candidate, hint)
                    blind = blind and not could_run
                singles = sum(len(c) == 1 for c in found_here)
                if split and blind and not has_split and singles >= split_after:
                    has_split = True
                    if split_candidate(candidate) or run_budget_spent() is not None:
                        continue
                conflict = explain_failure(candidate, hint, conflict=conflict)
                if conflict is None:  # it did not reproduce: the candidate is good
                    record_good(candidate)
                else:
                    record_conflict(conflict)
        except _OutOfBudget as stop:
            state.stopped_because = str(stop)
            break
        except _Aborted as stop:
            state.error = stop.why
            state.stopped_because = f"aborted: {stop.why}"
            emit("aborted", {"subset": set_key(stop.subset), "error": stop.why})
            break
        finally:  # a good set is kept, too, when the search ended while it was grown
            if len(state.maximal_good_sets) > n_good:  # and once proven, it stays so
                state.cheapest_proven = exact or (n_good > 0 and state.cheapest_proven)

    state.elapsed = time.time() - started
    state.maximal_good_sets = _keep_maximal(state.maximal_good_sets)
    return state


def confirm_conflict(
    conflict: ItemSet,
    candidate: ItemSet,
    *,
    run: Evaluate,
    shrink: Callable[..., ItemSet],
    out_of_budget: Callable[[], bool] = lambda: False,
    on_flake: Callable[[ItemSet], object] = lambda conflict: None,
    closed: Callable[[ItemSet], ItemSet] = lambda subset: subset,
) -> Optional[ItemSet]:
    """``conflict`` if it fails again when run for real, else what to record.

    ``run`` is a real, counted run (never answered from a log). A conflict that does not
    reproduce is a suspected flake (``on_flake``). The failing ``candidate`` it was shrunk
    from is then run again: when that passes it is a good set (returns ``None``); when it
    fails the failure is taken as real, and is shrunk afresh with real runs only (that
    shrink is not confirmed again: a second flake inside it is not caught).

    Confirmation stops when ``out_of_budget()`` says the run budget is spent (a probe
    with ``max_runs=1`` once spent four runs on confirming; mergeset#93): what is not yet
    confirmed stays recorded rather than being dropped or called good unrun. Before the
    first run that is the ``conflict``; once its flake is suspected and the ``candidate``
    cannot be re-run, ``None`` would call an unrun set good, so the ``candidate`` itself
    (it failed once, and is a conflict, if not a minimal one) is returned.

    ``closed`` says what ``run`` really runs for a set (with its prerequisites): the
    ``candidate`` is not run again when that is what has just passed.

    >>> passes = lambda s: Outcome(s, Verdict.PASS)  # neither run reproduces a failure
    >>> run = passes
    >>> confirm_conflict(frozenset('a'), frozenset('ab'), run=run, shrink=None) is None
    True
    """
    if not conflict or out_of_budget():
        return conflict
    if run(conflict).verdict is Verdict.FAIL:
        return conflict
    on_flake(conflict)
    if closed(conflict) == closed(candidate):
        return None  # it has just passed, and is not asked again until it fails
    if out_of_budget():
        return candidate
    if run(candidate).verdict is Verdict.PASS:
        return None
    if out_of_budget():
        return candidate
    return shrink(run, set_key(candidate))


class _Aborted(Exception):
    """An evaluation could not be performed (ADR 0017); ends the search, or a narrowing."""

    def __init__(self, subset: ItemSet, why: str):
        super().__init__(why)
        self.subset, self.why = subset, why


class _OutOfBudget(Exception):
    """A budget is spent, while a failure is explained or the next set to run is chosen."""


def _takes_keyword(function: Callable, name: str) -> bool:
    """Whether ``function`` (or the function a ``partial`` or a wrapper wraps) has a
    parameter ``name`` that can be passed by name.

    >>> from functools import partial
    >>> def split(items, evaluate, *, evaluate_many=None, p=None): ...
    >>> _takes_keyword(split, 'evaluate_many'), _takes_keyword(partial(split, p=0.1), 'evaluate_many')
    (True, True)
    >>> _takes_keyword(lambda items, evaluate, **options: None, 'evaluate_many')
    False
    """
    try:
        parameter = inspect.signature(function).parameters.get(name)
    except (TypeError, ValueError):  # no signature to read: a builtin, say
        return False
    return parameter is not None and parameter.kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    )


def _is_bad(evaluate: Evaluate, subset: ItemSet) -> bool:
    return evaluate(subset).verdict is Verdict.FAIL


def _next_candidate(
    hitting_sets: Iterable[ItemSet],
    all_changes: ItemSet,
    state: SearchState,
    tried: Set[ItemSet],
    parents: Dependencies,
) -> Tuple[Optional[ItemSet], ItemSet]:
    """The next not-yet-tried complement of a minimal hitting set, cheapest first, and
    that hitting set; ``None`` instead of the complement when there is no other.

    With stacked changes the complement is additionally narrowed to its largest
    downward-closed subset: dropping a change means dropping everything built on
    it, whether the hitting set said so or not.
    """
    for hitting_set in hitting_sets:
        candidate = all_changes - hitting_set
        if parents:
            candidate = largest_closed_subset(candidate, parents)
        if candidate in tried:
            continue
        if any(candidate <= good for good in state.maximal_good_sets):
            continue
        return candidate, hitting_set
    return None, frozenset()


def _checks_left(total: Optional[int], spent: int) -> Optional[int]:
    """What one more enumeration may spend of the search's ``total`` checks: the rest, or a
    hundredth of it when little is left, so that small groups of conflicts keep their order.

    >>> _checks_left(1000, 300), _checks_left(1000, 5000), _checks_left(None, 5000)
    (700, 10, None)
    """
    return None if total is None else max(total - spent, total // LEAST_SHARE)


def _grow_within_known(
    candidate: ItemSet,
    all_changes: ItemSet,
    state: SearchState,
    parents: Dependencies,
) -> ItemSet:
    """Add back anything no *known* conflict forbids, before calling it maximal.

    Costs no evaluations of its own: it only consults conflicts already found.
    Without it, upward-closing a hitting set over a stack can drop a change that
    nothing actually objected to, and the "maximal" set would be a set short.
    """
    grown = set(candidate)
    for extra in set_key(all_changes - candidate):
        trial = (
            set(grown)
            | {extra}
            | set(a for a in _ancestors_within(extra, parents, all_changes))
        )
        if any(conflict <= trial for conflict in state.conflicts):
            continue
        grown = trial
    return frozenset(grown)


def _ancestors_within(
    change: Item, parents: Dependencies, universe: ItemSet
) -> ItemSet:
    seen: Set[Item] = set()
    current = parents.get(change)
    while current is not None and current in universe and current not in seen:
        seen.add(current)
        current = parents.get(current)
    return frozenset(seen)


def _keep_maximal(sets: Sequence[ItemSet]) -> List[ItemSet]:
    """Drop any set contained in another; keep a stable, readable order."""
    unique = {frozenset(s) for s in sets}
    maximal = [s for s in unique if not any(s < other for other in unique)]
    return sorted(sort_sets(maximal), key=lambda s: -len(s))


def independent_components(
    changes: Iterable[Item],
    files_of: Callable[[Item], Iterable[str]],
) -> List[ItemSet]:
    """Split changes into groups that cannot possibly interact via files.

    Two changes touching disjoint file sets cannot conflict textually, and (as a
    working assumption worth stating out loud) rarely conflict semantically.
    Connected components of the file-overlap graph are therefore independent
    subproblems: solve each separately and combine the answers freely, which
    turns one ``2**n`` search into several much smaller ones.

    >>> files = {'a': ['x.py'], 'b': ['x.py'], 'c': ['y.py']}
    >>> [set_key(g) for g in independent_components(files, files.get)]
    [('a', 'b'), ('c',)]
    """
    changes = list(changes)
    file_sets: Dict[Item, Set[str]] = {c: set(files_of(c) or ()) for c in changes}
    parent: Dict[Item, Item] = {c: c for c in changes}

    def find(x: Item) -> Item:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: Item, y: Item) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx

    by_file: Dict[str, List[Item]] = {}
    for change, files in file_sets.items():
        for f in files:
            by_file.setdefault(f, []).append(change)
    for sharers in by_file.values():
        for other in sharers[1:]:
            union(sharers[0], other)

    groups: Dict[Item, Set[Item]] = {}
    for change in changes:
        groups.setdefault(find(change), set()).add(change)
    return sorted(sort_sets(map(frozenset, groups.values())), key=lambda s: -len(s))


def combine_components(
    per_component: Sequence[Sequence[ItemSet]],
) -> List[ItemSet]:
    """Cartesian-combine per-component maximal sets into global ones.

    >>> [set_key(s) for s in combine_components([[frozenset('a')], [frozenset('c')]])]
    [('a', 'c')]
    """
    combined = [frozenset()]
    for sets in per_component:
        combined = [acc | s for acc in combined for s in sets]
    return _keep_maximal(combined)
