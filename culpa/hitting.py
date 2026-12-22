"""Minimal hitting sets, cheapest first: which items to drop so that no conflict is left.

A hitting set touches every conflict, so its complement holds no known conflict. The
search (:mod:`culpa.search`) proposes the complement of the cheapest one, and asks
again each time it learns a new conflict. Finding the cheapest is a minimum weighted
hitting set (a vertex cover when the conflicts are pairs), which is exponential in the
worst case. Three things keep it usable (i2mint/culpa#10):

- **Components.** Conflicts that share no item, directly or through others, are solved
  apart and the answers combined. Most real conflicts do not overlap.
- **A bound.** Inside a component the partial sets are opened by what they cost plus the
  least that the conflicts they leave must still cost, so few of them are opened.
- **A limit.** After ``max_checks`` of work, the *order* is given up, not the enumeration: a greedy hitting set comes first, then all the others depth
  first, which opens nothing it does not need. :attr:`HittingSets.in_order` turns
  ``False``.
"""

from __future__ import annotations

import heapq
import itertools
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from culpa.base import Item, ItemSet, set_key

#: Work spent before cheapest-first is given up, counted in conflicts checked against a
#: partial set: seconds (more when thousands of conflicts hang together), and some tens of
#: megabytes.
MAX_CHECKS = 5_000_000

#: The part of ``max_checks`` that is left to each component, and to each enumeration of a
#: search, once the whole is spent: one over this. Small ones then keep their order.
LEAST_SHARE = 100


def minimal_hitting_sets(
    conflicts: Sequence[ItemSet],
    *,
    weight: Optional[Callable[[Item], float]] = None,
    limit: Optional[int] = None,
    max_checks: Optional[int] = None,
) -> Iterator[ItemSet]:
    """Yield each minimal hitting set of ``conflicts``, cheapest total weight first.

    A hitting set touches every conflict; its complement is therefore a set with
    no known conflict inside it. Enumerating hitting sets cheapest-first means
    the solver proposes dropping the *least valuable* changes first.

    Args:
        conflicts: The sets to hit.
        weight: ``item -> cost of having it in the hitting set``, 0 or more (default 1).
        limit: Stop after this many.
        max_checks: Work allowed before the order is given up. ``None`` (default) never gives it up, however long it takes: the
            first answer is the cheapest. With a limit, use :class:`HittingSets`, which
            says whether the order still holds.

    >>> hs = minimal_hitting_sets([frozenset({'a', 'b'}), frozenset({'b', 'c'})])
    >>> [sorted(h) for h in itertools.islice(hs, 3)]
    [['b'], ['a', 'c']]
    """
    return itertools.islice(
        HittingSets(conflicts, weight=weight, max_checks=max_checks), limit
    )


