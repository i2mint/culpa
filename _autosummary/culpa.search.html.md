# culpa.search

The search: from expensive yes/no evaluations to maximal good sets.

Vocabulary (standard in the MUS/MSS literature):

- a **conflict** is a minimal *bad* set (an MUS): remove any member and it stops
  being bad;
- a **maximal good set** is a good set that cannot be grown (an MSS);
- by Reiter’s hitting-set duality, the complement of a maximal good set is
  exactly a minimal hitting set of the conflicts.

So the loop is: propose the complement of the cheapest minimal hitting set of
the conflicts known so far; evaluate it; if it fails, shrink the failure to a
new conflict (QuickXplain) and propose again; if it passes, it is a maximal good
set — record it and ask for the next-cheapest hitting set.

Nothing here knows what an item is. The only thing it needs is
`evaluate(subset) -> outcome` (anything with a `verdict`, see [`culpa.base`](culpa.base.html.md#module-culpa.base)),
which is why it is testable without a repository, a build or a test suite.

Extracted from `mergeset.solve` (i2mint/mergeset), whose issue numbers the
docstrings below still cite as the record of why each choice was made.

### Module Attributes

| [`SHRINKS`](#culpa.search.SHRINKS)   | The conflict-shrinking strategies, by the name a CLI or a config gives them.   |
|------------------------------------------------------------|--------------------------------------------------------------------------------|

### Functions

| [`combine_components`](#culpa.search.combine_components)(per_component)              | Cartesian-combine per-component maximal sets into global ones.                       |
|-------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`confirm_conflict`](#culpa.search.confirm_conflict)(conflict, candidate, \*, ...) | `conflict` if it fails again when run for real, else what to record.                 |
| [`find_maximal_good_sets`](#culpa.search.find_maximal_good_sets)(changes, evaluate, \*)  | Enumerate maximal good subsets of `changes`, cheapest-dropped first.                 |
| [`halve_first`](#culpa.search.halve_first)(evaluate, candidates, \*[, ...])   | Shrink a known-bad set by halving; QuickXplain only for a failure across the halves. |
| [`independent_components`](#culpa.search.independent_components)(changes, files_of)      | Split changes into groups that cannot possibly interact via files.                   |
| [`ordered`](#culpa.search.ordered)(shrink, key, \*[, depends_on])         | `shrink` with its candidates sorted by `key` first: the order seam.                  |
| [`quickxplain`](#culpa.search.quickxplain)(evaluate, candidates, \*[, ...])   | Shrink a known-bad set to one minimal conflict, in O(k log n) evaluations.           |
| [`shrink_linear`](#culpa.search.shrink_linear)(evaluate, candidates, \*[, ...]) | One-at-a-time conflict shrinking: `n` evaluations, dead simple.                      |

### Classes

| [`SearchState`](#culpa.search.SearchState)([conflicts, maximal_good_sets, ...])   | Everything the search accumulated.   |
|-----------------------------------------------------------------------------------------------------|--------------------------------------|

### culpa.search.SHRINKS *= {'halve': <function halve_first>, 'linear': <function shrink_linear>, 'picire': <function lazy_picire_shrink>, 'quickxplain': <function quickxplain>}*

The conflict-shrinking strategies, by the name a CLI or a config gives them.

### *class* culpa.search.SearchState(conflicts=list(), maximal_good_sets=list(), evaluations=0, narrowed_evaluations=0, elapsed=0.0, exhausted=False, maximality_proven=True, cheapest_proven=True, stopped_because='', error='', suspected_flakes=list(), rounds=0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Everything the search accumulated. Derived entirely from the log.

#### add_conflict(conflict)

Add `conflict`, keeping the list free of non-minimal members.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### cheapest_proven *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

Whether no other good set can drop less than the cheapest one found. False when so
many conflicts overlap that the ways to resolve them were no longer tried cheapest
first (`max_checks`), or when prerequisites (`depends_on`) made the last set
found drop more than its conflicts ask for. True once every way was tried
(`exhausted`).

#### error *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)* *= ''*

Set when an evaluation could not be performed at all. The results below
are not wrong so much as unfinished, and must not be presented as an
answer: “we could not run the experiment” is not “the experiment failed”.

#### maximality_proven *: [bool](https://docs.python.org/3/builtins/functions.html#bool)* *= True*

False when the search stopped before it knew whether its last good set could
still grow (possible with `depends_on` only).

#### narrowed_evaluations *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 0*

Of `evaluations`, how many ran a narrowed check (only the failing
tests, #72) rather than the full validation.

#### rounds *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 0*

the `evaluations`, or fewer when
`evaluate_many` ran several of them together.

* **Type:**
  How many times the search waited for runs

#### suspected_flakes *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

the
evidence of a flake, which a conflict recorded on a single failure would
have hidden. Each is also in the log as a pass after a fail.

* **Type:**
  Failing sets that did not fail when run again (`confirm`)

### culpa.search.combine_components(per_component)

Cartesian-combine per-component maximal sets into global ones.

```pycon
>>> [set_key(s) for s in combine_components([[frozenset('a')], [frozenset('c')]])]
[('a', 'c')]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.search.confirm_conflict(conflict, candidate, \*, run, shrink, out_of_budget=<function <lambda>>, on_flake=<function <lambda>>, closed=<function <lambda>>)

`conflict` if it fails again when run for real, else what to record.

`run` is a real, counted run (never answered from a log). A conflict that does not
reproduce is a suspected flake (`on_flake`). The failing `candidate` it was shrunk
from is then run again: when that passes it is a good set (returns `None`); when it
fails the failure is taken as real, and is shrunk afresh with real runs only (that
shrink is not confirmed again: a second flake inside it is not caught).

Confirmation stops when `out_of_budget()` says the run budget is spent (a probe
with `max_runs=1` once spent four runs on confirming; mergeset#93): what is not yet
confirmed stays recorded rather than being dropped or called good unrun. Before the
first run that is the `conflict`; once its flake is suspected and the `candidate`
cannot be re-run, `None` would call an unrun set good, so the `candidate` itself
(it failed once, and is a conflict, if not a minimal one) is returned.

`closed` says what `run` really runs for a set (with its prerequisites): the
`candidate` is not run again when that is what has just passed.

```pycon
>>> passes = lambda s: Outcome(s, Verdict.PASS)  # neither run reproduces a failure
>>> run = passes
>>> confirm_conflict(frozenset('a'), frozenset('ab'), run=run, shrink=None) is None
True
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.search.find_maximal_good_sets(changes, evaluate, \*, evaluate_many=None, at_once=None, known_conflicts=(), depends_on=None, weight=None, max_evaluations=None, max_seconds=None, max_sets=None, finish_shrink=True, max_checks=5000000, shrink=<function quickxplain>, suspects=None, narrow=None, confirm=None, split=None, split_after=1, on_event=None)

Enumerate maximal good subsets of `changes`, cheapest-dropped first.

* **Parameters:**
  * **changes** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – The change ids in play.
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]) – The (cached, log-backed) oracle: a set in, an outcome or a plain
    `True`/`False` out.
  * **evaluate_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]]) – The same oracle for a batch of sets, `[set, ...] -> [outcome,
    ...]`, for machines that are idle (`culpa.in_threads(evaluate,
    workers=8)`). A failure is then shrunk with the sets it may need next run
    together ([`culpa.ahead`](culpa.ahead.html.md#module-culpa.ahead)): the same conflict, for fewer waits
    (`SearchState.rounds`) and more runs. A `split` that takes an
    `evaluate_many` is given it too: every set of its batches is needed,
    where only the first of a shrink’s is (the others are guesses). Sets the
    search has already run are asked again: the oracle answers them from its
    own memory (`localize`’s and mergeset’s do). Everything else goes through
    `evaluate`: the next set to try, a `narrow` check, `confirm`. Every run
    counts against the budgets. Under `max_evaluations`, sets are guessed at
    only with the runs left beyond what a pair may still take (`4 log2(n)`). The
    answer can still be less than one set at a time finds: with 16 at once, it was
    in 87 of 750 random searches with 5 to 90 runs (55 with 7 at once).
    An oracle whose passes take more `runs` than its failures can also pass the
    budget by most of a batch: what a pass costs is not known until the first one.
    An `ERROR` for a set only guessed at ends nothing (an exception does). Not
    used with a `shrink` that is not known to choose by the answers alone
    (picire’s): one of yours that does says `shrink.asks_in_turn = True`.
    Choosing a batch replays the shrink from its start, which is nothing beside a
    run, but for [`shrink_linear()`](#culpa.search.shrink_linear) on many hundreds of changes: minutes in all.
  * **at_once** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – The most sets in one batch. Default: what `evaluate_many.at_once` says
    (`in_threads` says its `workers`), else [`culpa.ahead.AT_ONCE`](culpa.ahead.html.md#culpa.ahead.AT_ONCE).
  * **known_conflicts** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – Conflicts already known for free — e.g. textual
    `git merge-tree` conflicts and singletons whose own CI is red.
    These cost zero evaluations and prune enormously.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `child -> parent` for stacked changes. When given, only
    downward-closed sets are ever proposed (a change is never evaluated
    without the changes it is built on) and dropping a change implicitly
    drops everything stacked on it. See [`culpa.prereq`](culpa.prereq.html.md#module-culpa.prereq).
  * **weight** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `id -> cost of dropping it`. Higher means “keep me”.
  * **max_evaluations** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budgets. Whichever trips first
    stops the search; partial results are always returned. Seconds are also
    looked at while choosing the next set to run, never during a run.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budgets. Whichever trips first
    stops the search; partial results are always returned. Seconds are also
    looked at while choosing the next set to run, never during a run.
  * **max_sets** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budgets. Whichever trips first
    stops the search; partial results are always returned. Seconds are also
    looked at while choosing the next set to run, never during a run.
  * **finish_shrink** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Whether a failure being shrunk to a conflict when a budget runs
    out is shrunk to the end (default), which takes a few runs more: about
    `2 log2(n)` for each change in the conflict. `False` stops before the
    next run (a set for which `evaluate.remembers(set)` is true, when it has
    that attribute, takes none), and that failure is in no conflict: a caller must then not take
    the set it was seen in for a good one.
  * **max_checks** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Work the whole search may spend on comparing ways to resolve the
    conflicts, to try the cheapest first ([`culpa.hitting`](culpa.hitting.html.md#module-culpa.hitting)); past it, a cheap
    one is tried and `cheapest_proven` is `False`. `None`: no limit.
  * **shrink** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – Conflict-minimization strategy ([`quickxplain()`](#culpa.search.quickxplain) by default).
  * **suspects** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Outcome`](culpa.base.html.md#culpa.base.Outcome), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]]) – `(failed evaluation, the set) -> the changes it implicates`.
    Lets the search shrink within the implicated changes instead of
    halving the whole set. A wrong hint costs one wasted check and then
    falls back. An outcome’s own `suspects` attribute, when
    present, is tried first.
  * **narrow** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Outcome`](culpa.base.html.md#culpa.base.Outcome), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]]]) – `(failed evaluation, the set) -> a cheaper oracle, or None`.
    The cheaper oracle checks only what reproduces that failure (the
    failing tests); the failure is shrunk with it, and the conflict it
    finds is recorded only once `evaluate` confirms it is a minimal
    conflict (it fails, and every set one change smaller passes). The
    narrowed check is used only if it fails on the set and passes on
    the base; otherwise, or if the confirmation fails, the failure is
    shrunk with `evaluate` (i2mint/mergeset#72). So it is after an
    `ERROR` in any of these runs: narrowing tries sets the plain search
    may never need, so one that cannot be run ends the shortcut, not the
    search. Sets of two changes or fewer are never narrowed: there is
    nothing to save.
  * **confirm** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]]) – An oracle that really runs the set (never answered from the
    log), used to confirm each minimal conflict once before it is
    recorded (i2mint/mergeset#76). Only a FAIL can be a flake under
    monotone validation, and only a conflict decides anything, so one
    extra run per conflict does what retrying every failure does at a
    fraction of the cost. A conflict that passes the second time is
    *not* recorded: it goes to `SearchState.suspected_flakes`, and the
    failing set it came from is run again, so the supersets are
    searched afresh (if that passes too, it is a good set; if it fails
    again the failure was real and is shrunk with fresh runs). `None`
    (the default here) records a conflict on its first failure.
  * **split** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Split`](culpa.split.html.md#culpa.split.Split)]]) – How to look for several broken changes at once:
    [`culpa.split.split_culprits()`](culpa.split.html.md#culpa.split.split_culprits), a `partial` of it with another
    `pool_size=`, or any function that takes the items, the oracle, and
    `depends_on`, `suspects`, `confirm`, `max_runs`, `max_seconds` and
    `on_event` by name, and returns a [`culpa.split.Split`](culpa.split.html.md#culpa.split.Split). The first failure after
    `split_after` changes were found failing on their own is split, once, and
    what is left is searched as usual. A failure that `suspects` or `narrow`
    has a clue for is not: following the clue is cheaper (unless a narrowed
    check could not be run). A splitter whose signature names `evaluate_many`
    ([`culpa.rounds.two_round_split()`](culpa.rounds.html.md#culpa.rounds.two_round_split), a `partial` of it, or a wrapper
    made with [`functools.wraps()`](https://docs.python.org/3/library/functools.html#functools.wraps), which shows the wrapped signature) is
    given this search’s, when it has one: its runs are counted and budgeted as
    the others are, and a batch of up to `at_once` sets is one wait
    (`SearchState.rounds`). A wrapper that only takes `**options` is not. `None`
    (default): one conflict at a time.
  * **split_after** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – How many changes the search must have found failing on their own
    before it splits (default 1, so one broken change costs what it did).
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback.
* **Return type:**
  [`SearchState`](#culpa.search.SearchState)
* **Returns:**
  A [`SearchState`](#culpa.search.SearchState). `exhausted` says whether the answer is
  complete or merely the best found within budget.

```pycon
>>> bad = [{'a', 'c'}]
>>> def ev(s):
...     ok = not any(p <= set(s) for p in bad)
...     return Outcome(s, Verdict.PASS if ok else Verdict.FAIL)
>>> state = find_maximal_good_sets(['a', 'b', 'c'], ev)
>>> [set_key(s) for s in state.maximal_good_sets]
[('a', 'b'), ('b', 'c')]
>>> [set_key(c) for c in state.conflicts]
[('a', 'c')]
```

### culpa.search.halve_first(evaluate, candidates, `*`, background=frozenset({}), key=None)

Shrink a known-bad set by halving; QuickXplain only for a failure across the halves.

Bisection as a merge queue does it (generalized binary splitting, Hwang 1972): run
one half; if it fails, keep halving inside it; if it passes, run the other half
and keep halving there. When both halves pass, the failure needs members of both
(an interaction), and [`quickxplain()`](#culpa.search.quickxplain) finds it (i2mint/mergeset#74).

`key` orders the candidates before they are split (see [`ordered()`](#culpa.search.ordered)).

Measured against [`quickxplain()`](#culpa.search.quickxplain): for one culprit the two cost the same runs
(a mean of 4.5, 6 and 7.5 at n = 8, 16, 32; QuickXplain is recursive halving
too), and inside the search, with the log answering repeated sets, halving costs
a few percent more with several culprits or interactions. It is kept as the
strategy a merge queue names, so the two can be compared on one log; what pays
is the order of the split ([`ordered()`](#culpa.search.ordered)).

```pycon
>>> bad = {'c'}
>>> runs = []
>>> def ev(s):
...     runs.append(set_key(s))
...     return Outcome(s, Verdict.FAIL if bad & set(s) else Verdict.PASS)
>>> sorted(halve_first(ev, 'abcdefgh')), len(runs)
(['c'], 4)
>>> bad_pair = [{'a', 'h'}]
>>> def ev2(s):
...     return Outcome(s, Verdict.FAIL if any(p <= set(s) for p in bad_pair) else Verdict.PASS)
>>> sorted(halve_first(ev2, 'abcdefgh'))
['a', 'h']
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.search.independent_components(changes, files_of)

Split changes into groups that cannot possibly interact via files.

Two changes touching disjoint file sets cannot conflict textually, and (as a
working assumption worth stating out loud) rarely conflict semantically.
Connected components of the file-overlap graph are therefore independent
subproblems: solve each separately and combine the answers freely, which
turns one `2**n` search into several much smaller ones.

```pycon
>>> files = {'a': ['x.py'], 'b': ['x.py'], 'c': ['y.py']}
>>> [set_key(g) for g in independent_components(files, files.get)]
[('a', 'b'), ('c',)]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.search.ordered(shrink, key, `*`, depends_on=None)

`shrink` with its candidates sorted by `key` first: the order seam.

Every shrink here splits its candidates in the order given, so the order decides
which changes share a half. Riskiest first (a per-item risk score)
keeps the likely culprits together, and the half that holds them is usually the
one that fails: measured on random worlds, about a third fewer runs when the
risks are informative, whichever shrink is used (i2mint/mergeset#75).

With `depends_on` (`child -> parent`) an item still comes after the ones it needs:
before them, [`quickxplain()`](#culpa.search.quickxplain) would blame it for one that fails alone.

```pycon
>>> runs = []
>>> def ev(s):
...     runs.append(set_key(s))
...     return Outcome(s, Verdict.FAIL if 'p' in s else Verdict.PASS)
>>> sorted(ordered(quickxplain, key=lambda c: (c != 'p', c))(ev, 'abcdefghijklmnop'))
['p']
>>> 'p' in runs[0]  # the first half tried holds the risky change
True
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.search.quickxplain(evaluate, candidates, `*`, background=frozenset({}))

Shrink a known-bad set to one minimal conflict, in O(k log n) evaluations.

Junker’s QuickXplain: recursive halving that costs `O(k log(n/k))`
evaluations for a conflict of size `k` among `n` candidates, rather than
the `O(n)` of naive one-at-a-time removal.

* **Parameters:**
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]) – The (cached) oracle.
  * **candidates** ([`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – Members that may be part of the conflict.
  * **background** ([`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)) – Members always present and assumed not, on their own, bad.
* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)
* **Returns:**
  A minimal subset `C` of `candidates` with `background | C` bad.

```pycon
>>> bad_pairs = [{'a', 'c'}]
>>> def ev(s):
...     ok = not any(p <= set(s) for p in bad_pairs)
...     return Outcome(s, Verdict.PASS if ok else Verdict.FAIL)
>>> sorted(quickxplain(ev, ['a', 'b', 'c', 'd']))
['a', 'c']
```

### culpa.search.shrink_linear(evaluate, candidates, `*`, background=frozenset({}))

One-at-a-time conflict shrinking: `n` evaluations, dead simple.

Kept because it is the obviously-correct reference that
[`quickxplain()`](#culpa.search.quickxplain) is checked against, and because for very small `n` it
is not actually slower.

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)
