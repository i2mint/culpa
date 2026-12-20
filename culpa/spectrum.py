"""Read one big run of many scenarios as many tests at once.

An end-to-end run executes ``m`` scenarios, and each scenario touches some of the
items (the modules its code path goes through, from coverage or traces). So one
run is ``m`` pooled tests, with the **coverage matrix** as the pooling design, and
its outcome is a vector, not a bit. Decoding that vector is non-adaptive group
testing and spectrum-based fault localisation at once:

- an item touched by a **passing** scenario does not fail on its own (the COMP rule
  of group testing): it is *cleared*;
- a **failing** scenario whose items are all cleared but one names that one: a
  *definite* culprit (the DD rule);
- every other item is ranked by the Ochiai score
  ``failed(i) / sqrt(total_failed * (failed(i) + passed(i)))``, the suspiciousness
  measure that does as well as any on real faults (Pearson et al. 2017).

Use the ranking as a prior (``localize(risk=spectrum.as_risk(p))``), never as the answer, and the
definite culprits as ``known_culprits``. Items with identical coverage columns form
an *ambiguity group*: no scenario run so far can tell them apart, so the next
scenario (or the adaptive search) should split the largest one.

Clearing assumes an item that is broken breaks every scenario that touches it. An
item that fails only in some paths, or only together with another item, can be
cleared wrongly; ``clear=False`` keeps the ranking and drops the clearing.

>>> coverage = {'today': ['geo', 'ui'], 'radar': ['geo', 'tiles', 'ui'],
...             'alerts': ['push', 'ui'], 'week': ['tiles', 'models']}
>>> outcomes = {'today': True, 'radar': False, 'alerts': True, 'week': False}
>>> s = read_spectrum(coverage, outcomes)
>>> sorted(s.cleared), sorted(s.definite)
(['geo', 'push', 'ui'], ['tiles'])
>>> max(s.scores, key=s.scores.get)
'tiles'
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Hashable, Iterable, List, Mapping

from culpa.base import Item, ItemSet

Scenario = Hashable


@dataclass
class Spectrum:
    """What one run of many scenarios says about the items."""

    #: Touched by a passing scenario: does not fail on its own.
    cleared: ItemSet = frozenset()
    #: The only uncleared item of some failing scenario.
    definite: ItemSet = frozenset()
    #: Ochiai suspiciousness, in [0, 1], for every item touched by some scenario.
    scores: Dict[Item, float] = field(default_factory=dict)
    #: Items no scenario so far tells apart (identical coverage), largest first.
    ambiguity_groups: List[ItemSet] = field(default_factory=list)
    #: Failing scenarios whose items were all cleared: an interaction, a path the
    #: coverage missed, or a flake.
    unexplained: List[Scenario] = field(default_factory=list)

    @property
    def suspects(self) -> ItemSet:
        """Items touched by a failing scenario and not cleared."""
        return frozenset(i for i, s in self.scores.items() if s > 0) - self.cleared

    def as_risk(self, p: float, *, items: Iterable[Item] = ()) -> Dict[Item, float]:
        """Probabilities for ``localize(risk=...)``, calibrated from the scores.

        Ochiai scores rank; they are not probabilities. This maps them onto the
        prior ``p``: a definite culprit gets 1, a cleared item 0, a suspect
        ``p * score / mean suspect score`` (capped at 1), and any other item of
        ``items`` keeps ``p``. A heuristic, to be replaced by a fitted calibration
        once failure histories exist.

        >>> s = read_spectrum({'x': ['a', 'b'], 'y': ['b', 'c']}, {'x': False, 'y': True})
        >>> s.as_risk(0.2, items='abcd')
        {'a': 1.0, 'b': 0.0, 'c': 0.0, 'd': 0.2}
        """
        if not 0 <= p <= 1:
            raise ValueError(f"p is a probability, between 0 and 1, not {p!r}.")
        risk: Dict[Item, float] = {item: p for item in items}
        suspects = self.suspects - self.definite
        mean = sum(self.scores[i] for i in suspects) / len(suspects) if suspects else 0
        for item in suspects:
            risk[item] = min(1.0, p * self.scores[item] / mean) if mean else p
        risk.update({item: 0.0 for item in self.cleared})
        risk.update({item: 1.0 for item in self.definite})
        return risk


def read_spectrum(
    coverage: Mapping[Scenario, Iterable[Item]],
    outcomes: Mapping[Scenario, bool],
    *,
    clear: bool = True,
) -> Spectrum:
    """Decode the outcomes of many scenarios, given which items each one touches.

    Args:
        coverage: ``scenario -> the items it touches``.
        outcomes: ``scenario -> True if it passed``. Scenarios missing here did not run.
        clear: Clear items touched by a passing scenario (see the module docstring).
    """
    ran = {s: frozenset(coverage[s]) for s in outcomes if s in coverage}
    passed = {s for s in ran if outcomes[s]}
    failed = set(ran) - passed
    cleared = (
        frozenset().union(*(ran[s] for s in passed))
        if (clear and passed)
        else frozenset()
    )
    n_pass: Dict[Item, int] = defaultdict(int)
    n_fail: Dict[Item, int] = defaultdict(int)
    columns: Dict[Item, set] = defaultdict(set)
    for s, items in ran.items():
        for i in items:
            columns[i].add(s)
            if s in passed:
                n_pass[i] += 1
            else:
                n_fail[i] += 1
    total_failed = len(failed)
    scores = {}
    for i in columns:
        touched = n_fail[i] + n_pass[i]
        scores[i] = (
            n_fail[i] / math.sqrt(total_failed * touched)
            if total_failed and touched
            else 0.0
        )
    definite = set()
    unexplained = []
    for s in sorted(failed, key=str):
        left = ran[s] - cleared
        if len(left) == 1:
            definite |= left
        elif not left:
            unexplained.append(s)
    groups: Dict[frozenset, set] = defaultdict(set)
    for i, col in columns.items():
        if i not in cleared:
            groups[frozenset(col)].add(i)
    ambiguity = sorted(
        (frozenset(g) for g in groups.values() if len(g) > 1),
        key=lambda g: (-len(g), sorted(map(str, g))),
    )
    return Spectrum(
        cleared=cleared,
        definite=frozenset(definite),
        scores=scores,
        ambiguity_groups=ambiguity,
        unexplained=unexplained,
    )
