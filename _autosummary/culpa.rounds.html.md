# culpa.rounds

Many runs at once: find the culprits in two rounds, when machines are idle.

[`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) spends the fewest runs, but each run waits for the one
before it. With several machines the wait matters more than the count. A **round** is a
batch of runs started together, and [`split_in_two_rounds()`](#culpa.rounds.split_in_two_rounds) needs two:

1. **Pools**: every item goes into a few pools, each shuffled differently. One pool that
   passes clears all its members.
2. **Singles**: every item that no passing pool cleared is run alone.

This is conservative two-stage group testing: every culprit was seen failing on its own,
so nothing is only deduced. With one pool per item it is Dorfman’s scheme; with two to
four it needs fewer runs when few items are broken
([`culpa.plan.two_round_design()`](culpa.plan.html.md#culpa.plan.two_round_design) chooses).

The seam is `evaluate_many`: a list of sets in, their outcomes out, in the same order.
[`in_threads()`](#culpa.rounds.in_threads) makes one from an ordinary oracle; a CI that takes many jobs at once is
another.

```pycon
>>> from culpa.base import as_oracle
>>> broken = {'c07', 'c31'}
>>> many = in_threads(as_oracle(lambda s: not broken & s), workers=4)
>>> found = split_in_two_rounds([f'c{i:02d}' for i in range(60)], many, p=0.03)
>>> sorted(found.culprits), found.rounds, found.runs < 60
(['c07', 'c31'], 2, True)
```

### Module Attributes

| [`ASSUMED_RATE`](#culpa.rounds.ASSUMED_RATE)   | The rate of broken items the pools are sized for when nobody gives one.   |
|-----------------------------------------------------------------|---------------------------------------------------------------------------|

### Functions

| [`in_threads`](#culpa.rounds.in_threads)(evaluate, \*, workers)               | `evaluate` as a batch oracle that runs up to `workers` sets at the same time.                                                                                                                 |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`one_by_one`](#culpa.rounds.one_by_one)(evaluate)                            | `evaluate` as a batch oracle that runs the sets in turn: the default, no faster.                                                                                                              |
| [`shuffled_pools`](#culpa.rounds.shuffled_pools)(items, \*, size, copies[, seed]) | Pools of at most `size`, with every item in `copies` of them.                                                                                                                                 |
| [`split_in_two_rounds`](#culpa.rounds.split_in_two_rounds)(items, evaluate_many, \*)   | Find the items of `items` that fail on their own, in two rounds of runs.                                                                                                                      |
| [`two_round_split`](#culpa.rounds.two_round_split)(items, evaluate, \*[, ...])     | [`split_in_two_rounds()`](#culpa.rounds.split_in_two_rounds), called like [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits). |

### culpa.rounds.ASSUMED_RATE *= 0.02*

The rate of broken items the pools are sized for when nobody gives one.

### culpa.rounds.in_threads(evaluate, `*`, workers)

`evaluate` as a batch oracle that runs up to `workers` sets at the same time.

`evaluate` must be safe to call from several threads: each call needs its own
working copy of whatever it integrates the items into. What a
`culpa.tiered()` oracle remembers of its tiers is kept (`failed_early`).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]

### culpa.rounds.one_by_one(evaluate)

`evaluate` as a batch oracle that runs the sets in turn: the default, no faster.

[`split_in_two_rounds()`](#culpa.rounds.split_in_two_rounds) gives it one set at a time, so that a budget in seconds is
looked at before each run, and each run counts as a round.

```pycon
>>> from culpa.base import as_oracle
>>> many = one_by_one(as_oracle(lambda s: 'b' not in s))
>>> [outcome.verdict.value for outcome in many([frozenset('a'), frozenset('ab')])]
['pass', 'fail']
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]

### culpa.rounds.shuffled_pools(items, `*`, size, copies, seed=0)

Pools of at most `size`, with every item in `copies` of them.

