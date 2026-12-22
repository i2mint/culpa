"""Simulated worlds: known culprits, interactions and flakes, to measure a strategy.

A :class:`World` knows the truth (which items are broken alone, which sets break
together) and exposes an oracle that answers from it, optionally flaky. It is what
the tests use, and what :func:`measure` uses to price a strategy on worlds that
look like yours before you spend real runs.

>>> w = World.random(50, p=0.04, seed=1)
>>> len(w.items), sorted(w.culprits)[:3]
(50, ['i09', 'i13', 'i19'])
>>> w.oracle(frozenset(w.items)).verdict
<Verdict.FAIL: 'fail'>
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from itertools import combinations
from typing import Callable, Dict, List, Optional, Sequence

from culpa.base import Item, ItemSet, Outcome, Verdict


@dataclass
class World:
    """The truth about which items break, alone or together."""

    items: List[Item]
    culprits: ItemSet = frozenset()
    interactions: List[ItemSet] = field(default_factory=list)
    #: Probability that a run of a set that should FAIL passes instead (missed failure).
    false_pass: float = 0.0
    #: Probability that a run of a set that should PASS fails instead (a flaky test).
    false_fail: float = 0.0
    seed: Optional[int] = None
    runs: int = 0
    #: Groups of items that tend to break together (``World.random(cluster_size=)``).
    clusters: List[ItemSet] = field(default_factory=list)

    def __post_init__(self):
        self._rng = random.Random(self.seed)

    @classmethod
    def random(
        cls,
        n: int,
        p: float,
        *,
        pair_rate: float = 0.0,
        cluster_size: int = 1,
        together: float = 1.0,
        false_pass: float = 0.0,
        false_fail: float = 0.0,
        seed: Optional[int] = None,
    ) -> "World":
        """``n`` items, each broken alone with probability ``p``.

        ``pair_rate`` is the probability that a given pair of otherwise healthy
        items breaks only together (interaction density: about
        ``pair_rate * n * (n - 1) / 2`` interactions expected).

        With ``cluster_size`` above 1, items break in clusters of that size, made of
        items drawn at random: a cluster is hit with probability ``p / together``, and
        each member of a hit cluster is broken with probability ``together``. So ``p``
        stays the share of broken items, and ``World.clusters`` holds the truth.

        >>> w = World.random(40, p=0.1, cluster_size=8, together=0.8, seed=9)
        >>> [len(w.culprits & cluster) for cluster in w.clusters]
        [0, 0, 4, 0, 5]
        """
        if cluster_size > 1 and not p <= together <= 1:
            raise ValueError(f"together is between p ({p}) and 1, not {together!r}.")
        rng = random.Random(seed)
        width = len(str(max(n - 1, 0)))
        items = [f"i{j:0{max(2, width)}d}" for j in range(n)]
        clusters: List[ItemSet] = []
        if cluster_size > 1:
            shuffled = rng.sample(items, n)
            clusters = [
                frozenset(shuffled[k : k + cluster_size])
                for k in range(0, n, cluster_size)
            ]
            hit = [c for c in clusters if rng.random() * together < p]
            culprits = frozenset(
                i for c in hit for i in sorted(c) if rng.random() < together
            )
        else:
            culprits = frozenset(i for i in items if rng.random() < p)
        healthy = [i for i in items if i not in culprits]
        interactions: List[ItemSet] = []
        if pair_rate > 0:
            for a, b in combinations(healthy, 2):
                if rng.random() < pair_rate:
                    interactions.append(frozenset({a, b}))
        return cls(
            items,
            culprits,
            interactions,
            clusters=clusters,
            false_pass=false_pass,
            false_fail=false_fail,
            seed=None if seed is None else seed + 1,
        )

    def truly_fails(self, subset: ItemSet) -> bool:
        """The noiseless answer: does ``subset`` contain a culprit or an interaction?"""
        return bool(self.culprits & subset) or any(
            c <= subset for c in self.interactions
        )

    def oracle(self, subset: ItemSet) -> Outcome:
        """One run: the truth, flipped by the noise rates. Counts ``runs``."""
        subset = frozenset(subset)
        self.runs += 1
        fails = self.truly_fails(subset)
        if fails and self._rng.random() < self.false_pass:
            fails = False
        elif not fails and self._rng.random() < self.false_fail:
            fails = True
        return Outcome(subset, Verdict.FAIL if fails else Verdict.PASS)


def measure(
    strategy: Callable[[World], object],
    *,
    n: int,
    p: float,
    pair_rate: float = 0.0,
    worlds: int = 200,
    seed: int = 0,
    **noise,
) -> Dict[str, float]:
    """Mean and spread of the runs ``strategy`` spends on random worlds.

    ``strategy(world)`` must localise using ``world.oracle``; its runs are counted.

    >>> from culpa.localize import localize
    >>> r = measure(lambda w: localize(w.items, w.oracle), n=40, p=0.02, worlds=30)
    >>> 1 < r['mean_runs'] < 40
    True
    """
    counts: List[int] = []
    for k in range(worlds):
        w = World.random(n, p, pair_rate=pair_rate, seed=seed + 7919 * k, **noise)
        strategy(w)
        counts.append(w.runs)
    return {
        "mean_runs": statistics.fmean(counts),
        "sd_runs": statistics.pstdev(counts),
        "max_runs": float(max(counts)),
        "runs_per_item": statistics.fmean(counts) / n,
    }
