# culpa.split

Generalised binary splitting: find the items that fail on their own, near the bound.

Hwang’s generalised binary splitting (1972) finds `d` defectives among `n`
items in at most `log2 C(n, d) + d - 1` tests, within `d - 1` of the
information-theoretic bound. It alternates two moves:

1. **Pool**: test a pool of `2**a` items, with `a = floor(log2((n - d + 1) / d))`
   (big pools while defectives are rare, single items once they are not). A pool
   that passes clears all its members at once.
2. **Halve**: a pool that fails holds at least one culprit; halve it, keeping the
   failing half (the passing half is cleared), until one item is left.

`d` is unknown here, so the pool size is a strategy ([`culpa.pooling`](culpa.pooling.html.md#module-culpa.pooling)): by default
(`'gallop'`) pools double from a coarse start until one fails, then `d` is
re-estimated before every pool from the culprits found so far (a Laplace estimate); the
prior rate `p` is used instead when given.

Halving *infers* that the second half fails when the first passes. That holds only
for items that fail on their own: when a pool fails because two of its items
interact, both halves can pass. So an item the halving only deduced is confirmed
with a run of its own, and a pool whose failure is not explained by a single item
is reported back as an **unexplained pool**, for [`culpa.search`](culpa.search.html.md#module-culpa.search) to shrink into
a minimal failing set of two or more.

```pycon
>>> from culpa.base import as_oracle
>>> bad = {'c07', 'c31'}
>>> found = split_culprits([f'c{i:02d}' for i in range(40)], as_oracle(lambda s: not bad & s))
>>> sorted(found.culprits), found.runs < 40
(['c07', 'c31'], True)
```

### Module Attributes

| [`Suspects`](#culpa.split.Suspects)   | `(failed evaluation, the set) -> the items it implicates`.   |
|-------------------------------------------------------------|--------------------------------------------------------------|
| [`ALONE_FROM`](#culpa.split.ALONE_FROM) | no pool pays above it (Ungar 1960).                          |

### Functions

| [`check_risk`](#culpa.split.check_risk)(risk)                              | `risk` as a dict of probabilities, or a `ValueError` naming the first bad one.     |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`implicated`](#culpa.split.implicated)(outcome, subset[, suspects])       | The members of the failing `subset` its failure points at, or `None`.              |
| [`split_culprits`](#culpa.split.split_culprits)(items, evaluate, \*[, p, ...]) | Find the items of `items` that fail on their own, by generalised binary splitting. |

### Classes

| [`Split`](#culpa.split.Split)([culprits, cleared, unexplained, ...])   | What generalised binary splitting found.   |
|-------------------------------------------------------------------------------------------------|--------------------------------------------|

### culpa.split.ALONE_FROM *= 0.3819660112501051*

no pool pays above it
(Ungar 1960).

* **Type:**
  An item at least this likely to be broken is tested alone

### *class* culpa.split.Split(culprits=list(), cleared=list(), unexplained=list(), runs=0, rounds=0, error='', errored=False, refuted=list(), blocked=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What generalised binary splitting found.

#### blocked *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[Hashable](https://docs.python.org/3/library/typing.html#typing.Hashable)]*

never run, as they cannot pass.

* **Type:**
  Items that need a culprit (`depends_on`)

#### error *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

Why the search stopped early (a budget or an ERROR); empty when it finished.

#### errored *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= False*

True when `error` is an ERROR verdict, not a budget.

#### refuted *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

evidence of a flaky oracle.

* **Type:**
  Culprits the `confirm` oracle did not reproduce

#### rounds *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 0*

as many as `runs` when each waits for the last.

* **Type:**
  Batches of runs asked for together

#### unexplained *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

interactions (or flakes) to shrink.

* **Type:**
  Failing sets no single item explains

### culpa.split.Suspects

`(failed evaluation, the set) -> the items it implicates`.

alias of `Callable`[[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]

### culpa.split.check_risk(risk)

`risk` as a dict of probabilities, or a `ValueError` naming the first bad one.

A risk is a *probability* that the item is broken, because the search acts on its
value (at [`ALONE_FROM`](#culpa.split.ALONE_FROM) an item is tested alone). Scores of another scale
(lines of code, a fault-localisation rank) must be calibrated first, for example
with [`culpa.spectrum.Spectrum.as_risk()`](culpa.spectrum.html.md#culpa.spectrum.Spectrum.as_risk).

```pycon
>>> check_risk({'a': 0.2})
{'a': 0.2}
>>> check_risk({'a': 12})
Traceback (most recent call last):
...
ValueError: risk['a'] is 12: a risk is a probability, between 0 and 1. Calibrate scores first (Spectrum.as_risk).
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### culpa.split.implicated(outcome, subset, suspects=None)

The members of the failing `subset` its failure points at, or `None`.

An oracle may return more than a bit: a merge failure names the changes it choked
on, a stack trace names a module. The outcome’s own `suspects` attribute is read
first, then the `suspects` function is asked. An outcome that names everything, or
nothing, gives no hint.

```pycon
>>> from culpa.base import Outcome
>>> failed = Outcome('abc', Verdict.FAIL)
>>> set_key(implicated(failed, frozenset('abc'), lambda outcome, subset: {'b', 'x'}))
('b',)
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.split.split_culprits(items, evaluate, `*`, p=None, pool_size=None, risk=None, background=frozenset({}), depends_on=None, suspects=None, confirm_singles=True, confirm=None, max_runs=None, max_seconds=None, on_event=None)

Find the items of `items` that fail on their own, by generalised binary splitting.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – The candidates.
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]) – The oracle. Each test is `evaluate(background | pool)`.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Prior probability that an item is broken. `None`: estimated as it goes.
  * **pool_size** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]) – How big the next pool is, when `p` is not known: a name of
    [`culpa.pooling.POOL_SIZES`](culpa.pooling.html.md#culpa.pooling.POOL_SIZES) (`'gallop'`, the default;
    `'estimated'`; `'zigzag'`) or a function of a
    [`culpa.pooling.PoolState`](culpa.pooling.html.md#culpa.pooling.PoolState).
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> probability it is broken` (see [`check_risk()`](#culpa.split.check_risk)). Items at
    or above [`ALONE_FROM`](#culpa.split.ALONE_FROM) are tested alone; the rest are pooled, least
    risky first.
  * **background** ([`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)) – Items always present (already known good).
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`. A pool is run with everything it
    needs, an item is tested after what it needs, and one that needs a culprit
    is not tested at all: it goes to `Split.blocked`.
  * **suspects** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]]) – `(failed evaluation, the set) -> the items it implicates`. They are
    tested first, in place of the first half. A wrong hint costs one run. An
    outcome’s own `suspects` attribute is tried before.
  * **confirm_singles** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Run an item the halving only *deduced* (its half was never
    seen failing on its own) before calling it a culprit (default True).
    Without it an interaction inside a pool is misreported as a culprit; with
    it, the last set seen failing is reported as unexplained.
  * **confirm** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]) – An oracle that really runs a set again (for flaky oracles). When
    given, every culprit, deduced or seen, is run alone once more through it
    before it is believed; one that passes there is reported as unexplained.
    [`culpa.confidence.until_sure()`](culpa.confidence.html.md#culpa.confidence.until_sure) makes one that runs it as often as it
    takes.
  * **max_runs** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budgets; the answer so far is returned when one trips.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budgets; the answer so far is returned when one trips.
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback: `'split_run'` after
    each run, `'culprit'` and `'unexplained'` as they are found.
* **Return type:**
  [`Split`](#culpa.split.Split)

```pycon
>>> from culpa.base import as_oracle
>>> pair = {'a', 'b'}                     # fail only together
>>> s = split_culprits('abcdefgh', as_oracle(lambda x: not pair <= x), p=0.1)
>>> s.culprits, [set_key(u) for u in s.unexplained]
([], [('a', 'b')])
```

A culprit next to an interaction is still found:

```pycon
>>> s = split_culprits('abcdefgh', as_oracle(lambda x: not (pair <= x or 'g' in x)), p=0.01)
>>> s.culprits
['g']
```

An item that needs a culprit is not run:

```pycon
>>> s = split_culprits('abc', as_oracle(lambda x: 'a' not in x), depends_on={'b': 'a'})
>>> s.culprits, s.blocked, s.cleared
(['a'], ['b'], ['c'])
```
