"""Items that break together: find the broken clusters first, then look inside them.

Real breakage is correlated: the modules of one package share a dependency, the flags of
one feature share its bug. When items come in **clusters** and one broken member makes
its siblings likely to be broken too, treating every item alike wastes runs twice: pools
that mix clusters fail more often, and after a culprit is found its siblings are pooled
as if they were as healthy as everything else.

:func:`split_clusters` searches at two levels, with the same splitting at each:

1. the clusters are the items: whole clusters are pooled, and a cluster that fails is
   found as a culprit would be. A cluster that passes is cleared in one run, or less;
2. inside each cluster that failed, the members are split with a rate estimated from
   that cluster alone, which starts high.

The clusters must mean something: groups drawn at random cost up to about a quarter more
runs than no groups at all.

>>> from culpa.base import as_oracle
>>> packages = [[f'{name}{i}' for i in range(8)] for name in 'abcdefgh']
>>> broken = {f'c{i}' for i in range(6)}          # most of one package
>>> items = [item for package in packages for item in package]
>>> found = split_clusters(items, as_oracle(lambda s: not broken & s), clusters=packages)
>>> set(found.culprits) == broken, len(items), found.runs
(True, 64, 15)
"""

from __future__ import annotations

import time
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Union

from culpa.base import Evaluate, Item, ItemSet, set_key
from culpa.pooling import PoolSize, PoolState, estimated
from culpa.split import Split, check_risk, split_culprits


def cluster_groups(
    items: Iterable[Item], clusters: Iterable[Iterable[Item]]
) -> List[List[Item]]:
    """``items`` as groups: one per cluster, and one for each item in no cluster.

    Members that are not in ``items`` are ignored. An item belongs to one cluster:

    >>> cluster_groups('abcd', ['ca', 'z'])
    [['a', 'c'], ['b'], ['d']]
    >>> cluster_groups('abc', ['ab', 'bc'])
    Traceback (most recent call last):
    ...
    ValueError: 'b' is in two clusters: an item belongs to one at most.
    >>> cluster_groups('ab', {'a': 'first', 'b': 'first'})
    Traceback (most recent call last):
    ...
    TypeError: clusters is groups of items, such as [['a', 'b'], ['c']], not a mapping.
    >>> cluster_groups(['net.a', 'ui.c'], ['net.a', 'ui.c'])
    Traceback (most recent call last):
    ...
    TypeError: clusters is groups of items, such as [['a', 'b'], ['c']], but 'net.a' is an item.
    """
    expected = "clusters is groups of items, such as [['a', 'b'], ['c']]"
    if isinstance(clusters, Mapping):
        raise TypeError(f"{expected}, not a mapping.")
    if isinstance(clusters, str):
        raise TypeError(f"{expected}, not a string.")
    items = list(items)
    names = {i for i in items if isinstance(i, str) and len(i) > 1}
    cluster_of: Dict[Item, int] = {}
    for index, cluster in enumerate(clusters):
        if isinstance(cluster, str) and cluster in names:
            raise TypeError(f"{expected}, but {cluster!r} is an item.")
        for item in cluster:
            if cluster_of.setdefault(item, index) != index:
                raise ValueError(
                    f"{item!r} is in two clusters: an item belongs to one at most."
                )
    groups: Dict[object, List[Item]] = {}
    for item in items:
        key = ("in", cluster_of[item]) if item in cluster_of else ("alone", item)
        groups.setdefault(key, []).append(item)
    return list(groups.values())


def _not_all_at_once(state: PoolState) -> int:
    """Hwang's estimated size, but never the whole cluster: it was just seen failing.

    >>> _not_all_at_once(PoolState(total=2, remaining=2, culprits=0))
    1
    """
    first = state.remaining == state.total
    return min(estimated(state), max(1, state.total - 1) if first else state.remaining)


