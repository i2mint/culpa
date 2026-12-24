# culpa.blocks

Blocks split side by side: between two rounds and one set at a time.

[`culpa.rounds.split_in_two_rounds()`](culpa.rounds.html.md#culpa.rounds.split_in_two_rounds) takes two waits and many runs;
[`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) takes about the fewest runs, one wait each.
[`split_in_blocks()`](#culpa.blocks.split_in_blocks) cuts the items into as many blocks as there are machines, and
splits each block on its own with [`split_culprits()`](culpa.split.html.md#culpa.split.split_culprits). The blocks move
together: every block’s next run is asked in one batch, so a wait is the time of the
slowest block’s next run. The runs are about those of splitting each block alone, and
the waits those of the slowest block.

What runs the blocks side by side is [`in_lockstep()`](#culpa.blocks.in_lockstep): any searches written as plain
functions of an oracle, each in a thread of its own, one thread running at a time, and
each batch made of the next question of every search still running.

```pycon
>>> from culpa.base import as_oracle
>>> from culpa.rounds import in_threads
>>> broken = {'c07', 'c31', 'c50'}
>>> check = as_oracle(lambda s: not broken & s)
>>> found = split_in_blocks([f'c{i:02d}' for i in range(64)], in_threads(check, workers=8))
>>> sorted(found.culprits), found.runs < 64, found.rounds < found.runs
(['c07', 'c31', 'c50'], True, True)
```

### Module Attributes

| [`SMALLEST_BLOCK`](#culpa.blocks.SMALLEST_BLOCK)   | smaller blocks need more runs to clear (each pays its own first pool) for few fewer waits.   |
|-------------------------------------------------------------------|----------------------------------------------------------------------------------------------|
| [`Search`](#culpa.blocks.Search)           | given one oracle by name for each batch oracle, its answer.                                  |

### Functions

| [`block_split`](#culpa.blocks.block_split)(items, evaluate, \*[, ...])            | [`split_in_blocks()`](#culpa.blocks.split_in_blocks), called like [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits).   |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`blocks_of`](#culpa.blocks.blocks_of)(items, count, \*[, depends_on])          | `items` in at most `count` blocks of about the same size, in their order.                                                                                                                   |
| [`in_lockstep`](#culpa.blocks.in_lockstep)(searches, oracles, \*[, before_batch]) | Run `searches` side by side, and return their answers in the same order.                                                                                                                    |
| [`shared_pool_size`](#culpa.blocks.shared_pool_size)(rule, sizes, \*[, whole_first])   | One pool-size rule for each block of `sizes` items, sharing what they learn.                                                                                                                |
| [`split_in_blocks`](#culpa.blocks.split_in_blocks)(items, evaluate_many, \*[, ...])   | Find the items that fail on their own, blocks of them split side by side.                                                                                                                   |

### culpa.blocks.SMALLEST_BLOCK *= 8*

smaller blocks need
more runs to clear (each pays its own first pool) for few fewer waits.

* **Type:**
  The fewest items in a block when nobody says how many blocks

### culpa.blocks.Search

given one oracle by name for each batch oracle, its answer.

* **Type:**
  A search

alias of `Callable`[[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), `Callable`[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### culpa.blocks.block_split(items, evaluate, `*`, evaluate_many=None, confirm=None, \*\*options)

[`split_in_blocks()`](#culpa.blocks.split_in_blocks), called like [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits).

So it can be the `split=` of [`culpa.search.find_maximal_good_sets()`](culpa.search.html.md#culpa.search.find_maximal_good_sets), which
hands it its own batch oracle. Without one, `evaluate` runs the sets one after
the other, in one block: [`split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) itself.

* **Return type:**
  [`Split`](culpa.split.html.md#culpa.split.Split)

### culpa.blocks.blocks_of(items, count, `*`, depends_on=None)

`items` in at most `count` blocks of about the same size, in their order.

A change and everything it needs, or that needs it, stay in one block, so a block
never runs a change without what it is built on being judged there too.

```pycon
>>> blocks_of('abcdefg', 3)
[['a', 'b', 'c'], ['d', 'e'], ['f', 'g']]
>>> blocks_of('abcdef', 2, depends_on={'b': 'e'})
[['a', 'e', 'b'], ['c', 'd', 'f']]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]

### culpa.blocks.in_lockstep(searches, oracles, `*`, before_batch=None)

Run `searches` side by side, and return their answers in the same order.

Each search is called with `{name: oracle}`, one plain oracle for each batch oracle
of `oracles`, and runs in a thread of its own; only one runs at a time. Whenever
every search still running has asked a question, the questions are asked together:
one call of `oracles[name]` for those asked of `name`, in the order of
`searches`. So the batches, and the answers, do not depend on how the threads are
scheduled. `before_batch(name, sets)`, when given, is asked in place of
`oracles[name]`: it may run fewer and answer the rest itself; an exception it
answers is raised in that search. An exception in a search, or in a batch, ends
every search and is raised here. A search asks one question at a time, from the
thread it is called in (its own); `contextvars` set by the caller hold there.

```pycon
>>> from culpa.base import as_oracle
>>> batches = []
>>> def many(sets):
...     batches.append(sorted(''.join(sorted(s)) for s in sets))
...     return [as_oracle(lambda s: 'x' not in s)(s) for s in sets]
>>> def first_failing(*names):
...     return lambda ask: next(n for n in names if not ask['run']({n}).ok)
>>> in_lockstep([first_failing('a', 'x'), first_failing('x', 'b')], {'run': many})
['x', 'x']
>>> batches
[['a', 'x'], ['x']]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### culpa.blocks.shared_pool_size(rule, sizes, `*`, whole_first=True)

One pool-size rule for each block of `sizes` items, sharing what they learn.

When there are several blocks and `whole_first`, each one’s first pool is the
whole block: one run clears a block with nothing broken in it, and a failure says
the block holds something. After that `rule` is asked about the block’s own items
and pools, with the culprits and the items settled in every block, so that a rate is
estimated from all of them ([`estimated()`](culpa.pooling.html.md#culpa.pooling.estimated), which `gallop` turns
to after a failure): its `total` is the block’s remaining items and every block’s
settled ones, and grows as they settle. One block is left to `rule` alone.

Each rule’s `finished(culprits)` says that its block is settled, which a block
that passed whole would not otherwise say.

```pycon
>>> from culpa.pooling import estimated
>>> first, second = shared_pool_size(estimated, [12, 12])
>>> first(PoolState(total=12, remaining=12)), second(PoolState(total=12, remaining=12))
(12, 12)
>>> first(PoolState(total=12, remaining=4, culprits=1, failures=(True,)))
4
>>> second(PoolState(total=12, remaining=11, culprits=0, failures=(True,)))
4
>>> estimated(PoolState(total=12, remaining=11, failures=(True,)))  # on its own
2
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]

### culpa.blocks.split_in_blocks(items, evaluate_many, `*`, blocks=None, p=None, pool_size=None, risk=None, depends_on=None, suspects=None, confirm_many=None, max_runs=None, max_seconds=None, on_event=None, smallest_block=8)

Find the items that fail on their own, blocks of them split side by side.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – The candidates.
  * **evaluate_many** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]) – The batch oracle: `[set, ...] -> [outcome, ...]`. Its
    `at_once` says how many sets it runs at a time.
  * **blocks** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – How many blocks. Default: `evaluate_many.at_once`, else
    [`culpa.ahead.AT_ONCE`](culpa.ahead.html.md#culpa.ahead.AT_ONCE), fewer if blocks would hold fewer than
    `smallest_block` items; one when it runs one set at a time.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – As for [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **pool_size** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – As for [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – As for [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **suspects** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – As for [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`. A stack of changes stays in one
    block, and an item that needs a culprit goes to `Split.blocked`.
  * **confirm_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]]) – A batch oracle that really runs a set again (for flaky ones): each
    culprit is run alone through it once more before it is believed.
  * **max_runs** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budgets for all the blocks together, looked at before
    each batch. Under `max_runs` the first batch is one set, to learn what an
    answer costs, and a batch that would pass the budget at the dearest cost
    seen is cut short.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budgets for all the blocks together, looked at before
    each batch. Under `max_runs` the first batch is one set, to learn what an
    answer costs, and a batch that would pass the budget at the dearest cost
    seen is cut short.
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback, as
    [`split_culprits()`](culpa.split.html.md#culpa.split.split_culprits) calls it, from the blocks’ threads.
    A set left unrun when the batches stop is not reported.
  * **smallest_block** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – The fewest items a default block holds.
* **Return type:**
  [`Split`](culpa.split.html.md#culpa.split.Split)
* **Returns:**
  A [`culpa.split.Split`](culpa.split.html.md#culpa.split.Split) of every block, with `rounds` the batches asked
  (`at_once` sets at most to a wait).
