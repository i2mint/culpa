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
- **A limit.** After ``max_checks`` of work on one component, the *order* is given
  up, not the enumeration: a greedy hitting set comes first, then all the others depth
  first, which needs almost no memory. :attr:`HittingSets.in_order` turns ``False``.
"""

from __future__ import annotations

import heapq
import itertools
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from culpa.base import Item, ItemSet, set_key

#: Work spent on one component before cheapest-first is given up, counted in conflicts
#: checked against a partial set: under a second, and a few megabytes.
MAX_CHECKS = 500_000


def minimal_hitting_sets(
    conflicts: Sequence[ItemSet],
    *,
    weight: Optional[Callable[[Item], float]] = None,
    limit: Optional[int] = None,
    max_checks: Optional[int] = MAX_CHECKS,
) -> Iterator[ItemSet]:
    """Yield each minimal hitting set of ``conflicts``, cheapest total weight first.

    A hitting set touches every conflict; its complement is therefore a set with
    no known conflict inside it. Enumerating hitting sets cheapest-first means
    the solver proposes dropping the *least valuable* changes first.

    Args:
        conflicts: The sets to hit.
        weight: ``item -> cost of having it in the hitting set``, 0 or more (default 1).
        limit: Stop after this many.
        max_checks: Work allowed per group of overlapping conflicts before the order is
            given up; ``None`` never gives it up. :class:`HittingSets` says whether it was.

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
    answers: raise in it to stop (a time budget). The other arguments are those of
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
        self._on_step = on_step
        self._max_checks = max_checks
        weight = weight or (lambda _: 1.0)
        streams = [
            _Replay(self._of_component(component, weight))
            for component in _components(conflicts)
        ]
        self._answers = self._combined(streams)

    def __iter__(self) -> Iterator[ItemSet]:
        return self

    def __next__(self) -> ItemSet:
        return next(self._answers)

    def _combined(self, streams: Sequence["_Replay"]) -> Iterator[ItemSet]:
        """One answer from each stream, in every combination, cheapest total first.

        A combination is the tuple of the ranks taken. It is reached from one other only
        (its last non-zero rank, less one), so none comes twice.
        """

        def total(ranks: Tuple[int, ...]) -> float:
            return sum(stream[rank][0] for stream, rank in zip(streams, ranks))

        counter = itertools.count()
        start = (0,) * len(streams)
        heap = [(total(start), next(counter), start)]
        while heap:
            _, _, ranks = heapq.heappop(heap)
            yield frozenset().union(*(s[r][1] for s, r in zip(streams, ranks)))
            last = max((k for k, rank in enumerate(ranks) if rank), default=0)
            for k in range(last, len(streams)):
                self._on_step()
                if streams[k].has(ranks[k] + 1):
                    more = ranks[:k] + (ranks[k] + 1,) + ranks[k + 1 :]
                    heapq.heappush(heap, (total(more), next(counter), more))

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
        while heap and (self._max_checks is None or checks < self._max_checks):
            self._on_step()
            node = heapq.heappop(heap)
            if not node[-1]:  # nothing left to hit
                found_any = True
                yield answer(node[2])
                continue
            for child in children(node):
                heapq.heappush(heap, child)
            checks += len(masks) * len(list(_bits(node[-1])))
        if not heap:
            return

        self.in_order = False
        first = None
        if not found_any:
            first = _greedy(masks, costs)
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


def _components(conflicts: Iterable[ItemSet]) -> List[List[ItemSet]]:
    """``conflicts`` in groups that share no item, in the order they were given.

    >>> groups = _components([frozenset('ab'), frozenset('xy'), frozenset('bc')])
    >>> [[''.join(sorted(c)) for c in group] for group in groups]
    [['ab', 'bc'], ['xy']]
    """
    groups: List[Tuple[set, List[ItemSet]]] = []
    for conflict in map(frozenset, conflicts):
        if not conflict:
            continue
        touching = [g for g in groups if not conflict.isdisjoint(g[0])]
        if not touching:
            groups.append((set(conflict), [conflict]))
            continue
        items, members = touching[0]
        items |= conflict
        for other in touching[1:]:
            items |= other[0]
            members += other[1]
        members.append(conflict)
        groups = [g for g in groups if not any(g is t for t in touching[1:])]
    return [members for _, members in groups]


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


def _greedy(masks: Sequence[int], costs: Sequence[float]) -> int:
    """A minimal hitting set by the greedy rule: the most conflicts hit for the cost, first."""
    taken, unhit = 0, list(masks)
    while unhit:
        hits: Dict[int, int] = {}
        for mask in unhit:
            for k in _bits(mask):
                hits[k] = hits.get(k, 0) + 1
        best = min(hits, key=lambda k: (costs[k] / hits[k], k))
        taken |= 1 << best
        unhit = [mask for mask in unhit if not mask & taken]
    for k in sorted(_bits(taken), key=lambda k: (-costs[k], k)):
        if all(mask & taken & ~(1 << k) for mask in masks):
            taken &= ~(1 << k)
    return taken
