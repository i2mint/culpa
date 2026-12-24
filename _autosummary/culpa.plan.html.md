# culpa.plan

How many runs a localisation will cost, and how big each increment should be.

One idea organises the whole question. Validating `n` items in increments of
`k` (integrate `k`, run the oracle, localise inside the increment if it fails)
is **Dorfman pooling with pool size k**:

- `k = n` is the big bang: integrate everything, test once, bisect on failure;
- `k = 1` is the one-at-a-time strangler: one item, one run;
- anything between is an incremental migration with slices of `k` items.

So “big bang or incremental?” is “which `k`?”, and group testing answers it from
the probability `p` that an item is broken. Expected runs per item:

- one at a time: `1`;
- Dorfman (test the pool, then each member if it failed):
  `1/k + 1 - (1-p)**k` [Dorfman 1943];
- pool then split (each failing pool searched adaptively, see [`split_per_item()`](#culpa.plan.split_per_item)):
  `min(1, (1 - h(q)) / k + h(p) + p / 2)` with `q = 1 - (1-p)**k`. Pool size
  barely matters once the search is adaptive (the minimum is where `q` is near
  1/2, a few percent below the big bang), so the big bang costs about the fewest
  runs; smaller increments pay for wall-clock time on parallel machines, or when a
  failing increment is localised by testing each member alone (Dorfman), as a
  strangler does;
- pool then bisect with one culprit per pool, both halves run, as fitted to an
  industrial CI system within about four points: `(1 + (1-(1-p)**k) 2 log2 k) / k`
  [Najafi, Rigby & Shang 2019];
- any adaptive scheme needs at least the entropy `h(p) = -p log2 p - (1-p) log2 (1-p)`
  [information-theoretic bound].

Pooling of any kind beats one-at-a-time only while `p < (3 - sqrt 5)/2 ≈ 0.382`
[Ungar 1960]; Dorfman’s own break-even is `1 - 3**(-1/3) ≈ 0.307`, and its best
pool is about `1 + 1/sqrt(p)` [Samuels 1978].

**Tiers move p.** A cheap per-item check that catches a fraction `q` of the broken
items (compiling each unit alone, a unit-level differential test) costs `c` per
item and leaves a residual `p' = p (1 - q)` for the expensive oracle. That is
usually what makes a big bang affordable: [`funnel()`](#culpa.plan.funnel) prices it.

**Interactions** (items that fail only together) are invisible to per-item checks
and to one-at-a-time testing of isolated items; each costs about `2 log2 n` extra
runs to isolate once integration exposes it (QuickXplain, conflict of size 2).

All functions return *expected* runs from closed forms; [`culpa.sim.measure()`](culpa.sim.html.md#culpa.sim.measure)
measures the package’s own search on random worlds when the closed form’s
assumptions (independent items, one culprit per failing pool) are in doubt.

### Module Attributes

| [`POOLING_CEILING`](#culpa.plan.POOLING_CEILING)    | No pooling scheme beats one-at-a-time at or above this failure rate (Ungar 1960).   |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`DORFMAN_BREAK_EVEN`](#culpa.plan.DORFMAN_BREAK_EVEN) | Dorfman two-stage pooling beats one-at-a-time below this rate.                      |
| [`MAX_COPIES`](#culpa.plan.MAX_COPIES)         | more save next to nothing.                                                          |

### Functions

| [`best_increment`](#culpa.plan.best_increment)(p, \*[, n, scheme])                | The increment size `k` that minimises expected runs per item (`1` = one at a time).    |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`big_bang_runs`](#culpa.plan.big_bang_runs)(n, p, \*[, interactions])           | Expected runs to localise everything when all `n` items are integrated at once.        |
| [`dorfman_per_item`](#culpa.plan.dorfman_per_item)(p, k)                            | Expected runs per item: test pools of `k`, then every member of a failing pool.        |
| [`entropy`](#culpa.plan.entropy)(p)                                        | Binary entropy in bits: the least expected runs per item any adaptive search needs.    |
| [`funnel`](#culpa.plan.funnel)(n, p, \*[, run_cost, tiers, interactions]) | Price big bang, increments and one-at-a-time, after optional per-item tiers.           |
| [`schedules`](#culpa.plan.schedules)(n, p, \*[, machines])                   | Runs against rounds: the ways to localise `n` items, soonest finished first.           |
| [`split_per_item`](#culpa.plan.split_per_item)(p, k)                              | Expected runs per item to localise pools of `k` by adaptive splitting.                 |
| [`two_round_design`](#culpa.plan.two_round_design)(n, p)                            | The `(size, copies)` of the pools that take the fewest expected runs for `n` items.    |
| [`two_round_runs`](#culpa.plan.two_round_runs)(n, p, size, copies)                | The runs of each round: `n` items in `copies` pools of `size`, then what none cleared. |

### Classes

| [`Option`](#culpa.plan.Option)(name, increment, oracle_runs, cost[, ...])   | One way to validate the items, priced.                                |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------|
| [`Plan`](#culpa.plan.Plan)(n, p, residual_p, options)                     | The options compared, cheapest first, and why.                        |
| [`Schedule`](#culpa.plan.Schedule)(name, strategy, runs, rounds, waits)       | One way to localise everything: what it costs, and how long it takes. |
| [`Tier`](#culpa.plan.Tier)(name, cost, catch[, false_failures])           | A per-item check run before the expensive oracle.                     |

### culpa.plan.DORFMAN_BREAK_EVEN *= 0.30663872564936523*

Dorfman two-stage pooling beats one-at-a-time below this rate.

### culpa.plan.MAX_COPIES *= 4*

more save next to nothing.

* **Type:**
  Pools an item is put in at most, by [`two_round_design()`](#culpa.plan.two_round_design)

### *class* culpa.plan.Option(name, increment, oracle_runs, cost, notes=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One way to validate the items, priced.

### culpa.plan.POOLING_CEILING *= 0.3819660112501051*

No pooling scheme beats one-at-a-time at or above this failure rate (Ungar 1960).

### *class* culpa.plan.Plan(n, p, residual_p, options)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The options compared, cheapest first, and why.

#### *property* best *: [Option](#culpa.plan.Option)*

The cheapest option.

#### table()

The options as a small text table.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* culpa.plan.Schedule(name, strategy, runs, rounds, waits)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One way to localise everything: what it costs, and how long it takes.

#### rounds *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Batches started one after the other.

#### runs *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Expected oracle runs, all machines together.

#### strategy *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The `strategy` of `culpa.localize.localize()` that does it, if one does.

#### waits *: [float](https://docs.python.org/3/builtins/functions.html#float)*

a round of more runs than machines takes several.

* **Type:**
  Wall-clock time, in runs

### *class* culpa.plan.Tier(name, cost, catch, false_failures=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A per-item check run before the expensive oracle.

`cost`: one item’s check, in the same unit as the oracle’s run cost.
`catch`: the fraction of broken items it detects (its sensitivity).
`false_failures`: the fraction of good items it fails all the same (a check
stricter than the oracle). 0, the default, is a sound check: what it fails is
broken, and costs no run. Otherwise [`funnel()`](#culpa.plan.funnel) prices one more search, with
the oracle, of what this tier failed (and every sound tier passed), so that the
good items among it are kept.

### culpa.plan.best_increment(p, `*`, n=None, scheme='dorfman')

The increment size `k` that minimises expected runs per item (`1` = one at a time).

```pycon
>>> [best_increment(p, scheme='dorfman') for p in (0.001, 0.01, 0.05, 0.2, 0.4)]
[32, 11, 5, 3, 1]
>>> best_increment(0.0001, n=500, scheme='dorfman')
101
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.plan.big_bang_runs(n, p, `*`, interactions=0.0)

Expected runs to localise everything when all `n` items are integrated at once.

The `k = n` case of [`split_per_item()`](#culpa.plan.split_per_item), plus about `2 log2 n` runs for
each expected interaction (QuickXplain on a conflict of two), and one final run of
the kept set as a whole.

```pycon
>>> round(big_bang_runs(200, 0.1), 1)
105.8
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.dorfman_per_item(p, k)

Expected runs per item: test pools of `k`, then every member of a failing pool.

```pycon
>>> round(dorfman_per_item(0.01, 11), 3)
0.196
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.entropy(p)

Binary entropy in bits: the least expected runs per item any adaptive search needs.

```pycon
>>> round(entropy(0.5), 3), round(entropy(0.01), 4)
(1.0, 0.0808)
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.funnel(n, p, `*`, run_cost=1.0, tiers=(), interactions=0.0)

Price big bang, increments and one-at-a-time, after optional per-item tiers.

Three options, after the tiers have lowered `p` to its residual:

- **big bang, then localise**: everything at once, localised by adaptive
  splitting ([`big_bang_runs()`](#culpa.plan.big_bang_runs), what `culpa.localize.localize()` does);
- **increments of k**: slices of `k` items, a failing slice localised by
  testing each member alone (Dorfman), at the best `k`. This is the strangler
  with slices; it costs more runs than the big bang but fewer than one at a
  time, and it is what to do when a run cannot be made of an arbitrary subset;
- **one at a time**: `n` runs.

A tier with `false_failures` adds runs to the big bang and to the increments:
what such a tier failed and every sound tier passed is searched again with the
oracle, apart from the rest, so that the good items among it are kept. The big
bang searches it adaptively (`localize(failed, evaluate, p=their_share)`),
the increments by Dorfman pooling, each one at a time when that is cheaper.
Any rate above 0 costs at least one run more for each broken item the tier
catches, since those are run again too, and more as the good items it fails
pile up. Such a tier is still worth having
while its `n` checks, plus `run_cost` for each run of the second search,
cost less than `run_cost` for each run it saves; compare the plans with and
without it:

```pycon
>>> lint = Tier('lint', cost=0.5, catch=0.9, false_failures=0.05)
>>> with_lint = funnel(200, 0.05, run_cost=60, tiers=[lint])
>>> round(with_lint.best.oracle_runs), round(with_lint.best.cost)
(29, 1848)
>>> without = funnel(200, 0.05, run_cost=60)
>>> round(without.best.oracle_runs), round(without.best.cost)
(64, 3857)
```

* **Parameters:**
  * **n** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Items to validate (modules, changes).
  * **p** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Probability that an item is broken before any check.
  * **run_cost** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Cost of one run of the expensive oracle (minutes, euros: any unit).
  * **tiers** ([`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`Tier`](#culpa.plan.Tier)]) – Cheap per-item checks run first, each lowering the residual `p`.
    What a tier fails costs no run unless it has `false_failures`.
  * **interactions** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Expected number of pairs that fail only together.
* **Return type:**
  [`Plan`](#culpa.plan.Plan)

```pycon
>>> plan = funnel(500, 0.45, run_cost=60, tiers=[Tier('compile', 0.05, 0.9)])
>>> plan.best.name, round(plan.residual_p, 3)
('big bang, then localise', 0.045)
>>> funnel(500, 0.45, run_cost=60).best.name
'one at a time'
>>> [funnel(200, p).best.name for p in (0.9, 1.0)]
['one at a time', 'one at a time']
```

### culpa.plan.schedules(n, p, `*`, machines=None)

Runs against rounds: the ways to localise `n` items, soonest finished first.

Each starts with one run of everything; when that fails, each ends with one of what is
kept. In between:

- **split**: one run after the other, the fewest runs (`strategy='split'`);
- **two rounds**: pools, then single items (`strategy='two-round'`);
- **one at a time**: every item alone, all in one round.

`machines`: how many runs go at the same time (`None`: as many as asked for).

```pycon
>>> for s in schedules(200, 0.02, machines=16):
...     print(f"{s.name:<14}{s.runs:>6.0f} runs{s.waits:>5.0f} waits")
two rounds        45 runs    6 waits
one at a time    198 runs   15 waits
split             32 runs   32 waits
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Schedule`](#culpa.plan.Schedule)]

### culpa.plan.split_per_item(p, k)

Expected runs per item to localise pools of `k` by adaptive splitting.

Information accounting: the `k` items carry `k h(p)` bits; the pool’s own
run yields `h(q)` of them (`q = 1 - (1-p)**k`, the chance the pool fails);
the search inside a failing pool needs the rest, plus a confirming run for each
culprit the halving only deduced (about half of them). Per item:
`(1 - h(q)) / k + h(p) + p / 2`. Pool size barely matters once
the search is adaptive (it is smallest where `q = 1/2`, Hwang’s choice of pool),
and [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) measures within a few percent of it on
random worlds (`n = 200`, `p` from 0.005 to 0.3).

```pycon
>>> round(split_per_item(0.1, 200), 3)
0.524
>>> split_per_item(0.9, 200)     # above the ceiling: no better than one at a time
1.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.two_round_design(n, p)

The `(size, copies)` of the pools that take the fewest expected runs for `n` items.

`(1, 1)`, every item alone, when no pool pays.

```pycon
>>> [two_round_design(500, p) for p in (0.005, 0.02, 0.1, 0.4)]
[(72, 4), (30, 4), (7, 2), (1, 1)]
```

* **Return type:**
  [`Tuple`](https://docs.python.org/3/library/typing.html#typing.Tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.plan.two_round_runs(n, p, size, copies)

The runs of each round: `n` items in `copies` pools of `size`, then what none cleared.

The second is an expectation: the `d` broken items, and each healthy one whose every
pool holds a broken one, averaged over `d`. (The pools of an item are unlucky
together when `d` happens to be high, so the average rate alone is too hopeful.)

```pycon
>>> [round(runs, 1) for runs in two_round_runs(200, 0.02, 25, 3)]
[24, 20.2]
```

* **Return type:**
  [`Tuple`](https://docs.python.org/3/library/typing.html#typing.Tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`float`](https://docs.python.org/3/builtins/functions.html#float)]