The first copy keeps the order of `items`, so neighbours that break together share
a pool; the others are shuffled, so an item shares its pools with different ones.

```pycon
>>> shuffled_pools('abcdef', size=3, copies=1)
[['a', 'b', 'c'], ['d', 'e', 'f']]
>>> pools = shuffled_pools('abcdef', size=3, copies=2)
>>> len(pools), sorted(pools[2] + pools[3])
(4, ['a', 'b', 'c', 'd', 'e', 'f'])
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]

### culpa.rounds.split_in_two_rounds(items, evaluate_many, `*`, p=None, risk=None, depends_on=None, confirm_many=None, max_runs=None, max_seconds=None, seed=0, on_event=None)

Find the items of `items` that fail on their own, in two rounds of runs.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – The candidates.
  * **evaluate_many** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]) – The batch oracle: `[set, ...] -> [outcome, ...]`.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Prior probability that an item is broken; it sizes the pools
    ([`ASSUMED_RATE`](#culpa.rounds.ASSUMED_RATE) when `None`). A wrong rate costs runs, never a
    wrong answer.
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> probability it is broken`. Items at
    [`culpa.split.ALONE_FROM`](culpa.split.html.md#culpa.split.ALONE_FROM) or above are run alone in the first round.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`. A set is run with everything it
    needs, and an item that needs a culprit goes to `Split.blocked`.
  * **confirm_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]]) – A batch oracle that really runs a set again (for flaky ones): a
    third round, in which each culprit must fail once more to be believed.
  * **max_runs** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budget. A round that would pass it is cut short, and is the last.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budget, looked at before each batch (a batch is not interrupted).
  * **seed** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Which shuffle the pools are drawn with.
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback: `'round'` (how many
    sets) before each round, `'split_run'` for each of its runs, then `'culprit'` and
    `'unexplained'`.
* **Return type:**
  [`Split`](culpa.split.html.md#culpa.split.Split)
* **Returns:**
  A [`culpa.split.Split`](culpa.split.html.md#culpa.split.Split), with its `rounds` counted. A failing set that no
  single item explains is in `unexplained`, for [`culpa.search`](culpa.search.html.md#module-culpa.search) to shrink.

```pycon
>>> from culpa.base import as_oracle
>>> pair = {'a', 'b'}                     # fail only together
>>> many = one_by_one(as_oracle(lambda s: not (pair <= s or 'g' in s)))
>>> s = split_in_two_rounds('abcdefgh', many, p=0.1)
>>> s.culprits, [set_key(u) for u in s.unexplained]
(['g'], [('a', 'b', 'c', 'd')])
```

### culpa.rounds.two_round_split(items, evaluate, `*`, evaluate_many=None, p=None, risk=None, depends_on=None, suspects=None, confirm=None, max_runs=None, max_seconds=None, seed=0, on_event=None)

[`split_in_two_rounds()`](#culpa.rounds.split_in_two_rounds), called like [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits).

So it can be the `split=` of [`culpa.search.find_maximal_good_sets()`](culpa.search.html.md#culpa.search.find_maximal_good_sets), which
hands a splitter that takes `evaluate_many` its own batch oracle, counted and
budgeted. Without one, `evaluate` runs the sets one after the other: more runs than
`split_culprits`, for nothing. `suspects` is not used: every set of a round is
chosen before any answer. `confirm` runs each culprit again, one after the other.

```pycon
>>> from culpa.base import as_oracle
>>> broken = {'c07', 'c31'}
>>> check = as_oracle(lambda s: not broken & s)
>>> found = two_round_split([f'c{i:02d}' for i in range(60)], check,
...                         evaluate_many=in_threads(check, workers=4), p=0.03)
>>> sorted(found.culprits), found.rounds
(['c07', 'c31'], 2)
```

* **Return type:**
  [`Split`](culpa.split.html.md#culpa.split.Split)
