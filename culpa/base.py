"""The vocabulary: items, sets of items, verdicts, and what an oracle returns.

An **item** is anything that can be included in, or left out of, what gets tested:
a code change, a pull request, a migrated module, a configuration flag. A **set**
is a ``frozenset`` of items. The **oracle** is the expensive thing: given a set, it
integrates exactly those items and says whether the result is good.

The search only ever reads ``outcome.verdict``. Everything else an oracle may know
is optional and read with ``getattr``, so any record with a ``verdict`` attribute is
an outcome, including richer records of a host package (mergeset's ``Evaluation``
is one):

- ``cached``: ``True`` when the answer came from a log, not a real run (costs nothing);
- ``note``: why an ``ERROR`` happened;
- ``suspects``: the items the failure itself implicates (a stack trace naming a
  module, a merge conflict naming a change), searched first;
- ``duration``: seconds the run took, read by :mod:`culpa.cost`;
- ``runs``: how many real runs it stands for, a whole number (1 when it does not say);
- ``confidence``: from a ``confirm=`` oracle, the probability that a FAIL is real.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import (
    Callable,
    Hashable,
    Iterable,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    runtime_checkable,
)

#: One thing that can be in or out of a tested set. Strings in practice: ids sort.
Item = Hashable
#: A set of items. Always a ``frozenset``, so it can key a cache.
ItemSet = frozenset


def item_set(items: Iterable[Item]) -> ItemSet:
    """Normalize any iterable of items into a ``frozenset``.

    >>> item_set(['b', 'a', 'b']) == frozenset({'a', 'b'})
    True
    """
    return frozenset(items)


def set_key(items: Iterable[Item]) -> tuple:
    """A stable, hashable, JSON-friendly key for a set.

    >>> set_key({'b', 'a'})
    ('a', 'b')

    Ids of mixed types, which do not compare, are ordered by their ``str``:

    >>> set_key({2, 'a'})
    (2, 'a')
    """
    items = list(items)
    try:
        return tuple(sorted(items))
    except TypeError:
        return tuple(sorted(items, key=lambda item: (str(item), type(item).__name__)))


def sort_sets(sets: Iterable[ItemSet]) -> List[ItemSet]:
    """``sets`` by their :func:`set_key`, or by its text when ids of mixed types do not
    compare.

    >>> [set_key(s) for s in sort_sets([frozenset('b'), frozenset('ab'), frozenset([1])])]
    [(1,), ('a', 'b'), ('b',)]
    """
    sets = list(sets)
    try:
        return sorted(sets, key=set_key)
    except TypeError:
        return sorted(sets, key=lambda s: tuple(map(str, set_key(s))))


class Verdict(str, Enum):
    """Outcome of evaluating a set."""

    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"  # the evaluation itself broke; carries no information on the items
    SKIPPED = "skipped"  # budget exhausted


@runtime_checkable
class OutcomeLike(Protocol):
    """Anything with a ``verdict``: the one attribute the search requires."""

    verdict: Verdict


def why_unanswered(outcome: OutcomeLike) -> Optional[str]:
    """Why ``outcome`` says nothing of its set, ``None`` when it does.

    Only PASS and FAIL are answers. Anything else (ERROR, SKIPPED) ends a search: read as
    "did not fail", it would blame the wrong items.

    >>> why_unanswered(Outcome('a', Verdict.SKIPPED, note='no machine left'))
    'no machine left'
    >>> why_unanswered(Outcome('a', Verdict.FAIL)) is None
    True
    """
    if outcome.verdict in (Verdict.PASS, Verdict.FAIL):
        return None
    return getattr(outcome, "note", "") or "an evaluation could not be performed"


def runs_of(outcome: OutcomeLike) -> int:
    """How many real runs ``outcome`` cost: none from a log, and one unless it says more.

    An oracle that runs a set several times says so with a ``runs`` attribute, a whole
    number; anything else by that name is the caller's own, and is not read.

    >>> runs_of(Outcome('a', Verdict.PASS)), runs_of(Outcome('a', Verdict.PASS, cached=True))
    (1, 0)
    """
    return 0 if getattr(outcome, "cached", False) else runs_taken(outcome)


def runs_taken(outcome: OutcomeLike) -> int:
    """How many real runs ``outcome`` took when it was run, though it may be free now.

    >>> runs_taken(Outcome('a', Verdict.PASS, cached=True))
    1
    """
    runs = getattr(outcome, "runs", 1)
    is_count = isinstance(runs, int) and not isinstance(runs, bool) and runs >= 0
    return runs if is_count else 1


def confidence_of(outcome: OutcomeLike) -> Optional[float]:
    """The probability that a failure is real, when ``outcome`` gives one: ``confidence``.

    >>> confidence_of(Outcome('a', Verdict.FAIL)) is None
    True
    """
    chance = getattr(outcome, "confidence", None)
    is_number = isinstance(chance, (int, float)) and not isinstance(chance, bool)
    return float(chance) if is_number and 0 <= chance <= 1 else None


@dataclass(frozen=True)
class Outcome:
    """A plain outcome record, for oracles that have nothing richer to return.

    >>> Outcome(frozenset('ab'), Verdict.FAIL).ok
    False
    """

    subset: ItemSet
    verdict: Verdict
    duration: float = 0.0
    note: str = ""
    suspects: Optional[ItemSet] = None
    cached: bool = False

    @property
    def ok(self) -> bool:
        """True iff the set evaluated as good."""
        return self.verdict is Verdict.PASS


#: The oracle: a set in, an outcome out.
Evaluate = Callable[[ItemSet], OutcomeLike]

#: A batch oracle: the sets of one round in, their outcomes out, in the same order.
EvaluateMany = Callable[[Sequence[ItemSet]], Iterable[OutcomeLike]]


def as_oracle(predicate: Callable[[ItemSet], bool]) -> Evaluate:
    """Turn a plain ``set -> bool`` (True means good) into an oracle.

    >>> ev = as_oracle(lambda s: 'x' not in s)
    >>> ev(frozenset('ab')).verdict, ev(frozenset('ax')).verdict
    (<Verdict.PASS: 'pass'>, <Verdict.FAIL: 'fail'>)
    """

    def evaluate(subset: ItemSet) -> Outcome:
        subset = frozenset(subset)
        return Outcome(subset, Verdict.PASS if predicate(subset) else Verdict.FAIL)

    return evaluate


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


def ask_many(
    evaluate_many: EvaluateMany, subsets: Sequence[ItemSet]
) -> List[OutcomeLike]:
    """The outcomes of ``subsets``, or a ``ValueError`` when some are missing.

    >>> ask_many(lambda subsets: [], [frozenset('a')])
    Traceback (most recent call last):
    ...
    ValueError: evaluate_many answered 0 outcomes for 1 sets: it owes one for each, in order.
    """
    answer = evaluate_many(subsets)
    if isinstance(answer, Mapping):
        raise TypeError("evaluate_many answers a list of outcomes, not a mapping.")
    outcomes = list(answer)
    if len(outcomes) != len(subsets):
        raise ValueError(
            f"evaluate_many answered {len(outcomes)} outcomes for {len(subsets)} sets: "
            "it owes one for each, in order."
        )
    return outcomes


def accepting_bools_many(evaluate_many: EvaluateMany) -> EvaluateMany:
    """:func:`accepting_bools`, for a batch."""

    def evaluate_any(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
        answers = ask_many(evaluate_many, subsets)
        return [accepting_bools(lambda _: a)(s) for s, a in zip(subsets, answers)]

    return like_batch(evaluate_many, evaluate_any)


#: What an oracle made by :func:`culpa.tiered` says of its tiers, kept by the wrappers.
TIER_RECORD = ("failed_early", "cheaper_tiers")


def keeping_tiers(wrapped: Callable, wrapper: Callable) -> Callable:
    """``wrapper``, with what ``wrapped`` (a :func:`culpa.tiered` oracle) says of its tiers."""
    for says in TIER_RECORD:
        if hasattr(wrapped, says):
            setattr(wrapper, says, getattr(wrapped, says))
    return wrapper


def like_batch(many: EvaluateMany, wrapper: EvaluateMany) -> EvaluateMany:
    """``wrapper``, saying of itself what ``many`` says: how many sets it runs at once."""
    for says in ("one_by_one", "at_once"):
        if hasattr(many, says):
            setattr(wrapper, says, getattr(many, says))
    return wrapper


class CulpaError(Exception):
    """Base class for errors this package raises deliberately."""
