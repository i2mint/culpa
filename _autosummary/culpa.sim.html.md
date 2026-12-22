# culpa.sim

Simulated worlds: known culprits, interactions and flakes, to measure a strategy.

A [`World`](#culpa.sim.World) knows the truth (which items are broken alone, which sets break
together) and exposes an oracle that answers from it, optionally flaky. It is what
the tests use, and what [`measure()`](#culpa.sim.measure) uses to price a strategy on worlds that
look like yours before you spend real runs.

```pycon
>>> w = World.random(50, p=0.04, seed=1)
>>> len(w.items), sorted(w.culprits)[:3]
(50, ['i09', 'i13', 'i19'])
>>> w.oracle(frozenset(w.items)).verdict
<Verdict.FAIL: 'fail'>
```

### Functions

| [`measure`](#culpa.sim.measure)(strategy, \*, n, p[, pair_rate, ...])   | Mean and spread of the runs `strategy` spends on random worlds.   |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------|

### Classes

| [`World`](#culpa.sim.World)(items[, culprits, interactions, ...])   | The truth about which items break, alone or together.   |
|------------------------------------------------------------------------------------------------|---------------------------------------------------------|

### *class* culpa.sim.World(items, culprits=frozenset({}), interactions=list(), false_pass=0.0, false_fail=0.0, seed=None, runs=0, clusters=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The truth about which items break, alone or together.

#### clusters *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

Groups of items that tend to break together (`World.random(cluster_size=)`).

#### false_fail *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 0.0*

Probability that a run of a set that should PASS fails instead (a flaky test).

#### false_pass *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 0.0*

Probability that a run of a set that should FAIL passes instead (missed failure).

#### oracle(subset)

One run: the truth, flipped by the noise rates. Counts `runs`.

* **Return type:**
  [`Outcome`](culpa.base.html.md#culpa.base.Outcome)

#### *classmethod* random(n, p, `*`, pair_rate=0.0, cluster_size=1, together=1.0, false_pass=0.0, false_fail=0.0, seed=None)

`n` items, each broken alone with probability `p`.

`pair_rate` is the probability that a given pair of otherwise healthy
items breaks only together (interaction density: about
`pair_rate * n * (n - 1) / 2` interactions expected).

With `cluster_size` above 1, items break in clusters of that size, made of
items drawn at random: a cluster is hit with probability `p / together`, and
each member of a hit cluster is broken with probability `together`. So `p`
stays the share of broken items, and `World.clusters` holds the truth.

```pycon
>>> w = World.random(40, p=0.1, cluster_size=8, together=0.8, seed=9)
>>> [len(w.culprits & cluster) for cluster in w.clusters]
[0, 0, 4, 0, 5]
```

* **Return type:**
  [`World`](#culpa.sim.World)

#### truly_fails(subset)

The noiseless answer: does `subset` contain a culprit or an interaction?

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### culpa.sim.measure(strategy, `*`, n, p, pair_rate=0.0, worlds=200, seed=0, \*\*noise)

Mean and spread of the runs `strategy` spends on random worlds.

`strategy(world)` must localise using `world.oracle`; its runs are counted.

```pycon
>>> from culpa.localize import localize
>>> r = measure(lambda w: localize(w.items, w.oracle), n=40, p=0.02, worlds=30)
>>> 1 < r['mean_runs'] < 40
True
```

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]
