# culpa.hitting

Minimal hitting sets, cheapest first: which items to drop so that no conflict is left.

A hitting set touches every conflict, so its complement holds no known conflict. The
search ([`culpa.search`](culpa.search.html.md#module-culpa.search)) proposes the complement of the cheapest one, and asks
again each time it learns a new conflict. Finding the cheapest is a minimum weighted
hitting set (a vertex cover when the conflicts are pairs), which is exponential in the
worst case. Three things keep it usable (i2mint/culpa#10):

- **Components.** Conflicts that share no item, directly or through others, are solved
  apart and the answers combined. Most real conflicts do not overlap.
- **A bound.** Inside a component the partial sets are opened by what they cost plus the
  least that the conflicts they leave must still cost, so few of them are opened.
- **A limit.** After `max_checks` of work, the *order* is given up, not the enumeration: a greedy hitting set comes first, then all the others depth
  first, which opens nothing it does not need. [`HittingSets.in_order`](#culpa.hitting.HittingSets.in_order) turns
  `False`.

### Module Attributes

| [`MAX_CHECKS`](#culpa.hitting.MAX_CHECKS)   | Work spent before cheapest-first is given up, counted in conflicts checked against a partial set: seconds (more when thousands of conflicts hang together), and some tens of megabytes.   |
|---------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`LEAST_SHARE`](#culpa.hitting.LEAST_SHARE)  | The part of `max_checks` that is left to each component, and to each enumeration of a search, once the whole is spent: one over this.                                                     |

### Functions

| [`minimal_hitting_sets`](#culpa.hitting.minimal_hitting_sets)(conflicts, \*[, weight, ...])   | Yield each minimal hitting set of `conflicts`, cheapest total weight first.   |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|

### Classes

| [`HittingSets`](#culpa.hitting.HittingSets)(conflicts, \*[, weight, ...])   | The minimal hitting sets of `conflicts`, one at a time: an iterator.   |
|----------------------------------------------------------------------------------------------|------------------------------------------------------------------------|

### *class* culpa.hitting.HittingSets(conflicts, \*, weight=None, max_checks=5000000, on_step=<function HittingSets.<lambda>>)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The minimal hitting sets of `conflicts`, one at a time: an iterator.

`on_step()` is called at each step of the work, which can be long between two
answers: raise in it to stop (a time budget); the iterator is then spent, and ends
without having given every answer. The other arguments are those of
[`minimal_hitting_sets()`](#culpa.hitting.minimal_hitting_sets).

```pycon
>>> pairs = [frozenset(p) for p in ('ab', 'bc', 'xy')]
>>> found = HittingSets(pairs)
>>> [''.join(sorted(h)) for h in found], found.in_order
(['bx', 'by', 'acx', 'acy'], True)
```

Past `max_checks` they still all come, a cheap one first, but in no order:

```pycon
>>> found = HittingSets(pairs, max_checks=0)
>>> sorted(''.join(sorted(h)) for h in found), found.in_order
(['acx', 'acy', 'bx', 'by'], False)
```

#### checks

Work done so far, in the unit of `max_checks`, over all components.

#### in_order

what was yielded since then
may cost more than what is still to come.

* **Type:**
  False once a component went past `max_checks`

### culpa.hitting.LEAST_SHARE *= 100*

The part of `max_checks` that is left to each component, and to each enumeration of a
search, once the whole is spent: one over this. Small ones then keep their order.

### culpa.hitting.MAX_CHECKS *= 5000000*

Work spent before cheapest-first is given up, counted in conflicts checked against a
partial set: seconds (more when thousands of conflicts hang together), and some tens of
megabytes.

### culpa.hitting.minimal_hitting_sets(conflicts, `*`, weight=None, limit=None, max_checks=None)

Yield each minimal hitting set of `conflicts`, cheapest total weight first.

A hitting set touches every conflict; its complement is therefore a set with
no known conflict inside it. Enumerating hitting sets cheapest-first means
the solver proposes dropping the *least valuable* changes first.

* **Parameters:**
  * **conflicts** ([`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – The sets to hit.
  * **weight** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> cost of having it in the hitting set`, 0 or more (default 1).
  * **limit** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Stop after this many.
  * **max_checks** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Work allowed before the order is given up. `None` (default) never gives it up, however long it takes: the
    first answer is the cheapest. With a limit, use [`HittingSets`](#culpa.hitting.HittingSets), which
    says whether the order still holds.
* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

```pycon
>>> hs = minimal_hitting_sets([frozenset({'a', 'b'}), frozenset({'b', 'c'})])
>>> [sorted(h) for h in itertools.islice(hs, 3)]
[['b'], ['a', 'c']]
```
