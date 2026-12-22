"""What a search that stopped early may still claim about each item.

A search that finishes sorts every item into *kept* or *dropped*. A search cut short by a
budget or an ERROR has items it cannot sort, and saying nothing about them reads as a
verdict. :class:`Evidence` remembers the sets that passed and failed, and sorts the items
into four groups by what those runs say:

- **kept**: the best set that ran as a whole and passed;
- **dropped**: a conflict the search found, or was told of, says it fails when added back
  to the kept set with what it needs (a culprit, the other side of an interaction with a
  kept item). One failing run nobody shrank is not enough: it may be a flake;
- **cleared**: seen in a passing set, so not failing on its own, and in no failing set
  still to explain. No failing set seen lies within kept and cleared together, so their
  union is the natural next set to run;
- **undecided**: no run says. The item was never in a set that passed, or belongs to a
  failing set (an interaction found, or a failure not yet shrunk) of which it is not
  settled which member has to go, or needs an undecided item.

A PASS is trusted and a FAIL is not (validation is monotone: a subset of a good set is
good), so a failing set inside a passing one is a flake and says nothing.

>>> from culpa.base import as_oracle
>>> evidence = Evidence()
>>> ev = evidence.recording(as_oracle(lambda s: 'c' not in s))
>>> _ = [ev(frozenset(s)) for s in ('abcdef', 'abc', 'ab', 'd')]
>>> verdicts = evidence.sort_items('abcdef')
>>> [''.join(sorted(group)) for group in verdicts]
['ab', '', 'd', 'cef']
>>> verdicts = evidence.sort_items('abcdef', conflicts=[frozenset('c')])
>>> ''.join(sorted(verdicts.dropped)), ''.join(sorted(verdicts.undecided))
('c', 'ef')
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set

from culpa.base import (
    Evaluate,
    Item,
    ItemSet,
    OutcomeLike,
    Verdict,
    confidence_of,
)
from culpa.prereq import Dependencies, close_down, close_up


class Verdicts(NamedTuple):
    """The items, each in exactly one group (see the module docstring)."""

    kept: ItemSet
    dropped: ItemSet
    cleared: ItemSet
    undecided: ItemSet


def _minimal(sets: Iterable[ItemSet]) -> List[ItemSet]:
    """The sets that contain no other one.

    >>> [sorted(s) for s in _minimal(map(frozenset, ['abc', 'b', 'ac']))]
    [['b'], ['a', 'c']]
    """
    minimal: List[ItemSet] = []
    for candidate in sorted(set(sets), key=len):
        if not any(smaller <= candidate for smaller in minimal):
            minimal.append(candidate)
    return minimal


@dataclass
class Evidence:
    """The sets seen passing and failing, whoever ran them."""

    passed: Set[ItemSet] = field(default_factory=set)
    failed: Set[ItemSet] = field(default_factory=set)
    #: How sure ``confirm`` was that a set really fails, when it said so.
    confidence: Dict[ItemSet, float] = field(default_factory=dict)

    def recording(self, evaluate: Evaluate, *, confirming: bool = False) -> Evaluate:
        """``evaluate``, with every answer it gives remembered here.

        ``confirming``: it is the oracle that runs suspects again, so how sure it is counts.
        """

        def evaluate_and_record(subset: ItemSet) -> OutcomeLike:
            outcome = evaluate(subset)
            if outcome.verdict is Verdict.PASS:
                self.passed.add(frozenset(subset))
            elif outcome.verdict is Verdict.FAIL:
                self.failed.add(frozenset(subset))
                sure = confidence_of(outcome) if confirming else None
                if sure is not None:
                    self.confidence[frozenset(subset)] = sure
            return outcome

        return evaluate_and_record

    def recording_many(self, evaluate_many: Callable) -> Callable:
        """:meth:`recording`, for an oracle that answers a batch of sets."""

        def evaluate_and_record(subsets: Sequence[ItemSet]) -> List[OutcomeLike]:
            subsets = list(subsets)
            outcomes = list(evaluate_many(subsets))
            for subset, outcome in zip(subsets, outcomes):
                self.recording(lambda _: outcome)(subset)
            return outcomes

        return evaluate_and_record

    def fails_empty(self) -> bool:
        """Did the empty set fail, and nothing pass? Then no item explains a failure."""
        return frozenset() in self.failed and not self.passed

    def confidence_in(self, failure: ItemSet) -> Optional[float]:
        """How sure ``confirm`` was of ``failure``; ``None`` for one that also passed.

        >>> a, b = frozenset('a'), frozenset('b')
        >>> evidence = Evidence(passed={a}, confidence={a: 0.99, b: 0.99})
        >>> evidence.confidence_in(a), evidence.confidence_in(b)
        (None, 0.99)
        """
        return None if self._flaked(failure) else self.confidence.get(failure)

    def _flaked(self, failure: ItemSet) -> bool:
        """Did ``failure`` pass, alone or inside a larger set?"""
        return any(failure <= good for good in self.passed)

    def believed(self, conflicts: Iterable[ItemSet]) -> List[ItemSet]:
        """The minimal ones of ``conflicts``, without those that passed when run again.

        >>> evidence = Evidence(passed={frozenset('cd')})
        >>> [sorted(c) for c in evidence.believed(map(frozenset, ['a', 'ab', 'cd']))]
        [['a']]
        """
        return _minimal(c for c in map(frozenset, conflicts) if not self._flaked(c))

    def sort_items(
        self,
        items: Iterable[Item],
        *,
        conflicts: Iterable[ItemSet] = (),
        parents: Optional[Dependencies] = None,
        preference: Optional[Callable[[ItemSet], object]] = None,
    ) -> Verdicts:
        """The :class:`Verdicts` the runs so far allow.

        Args:
            items: Every item in play.
            conflicts: Sets known to fail, by the search or beforehand.
            parents: ``item -> the item it needs``: an item goes with what it needs.
            preference: Sort key of the passing sets, best first, to choose the kept one
                (default: the largest).

        Neither side of an interaction is dropped until the other one is kept:

        >>> pair = frozenset('ab')
        >>> Evidence().sort_items('ab', conflicts=[pair]).undecided == pair
        True
        >>> verdicts = Evidence(passed={frozenset('a')}).sort_items('ab', conflicts=[pair])
        >>> sorted(verdicts.kept), sorted(verdicts.dropped)
        (['a'], ['b'])
        """
        items = frozenset(items)
        parents = parents or {}

        def drop_order(good: ItemSet) -> tuple:
            return (len(items - good), tuple(sorted(map(str, items - good))))

        goods = [good & items for good in self.passed]
        kept = min(goods, key=preference or drop_order, default=frozenset())

        known = self.believed(conflicts)
        missing = [conflict - kept for conflict in known]
        dropped = {
            item
            for item in (items - kept if missing else ())
            if any(rest <= close_down({item}, parents) for rest in missing)
        }

        unseen = items.difference(dropped, *self.passed)
        undecided = set(unseen)
        unflaked = (f for f in self.failed if not self._flaked(f))
        for failure in _minimal([*known, *unflaked]):
            # A failure holding an unseen item may be that item's doing. One whose members
            # all passed elsewhere is an interaction still to find: suspect them all.
            if not failure & unseen and not failure & dropped:
                undecided |= failure
        settled = kept | dropped
        undecided = close_up((undecided & items) - settled, parents) & (items - settled)
        return Verdicts(
            kept=kept,
            dropped=frozenset(dropped),
            cleared=items - settled - undecided,
            undecided=undecided,
        )
