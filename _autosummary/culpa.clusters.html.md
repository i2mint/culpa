# culpa.clusters

Items that break together: find the broken clusters first, then look inside them.

Real breakage is correlated: the modules of one package share a dependency, the flags of
one feature share its bug. When items come in **clusters** and one broken member makes
its siblings likely to be broken too, treating every item alike wastes runs twice: pools
that mix clusters fail more often, and after a culprit is found its siblings are pooled
as if they were as healthy as everything else.

[`split_clusters()`](#culpa.clusters.split_clusters) searches at two levels, with the same splitting at each:

1. the clusters are the items: whole clusters are pooled, and a cluster that fails is
   found as a culprit would be. A cluster that passes is cleared in one run, or less;
2. inside each cluster that failed, the members are split with a rate estimated from
   that cluster alone, which starts high.

The clusters must mean something: groups drawn at random cost up to about a quarter more
runs than no groups at all.

```pycon
>>> from culpa.base import as_oracle
>>> packages = [[f'{name}{i}' for i in range(8)] for name in 'abcdefgh']
>>> broken = {f'c{i}' for i in range(6)}          # most of one package
>>> items = [item for package in packages for item in package]
>>> found = split_clusters(items, as_oracle(lambda s: not broken & s), clusters=packages)
>>> set(found.culprits) == broken, len(items), found.runs
(True, 64, 15)
```

### Functions

| [`cluster_groups`](#culpa.clusters.cluster_groups)(items, clusters)               | `items` as groups: one per cluster, and one for each item in no cluster.                                                                   |
|------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| [`split_clusters`](#culpa.clusters.split_clusters)(items, evaluate, \*, clusters) | [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) for items that break in clusters. |

### culpa.clusters.cluster_groups(items, clusters)

`items` as groups: one per cluster, and one for each item in no cluster.

Members that are not in `items` are ignored. An item belongs to one cluster:

```pycon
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
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]

### culpa.clusters.split_clusters(items, evaluate, `*`, clusters, p=None, pool_size=None, risk=None, background=frozenset({}), confirm_singles=True, confirm=None, max_runs=None, max_seconds=None, on_event=None)

[`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) for items that break in clusters.

* **Parameters:**
  * **clusters** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – Groups of items that tend to break together (the modules of a package,
    the flags of a feature), such as [`culpa.search.independent_components()`](culpa.search.html.md#culpa.search.independent_components)
    returns. Items in no group stand alone.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – How *clusters* are pooled. A cluster counts as one item, as likely
    to be broken as any item is (its members break together, or nearly): when
    they do not, `p` is much too low for a cluster (up to half as many runs
    again), and leaving it out is cheaper.
    Inside a failing cluster the rate is always estimated.
  * **pool_size** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]) – How *clusters* are pooled. A cluster counts as one item, as likely
    to be broken as any item is (its members break together, or nearly): when
    they do not, `p` is much too low for a cluster (up to half as many runs
    again), and leaving it out is cheaper.
    Inside a failing cluster the rate is always estimated.
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – As in `split_culprits`; a cluster is as risky as its riskiest member.
* **Return type:**
  [`Split`](culpa.split.html.md#culpa.split.Split)

The other arguments, and the answer, are those of `split_culprits`. A failing
cluster none of whose members fails alone is reported as unexplained, and so is one
a budget left no run to search:

```pycon
>>> from culpa.base import as_oracle
>>> pair = {'a', 'b'}
>>> s = split_clusters('abcdef', as_oracle(lambda x: not pair <= x), clusters=['abc'])
>>> s.culprits, [set_key(u) for u in s.unexplained]
([], [('a', 'b', 'c')])
```
