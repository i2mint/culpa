# culpa.evidence

What a search that stopped early may still claim about each item.

A search that finishes sorts every item into *kept* or *dropped*. A search cut short by a
budget or an ERROR has items it cannot sort, and saying nothing about them reads as a
verdict. [`Evidence`](#culpa.evidence.Evidence) remembers the sets that passed and failed, and sorts the items
into four groups by what those runs say:

- **kept**: the best set that ran as a whole and passed;
- **dropped**: a conflict the search found, or was told of, says it fails when added back
  to the kept set with what it needs (a culprit, the other side of an interaction with a
  kept item). One failing run nobody shrank is not enough: it may be a flake;
- **cleared**: seen in a passing set, so not failing on its own, and in no failing set
  still to explain. No failing set seen lies within kept and cleared together, so their
  union is the natural next set to run;
- **undecided**: no run says. The item was never in a set that passed, or belongs to a
  failing set (an interaction found, or a failure not yet shrunk) of which it is not
  settled which member has to go, or needs an undecided item.

A PASS is trusted and a FAIL is not (validation is monotone: a subset of a good set is
good), so a failing set inside a passing one is a flake and says nothing.

```pycon
>>> from culpa.base import as_oracle
>>> evidence = Evidence()
>>> ev = evidence.recording(as_oracle(lambda s: 'c' not in s))
>>> _ = [ev(frozenset(s)) for s in ('abcdef', 'abc', 'ab', 'd')]
>>> verdicts = evidence.sort_items('abcdef')
>>> [''.join(sorted(group)) for group in verdicts]
['ab', '', 'd', 'cef']
>>> verdicts = evidence.sort_items('abcdef', conflicts=[frozenset('c')])
>>> ''.join(sorted(verdicts.dropped)), ''.join(sorted(verdicts.undecided))
('c', 'ef')
```

### Classes

| [`Evidence`](#culpa.evidence.Evidence)([passed, failed, confidence])      | The sets seen passing and failing, whoever ran them.             |
|----------------------------------------------------------------------------------------------|------------------------------------------------------------------|
| [`Verdicts`](#culpa.evidence.Verdicts)(kept, dropped, cleared, undecided) | The items, each in exactly one group (see the module docstring). |

### *class* culpa.evidence.Evidence(passed=set(), failed=set(), confidence=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The sets seen passing and failing, whoever ran them.

#### believed(conflicts)

The minimal ones of `conflicts`, without those that passed when run again.

```pycon
>>> evidence = Evidence(passed={frozenset('cd')})
>>> [sorted(c) for c in evidence.believed(map(frozenset, ['a', 'ab', 'cd']))]
[['a']]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

#### confidence *: [Dict](https://docs.python.org/3/library/typing.html#typing.Dict)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset), [float](https://docs.python.org/3/builtins/functions.html#float)]*

How sure `confirm` was that a set really fails, when it said so.

#### confidence_in(failure)

How sure `confirm` was of `failure`; `None` for one that also passed.

```pycon
>>> a, b = frozenset('a'), frozenset('b')
>>> evidence = Evidence(passed={a}, confidence={a: 0.99, b: 0.99})
>>> evidence.confidence_in(a), evidence.confidence_in(b)
(None, 0.99)
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]

#### fails_empty()

Did the empty set fail, and nothing pass? Then no item explains a failure.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### recording(evaluate, `*`, confirming=False)

`evaluate`, with every answer it gives remembered here.

`confirming`: it is the oracle that runs suspects again, so how sure it is counts.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]

#### recording_many(evaluate_many)

[`recording()`](#culpa.evidence.Evidence.recording), for an oracle that answers a batch of sets.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)

#### sort_items(items, `*`, conflicts=(), parents=None, preference=None)

The [`Verdicts`](#culpa.evidence.Verdicts) the runs so far allow.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – Every item in play.
  * **conflicts** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – Sets known to fail, by the search or beforehand.
  * **parents** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`: an item goes with what it needs.
  * **preference** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`object`](https://docs.python.org/3/builtins/functions.html#object)]]) – Sort key of the passing sets, best first, to choose the kept one
    (default: the largest).
* **Return type:**
  [`Verdicts`](#culpa.evidence.Verdicts)

Neither side of an interaction is dropped until the other one is kept:

```pycon
>>> pair = frozenset('ab')
>>> Evidence().sort_items('ab', conflicts=[pair]).undecided == pair
True
>>> verdicts = Evidence(passed={frozenset('a')}).sort_items('ab', conflicts=[pair])
>>> sorted(verdicts.kept), sorted(verdicts.dropped)
(['a'], ['b'])
```

### *class* culpa.evidence.Verdicts(kept, dropped, cleared, undecided)

Bases: [`NamedTuple`](https://docs.python.org/3/library/typing.html#typing.NamedTuple)

The items, each in exactly one group (see the module docstring).

#### cleared *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)*

Alias for field number 2

#### dropped *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)*

Alias for field number 1

#### kept *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)*

Alias for field number 0

#### undecided *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)*

Alias for field number 3
