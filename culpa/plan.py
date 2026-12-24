"""How many runs a localisation will cost, and how big each increment should be.

One idea organises the whole question. Validating ``n`` items in increments of
``k`` (integrate ``k``, run the oracle, localise inside the increment if it fails)
is **Dorfman pooling with pool size k**:

- ``k = n`` is the big bang: integrate everything, test once, bisect on failure;
- ``k = 1`` is the one-at-a-time strangler: one item, one run;
- anything between is an incremental migration with slices of ``k`` items.

So "big bang or incremental?" is "which ``k``?", and group testing answers it from
the probability ``p`` that an item is broken. Expected runs per item:

- one at a time: ``1``;
- Dorfman (test the pool, then each member if it failed):
  ``1/k + 1 - (1-p)**k`` [Dorfman 1943];
- pool then split (each failing pool searched adaptively, see :func:`split_per_item`):
  ``min(1, (1 - h(q)) / k + h(p) + p / 2)`` with ``q = 1 - (1-p)**k``. Pool size
  barely matters once the search is adaptive (the minimum is where ``q`` is near
  1/2, a few percent below the big bang), so the big bang costs about the fewest
  runs; smaller increments pay for wall-clock time on parallel machines, or when a
  failing increment is localised by testing each member alone (Dorfman), as a
  strangler does;
- pool then bisect with one culprit per pool, both halves run, as fitted to an
  industrial CI system within about four points: ``(1 + (1-(1-p)**k) 2 log2 k) / k``
  [Najafi, Rigby & Shang 2019];
- any adaptive scheme needs at least the entropy ``h(p) = -p log2 p - (1-p) log2 (1-p)``
  [information-theoretic bound].

Pooling of any kind beats one-at-a-time only while ``p < (3 - sqrt 5)/2 ≈ 0.382``
[Ungar 1960]; Dorfman's own break-even is ``1 - 3**(-1/3) ≈ 0.307``, and its best
pool is about ``1 + 1/sqrt(p)`` [Samuels 1978].

**Tiers move p.** A cheap per-item check that catches a fraction ``q`` of the broken
items (compiling each unit alone, a unit-level differential test) costs ``c`` per
item and leaves a residual ``p' = p (1 - q)`` for the expensive oracle. That is
usually what makes a big bang affordable: :func:`funnel` prices it.

**Interactions** (items that fail only together) are invisible to per-item checks
and to one-at-a-time testing of isolated items; each costs about ``2 log2 n`` extra
runs to isolate once integration exposes it (QuickXplain, conflict of size 2).

All functions return *expected* runs from closed forms; :func:`culpa.sim.measure`
measures the package's own search on random worlds when the closed form's
assumptions (independent items, one culprit per failing pool) are in doubt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

#: No pooling scheme beats one-at-a-time at or above this failure rate (Ungar 1960).
POOLING_CEILING = (3 - math.sqrt(5)) / 2
#: Dorfman two-stage pooling beats one-at-a-time below this rate.
DORFMAN_BREAK_EVEN = 1 - 3 ** (-1 / 3)
#: Pools an item is put in at most, by :func:`two_round_design`: more save next to nothing.
MAX_COPIES = 4
#: Log of the chance below which a number of broken items is left out of an average.
_NEGLIGIBLE = math.log(1e-9)


def _check_p(p: float) -> None:
    if not 0 <= p <= 1:
        raise ValueError(f"A failure rate is between 0 and 1, not {p!r}.")


def entropy(p: float) -> float:
    """Binary entropy in bits: the least expected runs per item any adaptive search needs.

    >>> round(entropy(0.5), 3), round(entropy(0.01), 4)
    (1.0, 0.0808)
    """
    _check_p(p)
    if p in (0, 1):
        return 0.0
    return -p * math.log2(p) - (1 - p) * math.log2(1 - p)


def dorfman_per_item(p: float, k: int) -> float:
    """Expected runs per item: test pools of ``k``, then every member of a failing pool.

    >>> round(dorfman_per_item(0.01, 11), 3)
    0.196
    """
    _check_p(p)
    if k < 1:
        raise ValueError("k is at least 1")
    if k == 1:
        return 1.0
    return 1 / k + 1 - (1 - p) ** k


def split_per_item(p: float, k: int) -> float:
    """Expected runs per item to localise pools of ``k`` by adaptive splitting.

    Information accounting: the ``k`` items carry ``k h(p)`` bits; the pool's own
    run yields ``h(q)`` of them (``q = 1 - (1-p)**k``, the chance the pool fails);
    the search inside a failing pool needs the rest, plus a confirming run for each
    culprit the halving only deduced (about half of them). Per item:
    ``(1 - h(q)) / k + h(p) + p / 2``. Pool size barely matters once
    the search is adaptive (it is smallest where ``q = 1/2``, Hwang's choice of pool),
    and :func:`culpa.split.split_culprits` measures within a few percent of it on
    random worlds (``n = 200``, ``p`` from 0.005 to 0.3).

    >>> round(split_per_item(0.1, 200), 3)
    0.524
    >>> split_per_item(0.9, 200)     # above the ceiling: no better than one at a time
    1.0
    """
    _check_p(p)
    if k < 1:
        raise ValueError("k is at least 1")
    if k == 1:
        return 1.0
    if p >= POOLING_CEILING:
        # A pool fails if any member does, so above Ungar's ceiling no pooled test
        # carries enough information: individual testing is optimal (the entropy
        # bound, which falls again towards p = 1, is not reachable with such tests).
        return 1.0
    q = 1 - (1 - p) ** k
    return min(1.0, (1 - entropy(q)) / k + entropy(p) + p / 2)


def two_round_runs(n: int, p: float, size: int, copies: int) -> Tuple[int, float]:
    """The runs of each round: ``n`` items in ``copies`` pools of ``size``, then what none cleared.

    The second is an expectation: the ``d`` broken items, and each healthy one whose every
    pool holds a broken one, averaged over ``d``. (The pools of an item are unlucky
    together when ``d`` happens to be high, so the average rate alone is too hopeful.)

    >>> [round(runs, 1) for runs in two_round_runs(200, 0.02, 25, 3)]
    [24, 20.2]
    """
    _check_p(p)
    if size < 1 or copies < 1:
        raise ValueError("size and copies are at least 1")
    if size == 1 or n <= 1:
        return n, 0.0
    n_pools = math.ceil(n / size)
    others = n / n_pools - 1  # members of a pool beside the item, pools dealt evenly

    def log_choose(a: float, b: float) -> float:
        return math.lgamma(a + 1) - math.lgamma(b + 1) - math.lgamma(a - b + 1)

    singles = float(n) if p == 1 else 0.0
    for d in range(1, n + 1) if 0 < p < 1 else ():
        log_chance = log_choose(n, d) + d * math.log(p) + (n - d) * math.log1p(-p)
        if log_chance < _NEGLIGIBLE:
            if d > n * p:
                break
            continue
        lucky = 0.0  # the chance that a healthy item's pool holds none of the d
        if n - 1 - d >= others:
            lucky = math.exp(log_choose(n - 1 - d, others) - log_choose(n - 1, others))
        singles += math.exp(log_chance) * (d + (n - d) * (1 - lucky) ** copies)
    return copies * n_pools, singles


def two_round_design(n: int, p: float) -> Tuple[int, int]:
    """The ``(size, copies)`` of the pools that take the fewest expected runs for ``n`` items.

    ``(1, 1)``, every item alone, when no pool pays.

    >>> [two_round_design(500, p) for p in (0.005, 0.02, 0.1, 0.4)]
    [(72, 4), (30, 4), (7, 2), (1, 1)]
    """
    _check_p(p)
    # One size for each number of pools: the smallest that makes no more of them.
    sizes = sorted({math.ceil(n / pools) for pools in range(1, n)}) if n > 1 else []
    designs = [(s, c) for c in range(1, MAX_COPIES + 1) for s in sizes if s > 1]
    return min(
        [(1, 1), *designs], key=lambda design: sum(two_round_runs(n, p, *design))
    )


_PER_ITEM = {"dorfman": dorfman_per_item, "split": split_per_item}


def best_increment(
    p: float, *, n: Optional[int] = None, scheme: str = "dorfman"
) -> int:
    """The increment size ``k`` that minimises expected runs per item (``1`` = one at a time).

    >>> [best_increment(p, scheme='dorfman') for p in (0.001, 0.01, 0.05, 0.2, 0.4)]
    [32, 11, 5, 3, 1]
    >>> best_increment(0.0001, n=500, scheme='dorfman')
    101
    """
    _check_p(p)
    per_item = _PER_ITEM[scheme]
    upper = n if n is not None else max(2, int(10 / math.sqrt(p)) if p > 0 else 10**6)
    if p == 0:
        return upper
    best_k, best = 1, 1.0
    for k in range(2, upper + 1):
        cost = per_item(p, k)
        if cost < best - 1e-12:
            best_k, best = k, cost
    return best_k


def big_bang_runs(n: int, p: float, *, interactions: float = 0.0) -> float:
    """Expected runs to localise everything when all ``n`` items are integrated at once.

    The ``k = n`` case of :func:`split_per_item`, plus about ``2 log2 n`` runs for
    each expected interaction (QuickXplain on a conflict of two), and one final run of
    the kept set as a whole.

    >>> round(big_bang_runs(200, 0.1), 1)
    105.8
    """
    _check_p(p)
    if n <= 1:
        return 1.0
    return n * split_per_item(p, n) + interactions * 2 * math.log2(n) + 1


@dataclass
class Tier:
    """A per-item check run before the expensive oracle.

    ``cost``: one item's check, in the same unit as the oracle's run cost.
    ``catch``: the fraction of broken items it detects (its sensitivity).
    ``false_failures``: the fraction of good items it fails all the same (a check
    stricter than the oracle). 0, the default, is a sound check: what it fails is
    broken, and costs no run. Otherwise :func:`funnel` prices one more search, with
    the oracle, of what this tier failed (and every sound tier passed), so that the
    good items among it are kept.
    """

    name: str
    cost: float
    catch: float
    false_failures: float = 0.0


@dataclass
class Option:
    """One way to validate the items, priced."""

    name: str
    increment: int
    oracle_runs: float
    cost: float
    notes: List[str] = field(default_factory=list)


@dataclass
class Plan:
    """The options compared, cheapest first, and why."""

    n: int
    p: float
    residual_p: float
    options: List[Option]

    @property
    def best(self) -> Option:
        """The cheapest option."""
        return self.options[0]

    def table(self) -> str:
        """The options as a small text table."""
        rows = [f"{'option':<34}{'k':>6}{'oracle runs':>14}{'cost':>12}"]
        for o in self.options:
            rows.append(
                f"{o.name:<34}{o.increment:>6}{o.oracle_runs:>14.1f}{o.cost:>12.1f}"
            )
        return "\n".join(rows)


def funnel(
    n: int,
    p: float,
    *,
    run_cost: float = 1.0,
    tiers: Sequence[Tier] = (),
    interactions: float = 0.0,
) -> Plan:
    """Price big bang, increments and one-at-a-time, after optional per-item tiers.

    Three options, after the tiers have lowered ``p`` to its residual:

    - **big bang, then localise**: everything at once, localised by adaptive
      splitting (:func:`big_bang_runs`, what :func:`culpa.localize.localize` does);
    - **increments of k**: slices of ``k`` items, a failing slice localised by
      testing each member alone (Dorfman), at the best ``k``. This is the strangler
      with slices; it costs more runs than the big bang but fewer than one at a
      time, and it is what to do when a run cannot be made of an arbitrary subset;
    - **one at a time**: ``n`` runs.

    A tier with ``false_failures`` adds runs to the big bang and to the increments:
    what such a tier failed and every sound tier passed is searched again with the
    oracle, apart from the rest, so that the good items among it are kept. The big
    bang searches it adaptively (``localize(failed, evaluate, p=their_share)``),
    the increments by Dorfman pooling, each one at a time when that is cheaper.
    Any rate above 0 costs at least one run more for each broken item the tier
    catches, since those are run again too, and more as the good items it fails
    pile up. Such a tier is still worth having
    while its ``n`` checks, plus ``run_cost`` for each run of the second search,
    cost less than ``run_cost`` for each run it saves; compare the plans with and
    without it:

    >>> lint = Tier('lint', cost=0.5, catch=0.9, false_failures=0.05)
    >>> with_lint = funnel(200, 0.05, run_cost=60, tiers=[lint])
    >>> round(with_lint.best.oracle_runs), round(with_lint.best.cost)
    (29, 1848)
    >>> without = funnel(200, 0.05, run_cost=60)
    >>> round(without.best.oracle_runs), round(without.best.cost)
    (64, 3857)

    Args:
        n: Items to validate (modules, changes).
        p: Probability that an item is broken before any check.
        run_cost: Cost of one run of the expensive oracle (minutes, euros: any unit).
        tiers: Cheap per-item checks run first, each lowering the residual ``p``.
            What a tier fails costs no run unless it has ``false_failures``.
        interactions: Expected number of pairs that fail only together.

    >>> plan = funnel(500, 0.45, run_cost=60, tiers=[Tier('compile', 0.05, 0.9)])
    >>> plan.best.name, round(plan.residual_p, 3)
    ('big bang, then localise', 0.045)
    >>> funnel(500, 0.45, run_cost=60).best.name
    'one at a time'
    >>> [funnel(200, p).best.name for p in (0.9, 1.0)]
    ['one at a time', 'one at a time']
    """
    _check_p(p)
    residual = p
    passes_good = 1.0  # the share of good items every tier passes
    passes_sound = 1.0  # the share of broken items every sound tier passes
    tier_cost = 0.0
    notes = []
    for tier in tiers:
        false_failures = getattr(tier, "false_failures", 0.0)
        _check_p(false_failures)
        tier_cost += n * tier.cost
        residual *= 1 - tier.catch
        passes_good *= 1 - false_failures
        if not false_failures:
            passes_sound *= 1 - tier.catch
        note = f"{tier.name}: {n} checks, catches {tier.catch:.0%}"
        if false_failures:
            note += f", fails {false_failures:.0%} of good items"
        notes.append(note)
    # What the unsound tiers failed and the sound ones passed, broken and good.
    # (The main search is still priced on all n items: what is taken out of it would
    # change its runs by a log of its size only.)
    broken = max(0.0, n * (p * passes_sound - residual))  # not -1e-16 from rounding
    doubted = (broken, n * (1 - p) * (1 - passes_good))
    recheck = _recheck_runs(*doubted)

    def noted(again: float) -> List[str]:
        """The notes, with the runs this option spends searching again, if any."""
        if not again:
            return list(notes)
        return notes + [f"what the tiers failed, searched again: {again:.1f} runs"]

    interaction_runs = interactions * 2 * math.log2(max(n, 2))
    options = []
    bb = big_bang_runs(n, residual, interactions=interactions) + recheck
    options.append(
        Option(
            "big bang, then localise", n, bb, tier_cost + bb * run_cost, noted(recheck)
        )
    )
    k = best_increment(residual, n=n, scheme="dorfman")
    if 1 < k < n:
        again = _recheck_runs(*doubted, scheme="dorfman")
        runs = n * dorfman_per_item(residual, k) + interaction_runs + again
        options.append(
            Option(
                "increments of k", k, runs, tier_cost + runs * run_cost, noted(again)
            )
        )
    runs = float(n) + interaction_runs
    options.append(
        Option("one at a time", 1, runs, tier_cost + runs * run_cost, list(notes))
    )
    options.sort(key=lambda o: o.cost)
    return Plan(n, p, residual, options)


def _recheck_runs(broken: float, good: float, *, scheme: str = "split") -> float:
    """Expected runs of the oracle to search again ``broken + good`` doubted items.

    The items a tier with ``false_failures`` failed: the good ones are kept only by
    running them again. ``scheme``: ``'split'``, an adaptive search
    (:func:`big_bang_runs`), or ``'dorfman'``, pools then each member of a failing
    one; one at a time when that is cheaper. No good item, no search.

    >>> _recheck_runs(22.5, 0.0)
    0.0
    >>> [round(_recheck_runs(22.5, 23.75, scheme=s), 1) for s in ('split', 'dorfman')]
    [46.2, 46.2]
    >>> round(_recheck_runs(0.0, 0.1), 2)      # a tenth of an item: a tenth of a run
    0.1
    """
    flagged = broken + good
    if good <= 0 or flagged <= 0:
        return 0.0
    q = broken / flagged
    count = max(2, round(flagged))
    if scheme == "dorfman":
        k = best_increment(q, n=count, scheme="dorfman")
        per_item = dorfman_per_item(q, k) if k > 1 else 1.0
    else:
        per_item = big_bang_runs(count, q) / count
    return flagged * min(per_item, 1.0)


@dataclass
class Schedule:
    """One way to localise everything: what it costs, and how long it takes."""

    name: str
    #: The ``strategy`` of :func:`culpa.localize.localize` that does it, if one does.
    strategy: Optional[str]
    #: Expected oracle runs, all machines together.
    runs: float
    #: Batches started one after the other.
    rounds: float
    #: Wall-clock time, in runs: a round of more runs than machines takes several.
    waits: float


def schedules(n: int, p: float, *, machines: Optional[int] = None) -> List[Schedule]:
    """Runs against rounds: the ways to localise ``n`` items, soonest finished first.

    Each starts with one run of everything; when that fails, each ends with one of what is
    kept. In between:

    - **split**: one run after the other, the fewest runs (``strategy='split'``);
    - **two rounds**: pools, then single items (``strategy='two-round'``);
    - **one at a time**: every item alone, all in one round.

    ``machines``: how many runs go at the same time (``None``: as many as asked for).

    >>> for s in schedules(200, 0.02, machines=16):
    ...     print(f"{s.name:<14}{s.runs:>6.0f} runs{s.waits:>5.0f} waits")
    two rounds        45 runs    6 waits
    one at a time    198 runs   15 waits
    split             32 runs   32 waits
    """
    if machines is not None and machines < 1:
        raise ValueError(f"machines is at least 1, not {machines!r}.")

    fails = 1 - (1 - p) ** n  # else the first run passes, and is the only one

    def schedule(name: str, strategy: Optional[str], *widths: float) -> Schedule:
        """A first run, then when it fails rounds of these widths, and a last run."""
        widths = [w for w in widths if w > 0] + [1]
        waits = sum(1 if machines is None else math.ceil(w / machines) for w in widths)
        return Schedule(
            name,
            strategy,
            runs=1 + fails * sum(widths),
            rounds=1 + fails * len(widths),
            waits=1 + fails * waits,
        )

    size, copies = two_round_design(n, p)
    # Averaged over the searches one run ends already, but for the last run.
    sequential = max(1.0, big_bang_runs(n, p) - (1 - fails))
    options = [
        Schedule("split", "split", sequential, sequential, sequential),
        schedule("one at a time", None, n),
    ]
    if size > 1 and fails:
        pools, singles = two_round_runs(n, p, size, copies)
        # The singles are averaged over the first runs that pass too, where there are none.
        options.append(schedule("two rounds", "two-round", pools, singles / fails))
    return sorted(options, key=lambda s: (s.waits, s.runs))
