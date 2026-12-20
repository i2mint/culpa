"""Reading many scenarios' outcomes against their coverage."""

import random

from culpa import localize, read_spectrum


def _world(seed, n_items=60, n_scen=40, broken=3):
    rng = random.Random(seed)
    items = [f"m{i:02d}" for i in range(n_items)]
    bad = set(rng.sample(items, broken))
    coverage = {f"s{j}": rng.sample(items, rng.randint(2, 8)) for j in range(n_scen)}
    outcomes = {s: not (bad & set(c)) for s, c in coverage.items()}
    return items, bad, coverage, outcomes


def test_clearing_never_clears_a_culprit_that_fails_everywhere():
    for seed in range(30):
        items, bad, coverage, outcomes = _world(seed)
        s = read_spectrum(coverage, outcomes)
        assert not (s.cleared & bad)
        assert s.definite <= bad
        assert not s.unexplained


def test_the_spectrum_makes_localisation_cheaper():
    plain = guided = 0
    for seed in range(20):
        items, bad, coverage, outcomes = _world(seed)
        s = read_spectrum(coverage, outcomes)
        runs = []

        def ev(subset):
            runs.append(1)
            return not (bad & subset)

        found = localize(items, ev)
        plain += len(runs)
        assert {next(iter(c)) for c in found.culprits} == bad
        runs.clear()
        found = localize(
            [i for i in items if i not in s.cleared],
            ev,
            risk=s.as_risk(0.05, items=items),
            known_culprits=s.definite,
        )
        guided += len(runs)
        assert {next(iter(c)) for c in found.culprits} == bad
    assert guided < plain


def test_without_clearing_only_the_ranking_is_kept():
    items, bad, coverage, outcomes = _world(1)
    s = read_spectrum(coverage, outcomes, clear=False)
    assert not s.cleared and s.scores
