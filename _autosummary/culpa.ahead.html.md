# culpa.ahead

Ask a search’s next questions before it asks them, when machines are idle.

A shrink ([`culpa.search.quickxplain()`](culpa.search.html.md#culpa.search.quickxplain)) runs one set, waits, and chooses the next one
from the answer. With several machines the wait matters more than the count, and the next
questions are not many: after this set, one set if it passes and another if it fails.
[`ask_ahead()`](#culpa.ahead.ask_ahead) runs them together, in one batch, and then walks to the end of what is
answered. Three answers ahead are at most 7 sets, so 7 machines make a shrink wait about
a third as often. The rest of the batch is the price: runs of the branch not taken.

It works on any function that asks its oracle in turn and is deterministic (given the
same answers, it asks the same questions), and gives back exactly what that function
would have given one set at a time: the choice of what to ask is still the function’s.

```pycon
>>> from culpa.base import as_oracle
>>> from culpa.rounds import one_by_one
>>> from culpa.search import quickxplain
>>> batches = []
>>> run = one_by_one(as_oracle(lambda s: not {'c03', 'c12'} <= s))
>>> many = lambda sets: batches.append(len(sets)) or run(sets)
>>> items = [f'c{i:02d}' for i in range(16)]
>>> find = lambda evaluate: quickxplain(evaluate, items)
>>> sorted(ask_ahead(find, many, at_once=1)), len(batches), sum(batches)
(['c03', 'c12'], 11, 11)
>>> batches.clear()
>>> sorted(ask_ahead(find, many, at_once=7)), len(batches), sum(batches)
(['c03', 'c12'], 4, 28)
```

### Module Attributes

| [`AT_ONCE`](#culpa.ahead.AT_ONCE)   | three answers ahead.   |
|------------------------------------------------------------|------------------------|

### Functions

| [`ask_ahead`](#culpa.ahead.ask_ahead)(ask, run_many, \*[, at_once, known])   | `ask(evaluate)`, with the sets it may ask for next run together.   |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|

### culpa.ahead.AT_ONCE *= 7*

three
answers ahead.

* **Type:**
  How many sets to run at once when neither the caller nor `evaluate_many` says

### culpa.ahead.ask_ahead(ask, run_many, `*`, at_once=7, known=None)

`ask(evaluate)`, with the sets it may ask for next run together.

* **Parameters:**
  * **ask** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]], `T`]) – Any deterministic function of an oracle.
  * **run_many** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]) – Runs the sets of one batch, at most `at_once`, and answers in order.
    The first set is certainly needed, the others only perhaps: it may answer
    fewer, from the first on, when a budget is short, and one that could not be
    run is asked again if it turns out to be needed.
  * **at_once** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – The most sets in one batch.
  * **known** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]]) – `set -> its outcome` when that costs no run (a log has it), else `None`.
* **Return type:**
  `T`
