> built 2026-12-24 18:45 UTC from 085e2cd (main) · culpa 0.0.21. Details: build_info.json

# index.html.md

# culpa

Find what broke, with as few expensive test runs as possible.

You have many items (code changes, pull requests, migrated modules, feature flags) and an expensive oracle: integrate a set of them and run the tests. `culpa` integrates everything, runs the oracle once, and only if it fails, finds the **culprits** (items that fail on their own) and the **interactions** (items that fail only together), and the largest set you can keep.

```default
pip install culpa
```

No dependencies.

```python
from culpa import localize


def evaluate(subset):  # your expensive oracle: True means the tests pass
    ...


found = localize(modules, evaluate)
found.culprits  # [frozenset({'radar'}), ...]   fail on their own
found.interactions  # [frozenset({'alerts', 'forecast'})]  fail only together
found.kept  # the largest set that passed, as a whole
found.runs  # how many oracle runs it cost
print(found.summary())
```

The oracle may return a bool, or any object with a `verdict` (`Verdict.PASS`, `FAIL`, `ERROR`), which can also carry `suspects` (items the failure names, searched first) and `note` (why an `ERROR`):

```python
from culpa import localize

broken = {"m3", "m8"}
found = localize([f"m{i}" for i in range(10)], lambda s: not broken & s)
sorted(found.dropped)  # ['m3', 'm8']
```

## How many runs it costs

For `n` items each broken with probability `p`, no adaptive search can need fewer than `n h(p)` runs on average, where `h(p) = -p log2 p - (1-p) log2(1-p)` is the binary entropy. `culpa`’s default strategy (generalised binary splitting, then conflict shrinking for interactions) measures within about 18 to 50% of that bound (the gap is largest when almost nothing is broken, where a handful of fixed runs dominate) on simulated worlds (mean of 200 worlds per column; the splitting phase alone is on the bound; the rest is the first run of everything, confirmations, and the final run of the kept set):

| n = 200                                       |   p = 0.005 |   0.02 |   0.05 |   0.1 |   0.2 |   0.3 |
|-----------------------------------------------|-------------|--------|--------|-------|-------|-------|
| information bound                             |           9 |     28 |     57 |    94 |   144 |   176 |
| `culpa.localize` (default, `p` not given)     |          14 |     36 |     69 |   111 |   172 |   207 |
| `culpa.localize(..., p=p)` (`p` known)        |          12 |     33 |     66 |   108 |   168 |   204 |
| conflict search only (`strategy='conflicts'`) |          14 |     50 |    121 |   231 |   431 |   608 |
| one at a time                                 |         200 |    200 |    200 |   200 |   200 |   200 |

Above `p ≈ 0.38` nothing beats testing one at a time (Ungar’s ceiling). So the lever is to **lower p before the expensive oracle**, with cheap per-item checks.

## Tiers: cheap checks first

```python
from culpa import localize, tiered

found = localize(modules, tiered(compiles, unit_tests, end_to_end))
```

`tiered` runs its oracles cheapest first and stops at the first that does not pass. Each tier must be a sound filter for the next (a set that does not compile fails its end-to-end tests too), so the expensive tier runs only on sets every cheaper one passed. Items a cheap per-item check already flagged go in `known_culprits=` and cost no runs at all.

A tier that is not sound is of two kinds. One that passes a set a later tier fails only costs runs: the later tier still runs and decides. One that fails a set the last tier passes (a linter stricter than the tests, a check that fails now and then) decides wrongly, and the good items it fails are reported as culprits with nothing to tell them apart. Give the last tier alone as `confirm=` (not the tiered oracle, which would fail them again): each culprit and interaction is run again by it before it is believed, and a set it passes is kept.

```python
found = localize(modules, tiered(lint, end_to_end), confirm=end_to_end)
found.tiers_disagree  # the smallest sets seen that lint failed and end_to_end passed
found.suspected_flakes  # the sets end_to_end itself failed once, then passed
```

## Many machines: fewer waits, more runs

The default search runs one set at a time, so other machines sit idle. `strategy='two-round'` finds the culprits in two batches: every item in a few shuffled pools, then every item that no passing pool cleared, alone.

```python
from culpa import in_threads, localize

found = localize(
    modules,
    evaluate,
    strategy="two-round",
    evaluate_many=in_threads(evaluate, workers=16),
)
found.runs, found.rounds
```

`evaluate_many` takes a list of sets and returns their outcomes in the same order, so a CI that starts many jobs at once fits too. The whole search for `n = 200` (mean of 200 simulated worlds, `p` not given; one wait is the time of one run):

|     p |   default search: runs = waits |   two rounds: runs |   waits, 16 machines |   waits, 64 machines |
|-------|--------------------------------|--------------------|----------------------|----------------------|
| 0.005 |                             14 |                 21 |                  3.6 |                  2.9 |
| 0.02  |                             36 |                 46 |                  5.6 |                  4   |
| 0.05  |                             69 |                 99 |                  8.9 |                  4.6 |
| 0.1   |                            111 |                180 |                 13.9 |                  5.9 |
| 0.2   |                            172 |                224 |                 16.8 |                  6.8 |

Give `p=` when you know it: 121 runs instead of 180 at 0.1. With flaky tests, give `confirm=` too: with 3% false failures it cut the searches that blamed a healthy item from 238 to 10 of 1,500 (40 items, 6% broken, `p` given). `culpa.schedules(n, p, machines=16)` lists the choices with their runs and waits.

**Items that only break together** are found with idle machines too. After each run the search knows which set it needs next if the answer is a pass, and which if it is a failure, so it runs both, and the ones after them. It finds the same conflict, for more runs and fewer waits; under `max_runs`, it guesses only with the runs a pair would not need, and may still find less than one run at a time. `localize` does it whenever it has an `evaluate_many` (also with `strategy="conflicts"`), and so does the search underneath:

```python
from culpa import find_maximal_good_sets

state = find_maximal_good_sets(
    items, evaluate, evaluate_many=in_threads(evaluate, workers=16)
)
state.evaluations, state.rounds  # runs, waits
```

The first search for a pair that only breaks together, until its largest working set is found (mean of 100 random pairs):

|   items |   one at a time: runs = waits | 3 machines: runs, waits   | 7 machines   | 16 machines   |
|---------|-------------------------------|---------------------------|--------------|---------------|
|      20 |                            13 | 19, 8                     | 29, 6        | 47, 5         |
|     200 |                            23 | 34, 13                    | 52, 9        | 84, 7         |

**Several broken items, while looking for interactions.** `find_maximal_good_sets(split=)` splits a failure to find the items that fail alone. A splitter that takes `evaluate_many` by name gets the search’s own, counted and budgeted: `culpa.rounds.two_round_split` runs its two rounds as batches of up to `at_once` sets.

```python
from culpa.rounds import two_round_split

state = find_maximal_good_sets(
    items,
    evaluate,
    evaluate_many=in_threads(evaluate, workers=16),
    split=two_round_split,
)
```

Runs and waits until the first largest working set, 16 machines (mean of 200 simulated worlds, `p` not given; `split_culprits` still batches the shrink, which is why its runs grow with the machines):

|   items |    p | `split=split_culprits`: runs, waits   | `split=two_round_split`: runs, waits   |
|---------|------|---------------------------------------|----------------------------------------|
|      40 | 0.02 | 27, 6.2                               | 28, 3.8                                |
|      40 | 0.1  | 53, 23                                | 58, 7.5                                |
|     200 | 0.02 | 75, 33                                | 85, 8.9                                |
|     200 | 0.05 | 107, 67                               | 135, 12                                |
|     200 | 0.1  | 148, 111                              | 215, 17                                |
|     200 | 0.2  | 205, 172                              | 259, 20                                |

**Between two rounds and one at a time: blocks side by side.** `strategy="blocks"` cuts the items into one block per machine (at least 8 items each) and splits every block as the default search does. Each block’s next run goes into one batch, so a wait is the slowest block’s next run. Unless `p` is given, each block is first run whole, and the blocks share what they learn about how much is broken. With the default pool size, from about one item in twenty broken, the runs are within about 8% of the default search’s; when almost none are broken, the blocks’ first runs add up (18 runs against 14 below). The waits are a few more than two rounds take, for far fewer runs:

```python
found = localize(
    modules, evaluate, strategy="blocks", evaluate_many=in_threads(evaluate, workers=16)
)
```

The whole search for `n = 200` (mean of 200 simulated worlds, `p` not given; a wait is one run, or a batch of up to that many sets). Each cell gives runs, waits:

|   machines |     p | default search   | `'two-round'`   | `'blocks'`   |
|------------|-------|------------------|-----------------|--------------|
|          4 | 0.02  | 35, 35           | 44, 13          | 36, 17       |
|          4 | 0.1   | 110, 110         | 179, 47         | 116, 39      |
|         16 | 0.005 | 14, 14           | 21, 3.6         | 18, 6.2      |
|         16 | 0.02  | 35, 35           | 44, 5.4         | 39, 10       |
|         16 | 0.05  | 67, 67           | 99, 8.8         | 68, 13       |
|         16 | 0.1   | 110, 110         | 179, 14         | 111, 17      |
|         16 | 0.2   | 171, 171         | 226, 17         | 182, 21      |
|         64 | 0.005 | 14, 14           | 21, 2.9         | 23, 5.7      |
|         64 | 0.1   | 110, 110         | 179, 5.8        | 111, 13      |

`culpa.blocks.in_lockstep` is what runs the blocks: any searches written as plain functions of an oracle, each in a thread of its own, one running at a time, and each batch is the next question of every search still running. `block_split` is the same splitter for `find_maximal_good_sets(split=)`.

## Big bang or increments?

Validating `n` items in increments of `k` is pooling with pool size `k`: `k = n` is the big bang, `k = 1` is one at a time, and anything between is an incremental migration. `culpa.plan` prices the options:

```python
from culpa.plan import funnel, Tier

plan = funnel(
    500, p=0.3, run_cost=45, tiers=[Tier("compile alone", cost=0.02, catch=0.7)]
)
print(plan.table())
plan.best.name  # 'big bang, then localise'
```

A per-item check may also fail good items (a linter stricter than the tests): give that rate as `Tier(..., false_failures=0.05)`. What such a check fails cannot simply be dropped, so `funnel` then prices one more search with the oracle of what it failed (and every sound check passed), apart from the rest (`localize(failed, evaluate, p=their_share)`), which keeps the good items. Any rate above 0 costs at least one run more for each broken item the check catches, since those are run again too, and more as the good items it fails pile up. The check is still worth having while its own cost, plus `run_cost` for each run of the second search, stays below `run_cost` for each run it saves. Mean runs to localise 200 items, 5% broken, after a check that catches 90% of them (100 simulated worlds each; `python tests/test_tier_false_failures.py`):

| good items the check fails   |   none (sound) |   1% |   5% |   20% |   no check at all |
|------------------------------|----------------|------|------|-------|-------------------|
| runs, measured               |             14 |   25 |   33 |    52 |                68 |
| runs, `funnel`’s estimate    |             11 |   22 |   29 |    50 |                64 |

Searching what the check failed in the same search as the rest, with `risk=`, costs more: 63 runs against 52 at 20%.

With an adaptive search the pool size barely matters below the ceiling, so the big bang costs about the fewest runs. Increments win when a failing increment can only be localised by testing each member alone, when runs happen in parallel and wall-clock time matters more than run count, or when the blast radius of a failure in production is the real cost. `culpa.sim.World` and `culpa.sim.measure` price any strategy on simulated worlds before you spend real runs.

## More

- `risk=` (item → probability it is broken, between 0 and 1): risky items are tested alone, the rest pooled. Scores of another scale must be calibrated first: `read_spectrum(...).as_risk(p)` does it for coverage-based scores.
- `pool_size=`: how pools are sized when `p` is unknown. The default, `'gallop'`, starts coarse and estimates `p` from the first failing pool on. `'estimated'`, the default up to 0.0.17, estimates `p` from the start and begins with single items: about 15% more runs at `p = 0.005`, 7% more at 0.02, and 1% fewer at 0.3 (`n = 200`). `'zigzag'` never estimates: the cheapest when only a handful of items are broken (15% fewer runs than `'gallop'` at 0.005), 9% dearer at 0.3 and about 26% at 0.5. Those figures are for items that break independently; when the broken ones are neighbours in name order, `'zigzag'` is the cheapest, from about 12% fewer runs for three in a row to half for twenty. A function of a `culpa.PoolState` is a rule too.
- `clusters=`: groups of items that tend to break together (the modules of a package, the flags of a feature). The failing groups are found first, then the culprits inside each: about 60% fewer runs when most of a hit group of ten is broken, 25% fewer when a third of it is (`n = 200`, `p = 0.05`). Groups that mean nothing cost up to about 25% more, and about 50% more when `p=` is given too. If broken items can pass by luck, one lucky pass clears a whole group: more culprits are missed than without groups (134 against 108 of 941 at 5% false passes). `independent_components` makes groups from the files items touch.
- `confirm=` an oracle that really re-runs each minimal failing set, culprits included, for flaky tests. `confirm=culpa.until_sure(evaluate)` runs it again until a flake is an unlikely explanation (`confidence=0.99`), learning how flaky the tests are as it goes; `found.confidence` then gives the probability of each conflict it ran again (none for one that also passed). Make a new one for each search: it remembers, by name, what passed. A plain oracle confirms once. False culprits and interactions in 2,000 simulated searches (40 items, 5% broken), and mean runs:

  | good runs that fail   | no `confirm`       | `confirm=evaluate`   | `confirm=until_sure(evaluate)`   |
  |-----------------------|--------------------|----------------------|----------------------------------|
  | 3%                    | 191 false, 19 runs | 17, 20 runs          | 0, 28 runs                       |
  | 15%                   | 1,683, 28 runs     | 479, 30 runs         | 0, 37 runs                       |
  | 30%                   | 6,442, 37 runs     | 2,152, 39 runs       | 40, 46 runs                      |

  Two limits. Above 20% flaky failures the “99%” is too hopeful (up to 2% wrong at 30%, 7% at 50%, more with fewer than 30 items): ask for `confidence=0.999`, and at 50% give `flake_rate=` too. And it trusts a pass: at 15% flaky failures, when 5% of the runs of a broken item pass by luck, it kept 24% of the broken items, against 7% with `confirm=evaluate`, for about twice the runs.
