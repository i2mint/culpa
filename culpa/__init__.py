"""culpa: find what broke, with as few expensive test runs as possible.

Integrate everything, run the expensive tests once, and only if they fail, search
for the culprits: the items that fail on their own, and the interactions (items
that fail only together). The search is group testing (generalised binary
splitting, near the information bound) followed by conflict shrinking
(QuickXplain) and Reiter's hitting-set duality for what to keep.

>>> from culpa import localize, as_oracle
>>> broken = {'m3', 'm8'}
>>> found = localize([f'm{i}' for i in range(10)], as_oracle(lambda s: not broken & s))
>>> sorted(found.dropped)
['m3', 'm8']

- :func:`localize`: the facade (:mod:`culpa.localize`);
- :func:`tiered`: cheap checks before expensive ones, as one oracle;
- :mod:`culpa.plan`: expected runs, and big bang versus increments;
- :func:`read_spectrum`: one run of many scenarios read as many tests (coverage);
- :mod:`culpa.sim`: simulated worlds to price a strategy before spending real runs;
- :mod:`culpa.pooling`: how big the next pool is, when nobody knows how much is broken;
- :mod:`culpa.rounds`: the culprits in two batches of runs, when machines are idle;
- :func:`until_sure`: run a suspect again until a flake is unlikely, and say how sure;
- :func:`split_clusters`: items that break together, searched cluster by cluster;
- :mod:`culpa.search`, :mod:`culpa.split`: the two searches, usable directly.
"""

from culpa.base import (
    CulpaError,
    Evaluate,
    Item,
    ItemSet,
    Outcome,
    OutcomeLike,
    Verdict,
    as_oracle,
    item_set,
    set_key,
)
from culpa.clusters import split_clusters
from culpa.confidence import until_sure
from culpa.localize import Localization, cached, localize, tiered
from culpa.plan import Plan, Tier, big_bang_runs, best_increment, funnel, schedules
from culpa.pooling import POOL_SIZES, PoolState
from culpa.rounds import EvaluateMany, in_threads
from culpa.search import (
    SHRINKS,
    SearchState,
    combine_components,
    find_maximal_good_sets,
    halve_first,
    independent_components,
    minimal_hitting_sets,
    ordered,
    quickxplain,
    shrink_linear,
)
from culpa.sim import World, measure
from culpa.split import Split, split_culprits
from culpa.spectrum import Spectrum, read_spectrum