class HittingSets:
    """The minimal hitting sets of ``conflicts``, one at a time: an iterator.

    ``on_step()`` is called at each step of the work, which can be long between two
    answers: raise in it to stop (a time budget); the iterator is then spent, and ends
    without having given every answer. The other arguments are those of
    :func:`minimal_hitting_sets`.

    >>> pairs = [frozenset(p) for p in ('ab', 'bc', 'xy')]
    >>> found = HittingSets(pairs)
    >>> [''.join(sorted(h)) for h in found], found.in_order
    (['bx', 'by', 'acx', 'acy'], True)

    Past ``max_checks`` they still all come, a cheap one first, but in no order:

    >>> found = HittingSets(pairs, max_checks=0)
    >>> sorted(''.join(sorted(h)) for h in found), found.in_order
    (['acx', 'acy', 'bx', 'by'], False)
    """

    def __init__(
        self,
        conflicts: Iterable[ItemSet],
        *,
        weight: Optional[Callable[[Item], float]] = None,
        max_checks: Optional[int] = MAX_CHECKS,
        on_step: Callable[[], object] = lambda: None,
    ):
        #: False once a component went past ``max_checks``: what was yielded since then
        #: may cost more than what is still to come.
        self.in_order = True
        #: Work done so far, in the unit of ``max_checks``, over all components.
        self.checks = 0
        self._on_step = on_step
        self._max_checks = max_checks
        weight = weight or (lambda _: 1.0)
        self._answers = self._combined(
            [
                self._of_component(component, weight)
                for component in _components(conflicts, on_step=on_step)
            ]
        )

    def __iter__(self) -> Iterator[ItemSet]:
        return self

    def __next__(self) -> ItemSet:
        return next(self._answers)

    def _combined(
        self, components: Sequence[Iterator[Tuple[float, ItemSet]]]
    ) -> Iterator[ItemSet]:
        """One answer from each component, in every combination, cheapest total first.

        A combination is written as its components that are not at their first answer:
        ``((component, rank), ...)``. With the components sorted by what their second
        answer adds, each combination is reached from exactly one other, no dearer than
        it, and leads to three at most: so few are held, and none comes twice.
        """
        if len(components) == 1:  # nothing to combine, nothing to keep
            yield from (found for _, found in components[0])
            return
        streams = [_Replay(answers) for answers in components]
        yield frozenset().union(*(stream[0][1] for stream in streams))
        several = []
        for stream in streams:
            self._on_step()
            if stream.has(1):
                several.append(stream)
        several.sort(key=lambda stream: stream[1][0] - stream[0][0])
        fixed = [stream[0] for stream in streams if not stream.has(1)]
        base = frozenset().union(*(found for _, found in fixed))
        spent = sum(cost for cost, _ in fixed)

        def picked(combination) -> List[Tuple[float, ItemSet]]:
            ranks = dict(combination)
            return [stream[ranks.get(k, 0)] for k, stream in enumerate(several)]

        def entry(combination) -> tuple:
            total = spent + sum(cost for cost, _ in picked(combination))
            return total, next(counter), combination

        counter = itertools.count()
        heap = [entry(((0, 1),))] if several else []
        while heap:
            self._on_step()
            _, _, combination = heapq.heappop(heap)
            yield base.union(*(found for _, found in picked(combination)))
            *before, (k, rank) = combination
            before = tuple(before)
            if several[k].has(rank + 1):
                heapq.heappush(heap, entry(before + ((k, rank + 1),)))
            if k + 1 < len(several):
                if rank == 1:
                    heapq.heappush(heap, entry(before + ((k + 1, 1),)))
                heapq.heappush(heap, entry(combination + ((k + 1, 1),)))

    def _of_component(
        self, conflicts: Sequence[ItemSet], weight: Callable[[Item], float]
    ) -> Iterator[Tuple[float, ItemSet]]:
        """``(cost, hitting set)`` for conflicts that hang together.

        A partial set is two bit masks, the items taken and the items refused. Opening
        one takes each item of a conflict it leaves unhit in turn, refusing those before
        it, so no set is reached twice and none has to be remembered.
        """
        items = set_key(frozenset().union(*conflicts))
        position = {item: k for k, item in enumerate(items)}
        costs = [weight(item) for item in items]
        masks = [sum(1 << position[item] for item in c) for c in conflicts]
        cheapest: Dict[int, float] = {}  # of the items of a mask

        def least(mask: int) -> float:
            if mask not in cheapest:
                cheapest[mask] = min(costs[k] for k in _bits(mask))
            return cheapest[mask]

        def answer(taken: int) -> Tuple[float, ItemSet]:
            members = [k for k in _bits(taken)]
            return sum(costs[k] for k in members), frozenset(items[k] for k in members)

        def children(node) -> list:
            """The partial sets that extend ``node`` by one item, those that can end well."""
            (_, depth, _), cost, taken, refused, branch = node
            out = []
            for k in _bits(branch & ~refused):
                bit = 1 << k
                child = _look(masks, taken | bit, refused, least)
                if child is not None:
                    more, unhit = child
                    spent = cost + costs[k]
                    rank = (spent + more, depth - 1, next(counter))
                    out.append((rank, spent, taken | bit, refused, unhit))
                refused |= bit
            return out

        counter = itertools.count()
        # Ranked by the least it can end up costing, then the most items taken.
        heap = [((0.0, 0, next(counter)), 0.0, 0, 0, masks[0])]
        checks, found_any = 0, False
        limit = self._max_checks
        while heap and (
            limit is None or self.checks < limit or checks < limit // LEAST_SHARE
        ):
            self._on_step()
            node = heapq.heappop(heap)
            if not node[-1]:  # nothing left to hit
                found_any = True
                yield answer(node[2])
                continue
            for child in children(node):
                heapq.heappush(heap, child)
            work = len(masks) * bin(node[-1]).count("1")
            checks += work
            self.checks += work
        if not heap:
            return

        self.in_order = False
        first = None
        if not found_any:
            first = _greedy(masks, costs, on_step=self._on_step)
            yield answer(first)
        stack = sorted(heap, reverse=True)
        del heap
        while stack:
            self._on_step()
            node = stack.pop()
            if node[-1]:
                stack.extend(sorted(children(node), reverse=True))
            elif node[2] != first:
                yield answer(node[2])


