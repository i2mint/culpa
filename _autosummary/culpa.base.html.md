# culpa.base

The vocabulary: items, sets of items, verdicts, and what an oracle returns.

An **item** is anything that can be included in, or left out of, what gets tested:
a code change, a pull request, a migrated module, a configuration flag. A **set**
is a `frozenset` of items. The **oracle** is the expensive thing: given a set, it
integrates exactly those items and says whether the result is good.

The search only ever reads `outcome.verdict`. Everything else an oracle may know
is optional and read with `getattr`, so any record with a `verdict` attribute is
an outcome, including richer records of a host package (mergeset’s `Evaluation`
is one):

- `cached`: `True` when the answer came from a log, not a real run (costs nothing);
- `note`: why an `ERROR` happened;
- `suspects`: the items the failure itself implicates (a stack trace naming a
  module, a merge conflict naming a change), searched first;
- `duration`: seconds the run took, read by [`culpa.cost`](culpa.cost.html.md#module-culpa.cost);
- `runs`: how many real runs it stands for, a whole number (1 when it does not say);
- `confidence`: from a `confirm=` oracle, the probability that a FAIL is real.

### Module Attributes

| [`Item`](#culpa.base.Item)         | ids sort.                                                                        |
|---------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`ItemSet`](#culpa.base.ItemSet)      | A set of items.                                                                  |
| [`Evaluate`](#culpa.base.Evaluate)     | a set in, an outcome out.                                                        |
| [`EvaluateMany`](#culpa.base.EvaluateMany) | the sets of one round in, their outcomes out, in the same order.                 |
| [`TIER_RECORD`](#culpa.base.TIER_RECORD)  | What an oracle made by `culpa.tiered()` says of its tiers, kept by the wrappers. |

### Functions

| [`accepting_bools`](#culpa.base.accepting_bools)(evaluate)           | `evaluate`, with a plain `True`/`False` answer read as PASS/FAIL.                                                                  |
|--------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`accepting_bools_many`](#culpa.base.accepting_bools_many)(evaluate_many) | [`accepting_bools()`](#culpa.base.accepting_bools), for a batch.                                                   |
| [`as_oracle`](#culpa.base.as_oracle)(predicate)                | Turn a plain `set -> bool` (True means good) into an oracle.                                                                       |
| [`ask_many`](#culpa.base.ask_many)(evaluate_many, subsets)    | The outcomes of `subsets`, or a `ValueError` when some are missing.                                                                |
| [`confidence_of`](#culpa.base.confidence_of)(outcome)              | The probability that a failure is real, when `outcome` gives one: `confidence`.                                                    |
| [`item_set`](#culpa.base.item_set)(items)                     | Normalize any iterable of items into a `frozenset`.                                                                                |
| [`keeping_tiers`](#culpa.base.keeping_tiers)(wrapped, wrapper)     | `wrapper`, with what `wrapped` (a `culpa.tiered()` oracle) says of its tiers.                                                      |
| [`like_batch`](#culpa.base.like_batch)(many, wrapper)           | `wrapper`, saying of itself what `many` says: how many sets it runs at once.                                                       |
| [`runs_of`](#culpa.base.runs_of)(outcome)                    | How many real runs `outcome` cost: none from a log, and one unless it says more.                                                   |
| [`runs_taken`](#culpa.base.runs_taken)(outcome)                 | How many real runs `outcome` took when it was run, though it may be free now.                                                      |
| [`set_key`](#culpa.base.set_key)(items)                      | A stable, hashable, JSON-friendly key for a set.                                                                                   |
| [`sort_sets`](#culpa.base.sort_sets)(sets)                     | `sets` by their [`set_key()`](#culpa.base.set_key), or by its text when ids of mixed types do not compare. |
| [`why_unanswered`](#culpa.base.why_unanswered)(outcome)             | Why `outcome` says nothing of its set, `None` when it does.                                                                        |

### Classes

| [`Outcome`](#culpa.base.Outcome)(subset, verdict[, duration, note, ...])   | A plain outcome record, for oracles that have nothing richer to return.   |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`OutcomeLike`](#culpa.base.OutcomeLike)(\*args, \*\*kwargs)                   | Anything with a `verdict`: the one attribute the search requires.         |
| [`Verdict`](#culpa.base.Verdict)(\*values)                                 | Outcome of evaluating a set.                                              |

### Exceptions

| [`CulpaError`](#culpa.base.CulpaError)   | Base class for errors this package raises deliberately.   |
|---------------------------------------------------------------|-----------------------------------------------------------|

### *exception* culpa.base.CulpaError

Bases: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

Base class for errors this package raises deliberately.

### culpa.base.Evaluate

a set in, an outcome out.

* **Type:**
  The oracle

alias of `Callable`[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](#culpa.base.OutcomeLike)]

### culpa.base.EvaluateMany

the sets of one round in, their outcomes out, in the same order.

* **Type:**
  A batch oracle

alias of `Callable`[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](#culpa.base.OutcomeLike)]]

### culpa.base.Item

ids sort.

* **Type:**
  One thing that can be in or out of a tested set. Strings in practice

alias of [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)

### culpa.base.ItemSet

A set of items. Always a `frozenset`, so it can key a cache.

### *class* culpa.base.Outcome(subset, verdict, duration=0.0, note='', suspects=None, cached=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A plain outcome record, for oracles that have nothing richer to return.

```pycon
>>> Outcome(frozenset('ab'), Verdict.FAIL).ok
False
```

#### *property* ok *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True iff the set evaluated as good.

### *class* culpa.base.OutcomeLike(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

Anything with a `verdict`: the one attribute the search requires.

### culpa.base.TIER_RECORD *= ('failed_early', 'cheaper_tiers')*

What an oracle made by `culpa.tiered()` says of its tiers, kept by the wrappers.

### *class* culpa.base.Verdict(\*values)

Bases: [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Enum`](https://docs.python.org/3/library/enum.html#enum.Enum)

Outcome of evaluating a set.

### culpa.base.accepting_bools(evaluate)

`evaluate`, with a plain `True`/`False` answer read as PASS/FAIL.

```pycon
>>> accepting_bools(lambda s: False)(frozenset('a')).verdict
<Verdict.FAIL: 'fail'>
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](#culpa.base.OutcomeLike)]

### culpa.base.accepting_bools_many(evaluate_many)

[`accepting_bools()`](#culpa.base.accepting_bools), for a batch.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](#culpa.base.OutcomeLike)]]

### culpa.base.as_oracle(predicate)

Turn a plain `set -> bool` (True means good) into an oracle.

```pycon
>>> ev = as_oracle(lambda s: 'x' not in s)
>>> ev(frozenset('ab')).verdict, ev(frozenset('ax')).verdict
(<Verdict.PASS: 'pass'>, <Verdict.FAIL: 'fail'>)
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](#culpa.base.OutcomeLike)]

### culpa.base.ask_many(evaluate_many, subsets)

The outcomes of `subsets`, or a `ValueError` when some are missing.

```pycon
>>> ask_many(lambda subsets: [], [frozenset('a')])
Traceback (most recent call last):
...
ValueError: evaluate_many answered 0 outcomes for 1 sets: it owes one for each, in order.
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`OutcomeLike`](#culpa.base.OutcomeLike)]

### culpa.base.confidence_of(outcome)

The probability that a failure is real, when `outcome` gives one: `confidence`.

```pycon
>>> confidence_of(Outcome('a', Verdict.FAIL)) is None
True
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]

### culpa.base.item_set(items)

Normalize any iterable of items into a `frozenset`.

```pycon
>>> item_set(['b', 'a', 'b']) == frozenset({'a', 'b'})
True
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.base.keeping_tiers(wrapped, wrapper)

`wrapper`, with what `wrapped` (a `culpa.tiered()` oracle) says of its tiers.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)

### culpa.base.like_batch(many, wrapper)

`wrapper`, saying of itself what `many` says: how many sets it runs at once.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](#culpa.base.OutcomeLike)]]

### culpa.base.runs_of(outcome)

How many real runs `outcome` cost: none from a log, and one unless it says more.

An oracle that runs a set several times says so with a `runs` attribute, a whole
number; anything else by that name is the caller’s own, and is not read.

```pycon
>>> runs_of(Outcome('a', Verdict.PASS)), runs_of(Outcome('a', Verdict.PASS, cached=True))
(1, 0)
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.base.runs_taken(outcome)

How many real runs `outcome` took when it was run, though it may be free now.

```pycon
>>> runs_taken(Outcome('a', Verdict.PASS, cached=True))
1
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.base.set_key(items)

A stable, hashable, JSON-friendly key for a set.

```pycon
>>> set_key({'b', 'a'})
('a', 'b')
```

Ids of mixed types, which do not compare, are ordered by their `str`:

```pycon
>>> set_key({2, 'a'})
(2, 'a')
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)

### culpa.base.sort_sets(sets)

`sets` by their [`set_key()`](#culpa.base.set_key), or by its text when ids of mixed types do not
compare.

```pycon
>>> [set_key(s) for s in sort_sets([frozenset('b'), frozenset('ab'), frozenset([1])])]
[(1,), ('a', 'b'), ('b',)]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.base.why_unanswered(outcome)

Why `outcome` says nothing of its set, `None` when it does.

Only PASS and FAIL are answers. Anything else (ERROR, SKIPPED) ends a search: read as
“did not fail”, it would blame the wrong items.

```pycon
>>> why_unanswered(Outcome('a', Verdict.SKIPPED, note='no machine left'))
'no machine left'
>>> why_unanswered(Outcome('a', Verdict.FAIL)) is None
True
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]
