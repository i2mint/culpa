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
- ``duration``: seconds the run took, read by :mod:`culpa.cost`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Hashable, Iterable, Optional, Protocol, runtime_checkable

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


def runs_of(outcome: OutcomeLike) -> int:
    """How many real runs ``outcome`` cost: none from a log, and one unless it says more.

    An oracle that runs a set several times says so with a ``runs`` attribute.

    >>> runs_of(Outcome('a', Verdict.PASS)), runs_of(Outcome('a', Verdict.PASS, cached=True))
    (1, 0)
    """
    if getattr(outcome, "cached", False):
        return 0
    return getattr(outcome, "runs", 1)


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


class CulpaError(Exception):
    """Base class for errors this package raises deliberately."""