- `all_conflicts=True`: every minimal failing set, not only those standing between you and one maximal good set; the result’s `conflicts_complete` says whether the search finished. By default `exhausted` means the kept set is maximal (it ran as a whole and passed, and adding back any dropped item fails). The result’s `cheapest_proven` is false when another set may drop less: many interactions overlap (hundreds of pairs, or some dozens of large ones), too many to compare every way of dropping items (`max_checks=None` compares them however long it takes), or prerequisites made the kept set drop more than the interactions ask for.
- `culpa.search.find_maximal_good_sets(..., split=split_culprits)`: the conflict search underneath, made to split the first failure after one culprit was found, if that failure gives no clue (no suspects, no narrower check). With 30 items: about 30% fewer runs when 20% are broken, half when 40% are, and at most half a run more at 2%.
- `depends_on=` prerequisites (item → the item it needs): only closed sets are tested, and what needs a culprit goes with it, unrun.
- `max_runs=`, `max_seconds=`: budgets; a partial answer is returned and says it is partial. No verdict is forced on what it did not settle: `kept` is the best set that passed so far, `dropped` only what is known to fail when added to it, `cleared` what passed in some other set (`kept | cleared` is the next set worth running), and `undecided` what to run by another route (one at a time, a person).
- `culpa.search`: the conflict search itself (QuickXplain, Reiter’s minimal hitting sets, maximal good sets), extracted from [mergeset](https://github.com/i2mint/mergeset), which uses it to find which pull requests can land together.

License: MIT (see `LICENSE`; the repository-level licence covers every file).

The research behind the design, with references, is in [docs/research/general](): start with [the synthesis](), which also gives the decision rule with a worked example.


# api.html.md

# API reference

| [`culpa`](_autosummary/culpa.html.md#module-culpa)   | culpa: find what broke, with as few expensive test runs as possible.   |
|-----------------------------------------------------------------------|------------------------------------------------------------------------|


# _autosummary/culpa.html.md

# culpa

culpa: find what broke, with as few expensive test runs as possible.

Integrate everything, run the expensive tests once, and only if they fail, search
for the culprits: the items that fail on their own, and the interactions (items
that fail only together). The search is group testing (generalised binary
splitting, near the information bound) followed by conflict shrinking
(QuickXplain) and Reiter’s hitting-set duality for what to keep.

```pycon
>>> from culpa import localize, as_oracle
>>> broken = {'m3', 'm8'}
>>> found = localize([f'm{i}' for i in range(10)], as_oracle(lambda s: not broken & s))
>>> sorted(found.dropped)
['m3', 'm8']
```

- [`localize()`](_autosummary/culpa.localize.html.md#culpa.localize): the facade ([`culpa.localize`](_autosummary/culpa.localize.html.md#culpa.localize));
- `tiered()`: cheap checks before expensive ones, as one oracle;
- [`culpa.plan`](_autosummary/culpa.plan.html.md#module-culpa.plan): expected runs, and big bang versus increments;
- `read_spectrum()`: one run of many scenarios read as many tests (coverage);
- [`culpa.sim`](_autosummary/culpa.sim.html.md#module-culpa.sim): simulated worlds to price a strategy before spending real runs;
- [`culpa.pooling`](_autosummary/culpa.pooling.html.md#module-culpa.pooling): how big the next pool is, when nobody knows how much is broken;
- [`culpa.rounds`](_autosummary/culpa.rounds.html.md#module-culpa.rounds): the culprits in two batches of runs, when machines are idle;
- `until_sure()`: run a suspect again until a flake is unlikely, and say how sure;
- `split_clusters()`: items that break together, searched cluster by cluster;
- [`culpa.search`](_autosummary/culpa.search.html.md#module-culpa.search), [`culpa.split`](_autosummary/culpa.split.html.md#module-culpa.split): the two searches, usable directly.

### Modules

| [`ahead`](_autosummary/culpa.ahead.html.md#module-culpa.ahead)                                      | Ask a search's next questions before it asks them, when machines are idle.                           |
|----------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| [`base`](_autosummary/culpa.base.html.md#module-culpa.base)                                        | The vocabulary: items, sets of items, verdicts, and what an oracle returns.                          |
| [`batching`](_autosummary/culpa.batching.html.md#module-culpa.batching)                                | How many changes to search together, given how often integration fails.                              |
| [`blocks`](_autosummary/culpa.blocks.html.md#module-culpa.blocks)                                    | Blocks split side by side: between two rounds and one set at a time.                                 |
| [`clusters`](_autosummary/culpa.clusters.html.md#module-culpa.clusters)                                | Items that break together: find the broken clusters first, then look inside them.                    |
| [`confidence`](_autosummary/culpa.confidence.html.md#module-culpa.confidence)                            | How sure a failure is: run a set again until flakes are an unlikely explanation.                     |
| [`cost`](_autosummary/culpa.cost.html.md#module-culpa.cost)                                        | What an evaluation costs — per validation tier, and per change.                                      |
| [`evidence`](_autosummary/culpa.evidence.html.md#module-culpa.evidence)                                | What a search that stopped early may still claim about each item.                                    |
| [`hitting`](_autosummary/culpa.hitting.html.md#module-culpa.hitting)                                  | Minimal hitting sets, cheapest first: which items to drop so that no conflict is left.               |
| [`localize`](_autosummary/culpa.localize.html.md#culpa.localize)(items, evaluate, \*[, strategy, ...]) | Test all `items` together; when that fails, find the culprits and interactions.                      |
| [`picire_backend`](_autosummary/culpa.picire_backend.html.md#module-culpa.picire_backend)                    | An optional `shrink=` backend: delta debugging by [picire](https://github.com/renatahodovan/picire). |
| [`plan`](_autosummary/culpa.plan.html.md#module-culpa.plan)                                        | How many runs a localisation will cost, and how big each increment should be.                        |
| [`pooling`](_autosummary/culpa.pooling.html.md#module-culpa.pooling)                                  | How big the next pool should be: the strategy generalised binary splitting is given.                 |
| [`prereq`](_autosummary/culpa.prereq.html.md#module-culpa.prereq)                                    | Stacked changes: when the candidates are not independent.                                            |
| [`rounds`](_autosummary/culpa.rounds.html.md#module-culpa.rounds)                                    | Many runs at once: find the culprits in two rounds, when machines are idle.                          |
| [`search`](_autosummary/culpa.search.html.md#module-culpa.search)                                    | The search: from expensive yes/no evaluations to maximal good sets.                                  |
| [`sim`](_autosummary/culpa.sim.html.md#module-culpa.sim)                                          | Simulated worlds: known culprits, interactions and flakes, to measure a strategy.                    |
| [`spectrum`](_autosummary/culpa.spectrum.html.md#module-culpa.spectrum)                                | Read one big run of many scenarios as many tests at once.                                            |
| [`split`](_autosummary/culpa.split.html.md#module-culpa.split)                                      | Generalised binary splitting: find the items that fail on their own, near the bound.                 |


# _autosummary/culpa.ahead.html.md

# culpa.ahead

Ask a search’s next questions before it asks them, when machines are idle.

A shrink ([`culpa.search.quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain)) runs one set, waits, and chooses the next one
from the answer. With several machines the wait matters more than the count, and the next
questions are not many: after this set, one set if it passes and another if it fails.
[`ask_ahead()`](_autosummary/culpa.ahead.html.md#culpa.ahead.ask_ahead) runs them together, in one batch, and then walks to the end of what is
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

| [`AT_ONCE`](_autosummary/culpa.ahead.html.md#culpa.ahead.AT_ONCE)   | three answers ahead.   |
|------------------------------------------------------------|------------------------|

### Functions

| [`ask_ahead`](_autosummary/culpa.ahead.html.md#culpa.ahead.ask_ahead)(ask, run_many, \*[, at_once, known])   | `ask(evaluate)`, with the sets it may ask for next run together.   |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|

### culpa.ahead.AT_ONCE *= 7*

three
answers ahead.

* **Type:**
  How many sets to run at once when neither the caller nor `evaluate_many` says

### culpa.ahead.ask_ahead(ask, run_many, `*`, at_once=7, known=None)

`ask(evaluate)`, with the sets it may ask for next run together.

* **Parameters:**
  * **ask** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]], `T`]) – Any deterministic function of an oracle.
  * **run_many** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]) – Runs the sets of one batch, at most `at_once`, and answers in order.
    The first set is certainly needed, the others only perhaps: it may answer
    fewer, from the first on, when a budget is short, and one that could not be
    run is asked again if it turns out to be needed.
  * **at_once** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – The most sets in one batch.
  * **known** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]]) – `set -> its outcome` when that costs no run (a log has it), else `None`.
* **Return type:**
  `T`


# _autosummary/culpa.base.html.md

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
- `duration`: seconds the run took, read by [`culpa.cost`](_autosummary/culpa.cost.html.md#module-culpa.cost);
- `runs`: how many real runs it stands for, a whole number (1 when it does not say);
- `confidence`: from a `confirm=` oracle, the probability that a FAIL is real.

### Module Attributes

| [`Item`](_autosummary/culpa.base.html.md#culpa.base.Item)         | ids sort.                                                                        |
|---------------------------------------------------------------|----------------------------------------------------------------------------------|
| [`ItemSet`](_autosummary/culpa.base.html.md#culpa.base.ItemSet)      | A set of items.                                                                  |
| [`Evaluate`](_autosummary/culpa.base.html.md#culpa.base.Evaluate)     | a set in, an outcome out.                                                        |
| [`EvaluateMany`](_autosummary/culpa.base.html.md#culpa.base.EvaluateMany) | the sets of one round in, their outcomes out, in the same order.                 |
| [`TIER_RECORD`](_autosummary/culpa.base.html.md#culpa.base.TIER_RECORD)  | What an oracle made by `culpa.tiered()` says of its tiers, kept by the wrappers. |

### Functions

| [`accepting_bools`](_autosummary/culpa.base.html.md#culpa.base.accepting_bools)(evaluate)           | `evaluate`, with a plain `True`/`False` answer read as PASS/FAIL.                                                                  |
|--------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`accepting_bools_many`](_autosummary/culpa.base.html.md#culpa.base.accepting_bools_many)(evaluate_many) | [`accepting_bools()`](_autosummary/culpa.base.html.md#culpa.base.accepting_bools), for a batch.                                                   |
| [`as_oracle`](_autosummary/culpa.base.html.md#culpa.base.as_oracle)(predicate)                | Turn a plain `set -> bool` (True means good) into an oracle.                                                                       |
| [`ask_many`](_autosummary/culpa.base.html.md#culpa.base.ask_many)(evaluate_many, subsets)    | The outcomes of `subsets`, or a `ValueError` when some are missing.                                                                |
| [`confidence_of`](_autosummary/culpa.base.html.md#culpa.base.confidence_of)(outcome)              | The probability that a failure is real, when `outcome` gives one: `confidence`.                                                    |
| [`item_set`](_autosummary/culpa.base.html.md#culpa.base.item_set)(items)                     | Normalize any iterable of items into a `frozenset`.                                                                                |
| [`keeping_tiers`](_autosummary/culpa.base.html.md#culpa.base.keeping_tiers)(wrapped, wrapper)     | `wrapper`, with what `wrapped` (a `culpa.tiered()` oracle) says of its tiers.                                                      |
| [`like_batch`](_autosummary/culpa.base.html.md#culpa.base.like_batch)(many, wrapper)           | `wrapper`, saying of itself what `many` says: how many sets it runs at once.                                                       |
| [`runs_of`](_autosummary/culpa.base.html.md#culpa.base.runs_of)(outcome)                    | How many real runs `outcome` cost: none from a log, and one unless it says more.                                                   |
| [`runs_taken`](_autosummary/culpa.base.html.md#culpa.base.runs_taken)(outcome)                 | How many real runs `outcome` took when it was run, though it may be free now.                                                      |
| [`set_key`](_autosummary/culpa.base.html.md#culpa.base.set_key)(items)                      | A stable, hashable, JSON-friendly key for a set.                                                                                   |
| [`sort_sets`](_autosummary/culpa.base.html.md#culpa.base.sort_sets)(sets)                     | `sets` by their [`set_key()`](_autosummary/culpa.base.html.md#culpa.base.set_key), or by its text when ids of mixed types do not compare. |
| [`why_unanswered`](_autosummary/culpa.base.html.md#culpa.base.why_unanswered)(outcome)             | Why `outcome` says nothing of its set, `None` when it does.                                                                        |

### Classes

| [`Outcome`](_autosummary/culpa.base.html.md#culpa.base.Outcome)(subset, verdict[, duration, note, ...])   | A plain outcome record, for oracles that have nothing richer to return.   |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)(\*args, \*\*kwargs)                   | Anything with a `verdict`: the one attribute the search requires.         |
| [`Verdict`](_autosummary/culpa.base.html.md#culpa.base.Verdict)(\*values)                                 | Outcome of evaluating a set.                                              |

### Exceptions

| [`CulpaError`](_autosummary/culpa.base.html.md#culpa.base.CulpaError)   | Base class for errors this package raises deliberately.   |
|---------------------------------------------------------------|-----------------------------------------------------------|

### *exception* culpa.base.CulpaError

Bases: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

Base class for errors this package raises deliberately.

### culpa.base.Evaluate

a set in, an outcome out.

* **Type:**
  The oracle

alias of `Callable`[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]

### culpa.base.EvaluateMany

the sets of one round in, their outcomes out, in the same order.

* **Type:**
  A batch oracle

alias of `Callable`[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]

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
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]

### culpa.base.accepting_bools_many(evaluate_many)

[`accepting_bools()`](_autosummary/culpa.base.html.md#culpa.base.accepting_bools), for a batch.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]

### culpa.base.as_oracle(predicate)

Turn a plain `set -> bool` (True means good) into an oracle.

```pycon
>>> ev = as_oracle(lambda s: 'x' not in s)
>>> ev(frozenset('ab')).verdict, ev(frozenset('ax')).verdict
(<Verdict.PASS: 'pass'>, <Verdict.FAIL: 'fail'>)
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]

### culpa.base.ask_many(evaluate_many, subsets)

The outcomes of `subsets`, or a `ValueError` when some are missing.

```pycon
>>> ask_many(lambda subsets: [], [frozenset('a')])
Traceback (most recent call last):
...
ValueError: evaluate_many answered 0 outcomes for 1 sets: it owes one for each, in order.
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]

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
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]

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

`sets` by their [`set_key()`](_autosummary/culpa.base.html.md#culpa.base.set_key), or by its text when ids of mixed types do not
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


# _autosummary/culpa.batching.html.md

# culpa.batching

How many changes to search together, given how often integration fails.

Searching a large candidate set in one go is cheap while failures are rare: up to about
5%, the cheapest or close to it (integration failures were measured at 0.7%,
i2mint/mergeset#70). As the failure rate *p* grows, most runs of a large set fail and have
to be split, so smaller batches cost less: about `1/sqrt(p)` changes each (Dorfman
pooling), and one at a time past the break-even (i2mint/mergeset#73). A small set is
best searched whole for longer: while at most one of its changes is expected to fail
(6 changes at 15%, 12 at 7%), the whole set costs the least.

That arithmetic counts runs, as if a failing run cost what a passing one does. With
`analyze(fail_first=True)` a failing set usually stops in its first predicted tests,
so a failed attempt at the whole set is cheap, and the whole pending set first
(`batch_size=None`, no cap from the caller) is the better bet; split only where
failing runs still cost about as much as passing ones.

### Module Attributes

| [`AUTO`](_autosummary/culpa.batching.html.md#culpa.batching.AUTO)                 | `batch_size` value asking for the size to be derived from the failure rate.                                                                                                                                                                       |
|-----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`WHOLE_SET_RATE`](_autosummary/culpa.batching.html.md#culpa.batching.WHOLE_SET_RATE)       | Below this failure rate the whole set at once costs less than batches of any size, or within about 15% of the best (simulation of this package's own search, i2mint/mergeset#70).                                                                 |
| [`WHOLE_SET_FAILURES`](_autosummary/culpa.batching.html.md#culpa.batching.WHOLE_SET_FAILURES)   | While no more changes of a set than this are expected to fail, the whole set at once costs the least, and the batches the rate alone would give up to 1.6 times as much (2 to 30 changes at 5% to 60%, simulated with this package's own search). |
| [`ONE_BY_ONE_RATE`](_autosummary/culpa.batching.html.md#culpa.batching.ONE_BY_ONE_RATE)      | From this failure rate on, a batch of one is the cheapest (the same simulation).                                                                                                                                                                  |
| [`MIN_CHANGES_MEASURED`](_autosummary/culpa.batching.html.md#culpa.batching.MIN_CHANGES_MEASURED) | a few rows give any rate at all, and a high one means the costliest batch size.                                                                                                                                                                   |

### Functions

| [`batch_size_for`](_autosummary/culpa.batching.html.md#culpa.batching.batch_size_for)(failure_rate, \*[, n])              | The batch size for a failure rate; `None` means do not split.     |
|-----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------|
| [`check_batch_size`](_autosummary/culpa.batching.html.md#culpa.batching.check_batch_size)(batch_size, \*[, failure_rate])   | Refuse a bad `batch_size` or `failure_rate` before anything runs. |
| [`split_into_batches`](_autosummary/culpa.batching.html.md#culpa.batching.split_into_batches)(groups, size, \*[, depends_on]) | Cut each group into batches of at most `size` changes.            |

### culpa.batching.AUTO *= 'auto'*

`batch_size` value asking for the size to be derived from the failure rate.

### culpa.batching.MIN_CHANGES_MEASURED *= 20*

a few
rows give any rate at all, and a high one means the costliest batch size.

* **Type:**
  Changes the log must have searched before `'auto'` believes its rate

### culpa.batching.ONE_BY_ONE_RATE *= 0.3*

From this failure rate on, a batch of one is the cheapest (the same simulation).

### culpa.batching.WHOLE_SET_FAILURES *= 1*

While no more changes of a set than this are expected to fail, the whole set at once
costs the least, and the batches the rate alone would give up to 1.6 times as much (2 to
30 changes at 5% to 60%, simulated with this package’s own search).

### culpa.batching.WHOLE_SET_RATE *= 0.05*

Below this failure rate the whole set at once costs less than batches of any size, or
within about 15% of the best (simulation of this package’s own search,
i2mint/mergeset#70).

### culpa.batching.batch_size_for(failure_rate, `*`, n=None)

The batch size for a failure rate; `None` means do not split.

`n` is the size of the one group to be cut: of a component, when each is cut on its
own, not of all of them together. Left out, the group is taken to be large.

```pycon
>>> [batch_size_for(p) for p in (0, 0.01, 0.05, 0.1, 0.2, 0.3, 0.9)]
[None, None, 4, 3, 2, 1, 1]
>>> [batch_size_for(0.1, n=n) for n in (3, 10, 11, 30)]
[None, None, 3, 3]
>>> batch_size_for(0.4, n=2), batch_size_for(0.4, n=3)
(None, 1)
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.batching.check_batch_size(batch_size, `*`, failure_rate=None)

Refuse a bad `batch_size` or `failure_rate` before anything runs.

```pycon
>>> check_batch_size(0)
Traceback (most recent call last):
...
ValueError: batch_size is None, 'auto' or a positive integer, not 0.
```

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### culpa.batching.split_into_batches(groups, size, `*`, depends_on=None)

Cut each group into batches of at most `size` changes.

A stack (`depends_on` maps a change to the one it sits on) is never cut,
so a stack longer than `size` makes one larger batch.

```pycon
>>> [set_key(b) for b in split_into_batches([frozenset('abcde')], 2)]
[('a', 'b'), ('c', 'd'), ('e',)]
>>> stack = {'c': 'b', 'b': 'a'}
>>> [set_key(b) for b in split_into_batches([frozenset('abcd')], 2, depends_on=stack)]
[('a', 'b', 'c'), ('d',)]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]


# _autosummary/culpa.blocks.html.md

# culpa.blocks

Blocks split side by side: between two rounds and one set at a time.

[`culpa.rounds.split_in_two_rounds()`](_autosummary/culpa.rounds.html.md#culpa.rounds.split_in_two_rounds) takes two waits and many runs;
[`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) takes about the fewest runs, one wait each.
[`split_in_blocks()`](_autosummary/culpa.blocks.html.md#culpa.blocks.split_in_blocks) cuts the items into as many blocks as there are machines, and
splits each block on its own with [`split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits). The blocks move
together: every block’s next run is asked in one batch, so a wait is the time of the
slowest block’s next run. The runs are about those of splitting each block alone, and
the waits those of the slowest block.

What runs the blocks side by side is [`in_lockstep()`](_autosummary/culpa.blocks.html.md#culpa.blocks.in_lockstep): any searches written as plain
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

| [`SMALLEST_BLOCK`](_autosummary/culpa.blocks.html.md#culpa.blocks.SMALLEST_BLOCK)   | smaller blocks need more runs to clear (each pays its own first pool) for few fewer waits.   |
|-------------------------------------------------------------------|----------------------------------------------------------------------------------------------|
| [`Search`](_autosummary/culpa.blocks.html.md#culpa.blocks.Search)           | given one oracle by name for each batch oracle, its answer.                                  |

### Functions

| [`block_split`](_autosummary/culpa.blocks.html.md#culpa.blocks.block_split)(items, evaluate, \*[, ...])            | [`split_in_blocks()`](_autosummary/culpa.blocks.html.md#culpa.blocks.split_in_blocks), called like [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits).   |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`blocks_of`](_autosummary/culpa.blocks.html.md#culpa.blocks.blocks_of)(items, count, \*[, depends_on])          | `items` in at most `count` blocks of about the same size, in their order.                                                                                                                   |
| [`in_lockstep`](_autosummary/culpa.blocks.html.md#culpa.blocks.in_lockstep)(searches, oracles, \*[, before_batch]) | Run `searches` side by side, and return their answers in the same order.                                                                                                                    |
| [`shared_pool_size`](_autosummary/culpa.blocks.html.md#culpa.blocks.shared_pool_size)(rule, sizes, \*[, whole_first])   | One pool-size rule for each block of `sizes` items, sharing what they learn.                                                                                                                |
| [`split_in_blocks`](_autosummary/culpa.blocks.html.md#culpa.blocks.split_in_blocks)(items, evaluate_many, \*[, ...])   | Find the items that fail on their own, blocks of them split side by side.                                                                                                                   |

### culpa.blocks.SMALLEST_BLOCK *= 8*

smaller blocks need
more runs to clear (each pays its own first pool) for few fewer waits.

* **Type:**
  The fewest items in a block when nobody says how many blocks

### culpa.blocks.Search

given one oracle by name for each batch oracle, its answer.

* **Type:**
  A search

alias of `Callable`[[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), `Callable`[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]], [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### culpa.blocks.block_split(items, evaluate, `*`, evaluate_many=None, confirm=None, \*\*options)

[`split_in_blocks()`](_autosummary/culpa.blocks.html.md#culpa.blocks.split_in_blocks), called like [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits).

So it can be the `split=` of [`culpa.search.find_maximal_good_sets()`](_autosummary/culpa.search.html.md#culpa.search.find_maximal_good_sets), which
hands it its own batch oracle. Without one, `evaluate` runs the sets one after
the other, in one block: [`split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) itself.

* **Return type:**
  [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)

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
estimated from all of them ([`estimated()`](_autosummary/culpa.pooling.html.md#culpa.pooling.estimated), which `gallop` turns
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
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]

### culpa.blocks.split_in_blocks(items, evaluate_many, `*`, blocks=None, p=None, pool_size=None, risk=None, depends_on=None, suspects=None, confirm_many=None, max_runs=None, max_seconds=None, on_event=None, smallest_block=8)

Find the items that fail on their own, blocks of them split side by side.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – The candidates.
  * **evaluate_many** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]) – The batch oracle: `[set, ...] -> [outcome, ...]`. Its
    `at_once` says how many sets it runs at a time.
  * **blocks** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – How many blocks. Default: `evaluate_many.at_once`, else
    [`culpa.ahead.AT_ONCE`](_autosummary/culpa.ahead.html.md#culpa.ahead.AT_ONCE), fewer if blocks would hold fewer than
    `smallest_block` items; one when it runs one set at a time.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – As for [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](_autosummary/culpa.blocks.html.md#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **pool_size** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – As for [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](_autosummary/culpa.blocks.html.md#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – As for [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](_autosummary/culpa.blocks.html.md#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **suspects** ([`Any`](https://docs.python.org/3/library/typing.html#typing.Any)) – As for [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits), which
    splits each block. The pool-size rule sees each block’s own items and
    pools, and the culprits and settled items of all of them
    ([`shared_pool_size()`](_autosummary/culpa.blocks.html.md#culpa.blocks.shared_pool_size)). With several blocks and no `p`, each is
    first run whole.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`. A stack of changes stays in one
    block, and an item that needs a culprit goes to `Split.blocked`.
  * **confirm_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]]) – A batch oracle that really runs a set again (for flaky ones): each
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
    [`split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) calls it, from the blocks’ threads.
    A set left unrun when the batches stop is not reported.
  * **smallest_block** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – The fewest items a default block holds.
* **Return type:**
  [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)
* **Returns:**
  A [`culpa.split.Split`](_autosummary/culpa.split.html.md#culpa.split.Split) of every block, with `rounds` the batches asked
  (`at_once` sets at most to a wait).


# _autosummary/culpa.clusters.html.md

# culpa.clusters

Items that break together: find the broken clusters first, then look inside them.

Real breakage is correlated: the modules of one package share a dependency, the flags of
one feature share its bug. When items come in **clusters** and one broken member makes
its siblings likely to be broken too, treating every item alike wastes runs twice: pools
that mix clusters fail more often, and after a culprit is found its siblings are pooled
as if they were as healthy as everything else.

[`split_clusters()`](_autosummary/culpa.clusters.html.md#culpa.clusters.split_clusters) searches at two levels, with the same splitting at each:

1. the clusters are the items: whole clusters are pooled, and a cluster that fails is
   found as a culprit would be. A cluster that passes is cleared in one run, or less;
2. inside each cluster that failed, the members are split with a rate estimated from
   that cluster alone, which starts high.

The clusters must mean something: groups drawn at random cost up to about a quarter more
runs than no groups at all.

```pycon
>>> from culpa.base import as_oracle
>>> packages = [[f'{name}{i}' for i in range(8)] for name in 'abcdefgh']
>>> broken = {f'c{i}' for i in range(6)}          # most of one package
>>> items = [item for package in packages for item in package]
>>> found = split_clusters(items, as_oracle(lambda s: not broken & s), clusters=packages)
>>> set(found.culprits) == broken, len(items), found.runs
(True, 64, 15)
```

### Functions

| [`cluster_groups`](_autosummary/culpa.clusters.html.md#culpa.clusters.cluster_groups)(items, clusters)               | `items` as groups: one per cluster, and one for each item in no cluster.                                                                   |
|------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| [`split_clusters`](_autosummary/culpa.clusters.html.md#culpa.clusters.split_clusters)(items, evaluate, \*, clusters) | [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) for items that break in clusters. |

### culpa.clusters.cluster_groups(items, clusters)

`items` as groups: one per cluster, and one for each item in no cluster.

Members that are not in `items` are ignored. An item belongs to one cluster:

```pycon
>>> cluster_groups('abcd', ['ca', 'z'])
[['a', 'c'], ['b'], ['d']]
>>> cluster_groups('abc', ['ab', 'bc'])
Traceback (most recent call last):
...
ValueError: 'b' is in two clusters: an item belongs to one at most.
>>> cluster_groups('ab', {'a': 'first', 'b': 'first'})
Traceback (most recent call last):
...
TypeError: clusters is groups of items, such as [['a', 'b'], ['c']], not a mapping.
>>> cluster_groups(['net.a', 'ui.c'], ['net.a', 'ui.c'])
Traceback (most recent call last):
...
TypeError: clusters is groups of items, such as [['a', 'b'], ['c']], but 'net.a' is an item.
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]

### culpa.clusters.split_clusters(items, evaluate, `*`, clusters, p=None, pool_size=None, risk=None, background=frozenset({}), confirm_singles=True, confirm=None, max_runs=None, max_seconds=None, on_event=None)

[`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) for items that break in clusters.

* **Parameters:**
  * **clusters** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – Groups of items that tend to break together (the modules of a package,
    the flags of a feature), such as [`culpa.search.independent_components()`](_autosummary/culpa.search.html.md#culpa.search.independent_components)
    returns. Items in no group stand alone.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – How *clusters* are pooled. A cluster counts as one item, as likely
    to be broken as any item is (its members break together, or nearly): when
    they do not, `p` is much too low for a cluster (up to half as many runs
    again), and leaving it out is cheaper.
    Inside a failing cluster the rate is always estimated.
  * **pool_size** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]) – How *clusters* are pooled. A cluster counts as one item, as likely
    to be broken as any item is (its members break together, or nearly): when
    they do not, `p` is much too low for a cluster (up to half as many runs
    again), and leaving it out is cheaper.
    Inside a failing cluster the rate is always estimated.
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – As in `split_culprits`; a cluster is as risky as its riskiest member.
* **Return type:**
  [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)

The other arguments, and the answer, are those of `split_culprits`. A failing
cluster none of whose members fails alone is reported as unexplained, and so is one
a budget left no run to search:

```pycon
>>> from culpa.base import as_oracle
>>> pair = {'a', 'b'}
>>> s = split_clusters('abcdef', as_oracle(lambda x: not pair <= x), clusters=['abc'])
>>> s.culprits, [set_key(u) for u in s.unexplained]
([], [('a', 'b', 'c')])
```


# _autosummary/culpa.confidence.html.md

# culpa.confidence

How sure a failure is: run a set again until flakes are an unlikely explanation.

A flaky check fails now and then on a set with nothing wrong in it. Running a suspect once
more catches most of these, not all. [`until_sure()`](_autosummary/culpa.confidence.html.md#culpa.confidence.until_sure) wraps an oracle into one that runs
the set again until it knows, for the `confirm=` argument of the searches:

- **a PASS is trusted**, and remembered: whatever is broken fails every time, so one pass
  settles a set and its subsets. Where broken items sometimes pass, this is the wrong tool:
  each run is one more chance of a lucky pass, and more of them are kept;
- **each FAIL makes a flake less likely**. With a share `f` of flaky failures, `k`
  failures in a row happen to a good set with probability `f**k`, so the odds that the
  failure is real are multiplied by `1 / f` each time (Bayes’ rule; Henderson et al.,
  ICST 2023, for culprit finding);
- **it stops** when the probability that the failure is real reaches `confidence`.

The share of flaky failures is seldom known. It is learned: a set that failed and then
passed has shown its flakes, and [`FlakeRate`](_autosummary/culpa.confidence.html.md#culpa.confidence.FlakeRate) keeps the count. In simulations the
confidence holds up to about 20% flaky failures. Of the “99% sure” ones up to 2% were wrong
at 30%, and 7% at 50% (more with fewer than 30 items): ask for more confidence there, and
at 50% give `flake_rate=` too.

```pycon
>>> from culpa import localize
>>> from culpa.sim import World
>>> world = World.random(40, p=0.05, false_fail=0.15, seed=1)
>>> found = localize(world.items, world.oracle, confirm=until_sure(world.oracle))
>>> found.dropped == world.culprits, min(found.confidence.values()) > 0.99
(True, True)
```

### Functions

| [`chance_real`](_autosummary/culpa.confidence.html.md#culpa.confidence.chance_real)(prior, all_fail)                | The probability that a failure is real, when a good set shows it with `all_fail`.   |
|----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`until_sure`](_autosummary/culpa.confidence.html.md#culpa.confidence.until_sure)(evaluate, \*[, confidence, ...]) | An oracle that runs a set until a failure is `confidence` sure to be real.          |

### Classes

| [`Confirmed`](_autosummary/culpa.confidence.html.md#culpa.confidence.Confirmed)(subset, verdict[, duration, note, ...])   | The answer of [`until_sure()`](_autosummary/culpa.confidence.html.md#culpa.confidence.until_sure): a verdict, how sure it is, and what it took.   |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| [`FlakeRate`](_autosummary/culpa.confidence.html.md#culpa.confidence.FlakeRate)([flakes, passes])                         | What is known of how often a good set fails: a Beta distribution.                                                           |

### *class* culpa.confidence.Confirmed(subset, verdict, duration=0.0, note='', suspects=None, cached=False, confidence=None, runs=1, flakes=None, last=None)

Bases: [`Outcome`](_autosummary/culpa.base.html.md#culpa.base.Outcome)

The answer of [`until_sure()`](_autosummary/culpa.confidence.html.md#culpa.confidence.until_sure): a verdict, how sure it is, and what it took.

Anything else asked of it is asked of `last`, the wrapped oracle’s own outcome.

#### confidence *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[float](https://docs.python.org/3/builtins/functions.html#float)]* *= None*

The probability that the set really fails, given its runs.

#### flakes *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[FlakeRate](_autosummary/culpa.confidence.html.md#culpa.confidence.FlakeRate)]* *= None*

What is known of the flakes after it.

#### last *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[OutcomeLike](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]* *= None*

The outcome of the last run, or `None` when the set was known to pass.

#### runs *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 1*

How many runs of the oracle it took.

### *class* culpa.confidence.FlakeRate(flakes=1.0, passes=4.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What is known of how often a good set fails: a Beta distribution.

`flakes` and `passes` are counts of runs of good sets, imagined ones at first: the
default, 1 in 5, is a cautious guess that a few dozen real runs outweigh.

```pycon
>>> rate = FlakeRate()
>>> rate.mean, round(rate.all_fail(2), 4)
(0.2, 0.0667)
>>> rate.seen(flakes=0, passes=45).mean
0.02
```

#### all_fail(runs)

The probability that a good set fails `runs` times in a row.

More than `mean ** runs`: failing twice also says that flakes may be common.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### *property* mean *: [float](https://docs.python.org/3/builtins/functions.html#float)*

The expected share of runs of a good set that fail.

#### seen(`*`, flakes, passes)

This, after so many more runs of good sets.

* **Return type:**
  [`FlakeRate`](_autosummary/culpa.confidence.html.md#culpa.confidence.FlakeRate)

### culpa.confidence.chance_real(prior, all_fail)

The probability that a failure is real, when a good set shows it with `all_fail`.

```pycon
>>> round(chance_real(0.5, 0.15 ** 2), 3)
0.978
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.confidence.until_sure(evaluate, `*`, confidence=0.99, flake_rate=None, prior=None, max_reruns=10)

An oracle that runs a set until a failure is `confidence` sure to be real.

Make one for each search: it remembers what passed, and is not for several threads.

* **Parameters:**
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]) – The oracle (`set -> outcome`, or `set -> bool`). It should really run
    each time: an answer from a log (`cached`) is no new evidence, and ends the
    reruns of that set.
  * **confidence** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Stop, and answer FAIL, at this probability that the set really fails.
  * **flake_rate** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`float`](https://docs.python.org/3/builtins/functions.html#float), [`FlakeRate`](_autosummary/culpa.confidence.html.md#culpa.confidence.FlakeRate)]) – The share of runs of a good set that fail, when it is known.
    `None`: learned from the sets that passed after failing. A
    [`FlakeRate`](_autosummary/culpa.confidence.html.md#culpa.confidence.FlakeRate): learned from there on (`answer.flakes` is one).
  * **prior** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – The probability that a set asked about really fails, before it is run.
    `None`: even at first, then lower when many of the sets asked about pass.
  * **max_reruns** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Runs of one set at most, each time it is asked about. When they are
    used up the answer is still FAIL, with the confidence reached, which is then
    lower than asked.
* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]
* **Returns:**
  An oracle for the `confirm=` of `culpa.localize.localize()`. It answers
  a [`Confirmed`](_autosummary/culpa.confidence.html.md#culpa.confidence.Confirmed), whose `runs` the searches count.

```pycon
>>> sure = until_sure(lambda s: 'x' not in s, flake_rate=0.15)
>>> answer = sure(frozenset('x'))
>>> answer.verdict.value, answer.runs, round(answer.confidence, 3)
('fail', 3, 0.997)
>>> [sure(frozenset('ab')).runs, sure(frozenset('a')).runs]
[1, 0]
```


# _autosummary/culpa.cost.html.md

# culpa.cost

What an evaluation costs — per validation tier, and per change.

Until i2mint/mergeset#17, `mergeset` (where this module comes from) treated every evaluation as costing the same: one suite
run. That is true only while there is one suite. As soon as validation is
*tiered* — a fast unit run, then a slow end-to-end run needing containers, a
database and a browser — the search is choosing between evaluations that differ
by two orders of magnitude, and it cannot choose well while it is told they are
the same.

So cost becomes an **input**, on the same footing as the changes and the base.
It is one keyword argument, and its default is measured rather than declared:
the evaluation log already records the wall-clock duration of everything that
has ever been run, so [`cost_from_log()`](_autosummary/culpa.cost.html.md#culpa.cost.cost_from_log) reads back data the package has been
storing all along.

**A cost model over CI timings has at least two regimes, because caching is what
makes CI affordable.** On a real run the base check — the empty set, evaluated
before anything else — took 51.2 s, while the nine candidate sets took 27.2 to
37.2 s. The base check is not a small candidate set: it is the first evaluation,
so it is the one that always pays the cold dependency install that every later
evaluation skips through a fingerprinted setup stage. It sits at the extreme of
the independent variable (size 0) *and* is the slowest run, which is exactly the
shape that dominates a linear fit: fit one line through both regimes and the
slope comes out **negative**, i.e. the model concludes that adding changes makes
validation faster. Budgets survive that, because the residual is enormous.
Ordering does not — and a wrong budget is visible where a wrong order is not.

Hence [`MeasuredCost.central()`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost.central): the slope is fitted on the body only, the
empty set is priced from its own regime instead of being extrapolated, and a
negative fitted slope degrades to the mean because adding a change cannot make
validation faster.

Two estimates, not one, because they answer different questions:

- [`estimate()`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost.estimate) — the central estimate, used for **ordering**.
- [`pessimistic()`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost.pessimistic) — plus the worst residual against that same
  model, used for **budget admission**, because overrunning a budget is a worse
  failure than deferring one evaluation. What it carries is the spread *within*
  a regime — an install that ran because the lockfile moved, a slow runner — and
  never a stand-in for a regime that should have been separated. The expensive
  regime is priced where it occurs and reserved explicitly instead; see
  the host’s tier budget (mergeset’s `tiers._runs_allowed`).

Held as a hypothesis rather than a law: on the only data available the body was
remarkably **flat** — sd 3.1 s across set sizes 1 to 13, against a 27 s floor —
so set size may barely predict cost at all, and the slope may be modelling
noise. Nine points on one repository is not enough to drop it (a validator that
selects tests per change would genuinely have a slope), but it is enough to say
that the reserve is load-bearing and the fit is not yet demonstrated to be.

### Module Attributes

| [`UNMEASURED_TIER_SECONDS`](_autosummary/culpa.cost.html.md#culpa.cost.UNMEASURED_TIER_SECONDS)   | What one evaluation of a tier is assumed to cost when nothing is known about it — nothing measured, nothing declared.   |
|----------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| [`Seconds`](_autosummary/culpa.cost.html.md#culpa.cost.Seconds)                   | total seconds, or a per-stage breakdown that is summed.                                                                 |

### Functions

| [`cost_from_log`](_autosummary/culpa.cost.html.md#culpa.cost.cost_from_log)(log, \*, tier[, declared, ...])   | Seed a cost model from an existing evaluation log — the real default.   |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`set_cost`](_autosummary/culpa.cost.html.md#culpa.cost.set_cost)(cost_model, tiers, subset, \*[, ...])  | What it costs to take `subset` all the way down `tiers`.                |

### Classes

| [`CostModel`](_autosummary/culpa.cost.html.md#culpa.cost.CostModel)(\*args, \*\*kwargs)             | What the scheduler needs to know about price.                         |
|--------------------------------------------------------------------------------------------|-----------------------------------------------------------------------|
| [`MeasuredCost`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost)([declared, per_change, ...]) | A per-tier cost model fitted to observations, backed by declarations. |

### *class* culpa.cost.CostModel(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

What the scheduler needs to know about price.

Any object with these four methods is a cost model: a table of declared
constants, a model fitted to the log, or something that queries a CI
provider’s historical timings.

#### estimate(tier, subset)

Central estimate, in seconds. Used to *order* candidate work.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### is_measured(tier)

Whether this tier’s estimate rests on observation or on a guess.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### observe(tier, subset, seconds)

Record what an evaluation cost, so the next estimate is better.

`seconds` is a total, or a per-stage mapping that is summed.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### pessimistic(tier, subset)

Upper estimate, in seconds. Used to *admit* work against a budget.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### *class* culpa.cost.MeasuredCost(declared=dict(), per_change=dict(), unmeasured_seconds=60.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A per-tier cost model fitted to observations, backed by declarations.

* **Parameters:**
  * **declared** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]) – `tier -> seconds`, used until that tier has been observed.
    This is how a tier nobody has ever run gets a sane price: the person
    adding it usually knows roughly what it costs.
  * **per_change** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]) – `change id -> extra seconds` this change adds to any
    evaluation containing it. The per-change half of the model, for the
    case where one candidate is known to be much heavier than the rest.
    Default: nothing, and the fitted slope carries the average
    per-change cost instead.
  * **unmeasured_seconds** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Price of a tier with neither observations nor a
    declaration. See [`UNMEASURED_TIER_SECONDS`](_autosummary/culpa.cost.html.md#culpa.cost.UNMEASURED_TIER_SECONDS).

```pycon
>>> cost = MeasuredCost(declared={'e2e': 300.0})
>>> cost.estimate('e2e', frozenset({'a'}))
300.0
>>> cost.is_measured('e2e')
False
>>> cost.observe('unit', frozenset({'a'}), 10.0)
>>> cost.observe('unit', frozenset({'a', 'b', 'c'}), 20.0)
>>> cost.observe('unit', frozenset({'a', 'b', 'c', 'd', 'e'}), 30.0)
>>> cost.estimate('unit', frozenset({'a', 'b', 'c', 'd'}))
25.0
>>> cost.is_measured('unit')
True
```

An unknown tier is priced, not free — otherwise a cost-ordered scheduler
would run it first, precisely because nobody has ever timed it:

```pycon
>>> cost.estimate('nobody-timed-this', frozenset({'a'}))
60.0
```

The base check is read from its own regime rather than extrapolated:

```pycon
>>> cold = MeasuredCost()
>>> cold.observe('unit', frozenset(), 51.2)                  # base, cold
>>> for n in range(1, 10):
...     cold.observe('unit', frozenset(range(n)), 30.0 + n / 10)
>>> round(cold.estimate('unit', frozenset()), 1)             # its own regime
51.2
>>> round(cold.estimate('unit', frozenset(range(9))), 1)     # the body's
30.9
```

#### central(tier, size)

Seconds for a set of `size` at `tier`, before per-change extras.

The one place the model lives, so [`estimate()`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost.estimate) and
[`pessimistic()`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost.pessimistic) cannot drift apart.

Never below the fastest run ever observed for the tier. An evaluation
that has never taken less than 27 s will not take 0 s, and a floor of
zero is not merely inaccurate: it makes a budget check divide by nothing
and conclude the tier is unlimited.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### estimate(tier, subset)

Central estimate of what evaluating `subset` at `tier` will cost.

```pycon
>>> cost = MeasuredCost(declared={'unit': 10.0}, per_change={'x': -50.0})
>>> cost.estimate('unit', frozenset({'x'}))
0.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### forget(tier)

Drop this tier’s observations, so a caller can re-ingest a log.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### is_measured(tier)

True iff this tier’s estimate comes from observations.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### observe(tier, subset, seconds)

Record one real timing, as a total or a per-stage breakdown.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### pessimistic(tier, subset)

Upper estimate: the central one plus the worst residual ever seen.

With no observations there is no residual to add and this is the central
estimate — the honest position, not an optimistic one: the declared or
unmeasured number is already the only thing known.

Note what this is *not* doing. The cold base check is priced by its own
regime (see [`central()`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost.central)), so it contributes no residual here. What
this carries is the spread *within* a regime, which is the variance no
candidate set predicts. The expensive regime is reserved explicitly by
the scheduler instead of being smuggled in as a hedge.

```pycon
>>> cost = MeasuredCost()
>>> cost.observe('unit', frozenset({'a'}), 45.0)
>>> cost.observe('unit', frozenset({'a'}), 80.0)   # the lockfile moved
>>> round(cost.estimate('unit', frozenset({'a'})), 1)
62.5
>>> round(cost.pessimistic('unit', frozenset({'a'})), 1)
80.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### runs(tier)

How many timings this tier’s estimate rests on.

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

#### summary()

Per-tier view of the model, for a report to print.

Says what the number is *and where it came from*, because an estimate
with no provenance is indistinguishable from a magic constant. This is
the published view of the evidence; the observation list itself is
private, so its shape can change without breaking callers.

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### culpa.cost.Seconds

total seconds, or a per-stage breakdown that is
summed. The mapping form exists so that recording per-stage durations
(i2mint/mergeset#17) lands as *data* rather than as a change to a published
signature — the regime this module infers today is one a breakdown states.

* **Type:**
  What one evaluation cost

alias of [`float`](https://docs.python.org/3/builtins/functions.html#float) | [`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### culpa.cost.UNMEASURED_TIER_SECONDS *= 60.0*

What one evaluation of a tier is assumed to cost when nothing is known about
it — nothing measured, nothing declared. It is the first run of a brand new
tier, and the honest answer is “we do not know yet”.

One minute is chosen to be *wrong in the safe direction*: large enough that a
cost-ordered scheduler puts an unknown tier after every tier it has actually
timed, small enough that a first run still gets scheduled at all. `inf`
would be safer still and would mean no new tier ever runs a first time, which
is not a cost model but a refusal. Override it with one keyword argument.

### culpa.cost.cost_from_log(log, `*`, tier, declared=None, per_change=None, unmeasured_seconds=60.0)

Seed a cost model from an existing evaluation log — the real default.

Every row of the log already carries `subset` and `duration`, so the
price of the tier that produced that log is not a thing anyone needs to
declare: it has been measured, repeatedly, and thrown away. This reads it
back.

`tier` names which tier those rows belong to, because the log itself does
not say — one log holds one tier’s rows by construction
(see mergeset’s `tiers` module).

```pycon
>>> from culpa.base import Outcome, Verdict
>>> rows = [Outcome(frozenset({'a'}), Verdict.PASS, duration=40.0),
...         Outcome(frozenset({'a', 'b', 'c'}), Verdict.FAIL, duration=60.0)]
>>> cost = cost_from_log(rows, tier='unit')
>>> cost.estimate('unit', frozenset({'a', 'b'}))
50.0
```

* **Return type:**
  [`MeasuredCost`](_autosummary/culpa.cost.html.md#culpa.cost.MeasuredCost)

### culpa.cost.set_cost(cost_model, tiers, subset, `*`, pessimistic=False)

What it costs to take `subset` all the way down `tiers`.

The tiers run in order and every one of them runs, so the price of a full
verdict is their sum — which is exactly what makes a cheap first tier worth
having: most sets never reach the second term.

```pycon
>>> cost = MeasuredCost(declared={'unit': 45.0, 'e2e': 300.0})
>>> set_cost(cost, ['unit', 'e2e'], frozenset({'a'}))
345.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)


# _autosummary/culpa.evidence.html.md

# culpa.evidence

What a search that stopped early may still claim about each item.

A search that finishes sorts every item into *kept* or *dropped*. A search cut short by a
budget or an ERROR has items it cannot sort, and saying nothing about them reads as a
verdict. [`Evidence`](_autosummary/culpa.evidence.html.md#culpa.evidence.Evidence) remembers the sets that passed and failed, and sorts the items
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

| [`Evidence`](_autosummary/culpa.evidence.html.md#culpa.evidence.Evidence)([passed, failed, confidence])      | The sets seen passing and failing, whoever ran them.             |
|----------------------------------------------------------------------------------------------|------------------------------------------------------------------|
| [`Verdicts`](_autosummary/culpa.evidence.html.md#culpa.evidence.Verdicts)(kept, dropped, cleared, undecided) | The items, each in exactly one group (see the module docstring). |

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
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]

#### recording_many(evaluate_many)

[`recording()`](_autosummary/culpa.evidence.html.md#culpa.evidence.Evidence.recording), for an oracle that answers a batch of sets.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)

#### sort_items(items, `*`, conflicts=(), parents=None, preference=None)

The [`Verdicts`](_autosummary/culpa.evidence.html.md#culpa.evidence.Verdicts) the runs so far allow.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – Every item in play.
  * **conflicts** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – Sets known to fail, by the search or beforehand.
  * **parents** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`: an item goes with what it needs.
  * **preference** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`object`](https://docs.python.org/3/builtins/functions.html#object)]]) – Sort key of the passing sets, best first, to choose the kept one
    (default: the largest).
* **Return type:**
  [`Verdicts`](_autosummary/culpa.evidence.html.md#culpa.evidence.Verdicts)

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


# _autosummary/culpa.hitting.html.md

# culpa.hitting

Minimal hitting sets, cheapest first: which items to drop so that no conflict is left.

A hitting set touches every conflict, so its complement holds no known conflict. The
search ([`culpa.search`](_autosummary/culpa.search.html.md#module-culpa.search)) proposes the complement of the cheapest one, and asks
again each time it learns a new conflict. Finding the cheapest is a minimum weighted
hitting set (a vertex cover when the conflicts are pairs), which is exponential in the
worst case. Three things keep it usable (i2mint/culpa#10):

- **Components.** Conflicts that share no item, directly or through others, are solved
  apart and the answers combined. Most real conflicts do not overlap.
- **A bound.** Inside a component the partial sets are opened by what they cost plus the
  least that the conflicts they leave must still cost, so few of them are opened.
- **A limit.** After `max_checks` of work, the *order* is given up, not the enumeration: a greedy hitting set comes first, then all the others depth
  first, which opens nothing it does not need. [`HittingSets.in_order`](_autosummary/culpa.hitting.html.md#culpa.hitting.HittingSets.in_order) turns
  `False`.

### Module Attributes

| [`MAX_CHECKS`](_autosummary/culpa.hitting.html.md#culpa.hitting.MAX_CHECKS)   | Work spent before cheapest-first is given up, counted in conflicts checked against a partial set: seconds (more when thousands of conflicts hang together), and some tens of megabytes.   |
|---------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`LEAST_SHARE`](_autosummary/culpa.hitting.html.md#culpa.hitting.LEAST_SHARE)  | The part of `max_checks` that is left to each component, and to each enumeration of a search, once the whole is spent: one over this.                                                     |

### Functions

| [`minimal_hitting_sets`](_autosummary/culpa.hitting.html.md#culpa.hitting.minimal_hitting_sets)(conflicts, \*[, weight, ...])   | Yield each minimal hitting set of `conflicts`, cheapest total weight first.   |
|-------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|

### Classes

| [`HittingSets`](_autosummary/culpa.hitting.html.md#culpa.hitting.HittingSets)(conflicts, \*[, weight, ...])   | The minimal hitting sets of `conflicts`, one at a time: an iterator.   |
|----------------------------------------------------------------------------------------------|------------------------------------------------------------------------|

### *class* culpa.hitting.HittingSets(conflicts, \*, weight=None, max_checks=5000000, on_step=<function HittingSets.<lambda>>)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The minimal hitting sets of `conflicts`, one at a time: an iterator.

`on_step()` is called at each step of the work, which can be long between two
answers: raise in it to stop (a time budget); the iterator is then spent, and ends
without having given every answer. The other arguments are those of
[`minimal_hitting_sets()`](_autosummary/culpa.hitting.html.md#culpa.hitting.minimal_hitting_sets).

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
    first answer is the cheapest. With a limit, use [`HittingSets`](_autosummary/culpa.hitting.html.md#culpa.hitting.HittingSets), which
    says whether the order still holds.
* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/typing.html#typing.Iterator)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

```pycon
>>> hs = minimal_hitting_sets([frozenset({'a', 'b'}), frozenset({'b', 'c'})])
>>> [sorted(h) for h in itertools.islice(hs, 3)]
[['b'], ['a', 'c']]
```


# _autosummary/culpa.localize.html.md

# culpa.localize

### culpa.localize(items, evaluate, \*, strategy='split', evaluate_many=None, p=None, pool_size=None, risk=None, clusters=None, shrink=<function quickxplain>, known_culprits=(), known_conflicts=(), depends_on=None, weight=None, confirm=None, all_conflicts=False, max_runs=None, max_seconds=None, max_checks=5000000, use_cache=True, on_event=None)

Test all `items` together; when that fails, find the culprits and interactions.

* **Parameters:**
  * **items** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – What can be in or out (hashable ids; they are ordered by `str`).
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]) – The oracle, `set -> outcome` (or `set -> bool`, True meaning
    good). Compose tiers with `tiered()`.
  * **strategy** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `'split'` (default), `'conflicts'`, `'two-round'` or
    `'blocks'`; see the module docstring.
  * **evaluate_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]]) – For every strategy but `'split'`: the oracle for a batch of
    sets, `[set, ...] -> [outcome, ...]`, such as
    `culpa.in_threads(evaluate, workers=8)`. Default: `evaluate`, one set
    after the other. The two rounds and the blocks use it (as many blocks as
    its `at_once` says), and the search for interactions
    (see [`culpa.search.find_maximal_good_sets()`](_autosummary/culpa.search.html.md#culpa.search.find_maximal_good_sets), also for what a budget
    does to it). A run nothing can be
    batched with (everything together, the kept set) goes through `evaluate`,
    and `confirm` reruns the culprits one after the other.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Prior probability that an item is broken (`'split'` sizes its pools from
    it); estimated from the culprits found when `None`. `'two-round'` cannot
    estimate it, and assumes [`culpa.rounds.ASSUMED_RATE`](_autosummary/culpa.rounds.html.md#culpa.rounds.ASSUMED_RATE).
  * **pool_size** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]) – How `'split'` and `'blocks'` size their pools when `p` is not
    known:
    `'gallop'` (default: fewer runs when at most about one item in ten is
    broken, a few percent more otherwise), `'estimated'` (the default up
    to 0.0.17), `'zigzag'` (when only a handful are), or a function; see
    [`culpa.pooling`](_autosummary/culpa.pooling.html.md#module-culpa.pooling).
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> probability it is broken`, between 0 and 1 (a
    `ValueError` otherwise). Items at [`culpa.split.ALONE_FROM`](_autosummary/culpa.split.html.md#culpa.split.ALONE_FROM) or above
    are tested alone; the rest are pooled (least risky first by `'split'`), and
    shrinking tries the riskiest first. A per-unit failure history fits as is; scores
    of another scale (a fault-localisation score, lines of code) must be
    calibrated first: [`culpa.spectrum.Spectrum.as_risk()`](_autosummary/culpa.spectrum.html.md#culpa.spectrum.Spectrum.as_risk).
  * **clusters** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]]) – Groups of items that tend to break together (the modules of a package,
    the flags of a feature): `'split'` looks for the failing groups first,
    then inside each. Items in no group stand alone. Not used by the
    `'conflicts'` search, nor with `depends_on`. With loose groups leave
    `p` out; see [`culpa.clusters`](_autosummary/culpa.clusters.html.md#module-culpa.clusters).
  * **shrink** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]]) – How a failing set is shrunk to one minimal failing set:
    [`culpa.search.quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain) (default), `halve_first` (generalised
    binary splitting, as merge queues bisect), `shrink_linear` (one at a time);
    or the name of one in [`culpa.search.SHRINKS`](_autosummary/culpa.search.html.md#culpa.search.SHRINKS).
  * **known_culprits** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]) – Items already known to fail on their own (a cheap per-item
    check, such as compiling each unit alone, found them): free conflicts.
  * **known_conflicts** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – Sets already known to fail together. One with a member that is
    not in `items` cannot fail here, and is left out.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs` (prerequisites): only sets closed
    under it are tested, see [`culpa.prereq`](_autosummary/culpa.prereq.html.md#module-culpa.prereq). What needs a culprit goes with
    it, unrun.
  * **weight** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)], [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> cost of dropping it` (higher means keep it).
  * **confirm** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]) – An oracle that really runs a set again, used to confirm each minimal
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
    overlap (see [`culpa.search.find_maximal_good_sets()`](_autosummary/culpa.search.html.md#culpa.search.find_maximal_good_sets)): no runs, only
    time. `None`: until the cheapest is proven.
  * **use_cache** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Never run the same set twice (default True).
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback.
* **Return type:**
  `Localization`
* **Returns:**
  A `Localization`.


# _autosummary/culpa.picire_backend.html.md

# culpa.picire_backend

An optional `shrink=` backend: delta debugging by [picire](https://github.com/renatahodovan/picire).

Install with `pip install culpa[picire]`. Nothing here imports picire until a shrink is
built, so culpa itself keeps no dependencies. Pick it by name (`shrink="picire"` through
[`culpa.search.SHRINKS`](_autosummary/culpa.search.html.md#culpa.search.SHRINKS)) or build it with options:

```default
from culpa.picire_backend import picire_shrink
find_maximal_good_sets(items, evaluate, shrink=picire_shrink(parallel=True, proc_num=4))
```

picire’s ddmin is 1-minimal like culpa’s own shrinks, but it needs about twice as many
evaluations as [`culpa.search.quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain) when run one at a time (measured on random
32-item worlds: 16.7 runs against 8.1). It pays only when evaluations can run in parallel
and wall-clock time matters more than the number of runs. `parallel=True` uses *threads*,
so `evaluate` must be thread-safe, and the search’s own counters (evaluation count,
budget) are not locked: treat the parallel mode as experimental until culpa guards them.

### Functions

| [`lazy_picire_shrink`](_autosummary/culpa.picire_backend.html.md#culpa.picire_backend.lazy_picire_shrink)(evaluate, candidates, \*)   | The default-options picire shrink, importing picire on first use (the `SHRINKS['picire']` entry).   |
|-------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| [`picire_shrink`](_autosummary/culpa.picire_backend.html.md#culpa.picire_backend.picire_shrink)(\*[, parallel, proc_num])        | A culpa `shrink` function that runs picire's delta debugging.                                       |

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


# _autosummary/culpa.plan.html.md

# culpa.plan

How many runs a localisation will cost, and how big each increment should be.

One idea organises the whole question. Validating `n` items in increments of
`k` (integrate `k`, run the oracle, localise inside the increment if it fails)
is **Dorfman pooling with pool size k**:

- `k = n` is the big bang: integrate everything, test once, bisect on failure;
- `k = 1` is the one-at-a-time strangler: one item, one run;
- anything between is an incremental migration with slices of `k` items.

So “big bang or incremental?” is “which `k`?”, and group testing answers it from
the probability `p` that an item is broken. Expected runs per item:

- one at a time: `1`;
- Dorfman (test the pool, then each member if it failed):
  `1/k + 1 - (1-p)**k` [Dorfman 1943];
- pool then split (each failing pool searched adaptively, see [`split_per_item()`](_autosummary/culpa.plan.html.md#culpa.plan.split_per_item)):
  `min(1, (1 - h(q)) / k + h(p) + p / 2)` with `q = 1 - (1-p)**k`. Pool size
  barely matters once the search is adaptive (the minimum is where `q` is near
  1/2, a few percent below the big bang), so the big bang costs about the fewest
  runs; smaller increments pay for wall-clock time on parallel machines, or when a
  failing increment is localised by testing each member alone (Dorfman), as a
  strangler does;
- pool then bisect with one culprit per pool, both halves run, as fitted to an
  industrial CI system within about four points: `(1 + (1-(1-p)**k) 2 log2 k) / k`
  [Najafi, Rigby & Shang 2019];
- any adaptive scheme needs at least the entropy `h(p) = -p log2 p - (1-p) log2 (1-p)`
  [information-theoretic bound].

Pooling of any kind beats one-at-a-time only while `p < (3 - sqrt 5)/2 ≈ 0.382`
[Ungar 1960]; Dorfman’s own break-even is `1 - 3**(-1/3) ≈ 0.307`, and its best
pool is about `1 + 1/sqrt(p)` [Samuels 1978].

**Tiers move p.** A cheap per-item check that catches a fraction `q` of the broken
items (compiling each unit alone, a unit-level differential test) costs `c` per
item and leaves a residual `p' = p (1 - q)` for the expensive oracle. That is
usually what makes a big bang affordable: [`funnel()`](_autosummary/culpa.plan.html.md#culpa.plan.funnel) prices it.

**Interactions** (items that fail only together) are invisible to per-item checks
and to one-at-a-time testing of isolated items; each costs about `2 log2 n` extra
runs to isolate once integration exposes it (QuickXplain, conflict of size 2).

All functions return *expected* runs from closed forms; [`culpa.sim.measure()`](_autosummary/culpa.sim.html.md#culpa.sim.measure)
measures the package’s own search on random worlds when the closed form’s
assumptions (independent items, one culprit per failing pool) are in doubt.

### Module Attributes

| [`POOLING_CEILING`](_autosummary/culpa.plan.html.md#culpa.plan.POOLING_CEILING)    | No pooling scheme beats one-at-a-time at or above this failure rate (Ungar 1960).   |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`DORFMAN_BREAK_EVEN`](_autosummary/culpa.plan.html.md#culpa.plan.DORFMAN_BREAK_EVEN) | Dorfman two-stage pooling beats one-at-a-time below this rate.                      |
| [`MAX_COPIES`](_autosummary/culpa.plan.html.md#culpa.plan.MAX_COPIES)         | more save next to nothing.                                                          |

### Functions

| [`best_increment`](_autosummary/culpa.plan.html.md#culpa.plan.best_increment)(p, \*[, n, scheme])                | The increment size `k` that minimises expected runs per item (`1` = one at a time).    |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`big_bang_runs`](_autosummary/culpa.plan.html.md#culpa.plan.big_bang_runs)(n, p, \*[, interactions])           | Expected runs to localise everything when all `n` items are integrated at once.        |
| [`dorfman_per_item`](_autosummary/culpa.plan.html.md#culpa.plan.dorfman_per_item)(p, k)                            | Expected runs per item: test pools of `k`, then every member of a failing pool.        |
| [`entropy`](_autosummary/culpa.plan.html.md#culpa.plan.entropy)(p)                                        | Binary entropy in bits: the least expected runs per item any adaptive search needs.    |
| [`funnel`](_autosummary/culpa.plan.html.md#culpa.plan.funnel)(n, p, \*[, run_cost, tiers, interactions]) | Price big bang, increments and one-at-a-time, after optional per-item tiers.           |
| [`schedules`](_autosummary/culpa.plan.html.md#culpa.plan.schedules)(n, p, \*[, machines])                   | Runs against rounds: the ways to localise `n` items, soonest finished first.           |
| [`split_per_item`](_autosummary/culpa.plan.html.md#culpa.plan.split_per_item)(p, k)                              | Expected runs per item to localise pools of `k` by adaptive splitting.                 |
| [`two_round_design`](_autosummary/culpa.plan.html.md#culpa.plan.two_round_design)(n, p)                            | The `(size, copies)` of the pools that take the fewest expected runs for `n` items.    |
| [`two_round_runs`](_autosummary/culpa.plan.html.md#culpa.plan.two_round_runs)(n, p, size, copies)                | The runs of each round: `n` items in `copies` pools of `size`, then what none cleared. |

### Classes

| [`Option`](_autosummary/culpa.plan.html.md#culpa.plan.Option)(name, increment, oracle_runs, cost[, ...])   | One way to validate the items, priced.                                |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------|
| [`Plan`](_autosummary/culpa.plan.html.md#culpa.plan.Plan)(n, p, residual_p, options)                     | The options compared, cheapest first, and why.                        |
| [`Schedule`](_autosummary/culpa.plan.html.md#culpa.plan.Schedule)(name, strategy, runs, rounds, waits)       | One way to localise everything: what it costs, and how long it takes. |
| [`Tier`](_autosummary/culpa.plan.html.md#culpa.plan.Tier)(name, cost, catch[, false_failures])           | A per-item check run before the expensive oracle.                     |

### culpa.plan.DORFMAN_BREAK_EVEN *= 0.30663872564936523*

Dorfman two-stage pooling beats one-at-a-time below this rate.

### culpa.plan.MAX_COPIES *= 4*

more save next to nothing.

* **Type:**
  Pools an item is put in at most, by [`two_round_design()`](_autosummary/culpa.plan.html.md#culpa.plan.two_round_design)

### *class* culpa.plan.Option(name, increment, oracle_runs, cost, notes=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One way to validate the items, priced.

### culpa.plan.POOLING_CEILING *= 0.3819660112501051*

No pooling scheme beats one-at-a-time at or above this failure rate (Ungar 1960).

### *class* culpa.plan.Plan(n, p, residual_p, options)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The options compared, cheapest first, and why.

#### *property* best *: [Option](_autosummary/culpa.plan.html.md#culpa.plan.Option)*

The cheapest option.

#### table()

The options as a small text table.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *class* culpa.plan.Schedule(name, strategy, runs, rounds, waits)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One way to localise everything: what it costs, and how long it takes.

#### rounds *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Batches started one after the other.

#### runs *: [float](https://docs.python.org/3/builtins/functions.html#float)*

Expected oracle runs, all machines together.

#### strategy *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The `strategy` of `culpa.localize.localize()` that does it, if one does.

#### waits *: [float](https://docs.python.org/3/builtins/functions.html#float)*

a round of more runs than machines takes several.

* **Type:**
  Wall-clock time, in runs

### *class* culpa.plan.Tier(name, cost, catch, false_failures=0.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A per-item check run before the expensive oracle.

`cost`: one item’s check, in the same unit as the oracle’s run cost.
`catch`: the fraction of broken items it detects (its sensitivity).
`false_failures`: the fraction of good items it fails all the same (a check
stricter than the oracle). 0, the default, is a sound check: what it fails is
broken, and costs no run. Otherwise [`funnel()`](_autosummary/culpa.plan.html.md#culpa.plan.funnel) prices one more search, with
the oracle, of what this tier failed (and every sound tier passed), so that the
good items among it are kept.

### culpa.plan.best_increment(p, `*`, n=None, scheme='dorfman')

The increment size `k` that minimises expected runs per item (`1` = one at a time).

```pycon
>>> [best_increment(p, scheme='dorfman') for p in (0.001, 0.01, 0.05, 0.2, 0.4)]
[32, 11, 5, 3, 1]
>>> best_increment(0.0001, n=500, scheme='dorfman')
101
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.plan.big_bang_runs(n, p, `*`, interactions=0.0)

Expected runs to localise everything when all `n` items are integrated at once.

The `k = n` case of [`split_per_item()`](_autosummary/culpa.plan.html.md#culpa.plan.split_per_item), plus about `2 log2 n` runs for
each expected interaction (QuickXplain on a conflict of two), and one final run of
the kept set as a whole.

```pycon
>>> round(big_bang_runs(200, 0.1), 1)
105.8
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.dorfman_per_item(p, k)

Expected runs per item: test pools of `k`, then every member of a failing pool.

```pycon
>>> round(dorfman_per_item(0.01, 11), 3)
0.196
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.entropy(p)

Binary entropy in bits: the least expected runs per item any adaptive search needs.

```pycon
>>> round(entropy(0.5), 3), round(entropy(0.01), 4)
(1.0, 0.0808)
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.funnel(n, p, `*`, run_cost=1.0, tiers=(), interactions=0.0)

Price big bang, increments and one-at-a-time, after optional per-item tiers.

Three options, after the tiers have lowered `p` to its residual:

- **big bang, then localise**: everything at once, localised by adaptive
  splitting ([`big_bang_runs()`](_autosummary/culpa.plan.html.md#culpa.plan.big_bang_runs), what `culpa.localize.localize()` does);
- **increments of k**: slices of `k` items, a failing slice localised by
  testing each member alone (Dorfman), at the best `k`. This is the strangler
  with slices; it costs more runs than the big bang but fewer than one at a
  time, and it is what to do when a run cannot be made of an arbitrary subset;
- **one at a time**: `n` runs.

A tier with `false_failures` adds runs to the big bang and to the increments:
what such a tier failed and every sound tier passed is searched again with the
oracle, apart from the rest, so that the good items among it are kept. The big
bang searches it adaptively (`localize(failed, evaluate, p=their_share)`),
the increments by Dorfman pooling, each one at a time when that is cheaper.
Any rate above 0 costs at least one run more for each broken item the tier
catches, since those are run again too, and more as the good items it fails
pile up. Such a tier is still worth having
while its `n` checks, plus `run_cost` for each run of the second search,
cost less than `run_cost` for each run it saves; compare the plans with and
without it:

```pycon
>>> lint = Tier('lint', cost=0.5, catch=0.9, false_failures=0.05)
>>> with_lint = funnel(200, 0.05, run_cost=60, tiers=[lint])
>>> round(with_lint.best.oracle_runs), round(with_lint.best.cost)
(29, 1848)
>>> without = funnel(200, 0.05, run_cost=60)
>>> round(without.best.oracle_runs), round(without.best.cost)
(64, 3857)
```

* **Parameters:**
  * **n** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Items to validate (modules, changes).
  * **p** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Probability that an item is broken before any check.
  * **run_cost** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Cost of one run of the expensive oracle (minutes, euros: any unit).
  * **tiers** ([`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`Tier`](_autosummary/culpa.plan.html.md#culpa.plan.Tier)]) – Cheap per-item checks run first, each lowering the residual `p`.
    What a tier fails costs no run unless it has `false_failures`.
  * **interactions** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Expected number of pairs that fail only together.
* **Return type:**
  [`Plan`](_autosummary/culpa.plan.html.md#culpa.plan.Plan)

```pycon
>>> plan = funnel(500, 0.45, run_cost=60, tiers=[Tier('compile', 0.05, 0.9)])
>>> plan.best.name, round(plan.residual_p, 3)
('big bang, then localise', 0.045)
>>> funnel(500, 0.45, run_cost=60).best.name
'one at a time'
>>> [funnel(200, p).best.name for p in (0.9, 1.0)]
['one at a time', 'one at a time']
```

### culpa.plan.schedules(n, p, `*`, machines=None)

Runs against rounds: the ways to localise `n` items, soonest finished first.

Each starts with one run of everything; when that fails, each ends with one of what is
kept. In between:

- **split**: one run after the other, the fewest runs (`strategy='split'`);
- **two rounds**: pools, then single items (`strategy='two-round'`);
- **one at a time**: every item alone, all in one round.

`machines`: how many runs go at the same time (`None`: as many as asked for).

```pycon
>>> for s in schedules(200, 0.02, machines=16):
...     print(f"{s.name:<14}{s.runs:>6.0f} runs{s.waits:>5.0f} waits")
two rounds        45 runs    6 waits
one at a time    198 runs   15 waits
split             32 runs   32 waits
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Schedule`](_autosummary/culpa.plan.html.md#culpa.plan.Schedule)]

### culpa.plan.split_per_item(p, k)

Expected runs per item to localise pools of `k` by adaptive splitting.

Information accounting: the `k` items carry `k h(p)` bits; the pool’s own
run yields `h(q)` of them (`q = 1 - (1-p)**k`, the chance the pool fails);
the search inside a failing pool needs the rest, plus a confirming run for each
culprit the halving only deduced (about half of them). Per item:
`(1 - h(q)) / k + h(p) + p / 2`. Pool size barely matters once
the search is adaptive (it is smallest where `q = 1/2`, Hwang’s choice of pool),
and [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) measures within a few percent of it on
random worlds (`n = 200`, `p` from 0.005 to 0.3).

```pycon
>>> round(split_per_item(0.1, 200), 3)
0.524
>>> split_per_item(0.9, 200)     # above the ceiling: no better than one at a time
1.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.plan.two_round_design(n, p)

The `(size, copies)` of the pools that take the fewest expected runs for `n` items.

`(1, 1)`, every item alone, when no pool pays.

```pycon
>>> [two_round_design(500, p) for p in (0.005, 0.02, 0.1, 0.4)]
[(72, 4), (30, 4), (7, 2), (1, 1)]
```

* **Return type:**
  [`Tuple`](https://docs.python.org/3/library/typing.html#typing.Tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.plan.two_round_runs(n, p, size, copies)

The runs of each round: `n` items in `copies` pools of `size`, then what none cleared.

The second is an expectation: the `d` broken items, and each healthy one whose every
pool holds a broken one, averaged over `d`. (The pools of an item are unlucky
together when `d` happens to be high, so the average rate alone is too hopeful.)

```pycon
>>> [round(runs, 1) for runs in two_round_runs(200, 0.02, 25, 3)]
[24, 20.2]
```

* **Return type:**
  [`Tuple`](https://docs.python.org/3/library/typing.html#typing.Tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`float`](https://docs.python.org/3/builtins/functions.html#float)]


# _autosummary/culpa.pooling.html.md

# culpa.pooling

How big the next pool should be: the strategy generalised binary splitting is given.

Splitting tests a pool, clears it when it passes, and halves it when it fails. The one
free choice is the pool’s size, and the best size depends on how many items are broken,
which nobody knows beforehand. A **pool-size rule** makes that choice from what has been
seen so far: any `PoolState -> int` is one (the answer is clamped to the items left).

- [`estimated()`](_autosummary/culpa.pooling.html.md#culpa.pooling.estimated): Hwang’s size for the rate of broken items estimated so far (a
  Laplace estimate). It assumes the worst at first, so it starts with single items.
- [`zigzag()`](_autosummary/culpa.pooling.html.md#culpa.pooling.zigzag): no estimate at all. Double the pool after a pass, halve it after a
  failure, starting from a quarter of the items [Cheng, Du & Xu 2014, simplified].
- [`gallop()`](_autosummary/culpa.pooling.html.md#culpa.pooling.gallop) (the default, [`DEFAULT_POOL_SIZE`](_autosummary/culpa.pooling.html.md#culpa.pooling.DEFAULT_POOL_SIZE)): start from an eighth of the
  items and double until a pool fails, then estimate as [`estimated()`](_autosummary/culpa.pooling.html.md#culpa.pooling.estimated) does.

Which one, when items break independently of each other: `gallop` when little is
expected to be broken (up to about one item in ten), and it costs at most a few percent
more when much is; `zigzag` when it is a handful of items at most, whatever the total;
`estimated` when much is known to be broken; and the known rate (`p=`) when there
is one. When the broken items are *neighbours* in the order they
are pooled (one package of modules sorted by name), an overall rate describes neither the
broken stretch nor the healthy rest, and `zigzag`, which follows the last few pools,
is the cheapest: about 12% fewer runs for three in a row, half for twenty in 200.

Neither [`zigzag()`](_autosummary/culpa.pooling.html.md#culpa.pooling.zigzag) nor [`gallop()`](_autosummary/culpa.pooling.html.md#culpa.pooling.gallop) carries the proven worst-case bound of the
published competitive algorithms, whose rules are more involved.

```pycon
>>> state = PoolState(total=64, remaining=64)
>>> estimated(state), zigzag(state), gallop(state)
(1, 16, 8)
```

### Module Attributes

| [`ZIGZAG_HALVINGS`](_autosummary/culpa.pooling.html.md#culpa.pooling.ZIGZAG_HALVINGS)   | the whole set, halved this many times.                         |
|--------------------------------------------------------------------|----------------------------------------------------------------|
| [`PoolSize`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolSize)          | what is known so far in, the size of the next pool out.        |
| [`POOL_SIZES`](_autosummary/culpa.pooling.html.md#culpa.pooling.POOL_SIZES)        | The pool-size rules, by the name a CLI or a config gives them. |
| [`DEFAULT_POOL_SIZE`](_autosummary/culpa.pooling.html.md#culpa.pooling.DEFAULT_POOL_SIZE) | The rule used when neither `pool_size` nor `p` is given.       |

### Functions

| [`as_pool_size`](_autosummary/culpa.pooling.html.md#culpa.pooling.as_pool_size)([pool_size, p])   | The rule meant by `pool_size` (a name of [`POOL_SIZES`](_autosummary/culpa.pooling.html.md#culpa.pooling.POOL_SIZES), or a rule) and `p`.   |
|---------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| [`at_rate`](_autosummary/culpa.pooling.html.md#culpa.pooling.at_rate)(p)                     | Hwang's pool size when each item is broken with the known probability `p`.                                                  |
| [`estimated`](_autosummary/culpa.pooling.html.md#culpa.pooling.estimated)(state)               | Hwang's pool size for the rate of broken items seen so far (Laplace's estimate).                                            |
| [`gallop`](_autosummary/culpa.pooling.html.md#culpa.pooling.gallop)(state)                  | Double from a coarse start until a pool fails, then [`estimated()`](_autosummary/culpa.pooling.html.md#culpa.pooling.estimated).           |
| [`next_pool_size`](_autosummary/culpa.pooling.html.md#culpa.pooling.next_pool_size)(rule, state)    | The size `rule` gives, as a whole number between 1 and the items left.                                                      |
| [`zigzag`](_autosummary/culpa.pooling.html.md#culpa.pooling.zigzag)(state)                  | Twice the last pool after a pass, half of it after a failure; no estimate.                                                  |

### Classes

| [`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)(total, remaining[, culprits, failures])   | What the splitting knows when it sizes its next pool.   |
|------------------------------------------------------------------------------------------------------|---------------------------------------------------------|

### culpa.pooling.DEFAULT_POOL_SIZE *= 'gallop'*

The rule used when neither `pool_size` nor `p` is given. Little broken is the
usual case, where `gallop` saves runs; `'estimated'` was the default up to 0.0.17.

### culpa.pooling.POOL_SIZES *: [Dict](https://docs.python.org/3/library/typing.html#typing.Dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/typing.html#typing.Callable)[[[PoolState](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [int](https://docs.python.org/3/builtins/functions.html#int)]]* *= {'estimated': <function estimated>, 'gallop': <function gallop>, 'zigzag': <function zigzag>}*

The pool-size rules, by the name a CLI or a config gives them.

### culpa.pooling.PoolSize

what is known so far in, the size of the next pool out.

* **Type:**
  A pool-size rule

alias of `Callable`[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### *class* culpa.pooling.PoolState(total, remaining, culprits=0, failures=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the splitting knows when it sizes its next pool.

Items tested alone for their risk are not pooled, and are counted nowhere here.

#### culprits *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 0*

How many of the items no longer left are culprits. The others passed in some
pool, or belong to a failing pool no single item explains.

#### failures *: [Tuple](https://docs.python.org/3/library/typing.html#typing.Tuple)[[bool](https://docs.python.org/3/builtins/functions.html#bool), ...]* *= ()*

did each one fail?

* **Type:**
  The pools so far, oldest first

#### *property* settled *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Items no longer left to pool.

#### total *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Items there were to pool at the start, and how many are left.

### culpa.pooling.ZIGZAG_HALVINGS *= 2*

the whole set, halved this many times.
The set is only split once it failed as a whole, so testing it again says nothing.

* **Type:**
  Where [`zigzag()`](_autosummary/culpa.pooling.html.md#culpa.pooling.zigzag) and [`gallop()`](_autosummary/culpa.pooling.html.md#culpa.pooling.gallop) start

### culpa.pooling.as_pool_size(pool_size=None, `*`, p=None)

The rule meant by `pool_size` (a name of [`POOL_SIZES`](_autosummary/culpa.pooling.html.md#culpa.pooling.POOL_SIZES), or a rule) and `p`.

```pycon
>>> as_pool_size() is gallop, as_pool_size('estimated') is estimated
(True, True)
>>> as_pool_size('zigzag', p=0.1)
Traceback (most recent call last):
...
ValueError: Give p (pools are sized for that rate) or pool_size, not both.
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.pooling.at_rate(p)

Hwang’s pool size when each item is broken with the known probability `p`.

```pycon
>>> at_rate(0.1)(PoolState(total=100, remaining=100))
8
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.pooling.estimated(state)

Hwang’s pool size for the rate of broken items seen so far (Laplace’s estimate).

```pycon
>>> estimated(PoolState(total=100, remaining=80, culprits=1))
8
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.pooling.gallop(state)

Double from a coarse start until a pool fails, then [`estimated()`](_autosummary/culpa.pooling.html.md#culpa.pooling.estimated).

```pycon
>>> [gallop(PoolState(64, 64, failures=f)) for f in [(), (False,), (False, False)]]
[8, 16, 32]
>>> gallop(PoolState(64, 40, culprits=1, failures=(False, False, True)))
8
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.pooling.next_pool_size(rule, state)

The size `rule` gives, as a whole number between 1 and the items left.

```pycon
>>> next_pool_size(lambda state: 7.9, PoolState(total=10, remaining=5))
5
>>> next_pool_size(lambda state: None, PoolState(total=10, remaining=5))
Traceback (most recent call last):
...
ValueError: The pool_size rule <lambda> answered None, not a number of items.
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.pooling.zigzag(state)

Twice the last pool after a pass, half of it after a failure; no estimate.

```pycon
>>> [zigzag(PoolState(64, 64, failures=f)) for f in [(), (False,), (True, True)]]
[16, 32, 4]
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)


# _autosummary/culpa.prereq.html.md

# culpa.prereq

Stacked changes: when the candidates are not independent.

A pull request opened against another pull request’s branch already *contains*
it. That single fact breaks the assumption that any subset of the candidates is
a meaningful thing to evaluate, and it breaks it in three places at once:

- **Validity.** Asking for `{616}` when 616 is stacked on 604 on 587 really
  means `{587, 604, 616}`. A valid set must be **downward-closed** under the
  parent relation. Note “downward-closed in a forest”, not “a prefix of a
  chain”: stacks branch, so two changes can be siblings on the same parent.
- **Cost.** Merging a stack’s tip brings every ancestor with it, so merging the
  ancestors explicitly is wasted work and can perturb merge order. Reduce a set
  to its **tips** before merging.
- **Weight.** Dropping a change drops its whole descendant cone. Weighting
  changes independently lets a hitting set cheerfully discard thousands of lines
  while believing it discarded one small PR.

Discovering the relation is the host (mergeset’s `sources.detect_stacks` for pull requests); acting on it
is here. The dependency map is always `child -> parent`.

### Module Attributes

| [`Dependencies`](_autosummary/culpa.prereq.html.md#culpa.prereq.Dependencies)   | `child -> parent`.   |
|-----------------------------------------------------------------|----------------------|

### Functions

| [`ancestors`](_autosummary/culpa.prereq.html.md#culpa.prereq.ancestors)(change, parents)             | Every change `change` is stacked on, transitively.                              |
|-----------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`close_down`](_autosummary/culpa.prereq.html.md#culpa.prereq.close_down)(subset, parents)            | Add every ancestor, so the set becomes a valid thing to ask for.                |
| [`close_up`](_autosummary/culpa.prereq.html.md#culpa.prereq.close_up)(subset, parents)              | Add every descendant — what dropping these changes actually costs.              |
| [`cone_weights`](_autosummary/culpa.prereq.html.md#culpa.prereq.cone_weights)(weights, parents)         | Re-weight each change by the cost of dropping its whole descendant cone.        |
| [`count_closed_subsets`](_autosummary/culpa.prereq.html.md#culpa.prereq.count_closed_subsets)(parents, changes) | How many downward-closed subsets exist — the size of the real search space.     |
| [`descendants`](_autosummary/culpa.prereq.html.md#culpa.prereq.descendants)(change, parents)           | Every change stacked on `change`, transitively — its *cone*.                    |
| [`edges_within`](_autosummary/culpa.prereq.html.md#culpa.prereq.edges_within)(parents, items)           | The edges of `parents` with both ends in `items`.                               |
| [`largest_closed_subset`](_autosummary/culpa.prereq.html.md#culpa.prereq.largest_closed_subset)(subset, parents) | Drop members whose ancestors are missing — the set you can actually merge.      |
| [`prerequisites_first`](_autosummary/culpa.prereq.html.md#culpa.prereq.prerequisites_first)(items, parents)    | `items` in their order, except that each comes after the ones it is stacked on. |
| [`stack_roots`](_autosummary/culpa.prereq.html.md#culpa.prereq.stack_roots)(parents, changes)          | Group changes into stacks (connected components of the parent relation).        |
| [`tips`](_autosummary/culpa.prereq.html.md#culpa.prereq.tips)(subset, parents)                  | The members of `subset` that nothing else in `subset` is stacked on.            |

### culpa.prereq.Dependencies

`child -> parent`. A change absent from the mapping has no parent.

alias of [`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]

### culpa.prereq.ancestors(change, parents)

Every change `change` is stacked on, transitively.

```pycon
>>> set_key(ancestors('c', {'c': 'b', 'b': 'a'}))
('a', 'b')
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.prereq.close_down(subset, parents)

Add every ancestor, so the set becomes a valid thing to ask for.

```pycon
>>> set_key(close_down({'c'}, {'c': 'b', 'b': 'a'}))
('a', 'b', 'c')
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.prereq.close_up(subset, parents)

Add every descendant — what dropping these changes actually costs.

```pycon
>>> set_key(close_up({'a'}, {'c': 'b', 'b': 'a'}))
('a', 'b', 'c')
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.prereq.cone_weights(weights, parents)

Re-weight each change by the cost of dropping its whole descendant cone.

Dropping a stack’s root drops the stack. The hitting set has to know that,
or it will pick the “cheapest” change and take eight thousand lines with it.

```pycon
>>> cone_weights({'a': 1.0, 'b': 2.0}, {'b': 'a'})
{'a': 3.0, 'b': 2.0}
```

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

### culpa.prereq.count_closed_subsets(parents, changes)

How many downward-closed subsets exist — the size of the real search space.

Worth reporting: on a 15-change forest of four stacks this is 576 rather
than 32768, which is the difference between “enumerate carefully” and
“hopeless”.

```pycon
>>> count_closed_subsets({'b': 'a'}, ['a', 'b'])
3
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.prereq.descendants(change, parents)

Every change stacked on `change`, transitively — its *cone*.

```pycon
>>> set_key(descendants('a', {'c': 'b', 'b': 'a', 'd': 'a'}))
('b', 'c', 'd')
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.prereq.edges_within(parents, items)

The edges of `parents` with both ends in `items`.

```pycon
>>> edges_within({'c': 'b', 'b': 'a'}, 'bc')
{'c': 'b'}
```

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]

### culpa.prereq.largest_closed_subset(subset, parents)

Drop members whose ancestors are missing — the set you can actually merge.

This is the *other* way to make a set valid, and it is the one the solver
needs: when the search decides to drop a parent, the descendants have to go
too, and no amount of wanting them back changes that.

```pycon
>>> set_key(largest_closed_subset({'b', 'c'}, {'c': 'b', 'b': 'a'}))
()
>>> set_key(largest_closed_subset({'a', 'b', 'd'}, {'c': 'b', 'b': 'a'}))
('a', 'b', 'd')
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### culpa.prereq.prerequisites_first(items, parents)

`items` in their order, except that each comes after the ones it is stacked on.

So every prefix is closed under the parent relation, seen within `items`.

```pycon
>>> prerequisites_first('dcab', {'c': 'b', 'b': 'a'})
['d', 'a', 'b', 'c']
>>> prerequisites_first([None, 'b', 'a'], {'b': 'a'})  # None is an item like any other
[None, 'a', 'b']
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]

### culpa.prereq.stack_roots(parents, changes)

Group changes into stacks (connected components of the parent relation).

```pycon
>>> [set_key(g) for g in stack_roots({'b': 'a', 'd': 'c'}, 'abcde')]
[('a', 'b'), ('c', 'd'), ('e',)]
```

* **Return type:**
  [`List`](https://docs.python.org/3/library/typing.html#typing.List)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]

### culpa.prereq.tips(subset, parents)

The members of `subset` that nothing else in `subset` is stacked on.

Merging these brings the rest along for free.

```pycon
>>> set_key(tips({'a', 'b', 'c'}, {'c': 'b', 'b': 'a'}))
('c',)
>>> set_key(tips({'a', 'b', 'd'}, {'b': 'a', 'd': 'a'}))
('b', 'd')
```

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)


# _autosummary/culpa.rounds.html.md

# culpa.rounds

Many runs at once: find the culprits in two rounds, when machines are idle.

[`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits) spends the fewest runs, but each run waits for the one
before it. With several machines the wait matters more than the count. A **round** is a
batch of runs started together, and [`split_in_two_rounds()`](_autosummary/culpa.rounds.html.md#culpa.rounds.split_in_two_rounds) needs two:

1. **Pools**: every item goes into a few pools, each shuffled differently. One pool that
   passes clears all its members.
2. **Singles**: every item that no passing pool cleared is run alone.

This is conservative two-stage group testing: every culprit was seen failing on its own,
so nothing is only deduced. With one pool per item it is Dorfman’s scheme; with two to
four it needs fewer runs when few items are broken
([`culpa.plan.two_round_design()`](_autosummary/culpa.plan.html.md#culpa.plan.two_round_design) chooses).

The seam is `evaluate_many`: a list of sets in, their outcomes out, in the same order.
[`in_threads()`](_autosummary/culpa.rounds.html.md#culpa.rounds.in_threads) makes one from an ordinary oracle; a CI that takes many jobs at once is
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

| [`ASSUMED_RATE`](_autosummary/culpa.rounds.html.md#culpa.rounds.ASSUMED_RATE)   | The rate of broken items the pools are sized for when nobody gives one.   |
|-----------------------------------------------------------------|---------------------------------------------------------------------------|

### Functions

| [`in_threads`](_autosummary/culpa.rounds.html.md#culpa.rounds.in_threads)(evaluate, \*, workers)               | `evaluate` as a batch oracle that runs up to `workers` sets at the same time.                                                                                                                 |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`one_by_one`](_autosummary/culpa.rounds.html.md#culpa.rounds.one_by_one)(evaluate)                            | `evaluate` as a batch oracle that runs the sets in turn: the default, no faster.                                                                                                              |
| [`shuffled_pools`](_autosummary/culpa.rounds.html.md#culpa.rounds.shuffled_pools)(items, \*, size, copies[, seed]) | Pools of at most `size`, with every item in `copies` of them.                                                                                                                                 |
| [`split_in_two_rounds`](_autosummary/culpa.rounds.html.md#culpa.rounds.split_in_two_rounds)(items, evaluate_many, \*)   | Find the items of `items` that fail on their own, in two rounds of runs.                                                                                                                      |
| [`two_round_split`](_autosummary/culpa.rounds.html.md#culpa.rounds.two_round_split)(items, evaluate, \*[, ...])     | [`split_in_two_rounds()`](_autosummary/culpa.rounds.html.md#culpa.rounds.split_in_two_rounds), called like [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits). |

### culpa.rounds.ASSUMED_RATE *= 0.02*

The rate of broken items the pools are sized for when nobody gives one.

### culpa.rounds.in_threads(evaluate, `*`, workers)

`evaluate` as a batch oracle that runs up to `workers` sets at the same time.

`evaluate` must be safe to call from several threads: each call needs its own
working copy of whatever it integrates the items into. What a
`culpa.tiered()` oracle remembers of its tiers is kept (`failed_early`).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]

### culpa.rounds.one_by_one(evaluate)

`evaluate` as a batch oracle that runs the sets in turn: the default, no faster.

[`split_in_two_rounds()`](_autosummary/culpa.rounds.html.md#culpa.rounds.split_in_two_rounds) gives it one set at a time, so that a budget in seconds is
looked at before each run, and each run counts as a round.

```pycon
>>> from culpa.base import as_oracle
>>> many = one_by_one(as_oracle(lambda s: 'b' not in s))
>>> [outcome.verdict.value for outcome in many([frozenset('a'), frozenset('ab')])]
['pass', 'fail']
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]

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
  * **evaluate_many** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]) – The batch oracle: `[set, ...] -> [outcome, ...]`.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Prior probability that an item is broken; it sizes the pools
    ([`ASSUMED_RATE`](_autosummary/culpa.rounds.html.md#culpa.rounds.ASSUMED_RATE) when `None`). A wrong rate costs runs, never a
    wrong answer.
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> probability it is broken`. Items at
    [`culpa.split.ALONE_FROM`](_autosummary/culpa.split.html.md#culpa.split.ALONE_FROM) or above are run alone in the first round.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`. A set is run with everything it
    needs, and an item that needs a culprit goes to `Split.blocked`.
  * **confirm_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]]) – A batch oracle that really runs a set again (for flaky ones): a
    third round, in which each culprit must fail once more to be believed.
  * **max_runs** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budget. A round that would pass it is cut short, and is the last.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budget, looked at before each batch (a batch is not interrupted).
  * **seed** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Which shuffle the pools are drawn with.
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback: `'round'` (how many
    sets) before each round, `'split_run'` for each of its runs, then `'culprit'` and
    `'unexplained'`.
* **Return type:**
  [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)
* **Returns:**
  A [`culpa.split.Split`](_autosummary/culpa.split.html.md#culpa.split.Split), with its `rounds` counted. A failing set that no
  single item explains is in `unexplained`, for [`culpa.search`](_autosummary/culpa.search.html.md#module-culpa.search) to shrink.

```pycon
>>> from culpa.base import as_oracle
>>> pair = {'a', 'b'}                     # fail only together
>>> many = one_by_one(as_oracle(lambda s: not (pair <= s or 'g' in s)))
>>> s = split_in_two_rounds('abcdefgh', many, p=0.1)
>>> s.culprits, [set_key(u) for u in s.unexplained]
(['g'], [('a', 'b', 'c', 'd')])
```

### culpa.rounds.two_round_split(items, evaluate, `*`, evaluate_many=None, p=None, risk=None, depends_on=None, suspects=None, confirm=None, max_runs=None, max_seconds=None, seed=0, on_event=None)

[`split_in_two_rounds()`](_autosummary/culpa.rounds.html.md#culpa.rounds.split_in_two_rounds), called like [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits).

So it can be the `split=` of [`culpa.search.find_maximal_good_sets()`](_autosummary/culpa.search.html.md#culpa.search.find_maximal_good_sets), which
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
  [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)


# _autosummary/culpa.search.html.md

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
`evaluate(subset) -> outcome` (anything with a `verdict`, see [`culpa.base`](_autosummary/culpa.base.html.md#module-culpa.base)),
which is why it is testable without a repository, a build or a test suite.

Extracted from `mergeset.solve` (i2mint/mergeset), whose issue numbers the
docstrings below still cite as the record of why each choice was made.

### Module Attributes

| [`SHRINKS`](_autosummary/culpa.search.html.md#culpa.search.SHRINKS)   | The conflict-shrinking strategies, by the name a CLI or a config gives them.   |
|------------------------------------------------------------|--------------------------------------------------------------------------------|

### Functions

| [`combine_components`](_autosummary/culpa.search.html.md#culpa.search.combine_components)(per_component)              | Cartesian-combine per-component maximal sets into global ones.                       |
|-------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`confirm_conflict`](_autosummary/culpa.search.html.md#culpa.search.confirm_conflict)(conflict, candidate, \*, ...) | `conflict` if it fails again when run for real, else what to record.                 |
| [`find_maximal_good_sets`](_autosummary/culpa.search.html.md#culpa.search.find_maximal_good_sets)(changes, evaluate, \*)  | Enumerate maximal good subsets of `changes`, cheapest-dropped first.                 |
| [`halve_first`](_autosummary/culpa.search.html.md#culpa.search.halve_first)(evaluate, candidates, \*[, ...])   | Shrink a known-bad set by halving; QuickXplain only for a failure across the halves. |
| [`independent_components`](_autosummary/culpa.search.html.md#culpa.search.independent_components)(changes, files_of)      | Split changes into groups that cannot possibly interact via files.                   |
| [`ordered`](_autosummary/culpa.search.html.md#culpa.search.ordered)(shrink, key, \*[, depends_on])         | `shrink` with its candidates sorted by `key` first: the order seam.                  |
| [`quickxplain`](_autosummary/culpa.search.html.md#culpa.search.quickxplain)(evaluate, candidates, \*[, ...])   | Shrink a known-bad set to one minimal conflict, in O(k log n) evaluations.           |
| [`shrink_linear`](_autosummary/culpa.search.html.md#culpa.search.shrink_linear)(evaluate, candidates, \*[, ...]) | One-at-a-time conflict shrinking: `n` evaluations, dead simple.                      |

### Classes

| [`SearchState`](_autosummary/culpa.search.html.md#culpa.search.SearchState)([conflicts, maximal_good_sets, ...])   | Everything the search accumulated.   |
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
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]) – The (cached, log-backed) oracle: a set in, an outcome or a plain
    `True`/`False` out.
  * **evaluate_many** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Sequence`](https://docs.python.org/3/library/typing.html#typing.Sequence)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]]) – The same oracle for a batch of sets, `[set, ...] -> [outcome,
    ...]`, for machines that are idle (`culpa.in_threads(evaluate,
    workers=8)`). A failure is then shrunk with the sets it may need next run
    together ([`culpa.ahead`](_autosummary/culpa.ahead.html.md#module-culpa.ahead)): the same conflict, for fewer waits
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
    run, but for [`shrink_linear()`](_autosummary/culpa.search.html.md#culpa.search.shrink_linear) on many hundreds of changes: minutes in all.
  * **at_once** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – The most sets in one batch. Default: what `evaluate_many.at_once` says
    (`in_threads` says its `workers`), else [`culpa.ahead.AT_ONCE`](_autosummary/culpa.ahead.html.md#culpa.ahead.AT_ONCE).
  * **known_conflicts** ([`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – Conflicts already known for free — e.g. textual
    `git merge-tree` conflicts and singletons whose own CI is red.
    These cost zero evaluations and prune enormously.
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `child -> parent` for stacked changes. When given, only
    downward-closed sets are ever proposed (a change is never evaluated
    without the changes it is built on) and dropping a change implicitly
    drops everything stacked on it. See [`culpa.prereq`](_autosummary/culpa.prereq.html.md#module-culpa.prereq).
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
    conflicts, to try the cheapest first ([`culpa.hitting`](_autosummary/culpa.hitting.html.md#module-culpa.hitting)); past it, a cheap
    one is tried and `cheapest_proven` is `False`. `None`: no limit.
  * **shrink** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]) – Conflict-minimization strategy ([`quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain) by default).
  * **suspects** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Outcome`](_autosummary/culpa.base.html.md#culpa.base.Outcome), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]]) – `(failed evaluation, the set) -> the changes it implicates`.
    Lets the search shrink within the implicated changes instead of
    halving the whole set. A wrong hint costs one wasted check and then
    falls back. An outcome’s own `suspects` attribute, when
    present, is tried first.
  * **narrow** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`Outcome`](_autosummary/culpa.base.html.md#culpa.base.Outcome), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]]]) – `(failed evaluation, the set) -> a cheaper oracle, or None`.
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
  * **confirm** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]) – An oracle that really runs the set (never answered from the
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
  * **split** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)]]) – How to look for several broken changes at once:
    [`culpa.split.split_culprits()`](_autosummary/culpa.split.html.md#culpa.split.split_culprits), a `partial` of it with another
    `pool_size=`, or any function that takes the items, the oracle, and
    `depends_on`, `suspects`, `confirm`, `max_runs`, `max_seconds` and
    `on_event` by name, and returns a [`culpa.split.Split`](_autosummary/culpa.split.html.md#culpa.split.Split). The first failure after
    `split_after` changes were found failing on their own is split, once, and
    what is left is searched as usual. A failure that `suspects` or `narrow`
    has a clue for is not: following the clue is cheaper (unless a narrowed
    check could not be run). A splitter whose signature names `evaluate_many`
    ([`culpa.rounds.two_round_split()`](_autosummary/culpa.rounds.html.md#culpa.rounds.two_round_split), a `partial` of it, or a wrapper
    made with [`functools.wraps()`](https://docs.python.org/3/library/functools.html#functools.wraps), which shows the wrapped signature) is
    given this search’s, when it has one: its runs are counted and budgeted as
    the others are, and a batch of up to `at_once` sets is one wait
    (`SearchState.rounds`). A wrapper that only takes `**options` is not. `None`
    (default): one conflict at a time.
  * **split_after** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – How many changes the search must have found failing on their own
    before it splits (default 1, so one broken change costs what it did).
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback.
* **Return type:**
  [`SearchState`](_autosummary/culpa.search.html.md#culpa.search.SearchState)
* **Returns:**
  A [`SearchState`](_autosummary/culpa.search.html.md#culpa.search.SearchState). `exhausted` says whether the answer is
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
(an interaction), and [`quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain) finds it (i2mint/mergeset#74).

`key` orders the candidates before they are split (see [`ordered()`](_autosummary/culpa.search.html.md#culpa.search.ordered)).

Measured against [`quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain): for one culprit the two cost the same runs
(a mean of 4.5, 6 and 7.5 at n = 8, 16, 32; QuickXplain is recursive halving
too), and inside the search, with the log answering repeated sets, halving costs
a few percent more with several culprits or interactions. It is kept as the
strategy a merge queue names, so the two can be compared on one log; what pays
is the order of the split ([`ordered()`](_autosummary/culpa.search.html.md#culpa.search.ordered)).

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
before them, [`quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain) would blame it for one that fails alone.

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
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]) – The (cached) oracle.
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
[`quickxplain()`](_autosummary/culpa.search.html.md#culpa.search.quickxplain) is checked against, and because for very small `n` it
is not actually slower.

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)


# _autosummary/culpa.sim.html.md

# culpa.sim

Simulated worlds: known culprits, interactions and flakes, to measure a strategy.

A [`World`](_autosummary/culpa.sim.html.md#culpa.sim.World) knows the truth (which items are broken alone, which sets break
together) and exposes an oracle that answers from it, optionally flaky. It is what
the tests use, and what [`measure()`](_autosummary/culpa.sim.html.md#culpa.sim.measure) uses to price a strategy on worlds that
look like yours before you spend real runs.

```pycon
>>> w = World.random(50, p=0.04, seed=1)
>>> len(w.items), sorted(w.culprits)[:3]
(50, ['i09', 'i13', 'i19'])
>>> w.oracle(frozenset(w.items)).verdict
<Verdict.FAIL: 'fail'>
```

### Functions

| [`measure`](_autosummary/culpa.sim.html.md#culpa.sim.measure)(strategy, \*, n, p[, pair_rate, ...])   | Mean and spread of the runs `strategy` spends on random worlds.   |
|--------------------------------------------------------------------------------------------------|-------------------------------------------------------------------|

### Classes

| [`World`](_autosummary/culpa.sim.html.md#culpa.sim.World)(items[, culprits, interactions, ...])   | The truth about which items break, alone or together.   |
|------------------------------------------------------------------------------------------------|---------------------------------------------------------|

### *class* culpa.sim.World(items, culprits=frozenset({}), interactions=list(), false_pass=0.0, false_fail=0.0, seed=None, runs=0, clusters=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The truth about which items break, alone or together.

#### clusters *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

Groups of items that tend to break together (`World.random(cluster_size=)`).

#### false_fail *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 0.0*

Probability that a run of a set that should PASS fails instead (a flaky test).

#### false_pass *: [float](https://docs.python.org/3/builtins/functions.html#float)* *= 0.0*

Probability that a run of a set that should FAIL passes instead (missed failure).

#### oracle(subset)

One run: the truth, flipped by the noise rates. Counts `runs`.

* **Return type:**
  [`Outcome`](_autosummary/culpa.base.html.md#culpa.base.Outcome)

#### *classmethod* random(n, p, `*`, pair_rate=0.0, cluster_size=1, together=1.0, false_pass=0.0, false_fail=0.0, seed=None)

`n` items, each broken alone with probability `p`.

`pair_rate` is the probability that a given pair of otherwise healthy
items breaks only together (interaction density: about
`pair_rate * n * (n - 1) / 2` interactions expected).

With `cluster_size` above 1, items break in clusters of that size, made of
items drawn at random: a cluster is hit with probability `p / together`, and
each member of a hit cluster is broken with probability `together`. So `p`
stays the share of broken items, and `World.clusters` holds the truth.

```pycon
>>> w = World.random(40, p=0.1, cluster_size=8, together=0.8, seed=9)
>>> [len(w.culprits & cluster) for cluster in w.clusters]
[0, 0, 4, 0, 5]
```

* **Return type:**
  [`World`](_autosummary/culpa.sim.html.md#culpa.sim.World)

#### truly_fails(subset)

The noiseless answer: does `subset` contain a culprit or an interaction?

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### culpa.sim.measure(strategy, `*`, n, p, pair_rate=0.0, worlds=200, seed=0, \*\*noise)

Mean and spread of the runs `strategy` spends on random worlds.

`strategy(world)` must localise using `world.oracle`; its runs are counted.

```pycon
>>> from culpa.localize import localize
>>> r = measure(lambda w: localize(w.items, w.oracle), n=40, p=0.02, worlds=30)
>>> 1 < r['mean_runs'] < 40
True
```

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`float`](https://docs.python.org/3/builtins/functions.html#float)]


# _autosummary/culpa.spectrum.html.md

# culpa.spectrum

Read one big run of many scenarios as many tests at once.

An end-to-end run executes `m` scenarios, and each scenario touches some of the
items (the modules its code path goes through, from coverage or traces). So one
run is `m` pooled tests, with the **coverage matrix** as the pooling design, and
its outcome is a vector, not a bit. Decoding that vector is non-adaptive group
testing and spectrum-based fault localisation at once:

- an item touched by a **passing** scenario does not fail on its own (the COMP rule
  of group testing): it is *cleared*;
- a **failing** scenario whose items are all cleared but one names that one: a
  *definite* culprit (the DD rule);
- every other item is ranked by the Ochiai score
  `failed(i) / sqrt(total_failed * (failed(i) + passed(i)))`, the suspiciousness
  measure that does as well as any on real faults (Pearson et al. 2017).

Use the ranking as a prior (`localize(risk=spectrum.as_risk(p))`), never as the answer, and the
definite culprits as `known_culprits`. Items with identical coverage columns form
an *ambiguity group*: no scenario run so far can tell them apart, so the next
scenario (or the adaptive search) should split the largest one.

Clearing assumes an item that is broken breaks every scenario that touches it. An
item that fails only in some paths, or only together with another item, can be
cleared wrongly; `clear=False` keeps the ranking and drops the clearing.

```pycon
>>> coverage = {'today': ['geo', 'ui'], 'radar': ['geo', 'tiles', 'ui'],
...             'alerts': ['push', 'ui'], 'week': ['tiles', 'models']}
>>> outcomes = {'today': True, 'radar': False, 'alerts': True, 'week': False}
>>> s = read_spectrum(coverage, outcomes)
>>> sorted(s.cleared), sorted(s.definite)
(['geo', 'push', 'ui'], ['tiles'])
>>> max(s.scores, key=s.scores.get)
'tiles'
```

### Functions

| [`read_spectrum`](_autosummary/culpa.spectrum.html.md#culpa.spectrum.read_spectrum)(coverage, outcomes, \*[, clear])   | Decode the outcomes of many scenarios, given which items each one touches.   |
|---------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------|

### Classes

| [`Spectrum`](_autosummary/culpa.spectrum.html.md#culpa.spectrum.Spectrum)([cleared, definite, scores, ...])   | What one run of many scenarios says about the items.   |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------|

### *class* culpa.spectrum.Spectrum(cleared=frozenset({}), definite=frozenset({}), scores=dict(), ambiguity_groups=list(), unexplained=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What one run of many scenarios says about the items.

#### ambiguity_groups *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

Items no scenario so far tells apart (identical coverage), largest first.

#### as_risk(p, `*`, items=())

Probabilities for `localize(risk=...)`, calibrated from the scores.

Ochiai scores rank; they are not probabilities. This maps them onto the
prior `p`: a definite culprit gets 1, a cleared item 0, a suspect
`p * score / mean suspect score` (capped at 1), and any other item of
`items` keeps `p`. A heuristic, to be replaced by a fitted calibration
once failure histories exist.

```pycon
>>> s = read_spectrum({'x': ['a', 'b'], 'y': ['b', 'c']}, {'x': False, 'y': True})
>>> s.as_risk(0.2, items='abcd')
{'a': 1.0, 'b': 0.0, 'c': 0.0, 'd': 0.2}
```

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

#### cleared *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)* *= frozenset({})*

does not fail on its own.

* **Type:**
  Touched by a passing scenario

#### definite *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)* *= frozenset({})*

The only uncleared item of some failing scenario.

#### scores *: [Dict](https://docs.python.org/3/library/typing.html#typing.Dict)[[Hashable](https://docs.python.org/3/library/typing.html#typing.Hashable), [float](https://docs.python.org/3/builtins/functions.html#float)]*

Ochiai suspiciousness, in [0, 1], for every item touched by some scenario.

#### *property* suspects *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)*

Items touched by a failing scenario and not cleared.

#### unexplained *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[Hashable](https://docs.python.org/3/library/typing.html#typing.Hashable)]*

an interaction, a path the
coverage missed, or a flake.

* **Type:**
  Failing scenarios whose items were all cleared

### culpa.spectrum.read_spectrum(coverage, outcomes, `*`, clear=True)

Decode the outcomes of many scenarios, given which items each one touches.

* **Parameters:**
  * **coverage** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `scenario -> the items it touches`.
  * **outcomes** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]) – `scenario -> True if it passed`. Scenarios missing here did not run.
  * **clear** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Clear items touched by a passing scenario (see the module docstring).
* **Return type:**
  [`Spectrum`](_autosummary/culpa.spectrum.html.md#culpa.spectrum.Spectrum)


# _autosummary/culpa.split.html.md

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

`d` is unknown here, so the pool size is a strategy ([`culpa.pooling`](_autosummary/culpa.pooling.html.md#module-culpa.pooling)): by default
(`'gallop'`) pools double from a coarse start until one fails, then `d` is
re-estimated before every pool from the culprits found so far (a Laplace estimate); the
prior rate `p` is used instead when given.

Halving *infers* that the second half fails when the first passes. That holds only
for items that fail on their own: when a pool fails because two of its items
interact, both halves can pass. So an item the halving only deduced is confirmed
with a run of its own, and a pool whose failure is not explained by a single item
is reported back as an **unexplained pool**, for [`culpa.search`](_autosummary/culpa.search.html.md#module-culpa.search) to shrink into
a minimal failing set of two or more.

```pycon
>>> from culpa.base import as_oracle
>>> bad = {'c07', 'c31'}
>>> found = split_culprits([f'c{i:02d}' for i in range(40)], as_oracle(lambda s: not bad & s))
>>> sorted(found.culprits), found.runs < 40
(['c07', 'c31'], True)
```

### Module Attributes

| [`Suspects`](_autosummary/culpa.split.html.md#culpa.split.Suspects)   | `(failed evaluation, the set) -> the items it implicates`.   |
|-------------------------------------------------------------|--------------------------------------------------------------|
| [`ALONE_FROM`](_autosummary/culpa.split.html.md#culpa.split.ALONE_FROM) | no pool pays above it (Ungar 1960).                          |

### Functions

| [`check_risk`](_autosummary/culpa.split.html.md#culpa.split.check_risk)(risk)                              | `risk` as a dict of probabilities, or a `ValueError` naming the first bad one.     |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`implicated`](_autosummary/culpa.split.html.md#culpa.split.implicated)(outcome, subset[, suspects])       | The members of the failing `subset` its failure points at, or `None`.              |
| [`split_culprits`](_autosummary/culpa.split.html.md#culpa.split.split_culprits)(items, evaluate, \*[, p, ...]) | Find the items of `items` that fail on their own, by generalised binary splitting. |

### Classes

| [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)([culprits, cleared, unexplained, ...])   | What generalised binary splitting found.   |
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

alias of `Callable`[[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]

### culpa.split.check_risk(risk)

`risk` as a dict of probabilities, or a `ValueError` naming the first bad one.

A risk is a *probability* that the item is broken, because the search acts on its
value (at [`ALONE_FROM`](_autosummary/culpa.split.html.md#culpa.split.ALONE_FROM) an item is tested alone). Scores of another scale
(lines of code, a fault-localisation rank) must be calibrated first, for example
with [`culpa.spectrum.Spectrum.as_risk()`](_autosummary/culpa.spectrum.html.md#culpa.spectrum.Spectrum.as_risk).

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
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]) – The oracle. Each test is `evaluate(background | pool)`.
  * **p** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Prior probability that an item is broken. `None`: estimated as it goes.
  * **pool_size** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]]) – How big the next pool is, when `p` is not known: a name of
    [`culpa.pooling.POOL_SIZES`](_autosummary/culpa.pooling.html.md#culpa.pooling.POOL_SIZES) (`'gallop'`, the default;
    `'estimated'`; `'zigzag'`) or a function of a
    [`culpa.pooling.PoolState`](_autosummary/culpa.pooling.html.md#culpa.pooling.PoolState).
  * **risk** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]]) – `item -> probability it is broken` (see [`check_risk()`](_autosummary/culpa.split.html.md#culpa.split.check_risk)). Items at
    or above [`ALONE_FROM`](_autosummary/culpa.split.html.md#culpa.split.ALONE_FROM) are tested alone; the rest are pooled, least
    risky first.
  * **background** ([`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)) – Items always present (already known good).
  * **depends_on** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `item -> the item it needs`. A pool is run with everything it
    needs, an item is tested after what it needs, and one that needs a culprit
    is not tested at all: it goes to `Split.blocked`.
  * **suspects** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike), [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]]) – `(failed evaluation, the set) -> the items it implicates`. They are
    tested first, in place of the first half. A wrong hint costs one run. An
    outcome’s own `suspects` attribute is tried before.
  * **confirm_singles** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Run an item the halving only *deduced* (its half was never
    seen failing on its own) before calling it a culprit (default True).
    Without it an interaction inside a pool is misreported as a culprit; with
    it, the last set seen failing is reported as unexplained.
  * **confirm** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](_autosummary/culpa.base.html.md#culpa.base.OutcomeLike)]]) – An oracle that really runs a set again (for flaky oracles). When
    given, every culprit, deduced or seen, is run alone once more through it
    before it is believed; one that passes there is reported as unexplained.
    [`culpa.confidence.until_sure()`](_autosummary/culpa.confidence.html.md#culpa.confidence.until_sure) makes one that runs it as often as it
    takes.
  * **max_runs** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`int`](https://docs.python.org/3/builtins/functions.html#int)]) – Budgets; the answer so far is returned when one trips.
  * **max_seconds** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – Budgets; the answer so far is returned when one trips.
  * **on_event** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)], [`None`](https://docs.python.org/3/builtins/constants.html#None)]]) – `(event_name, payload)` progress callback: `'split_run'` after
    each run, `'culprit'` and `'unexplained'` as they are found.
* **Return type:**
  [`Split`](_autosummary/culpa.split.html.md#culpa.split.Split)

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


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-24 18:45 UTC** from commit 085e2cd on branch main, for **culpa 0.0.21** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 085e2cd116bc558757bafae1375078505cab0f6c |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 51646257917                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 085e2cd116bc558757bafae1375078505cab0f6c (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #00658b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.21, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout 085e2cd116bc558757bafae1375078505cab0f6c
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


