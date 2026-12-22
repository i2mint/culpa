"""What a search that stopped early may still claim about each item.

A search that finishes sorts every item into *kept* or *dropped*. A search cut short by a
budget or an ERROR has items it cannot sort, and saying nothing about them reads as a
verdict. :class:`Evidence` remembers the sets that passed and failed, and sorts the items
into four groups by what those runs say:

- **kept**: the best set that ran as a whole and passed;
- **dropped**: known to fail when added back to the kept set (a culprit, the other side
  of an interaction with a kept item), or needing an item that is;
- **cleared**: seen in a passing set, so not failing on its own, and in no failing set
  still to explain. No failing set seen lies within kept and cleared together, so their
  union is the natural next set to run;
- **undecided**: no run says. The item was never in a set that passed, or belongs to a
  failing set (an interaction found, or a failure not yet shrunk) of which it is not
  settled which member has to go.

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
from typing import Callable, Iterable, List, NamedTuple, Optional, Set

from culpa.base import Evaluate, Item, ItemSet, OutcomeLike, Verdict
from culpa.prereq import Dependencies, close_up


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

    def recording(self, evaluate: Evaluate) -> Evaluate:
        """``evaluate``, with every answer it gives remembered here."""

        def evaluate_and_record(subset: ItemSet) -> OutcomeLike:
            outcome = evaluate(subset)
            if outcome.verdict is Verdict.PASS:
                self.passed.add(frozenset(subset))
            elif outcome.verdict is Verdict.FAIL:
                self.failed.add(frozenset(subset))
            return outcome

        return evaluate_and_record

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
            parents: ``item -> the item it needs``: what needs a dropped item is dropped.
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

        def drop_order(good: ItemSet) -> tuple:
            return (len(items - good), tuple(sorted(map(str, items - good))))

        goods = [good & items for good in self.passed]
        kept = min(goods, key=preference or drop_order, default=frozenset())

        def flaked(failure: ItemSet) -> bool:
            return any(failure <= good for good in self.passed)

        known = _minimal(c for c in map(frozenset, conflicts) if not flaked(c))
        blocked = {
            item for c in known if len(c - kept) == 1 for item in c - kept
        } & items
        dropped = (close_up(blocked, parents or {}) & items) - kept

        unseen = items.difference(dropped, *self.passed)
        undecided = set(unseen)
        for failure in _minimal([*known, *(f for f in self.failed if not flaked(f))]):
            # A failure holding an unseen item may be that item's doing. One whose members
            # all passed elsewhere is an interaction still to find: suspect them all.
            if not failure & unseen and not failure & dropped:
                undecided |= failure
        undecided = (undecided & items) - kept - dropped
        return Verdicts(
            kept=kept,
            dropped=frozenset(dropped),
            cleared=items - kept - dropped - undecided,
            undecided=frozenset(undecided),
        )
