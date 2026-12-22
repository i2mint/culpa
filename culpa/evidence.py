"""What a search that stopped early may still claim about each item.

A search that finishes sorts every item into *kept* (it ran in a set that passed as a
whole) or *dropped* (a conflict put it out). A search cut short by a budget or an
ERROR leaves items it cannot sort, and saying nothing about them reads as a verdict.
:class:`Evidence` remembers the sets that passed and failed, and tells them apart:

- **cleared**: the item was in a set that passed, so it does not fail on its own, and
  no failure on record is left without an explanation among the cleared items;
- **undecided**: no run says. Either the item was never in a set that passed, or a
  failing set is still unexplained although each of its members passed elsewhere (an
  interaction somewhere inside it, not yet shrunk).

A PASS is trusted and a FAIL is not (validation is monotone: a subset of a good set is
good), so a failing set inside a passing one is a flake and says nothing.

>>> from culpa.base import as_oracle
>>> evidence = Evidence()
>>> ev = evidence.recording(as_oracle(lambda s: 'c' not in s))
>>> _ = ev(frozenset('abcd')), ev(frozenset('ab'))
>>> cleared, undecided = evidence.sort_items('abcd')
>>> sorted(cleared), sorted(undecided)
(['a', 'b'], ['c', 'd'])
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Set, Tuple

from culpa.base import Evaluate, Item, ItemSet, OutcomeLike, Verdict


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
        self, items: Iterable[Item], *, conflicts: Iterable[ItemSet] = ()
    ) -> Tuple[ItemSet, ItemSet]:
        """``(cleared, undecided)`` among ``items``, leaving out members of ``conflicts``.

        No recorded failing set lies within the cleared items. So an interaction not
        yet shrunk leaves its whole failing set undecided, even though each member
        passed in some other set:

        >>> passed = {frozenset('a'), frozenset('bc')}
        >>> evidence = Evidence(passed=passed, failed={frozenset('abc')})
        >>> [sorted(group) for group in evidence.sort_items('abc')]
        [[], ['a', 'b', 'c']]
        >>> pair = frozenset('ab')
        >>> [sorted(group) for group in evidence.sort_items('abc', conflicts=[pair])]
        [['c'], []]
        """
        conflicts = [frozenset(c) for c in conflicts]
        open_items = frozenset(items).difference(*conflicts)
        undecided = set(open_items.difference(*self.passed))
        uncovered = frozenset(undecided)
        minimal: List[ItemSet] = []  # failing sets that hold no smaller failing set
        for failure in sorted(self.failed, key=len):
            if any(failure <= good for good in self.passed):
                continue  # a flake: it passed inside a larger set
            if any(smaller <= failure for smaller in (*conflicts, *minimal)):
                continue
            minimal.append(failure)
            if not failure & uncovered:  # no member to suspect: suspect them all
                undecided |= failure & open_items
        return frozenset(open_items - undecided), frozenset(undecided)
