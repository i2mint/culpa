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
