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

- [`localize()`](culpa.localize.html.md#culpa.localize): the facade ([`culpa.localize`](culpa.localize.html.md#culpa.localize));
- `tiered()`: cheap checks before expensive ones, as one oracle;
- [`culpa.plan`](culpa.plan.html.md#module-culpa.plan): expected runs, and big bang versus increments;
- `read_spectrum()`: one run of many scenarios read as many tests (coverage);
- [`culpa.sim`](culpa.sim.html.md#module-culpa.sim): simulated worlds to price a strategy before spending real runs;
- [`culpa.pooling`](culpa.pooling.html.md#module-culpa.pooling): how big the next pool is, when nobody knows how much is broken;
- [`culpa.rounds`](culpa.rounds.html.md#module-culpa.rounds): the culprits in two batches of runs, when machines are idle;
- `until_sure()`: run a suspect again until a flake is unlikely, and say how sure;
- `split_clusters()`: items that break together, searched cluster by cluster;
- [`culpa.search`](culpa.search.html.md#module-culpa.search), [`culpa.split`](culpa.split.html.md#module-culpa.split): the two searches, usable directly.

### Modules

| [`ahead`](culpa.ahead.html.md#module-culpa.ahead)                                      | Ask a search's next questions before it asks them, when machines are idle.                           |
|----------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|
| [`base`](culpa.base.html.md#module-culpa.base)                                        | The vocabulary: items, sets of items, verdicts, and what an oracle returns.                          |
| [`batching`](culpa.batching.html.md#module-culpa.batching)                                | How many changes to search together, given how often integration fails.                              |
| [`blocks`](culpa.blocks.html.md#module-culpa.blocks)                                    | Blocks split side by side: between two rounds and one set at a time.                                 |
| [`clusters`](culpa.clusters.html.md#module-culpa.clusters)                                | Items that break together: find the broken clusters first, then look inside them.                    |
| [`confidence`](culpa.confidence.html.md#module-culpa.confidence)                            | How sure a failure is: run a set again until flakes are an unlikely explanation.                     |
| [`cost`](culpa.cost.html.md#module-culpa.cost)                                        | What an evaluation costs — per validation tier, and per change.                                      |
| [`evidence`](culpa.evidence.html.md#module-culpa.evidence)                                | What a search that stopped early may still claim about each item.                                    |
| [`hitting`](culpa.hitting.html.md#module-culpa.hitting)                                  | Minimal hitting sets, cheapest first: which items to drop so that no conflict is left.               |
| [`localize`](culpa.localize.html.md#culpa.localize)(items, evaluate, \*[, strategy, ...]) | Test all `items` together; when that fails, find the culprits and interactions.                      |
| [`picire_backend`](culpa.picire_backend.html.md#module-culpa.picire_backend)                    | An optional `shrink=` backend: delta debugging by [picire](https://github.com/renatahodovan/picire). |
| [`plan`](culpa.plan.html.md#module-culpa.plan)                                        | How many runs a localisation will cost, and how big each increment should be.                        |
| [`pooling`](culpa.pooling.html.md#module-culpa.pooling)                                  | How big the next pool should be: the strategy generalised binary splitting is given.                 |
| [`prereq`](culpa.prereq.html.md#module-culpa.prereq)                                    | Stacked changes: when the candidates are not independent.                                            |
| [`rounds`](culpa.rounds.html.md#module-culpa.rounds)                                    | Many runs at once: find the culprits in two rounds, when machines are idle.                          |
| [`search`](culpa.search.html.md#module-culpa.search)                                    | The search: from expensive yes/no evaluations to maximal good sets.                                  |
| [`sim`](culpa.sim.html.md#module-culpa.sim)                                          | Simulated worlds: known culprits, interactions and flakes, to measure a strategy.                    |
| [`spectrum`](culpa.spectrum.html.md#module-culpa.spectrum)                                | Read one big run of many scenarios as many tests at once.                                            |
| [`split`](culpa.split.html.md#module-culpa.split)                                      | Generalised binary splitting: find the items that fail on their own, near the bound.                 |