class _Replay:
    """An iterator whose answers can be read again, by rank; read only as far as asked."""

    def __init__(self, answers: Iterator[Tuple[float, ItemSet]]):
        self._rest = answers
        self._read: List[Tuple[float, ItemSet]] = []

    def has(self, rank: int) -> bool:
        while len(self._read) <= rank:
            answer = next(self._rest, None)
            if answer is None:
                return False
            self._read.append(answer)
        return True

    def __getitem__(self, rank: int) -> Tuple[float, ItemSet]:
        if not self.has(rank):
            raise IndexError(rank)
        return self._read[rank]


def _components(
    conflicts: Iterable[ItemSet], *, on_step: Callable[[], object] = lambda: None
) -> List[List[ItemSet]]:
    """``conflicts`` in groups that share no item, in the order they were given.

    >>> groups = _components([frozenset('ab'), frozenset('xy'), frozenset('bc')])
    >>> [[''.join(sorted(c)) for c in group] for group in groups]
    [['ab', 'bc'], ['xy']]
    """
    conflicts = [c for c in map(frozenset, conflicts) if c]
    having: Dict[Item, List[int]] = {}
    for k, conflict in enumerate(conflicts):
        for item in conflict:
            having.setdefault(item, []).append(k)
    groups, seen = [], set()
    for start in range(len(conflicts)):
        if start in seen:
            continue
        seen.add(start)
        group, to_follow = [], [start]
        while to_follow:
            on_step()
            k = to_follow.pop()
            group.append(k)
            for item in conflicts[k]:
                # Followed once: an item in many conflicts is not looked at again.
                for other in having.pop(item, ()):
                    if other not in seen:
                        seen.add(other)
                        to_follow.append(other)
        groups.append([conflicts[k] for k in sorted(group)])
    return groups


def _bits(mask: int) -> Iterator[int]:
    """The positions of the ones in ``mask``, lowest first."""
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def _look(
    masks: Sequence[int], taken: int, refused: int, least: Callable[[int], float]
) -> Optional[Tuple[float, int]]:
    """``(the least still to pay, a conflict still to hit)``, or ``None``: no minimal end.

    A partial set cannot become a *minimal* hitting set once one of its items is not the
    only one to hit some conflict; nor any hitting set once a conflict has only refused
    items. The least still to pay counts unhit conflicts that share no item, each at its
    cheapest member: they need one item each.
    """
    needed = counted = 0
    branch, fewest = 0, 0
    pay = 0.0
    for mask in masks:
        hit = mask & taken
        if hit:
            if not hit & (hit - 1):
                needed |= hit
            continue
        free = mask & ~refused
        if not free:
            return None
        size = bin(free).count("1")
        if not branch or size < fewest:
            branch, fewest = free, size
        if not free & counted:
            counted |= free
            pay += least(free)
    if needed != taken:
        return None
    return pay, branch


def _greedy(
    masks: Sequence[int],
    costs: Sequence[float],
    *,
    on_step: Callable[[], object] = lambda: None,
) -> int:
    """A minimal hitting set by the greedy rule: the most conflicts hit for the cost, first.

    >>> pairs = [0b011, 0b101]  # item 0 is in both
    >>> bin(_greedy(pairs, [1, 1, 1])), bin(_greedy(pairs, [5, 1, 1]))
    ('0b1', '0b110')
    """
    having: Dict[int, List[int]] = {}
    for m, mask in enumerate(masks):
        for k in _bits(mask):
            having.setdefault(k, []).append(m)
    hits = {
        k: len(found) for k, found in having.items()
    }  # of the conflicts still unhit
    times = [0] * len(masks)  # each conflict is hit
    taken = []
    heap = [(costs[k] / hits[k], k) for k in hits]
    heapq.heapify(heap)
    while heap:
        on_step()
        rate, k = heapq.heappop(heap)
        if not hits[k]:
            continue
        if costs[k] / hits[k] != rate:  # some were hit since: it is worth less now
            heapq.heappush(heap, (costs[k] / hits[k], k))
            continue
        taken.append(k)
        for m in having[k]:
            if not times[m]:
                for other in _bits(masks[m]):
                    hits[other] -= 1
            times[m] += 1
    kept = 0
    for k in sorted(taken, key=lambda k: (-costs[k], k)):
        if all(times[m] > 1 for m in having[k]):
            for m in having[k]:
                times[m] -= 1
        else:
            kept |= 1 << k
    return kept
