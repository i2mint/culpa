# culpa.localize

### culpa.localize(items, evaluate, \*, strategy='split', evaluate_many=None, p=None, pool_size=None, risk=None, clusters=None, shrink=<function quickxplain>, known_culprits=(), known_conflicts=(), depends_on=None, weight=None, confirm=None, all_conflicts=False, max_runs=None, max_seconds=None, max_checks=5000000, use_cache=True, on_event=None)

Test all `items` together; when that fails, find the culprits and interactions.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – What can be in or out (hashable ids; they are ordered by `str`).
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]) – The oracle, `set -> outcome` (or `set -> bool`, True meaning
    good). Compose tiers with `tiered()`.
  * **strategy** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `'split'` (default), `'conflicts'`, `'two-round'` or
    `'blocks'`; see the module docstring.
  * **evaluate_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]]) – For every strategy but `'split'`: the oracle for a batch of
    sets, `[set, ...] -> [outcome, ...]`, such as
    `culpa.in_threads(evaluate, workers=8)`. Default: `evaluate`, one set
    after the other. The two rounds and the blocks use it (as many blocks as
    its `at_once` says), and the search for interactions
    (see [`culpa.search.find_maximal_good_sets()`](culpa.search.html.md#culpa.search.find_maximal_good_sets), also for what a budget
    does to it). A run nothing can be
    batched with (everything together, the kept set) goes through `evaluate`,
    and `confirm` reruns the culprits one after the other.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Prior probability that an item is broken (`'split'` sizes its pools from
    it); estimated from the culprits found when `None`. `'two-round'` cannot
    estimate it, and assumes [`culpa.rounds.ASSUMED_RATE`](culpa.rounds.html.md#culpa.rounds.ASSUMED_RATE).
  * **pool_size** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]) – How `'split'` and `'blocks'` size their pools when `p` is not
    known:
    `'gallop'` (default: fewer runs when at most about one item in ten is
    broken, a few percent more otherwise), `'estimated'` (the default up
    to 0.0.17), `'zigzag'` (when only a handful are), or a function; see
    [`culpa.pooling`](culpa.pooling.html.md#module-culpa.pooling).
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> probability it is broken`, between 0 and 1 (a
    `ValueError` otherwise). Items at [`culpa.split.ALONE_FROM`](culpa.split.html.md#culpa.split.ALONE_FROM) or above
    are tested alone; the rest are pooled (least risky first by `'split'`), and
    shrinking tries the riskiest first. A per-unit failure history fits as is; scores
    of another scale (a fault-localisation score, lines of code) must be
    calibrated first: [`culpa.spectrum.Spectrum.as_risk()`](culpa.spectrum.html.md#culpa.spectrum.Spectrum.as_risk).
  * **clusters** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]]) – Groups of items that tend to break together (the modules of a package,
    the flags of a feature): `'split'` looks for the failing groups first,
    then inside each. Items in no group stand alone. Not used by the
    `'conflicts'` search, nor with `depends_on`. With loose groups leave
    `p` out; see [`culpa.clusters`](culpa.clusters.html.md#module-culpa.clusters).
  * **shrink** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]]) – How a failing set is shrunk to one minimal failing set:
    [`culpa.search.quickxplain()`](culpa.search.html.md#culpa.search.quickxplain) (default), `halve_first` (generalised
    binary splitting, as merge queues bisect), `shrink_linear` (one at a time);
    or the name of one in [`culpa.search.SHRINKS`](culpa.search.html.md#culpa.search.SHRINKS).
  * **known_culprits** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – Items already known to fail on their own (a cheap per-item
    check, such as compiling each unit alone, found them): free conflicts.
  * **known_conflicts** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – Sets already known to fail together. One with a member that is
    not in `items` cannot fail here, and is left out.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs` (prerequisites): only sets closed
    under it are tested, see [`culpa.prereq`](culpa.prereq.html.md#module-culpa.prereq). What needs a culprit goes with
    it, unrun.
  * **weight** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> cost of dropping it` (higher means keep it).
  * **confirm** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]) – An oracle that really runs a set again, used to confirm each minimal
    failing set (culprits included) once before believing it (for flaky
    oracles). A plain bool oracle is accepted. For more than one run, and a
    confidence: `culpa.until_sure(evaluate)`. Its runs are counted, but a
    budget is not looked at between them.
  * **all_conflicts** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Find every minimal failing set, not only those that stand
    between the items and one maximal good set (default False: cheaper). Sets
    `conflicts_complete` when the search finishes.
  * **max_runs** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budgets; the answer so far is returned when one trips,
    with the items it does not settle in `undecided`. A run, or a batch given
    to `evaluate_many`, is not interrupted: seconds are checked before each.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budgets; the answer so far is returned when one trips,
    with the items it does not settle in `undecided`. A run, or a batch given
    to `evaluate_many`, is not interrupted: seconds are checked before each.
  * **max_checks** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Work spent on choosing the cheapest items to drop when interactions
    overlap (see [`culpa.search.find_maximal_good_sets()`](culpa.search.html.md#culpa.search.find_maximal_good_sets)): no runs, only
    time. `None`: until the cheapest is proven.
  * **use_cache** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Never run the same set twice (default True).
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback.
* **Return type:**
  `Localization`
* **Returns:**
  A `Localization`.