def split_clusters(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    clusters: Iterable[Iterable[Item]],
    p: Optional[float] = None,
    pool_size: Union[None, str, PoolSize] = None,
    risk: Optional[Mapping[Item, float]] = None,
    background: ItemSet = frozenset(),
    confirm_singles: bool = True,
    confirm: Optional[Evaluate] = None,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Split:
    """:func:`culpa.split.split_culprits` for items that break in clusters.

    Args:
        clusters: Groups of items that tend to break together (the modules of a package,
            the flags of a feature), such as :func:`culpa.search.independent_components`
            returns. Items in no group stand alone.
        p, pool_size: How *clusters* are pooled. A cluster counts as one item, as likely
            to be broken as any item is (its members break together, or nearly): when
            they do not, ``p`` is much too low for a cluster (up to half as many runs
            again), and leaving it out is cheaper.
            Inside a failing cluster the rate is always estimated.
        risk: As in ``split_culprits``; a cluster is as risky as its riskiest member.

    The other arguments, and the answer, are those of ``split_culprits``. A failing
    cluster none of whose members fails alone is reported as unexplained, and so is one
    a budget left no run to search:

    >>> from culpa.base import as_oracle
    >>> pair = {'a', 'b'}
    >>> s = split_clusters('abcdef', as_oracle(lambda x: not pair <= x), clusters=['abc'])
    >>> s.culprits, [set_key(u) for u in s.unexplained]
    ([], [('a', 'b', 'c')])
    """
    groups = cluster_groups(items, clusters)
    risk = check_risk(risk)
    started = time.monotonic()
    emit = on_event or (lambda name, payload: None)
    found = Split()

    def members(indices: Iterable[int]) -> ItemSet:
        return frozenset(item for index in indices for item in groups[index])

    def budgets() -> dict:
        return {
            "max_runs": None if max_runs is None else max(0, max_runs - found.runs),
            "max_seconds": (
                None
                if max_seconds is None
                else max(0.0, max_seconds - (time.monotonic() - started))
            ),
        }

    def evaluate_clusters(indices: ItemSet):
        subset = background | members(indices)
        outcome = evaluate(subset)
        emit(
            "split_run",
            {"subset": set_key(map(str, subset)), "verdict": outcome.verdict.value},
        )
        return outcome

    def stopped_by(part: Split) -> bool:
        """Take ``part``'s runs, and its reason to stop when it has one."""
        found.runs += part.runs
        found.rounds += part.rounds
        found.error, found.errored = part.error, part.errored
        if part.error.startswith("max_runs"):  # name the caller's budget, not the rest
            found.error = f"max_runs ({max_runs}) reached"
        elif part.error.startswith("max_seconds"):
            found.error = f"max_seconds ({max_seconds}) reached"
        return bool(part.error)

    def unexplained(group: ItemSet) -> None:
        """No single member explains why ``group`` fails."""
        found.unexplained.append(group)
        found.cleared = [item for item in found.cleared if item not in group]
        emit("unexplained", {"subset": set_key(map(str, group))})

    def search_inside(group: List[Item]) -> None:
        """Settle the members of a cluster that failed, or stop with a reason."""
        if len(group) == 1 and confirm is None:  # it was just seen failing, alone
            found.culprits.extend(group)
            emit("culprit", {"item": str(group[0])})
            return
        inner = split_culprits(
            group,
            # A cluster of one has nothing to split: what is left is to confirm it.
            evaluate if len(group) > 1 else confirm,
            pool_size=_not_all_at_once,
            risk=risk,
            background=background,
            confirm_singles=confirm_singles,
            confirm=confirm if len(group) > 1 else None,
            on_event=on_event,
            **budgets(),
        )
        found.culprits += inner.culprits
        found.cleared += inner.cleared
        found.unexplained += inner.unexplained
        found.refuted += inner.refuted
        stopped = stopped_by(inner)
        if not inner.culprits and not inner.unexplained:
            if len(group) == 1 and not stopped:
                found.refuted.append(frozenset(group))
            unexplained(frozenset(group))

    outer = split_culprits(
        range(len(groups)),
        evaluate_clusters,
        p=p,
        pool_size=pool_size,
        risk={i: max(risk.get(item, 0.0) for item in g) for i, g in enumerate(groups)}
        if risk
        else None,
        # `confirm` is asked about members, below: here it means a deduced cluster is run.
        confirm_singles=confirm_singles or confirm is not None,
        **budgets(),
    )
    stopped_by(outer)
    found.cleared = [item for index in outer.cleared for item in groups[index]]
    for indices in outer.unexplained:
        unexplained(members(indices))
    # The clusters of one first: they are answers already, even when a budget is spent.
    for group in sorted((groups[index] for index in outer.culprits), key=len):
        if not found.error or (len(group) == 1 and confirm is None):
            search_inside(group)
        else:
            unexplained(frozenset(group))
    return found
