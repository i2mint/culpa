# culpa.picire_backend

An optional `shrink=` backend: delta debugging by [picire](https://github.com/renatahodovan/picire).

Install with `pip install culpa[picire]`. Nothing here imports picire until a shrink is
built, so culpa itself keeps no dependencies. Pick it by name (`shrink="picire"` through
[`culpa.search.SHRINKS`](culpa.search.html.md#culpa.search.SHRINKS)) or build it with options:

```default
from culpa.picire_backend import picire_shrink
find_maximal_good_sets(items, evaluate, shrink=picire_shrink(parallel=True, proc_num=4))
```

picire’s ddmin is 1-minimal like culpa’s own shrinks, but it needs about twice as many
evaluations as [`culpa.search.quickxplain()`](culpa.search.html.md#culpa.search.quickxplain) when run one at a time (measured on random
32-item worlds: 16.7 runs against 8.1). It pays only when evaluations can run in parallel
and wall-clock time matters more than the number of runs. `parallel=True` uses *threads*,
so `evaluate` must be thread-safe, and the search’s own counters (evaluation count,
budget) are not locked: treat the parallel mode as experimental until culpa guards them.

### Functions

| [`lazy_picire_shrink`](#culpa.picire_backend.lazy_picire_shrink)(evaluate, candidates, \*)   | The default-options picire shrink, importing picire on first use (the `SHRINKS['picire']` entry).   |
|-------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`picire_shrink`](#culpa.picire_backend.picire_shrink)(\*[, parallel, proc_num])        | A culpa `shrink` function that runs picire's delta debugging.                                       |

### culpa.picire_backend.lazy_picire_shrink(evaluate, candidates, `*`, background=frozenset({}))

The default-options picire shrink, importing picire on first use (the `SHRINKS['picire']` entry).

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.picire_backend.picire_shrink(`*`, parallel=False, proc_num=None, \*\*dd_options)

A culpa `shrink` function that runs picire’s delta debugging.

* **Parameters:**
  * **parallel** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Use `picire.ParallelDD` (threads; `evaluate` must be thread-safe).
  * **proc_num** ([`int`](https://docs.python.org/3/builtins/functions.html#int) | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – Worker count for the parallel mode (picire’s default when `None`).
  * **\*\*dd_options** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – Passed to picire’s `DD` / `ParallelDD` constructor.
* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

Raises `ImportError` with the install hint when picire is missing.
