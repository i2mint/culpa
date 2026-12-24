"""Localisation against worlds whose truth is known."""

import time
from dataclasses import replace

import pytest

from culpa import POOL_SIZES, Outcome, PoolState, Verdict, World, localize, measure
from culpa import split_clusters, split_culprits, tiered
from culpa.base import as_oracle
from culpa.evidence import Evidence
from culpa.localize import STRATEGIES, cached
from itertools import combinations

from culpa.plan import big_bang_runs, entropy, funnel
from culpa.search import find_maximal_good_sets


@pytest.mark.parametrize("strategy", ["split", "conflicts"])
@pytest.mark.parametrize("seed", range(25))
def test_finds_every_culprit_and_keeps_a_passing_set(strategy, seed):
    w = World.random(60, p=0.06, pair_rate=0.0008, seed=seed)
    found = localize(w.items, w.oracle, strategy=strategy)
    assert not found.error
    assert {next(iter(c)) for c in found.culprits} == set(w.culprits)
    # The kept set really passes, and nothing outside it was dropped for nothing.
    assert not w.truly_fails(found.kept)
    for c in found.interactions:
        assert any(i <= c for i in w.interactions) or w.truly_fails(c)
    for item in found.dropped:
        assert w.truly_fails(found.kept | {item})


def test_split_is_near_the_information_bound():
    n, p = 200, 0.05
    runs = []
    for seed in range(30):
        w = World.random(n, p, seed=seed)
        localize(w.items, w.oracle, p=p)
        runs.append(w.runs)
    mean = sum(runs) / len(runs)
    assert n * entropy(p) * 0.9 < mean < n * entropy(p) * 1.4
    assert abs(mean - big_bang_runs(n, p)) / mean < 0.15


def test_split_beats_the_conflict_search_when_many_items_are_broken():
    def mean_runs(strategy):
        total = 0
        for seed in range(15):
            w = World.random(100, p=0.15, seed=seed)
            localize(w.items, w.oracle, strategy=strategy)
            total += w.runs
        return total / 15

    assert mean_runs("split") < 0.6 * mean_runs("conflicts")


def test_everything_passes_in_one_run():
    w = World.random(100, p=0.0, seed=0)
    found = localize(w.items, w.oracle)
    assert found.runs == 1 and found.kept == frozenset(w.items) and found.exhausted


def test_an_interaction_inside_a_pool_is_not_called_a_culprit():
    pair = frozenset({"c", "d"})
    split = split_culprits("abcdefgh", as_oracle(lambda s: not pair <= s), p=0.05)
    assert split.culprits == []
    assert split.unexplained and pair <= split.unexplained[0]
    found = localize("abcdefgh", as_oracle(lambda s: not pair <= s))
    assert found.culprits == [] and found.interactions == [pair]


def test_risky_items_are_tested_alone():
    seen = []

    def ev(s):
        seen.append(frozenset(s))
        return Outcome(frozenset(s), Verdict.FAIL if "x" in s else Verdict.PASS)

    split_culprits(["a", "b", "x", "c"], ev, risk={"x": 0.9})
    assert seen[0] == frozenset({"x"})


def test_known_culprits_cost_nothing():
    ev = as_oracle(lambda s: "z" not in s)
    found = localize("abcz", ev, known_culprits=["z"])
    assert found.runs == 1 and [set(c) for c in found.culprits] == [{"z"}]


def test_an_error_stops_and_says_so():
    def ev(s):
        if len(s) == 2:
            return Outcome(frozenset(s), Verdict.ERROR, note="no runner")
        return Outcome(frozenset(s), Verdict.FAIL if "a" in s else Verdict.PASS)

    found = localize("abcd", ev)
    assert "no runner" in found.error and not found.exhausted


def test_a_budget_stops_with_a_partial_answer():
    w = World.random(80, p=0.1, seed=3)
    found = localize(w.items, w.oracle, max_runs=10)
    assert found.runs <= 10 and not found.exhausted


def test_tiered_runs_the_expensive_tier_only_on_survivors():
    ran = []
    cheap = as_oracle(lambda s: ran.append("cheap") or "x" not in s)
    dear = as_oracle(lambda s: ran.append("dear") or "y" not in s)
    found = localize("abxy", tiered(cheap, dear))
    assert {next(iter(c)) for c in found.culprits} == {"x", "y"}
    assert ran.count("dear") < ran.count("cheap")


def test_flaky_failures_are_confirmed_before_believed():
    # A world whose oracle sometimes fails a good set.
    w = World.random(40, p=0.05, false_fail=0.05, seed=11)
    found = localize(w.items, w.oracle, confirm=w.oracle, use_cache=True)
    assert set(w.culprits) <= {next(iter(c)) for c in found.culprits} | set(
        found.dropped
    )


def test_prerequisites_are_respected():
    # 'b' needs 'a'; 'a' is broken, so 'b' cannot be kept without it.
    ev = as_oracle(lambda s: "a" not in s)
    found = localize("abc", ev, depends_on={"b": "a"}, strategy="conflicts")
    assert "a" in found.dropped and "b" in found.dropped and "c" in found.kept


# --- Regressions from the first adversarial review -------------------------------


def test_a_culprit_next_to_an_interaction_is_still_found():
    pair = {"a", "b"}
    s = split_culprits(
        "abcdefgh", as_oracle(lambda x: not (pair <= x or "g" in x)), p=0.01
    )
    assert s.culprits == ["g"]
    assert all(u <= frozenset("abcdefh") for u in s.unexplained)


def test_split_confirms_its_culprits_on_a_flaky_oracle():
    false_culprits = 0
    for seed in range(200):
        w = World.random(12, p=0.0, seed=seed, false_fail=0.15)
        w.culprits = frozenset({w.items[3]})
        found = localize(w.items, w.oracle, confirm=w.oracle)
        false_culprits += any(next(iter(c)) != w.items[3] for c in found.culprits)
    assert false_culprits <= 30  # was 85 of 300 before confirm reached the split


def test_confirm_may_be_a_bool_oracle():
    found = localize("abc", lambda s: "b" not in s, confirm=lambda s: "b" not in s)
    assert [sorted(c) for c in found.culprits] == [["b"]]


def test_an_error_on_the_first_run_costs_one_run():
    calls = []

    def ev(s):
        calls.append(s)
        return Outcome(frozenset(s), Verdict.ERROR, note="runner down")

    found = localize("abcd", ev)
    assert len(calls) == 1 and found.error == "runner down" and not found.exhausted


def test_known_conflicts_outside_the_items_are_ignored():
    found = localize("ab", lambda s: "b" not in s, known_conflicts=[{"z"}])
    assert [sorted(c) for c in found.culprits] == [["b"]]


def test_a_budget_reports_the_callers_budget():
    w = World.random(80, p=0.2, seed=5)
    found = localize(w.items, w.oracle, max_runs=4)
    assert "max_runs (4)" in found.stopped_because and found.runs <= 4
    assert not found.exhausted and not found.error


def test_risk_must_be_a_probability():
    with pytest.raises(ValueError, match="probability"):
        localize("ab", lambda s: True, risk={"a": 12})


def test_mixed_id_types_do_not_crash():
    found = localize([1, "a", 2], lambda s: 2 not in s)
    assert [sorted(c, key=str) for c in found.culprits] == [[2]]


def test_the_plan_never_prefers_a_big_bang_above_the_ceiling():
    for p in (0.4, 0.6, 0.9, 1.0):
        assert funnel(200, p).best.name == "one at a time"


def _brute_force(items, fails):
    """Every minimal failing set, by enumeration."""
    failing = [
        frozenset(c)
        for r in range(1, len(items) + 1)
        for c in combinations(items, r)
        if fails(frozenset(c))
    ]
    return {c for c in failing if not any(o < c for o in failing)}


@pytest.mark.parametrize("strategy", ["split", "conflicts"])
def test_all_conflicts_matches_brute_force(strategy):
    import random

    for seed in range(60):
        rng = random.Random(seed)
        items = [f"x{i}" for i in range(rng.randint(3, 8))]
        conflicts = [frozenset({i}) for i in items if rng.random() < 0.15]
        for size in (2, 3):
            for _ in range(rng.randint(0, 2)):
                conflicts.append(frozenset(rng.sample(items, size)))

        def fails(s, conflicts=conflicts):
            return any(c <= s for c in conflicts)

        truth = _brute_force(items, fails)
        found = localize(
            items, lambda s: not fails(s), strategy=strategy, all_conflicts=True
        )
        assert set(found.conflicts) == truth, (seed, truth, found.conflicts)
        assert found.conflicts_complete and found.exhausted
        assert not fails(found.kept)
        assert all(fails(found.kept | {i}) for i in found.dropped)


def test_kept_is_the_cheapest_set_to_drop_when_weighted():
    # 'a' and 'b' conflict; dropping 'a' costs 10, dropping 'b' costs 1.
    cost = {"a": 10, "b": 1, "c": 1}
    for all_conflicts in (False, True):
        found = localize(
            "abc",
            lambda s: not {"a", "b"} <= s,
            weight=cost.get,
            all_conflicts=all_conflicts,
        )
        assert found.dropped == {"b"}, all_conflicts


def test_a_time_budget_is_named_as_such():
    def slow(s):
        time.sleep(0.02)
        return "x" not in s

    found = localize(
        [f"i{k}" for k in range(40)] + ["x"], slow, max_runs=1000, max_seconds=0.05
    )
    assert "max_seconds" in found.stopped_because


def test_a_culprit_refuted_by_confirm_is_reported_as_a_flake():
    flaky = iter([False, False, False, False, False, True] + [True] * 50)
    found = localize("ab", lambda s: next(flaky), confirm=lambda s: True)
    assert found.suspected_flakes


# --- A search cut short says what it did not settle (#6) ---------------------------


def _cut_short(w, **kwargs):
    """``localize`` on ``w``, its partition checked, with the sets seen passing/failing."""
    passed, failed = set(), set()

    def ev(s):
        outcome = w.oracle(s)
        (failed if outcome.verdict is Verdict.FAIL else passed).add(s)
        return outcome

    found = localize(w.items, ev, **kwargs)
    groups = [found.kept, found.dropped, found.cleared, found.undecided]
    assert frozenset().union(*groups) == found.items
    assert sum(map(len, groups)) == len(found.items)
    if found.exhausted:
        assert not found.cleared and not found.undecided
    return found, passed, failed


@pytest.mark.parametrize("strategy", ["split", "conflicts"])
@pytest.mark.parametrize("p, pair_rate", [(0.08, 0.003), (0.0, 0.008)])
def test_a_budget_forces_no_verdict(strategy, p, pair_rate):
    partial = interactions = 0
    for seed in range(40):
        for max_runs in (0, 1, 2, 5, 9, 14, 21, 33, 65):
            w = World.random(26, p=p, pair_rate=pair_rate, seed=seed)
            weight = {item: 1 + k % 5 for k, item in enumerate(w.items)}.get
            found, passed, failed = _cut_short(
                w, strategy=strategy, max_runs=max_runs, weight=weight
            )
            if not found.exhausted:
                partial += 1
                interactions += len(found.interactions)
                # Kept is the most valuable set that passed.
                worth = max((sum(map(weight, good)) for good in passed), default=0)
                assert sum(map(weight, found.kept)) == worth
            # Kept ran and passed; dropped is known to fail when added back to it.
            assert not found.kept or found.kept in passed
            assert all(w.truly_fails(found.kept | {i}) for i in found.dropped)
            assert w.culprits <= found.dropped | found.undecided
            assert not any(f <= found.kept | found.cleared for f in failed)
            assert all(any(i in good for good in passed) for i in found.cleared)
    assert partial > 50 and interactions > 5


def test_a_flaky_failure_drops_nothing_that_passed():
    first = iter([False])  # only the first run ever fails
    ev = lambda s: next(first, True)
    found = localize("abcdefgh", ev, confirm=ev, max_runs=20)
    assert found.kept == frozenset("abcdefgh") and not found.dropped
    assert found.suspected_flakes

    for seed in range(60):
        w = World.random(30, 0.05, false_fail=0.15, seed=seed)
        found, *_ = _cut_short(w, confirm=w.oracle, max_runs=25)
        assert found.exhausted or len(found.dropped - w.culprits) <= 4


def test_what_passed_as_a_whole_is_kept_even_when_the_budget_trips():
    found = localize("abc", lambda s: True, max_runs=1)
    assert found.kept == frozenset("abc") and "cleared" not in found.summary()


def test_neither_side_of_an_interaction_is_dropped_before_the_other_is_kept():
    pair = frozenset("ab")
    found = localize("ab", lambda s: True, known_conflicts=[pair], max_runs=0)
    assert found.undecided == pair and not found.dropped
    with_a = Evidence(passed={frozenset("ac")}).sort_items("abc", conflicts=[pair])
    assert with_a.kept == frozenset("ac") and with_a.dropped == frozenset("b")


def test_an_error_leaves_the_items_it_hid_undecided():
    def ev(s):
        if s == {"a"}:
            return Outcome(frozenset(s), Verdict.ERROR, note="no runner")
        return Outcome(frozenset(s), Verdict.FAIL if "a" in s else Verdict.PASS)

    found = localize("abcd", ev, p=0.3)
    assert found.error == "no runner" and "a" in found.undecided
    assert not found.dropped

    first = localize("ab", lambda s: Outcome(frozenset(s), Verdict.ERROR, note="down"))
    assert first.undecided == {"a", "b"} and not first.dropped


def test_an_error_after_a_good_set_keeps_it():
    # 'a'+'b' and 'c'+'d' clash; the runner dies once a maximal good set was found.
    clashes = [frozenset("ab"), frozenset("cd")]
    good = []

    def ev(s):
        if good:
            return Outcome(s, Verdict.ERROR, note="gone")
        fails = any(c <= s for c in clashes)
        if not fails and len(s) == 3:
            good.append(s)
        return Outcome(s, Verdict.FAIL if fails else Verdict.PASS)

    found = localize("abcde", ev, known_conflicts=clashes, all_conflicts=True)
    assert found.error == "gone" and not found.exhausted
    assert found.kept == good[0] and found.dropped == frozenset("abcde") - good[0]


def test_what_needs_a_culprit_is_dropped_with_it():
    ev = as_oracle(lambda s: not s & {"a", "z"})
    needs = {"b": "a", "c": "b", "x": "outside", "outside": "a"}
    found = localize("abcxyz", ev, depends_on=needs, known_culprits=["a"], max_runs=0)
    assert found.dropped == {"a", "b", "c"} and found.undecided == {"x", "y", "z"}


@pytest.mark.parametrize(
    "passed, failed, conflicts, expected",
    [
        # a failure inside a passing set is a flake
        (["abc"], ["ab"], [], ("abc", "", "", "d")),
        # {a,b} failed though each passed elsewhere; it also explains {a,b,c,d}
        (["ac", "bd"], ["ab", "abcd"], [], ("bd", "", "c", "a")),
        # c was never seen passing: the failure may be its doing, so a is cleared
        (["a", "b"], ["abc"], [], ("b", "", "a", "cd")),
        # a known culprit explains the failure, and a conflict around it says nothing
        (["b", "d"], ["abd"], ["a", "ab"], ("d", "a", "b", "c")),
        # b goes because a stays, which explains the failure of {b,c}
        (["ad", "b", "c"], ["bc"], ["ab"], ("ad", "b", "c", "")),
        # {a,b} failed once and passed once: a flake, outside the kept set too
        (["ab", "cd"], ["ab"], [], ("cd", "", "ab", "")),
        # a "culprit" that passed when run again is cleared, not dropped
        (["a", "bcd"], [], ["a"], ("bcd", "", "a", "")),
        # a clash found between two items that each passed, neither of them kept
        (["a", "b", "cd"], [], ["ab"], ("cd", "", "", "ab")),
        # one failing run nobody shrank does not drop b
        (["acd"], ["abcd"], [], ("acd", "", "", "b")),
        # a conflict that passed when run again is no conflict
        (["abcd"], ["abcd"], ["abcd"], ("abcd", "", "", "")),
    ],
)
def test_what_the_runs_say_about_each_item(passed, failed, conflicts, expected):
    evidence = Evidence({*map(frozenset, passed)}, {*map(frozenset, failed)})
    verdicts = evidence.sort_items("abcd", conflicts=map(frozenset, conflicts))
    assert tuple("".join(sorted(group)) for group in verdicts) == expected


def test_an_item_shares_the_fate_of_what_it_needs():
    pair = frozenset("ab")
    clash = Evidence().sort_items("ab", conflicts=[pair], parents={"b": "a"})
    assert clash.dropped == {"b"} and clash.undecided == {"a"}  # b cannot come alone
    # c passed (once, without what it needs), but a is still undecided.
    evidence = Evidence(passed={frozenset("de"), frozenset("c")})
    assert evidence.sort_items("acde").cleared == {"c"}
    assert evidence.sort_items("acde", parents={"c": "a"}).undecided == {"a", "c"}


@pytest.mark.parametrize("strategy", ["split", "conflicts"])
def test_a_partial_answer_names_only_conflicts_it_believes(strategy):
    first = iter([False])
    ev = lambda s: next(first, True)
    found = localize("ab", ev, strategy=strategy, confirm=ev, max_runs=3)
    assert not any(c <= found.kept for c in found.conflicts)
    found = localize(
        "abcd",
        lambda s: True,
        strategy=strategy,
        known_culprits="a",
        known_conflicts=["ab"],
        max_runs=0,
    )
    assert found.conflicts == [frozenset("a")]


def test_a_partial_answer_counts_its_runs_and_flakes():
    w = World.random(40, p=0.1, seed=2)
    for max_runs in (3, 12, 30):
        before = w.runs
        assert localize(w.items, w.oracle, max_runs=max_runs).runs == w.runs - before
    flaky = iter([False, False, False])  # all, 'a', then the runner recovers
    found = localize(
        "abcd", lambda s: next(flaky, True), confirm=lambda s: True, max_runs=3
    )
    assert frozenset("a") in found.suspected_flakes and not found.exhausted
    pairs = [frozenset("ab"), frozenset("cd")]
    ev = as_oracle(lambda s: not any(c <= s for c in pairs))
    cut = localize(
        "abcd",
        ev,
        strategy="conflicts",
        known_conflicts=pairs,
        all_conflicts=True,
        max_runs=1,
    )
    assert cut.exhausted and not cut.conflicts_complete


def test_the_set_kept_so_far_is_the_cheapest_to_drop_the_rest_of():
    evidence = Evidence(passed={frozenset("ab"), frozenset("c")})
    cost = {"a": 1, "b": 1, "c": 9}

    def drop_cost(good):
        return sum(cost[i] for i in "abc" if i not in good)

    assert evidence.sort_items("abc").kept == frozenset("ab")
    assert evidence.sort_items("abc", preference=drop_cost).kept == frozenset("c")


# --- Pool sizing when p is unknown (#3) --------------------------------------------


def _mean_runs(n, p, worlds=40, **kwargs):
    def strategy(w):
        localize(w.items, w.oracle, **kwargs)

    return measure(strategy, n=n, p=p, worlds=worlds, seed=0)["mean_runs"]


@pytest.mark.parametrize(
    "pool_size",
    [*POOL_SIZES, lambda state: 7, lambda state: 0, lambda state: 2.5, lambda s: 1e30],
)
def test_every_pool_size_rule_finds_every_culprit(pool_size):
    for seed in range(20):
        w = World.random(60, p=0.06, pair_rate=0.0008, seed=seed)
        found = localize(w.items, w.oracle, pool_size=pool_size)
        assert {next(iter(c)) for c in found.culprits} == set(w.culprits)
        assert found.exhausted and not w.truly_fails(found.kept)
        assert all(w.truly_fails(found.kept | {i}) for i in found.dropped)


def test_coarse_starts_save_runs_when_little_is_broken():
    # "default" is the rule that was the default up to 0.0.17
    default = _mean_runs(200, 0.005, pool_size="estimated")
    assert _mean_runs(200, 0.005, pool_size="gallop") < 0.92 * default
    assert _mean_runs(200, 0.005, pool_size="zigzag") < 0.88 * default


def test_gallop_is_the_default_and_estimated_stays_selectable():
    def runs(**kwargs):
        w = World.random(120, p=0.02, seed=3)
        localize(w.items, w.oracle, **kwargs)
        return w.runs

    assert runs() == runs(pool_size="gallop")
    assert runs(pool_size="estimated") != runs()


def test_gallop_costs_little_when_much_is_broken():
    estimated = _mean_runs(200, 0.3, pool_size="estimated")
    assert _mean_runs(200, 0.3, pool_size="gallop") < 1.03 * estimated


def test_zigzag_follows_a_broken_stretch_of_neighbours():
    items = [f"m{i:03d}" for i in range(200)]
    broken = set(items[90:110])

    def runs(pool_size):
        return localize(items, lambda s: not broken & s, pool_size=pool_size).runs

    assert runs("zigzag") < 0.6 * runs("estimated")


def test_zigzag_never_grows_past_the_whole_set():
    passes = PoolState(total=20, remaining=1, failures=(False,) * 9)
    assert POOL_SIZES["zigzag"](passes) == 16
    assert POOL_SIZES["zigzag"](replace(passes, failures=(False,) * 9 + (True,))) == 8


def test_a_rule_sees_the_pools_so_far_and_not_the_risky_items_tested_alone():
    seen = []

    def two_at_a_time(state):
        seen.append(state)
        return 2

    found = split_culprits(
        "abcdefghx",  # x and c are broken, d and e clash
        as_oracle(lambda s: not s & {"x", "c"} and not {"d", "e"} <= s),
        risk={"x": 0.9},
        pool_size=two_at_a_time,
    )
    assert found.culprits == ["x", "c"] and found.unexplained == [frozenset("de")]
    p, f = False, True
    assert seen == [
        PoolState(total=8, remaining=8),
        PoolState(total=8, remaining=6, failures=(p,)),
        PoolState(total=8, remaining=5, culprits=1, failures=(p, f)),
        PoolState(total=8, remaining=3, culprits=1, failures=(p, f, f)),
        PoolState(total=8, remaining=1, culprits=1, failures=(p, f, f, p)),
    ]


def test_items_known_to_be_risky_do_not_make_the_rest_look_broken():
    def runs(risk):
        total = 0
        for seed in range(20):
            w = World.random(150, p=0.01, seed=seed)
            hot = {i: 0.9 for i in w.items[:15]}
            w.culprits |= set(hot)
            found = localize(w.items, w.oracle, risk=hot if risk else None)
            total += found.runs
        return total / 20

    # 15 runs for the hot ones, then no more than a healthy set of 135 needs.
    assert runs(risk=True) < 15 + 1.2 * _mean_runs(135, 0.01)


@pytest.mark.parametrize("answer", [None, float("inf"), float("nan")])
def test_a_rule_that_answers_nonsense_is_named(answer):
    def shrug(state):
        return answer

    with pytest.raises(ValueError, match=f"shrug answered {answer}"):
        localize("ab", lambda s: "a" not in s, pool_size=shrug)


@pytest.mark.parametrize(
    "bad", [{"pool_size": "zag"}, {"pool_size": "zigzag", "p": 0.1}]
)
def test_a_bad_pool_size_is_refused_before_anything_runs(bad):
    ran = []
    with pytest.raises(ValueError, match="pool_size"):
        localize("ab", lambda s: ran.append(s) or True, **bad)
    assert not ran


# --- Items that break together (#4) -------------------------------------------------


@pytest.mark.parametrize("truth", [True, False])
@pytest.mark.parametrize("kwargs", [{}, {"p": 0.08}, {"pool_size": "gallop"}])
def test_clusters_find_every_culprit_and_keep_a_maximal_set(kwargs, truth):
    for seed in range(20):
        w = World.random(
            50, p=0.08, pair_rate=0.001, cluster_size=7, together=0.6, seed=seed
        )
        groups = w.clusters if truth else [w.items[:20], w.items[25:28], ["nowhere"]]
        found = localize(w.items, w.oracle, clusters=groups, **kwargs)
        assert {next(iter(c)) for c in found.culprits} == set(w.culprits)
        assert found.exhausted and not w.truly_fails(found.kept)
        assert all(w.truly_fails(found.kept | {i}) for i in found.dropped)


def test_clusters_halve_the_runs_when_items_break_together():
    world = {"n": 200, "p": 0.05, "worlds": 40, "cluster_size": 10, "together": 0.8}
    plain = measure(lambda w: localize(w.items, w.oracle), **world)
    aware = measure(lambda w: localize(w.items, w.oracle, clusters=w.clusters), **world)
    assert aware["mean_runs"] < 0.5 * plain["mean_runs"]


def test_one_failing_cluster_is_found_without_running_the_others_members():
    groups = [[f"{name}{i}" for i in range(10)] for name in "abcdefgh"]
    items = [i for g in groups for i in g]
    ran = []

    def ev(s):
        ran.append(s)
        return "d3" not in s

    found = localize(items, ev, clusters=groups)
    assert [sorted(c) for c in found.culprits] == [["d3"]]
    for s in ran[
        1:-1
    ]:  # every pool is made of whole groups, or lies in the failing one
        assert s <= set(groups[3]) or all(set(g) <= s or not set(g) & s for g in groups)


def test_an_item_in_two_clusters_is_refused_before_anything_runs():
    ran = []
    with pytest.raises(ValueError, match="two clusters"):
        localize("abc", lambda s: ran.append(s) or True, clusters=["ab", "bc"])
    assert not ran


def _split_clusters_on(w, *, error_at=None, confirmed=False, **kwargs):
    """``split_clusters`` on ``w``, checked against what its oracle and events said."""
    failed, passed, events = [], [], []
    background = kwargs.get("background", frozenset())

    def ev(s):
        assert background <= s
        s = s - background
        if len(failed) + len(passed) == error_at:
            return Outcome(s, Verdict.ERROR, note="gone")
        outcome = w.oracle(s)
        (failed if outcome.verdict is Verdict.FAIL else passed).append(s)
        return outcome

    if confirmed:
        kwargs["confirm"] = ev
    found = split_clusters(
        w.items, ev, on_event=lambda *event: events.append(event), **kwargs
    )
    if not confirmed:
        assert len(failed) == len(set(failed))  # nothing seen failing is run again
    assert not found.refuted  # the oracle is repeatable
    runs = [e["subset"] for name, e in events if name == "split_run"]
    assert len(runs) == found.runs == w.runs + (found.errored and 1)
    assert all(set(subset) <= set(w.items) | background for subset in runs)
    named = [e["item"] for name, e in events if name == "culprit"]
    assert sorted(named) == sorted(found.culprits)
    clashes = [set(e["subset"]) for name, e in events if name == "unexplained"]
    assert sorted(map(sorted, clashes)) == sorted(map(sorted, found.unexplained))
    # A cluster seen failing is answered for, by a culprit in it or as unexplained; so
    # is every failing set, unless the search stopped while halving it.
    for s in failed:
        if not found.error or s in kwargs["clusters"]:
            assert s & set(found.culprits) or any(u <= s for u in found.unexplained)
    seen_alone = {next(iter(s)) for s in failed if len(s) == 1}
    assert set(found.culprits) <= w.culprits
    if not (confirmed and found.error):  # a stop can fall before the confirmation
        assert seen_alone <= set(found.culprits)
    if confirmed:
        assert all(failed.count(frozenset({c})) >= 1 for c in found.culprits)
    assert not set(found.cleared) & (w.culprits | set().union(*found.unexplained))
    if not found.error:
        settled = {*found.culprits, *found.cleared}.union(*found.unexplained)
        assert settled == set(w.items) and set(found.culprits) == w.culprits
    return found


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"p": 0.1},
        {"pool_size": "zigzag"},
        {"risk": {"i03": 0.9, "i07": 0.2}, "background": frozenset({"base"})},
        {"confirmed": True},
        {"confirmed": True, "confirm_singles": False, "pool_size": "gallop"},
    ],
)
def test_split_clusters_answers_for_every_failure_it_saw(kwargs):
    for seed in range(12):

        def world():
            return World.random(
                36, p=0.1, pair_rate=0.002, cluster_size=6, together=0.6, seed=seed
            )

        w = world()
        kwargs = {**kwargs, "clusters": w.clusters[:4]}  # the other items stand alone
        whole = _split_clusters_on(w, **kwargs)
        assert not whole.error
        for cut in range(whole.runs):
            short = _split_clusters_on(world(), max_runs=cut, **kwargs)
            assert short.error == f"max_runs ({cut}) reached" and not short.errored
            broke = _split_clusters_on(world(), error_at=cut, **kwargs)
            assert broke.error == "gone" and broke.errored


def test_split_clusters_out_of_time_says_so_with_the_callers_budget():
    found = split_clusters(
        "abc", as_oracle(lambda s: False), clusters=[], max_seconds=0
    )
    assert found.error == "max_seconds (0) reached" and found.runs == 0


@pytest.mark.parametrize("clusters", [["abc"], []])
def test_split_clusters_confirms_each_culprit_once(clusters):
    confirmed = []

    def confirm(s):
        confirmed.append(s)
        return Outcome(s, Verdict.FAIL if "f" in s else Verdict.PASS)

    ran = []
    found = split_clusters(
        "abcdef",
        as_oracle(lambda s: ran.append(s) or not s & {"b", "f"}),
        clusters=clusters,
        confirm=confirm,  # 'b' does not reproduce
        background=frozenset("z"),
    )
    assert found.culprits == ["f"] and found.refuted == [frozenset("b")]
    assert "b" not in found.cleared and any("b" in u for u in found.unexplained)
    assert sorted(map(sorted, confirmed)) == [["b", "z"], ["f", "z"]]
    assert all("z" in s for s in ran) and ran.count(frozenset("fz")) == 1
    assert found.runs == len(ran) + len(confirmed)


def test_the_riskiest_member_makes_a_cluster_risky():
    ran = []
    split_clusters(
        "abcdefgh",
        as_oracle(lambda s: ran.append(s) or "d" not in s),
        clusters=["ab", "cd", "ef"],
        risk={"d": 0.9, "c": 0.1},
    )
    # The risky cluster runs first and alone, then its risky member does.
    assert ran[0] == frozenset("cd") and frozenset("d") in ran


def test_the_risk_of_a_member_counts_inside_its_cluster_too():
    ran = []
    split_clusters(
        "abcdefgh",
        as_oracle(lambda s: ran.append(s) or "g" not in s),
        clusters=["abcdefgh"],
        risk={"g": 0.9},
    )
    assert ran[:2] == [frozenset("abcdefgh"), frozenset("g")]


def test_p_and_pool_size_say_how_clusters_are_pooled():
    pairs = [f"{a}{b}" for a, b in zip("abcdefgh", "ABCDEFGH")]
    items = "".join(pairs)

    def first_pool(**kwargs):
        ran = []
        ev = as_oracle(lambda s: ran.append(s) or True)
        split_clusters(items, ev, clusters=pairs, **kwargs)
        return ran[0]

    assert len(first_pool()) == 2  # one cluster: gallop starts from an eighth of 8
    assert len(first_pool(p=0.01)) == 16
    seen = []
    assert len(first_pool(pool_size=lambda state: seen.append(state) or 3)) == 6
    assert seen[0].total == 8  # clusters, not items


def test_a_mapping_of_clusters_is_refused():
    with pytest.raises(TypeError, match="groups of items"):
        localize("ab", lambda s: True, clusters={"a": "one", "b": "one"})


def test_clustered_worlds_keep_the_share_of_broken_items():
    def broken(**kwargs):
        worlds = [World.random(100, p=0.1, seed=s, **kwargs) for s in range(300)]
        return sum(len(w.culprits) for w in worlds) / 300 / 100

    assert 0.08 < broken(cluster_size=5, together=0.5) < 0.12
    assert 0.09 < broken() < 0.11
    with pytest.raises(ValueError, match="together"):
        World.random(10, p=0.5, cluster_size=5, together=0.3)


def test_clusters_cut_short_leave_nothing_with_a_forced_verdict():
    for seed in range(10):
        for max_runs in (1, 4, 9, 16):
            w = World.random(40, p=0.1, cluster_size=5, together=0.6, seed=seed)
            found, passed, failed = _cut_short(
                w, clusters=w.clusters, max_runs=max_runs
            )
            assert w.culprits <= found.dropped | found.undecided
            assert found.dropped <= w.culprits
            assert not any(f <= found.kept | found.cleared for f in failed)


def test_a_failing_pair_is_not_run_again_whole():
    ran = []
    ev = as_oracle(lambda s: ran.append(s) or "a" not in s)
    assert split_clusters("abcdef", ev, clusters=["ab"]).culprits == ["a"]
    assert ran.count(frozenset("ab")) == 1


def test_deduced_singles_can_be_believed_inside_a_cluster_too():
    ev = as_oracle(lambda s: "c" not in s)
    checked = split_clusters("abc", ev, clusters=["abc"])
    believed = split_clusters("abc", ev, clusters=["abc"], confirm_singles=False)
    assert checked.culprits == believed.culprits == ["c"]
    assert believed.runs == checked.runs - 1


# --- What the review of the merged work found --------------------------------------


def test_a_known_conflict_with_another_item_blames_nobody():
    """A search on fewer items is told what an earlier one found."""
    for strategy in STRATEGIES:
        found = localize(
            "abc", lambda s: True, known_conflicts=["az", "yz"], strategy=strategy
        )
        assert found.kept == frozenset("abc") and not found.conflicts, strategy


def test_tiers_and_a_cached_oracle_may_answer_with_bools():
    seen = []
    oracle = tiered(
        lambda s: True,
        cached(lambda s: "b" not in s),
        on_tier=lambda index, subset, outcome: seen.append(outcome.verdict),
    )
    assert localize("abc", oracle).culprits == [frozenset("b")]
    assert set(seen) == {Verdict.PASS, Verdict.FAIL}


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("p, pair_rate", [(0.05, 0.0), (0.0, 0.003), (0.05, 0.003)])
def test_a_budget_of_runs_is_never_passed(strategy, p, pair_rate):
    for seed in range(6):
        for max_runs in (0, 1, 3, 8, 20, 45):
            w = World.random(60, p=p, pair_rate=pair_rate, seed=seed)
            found = localize(
                w.items,
                w.oracle,
                strategy=strategy,
                max_runs=max_runs,
                confirm=w.oracle,
            )
            assert w.runs == found.runs <= max_runs
            assert w.culprits <= found.dropped | found.undecided
            if "max_sets" not in found.stopped_because:
                assert f"max_runs ({max_runs}) reached" in found.stopped_because


def test_a_search_may_finish_the_shrink_it_is_in():
    """mergeset counts on it: a set seen failing is then in a conflict."""
    items = [f"m{k:02}" for k in range(64)]
    pair = frozenset({"m03", "m40"})
    oracle = as_oracle(lambda s: not pair <= s)
    state = find_maximal_good_sets(items, oracle, max_evaluations=1)
    assert state.conflicts == [pair] and state.evaluations > 1
    state = find_maximal_good_sets(
        items, oracle, max_evaluations=1, finish_shrink=False
    )
    assert not state.conflicts and state.evaluations == 1
    assert state.stopped_because == "max_evaluations (1) reached"


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_seconds_are_looked_at_before_each_run(strategy, monkeypatch):
    """Finding these two takes 16 runs, each as long as a third of the budget."""
    now = [0.0]
    for clock in ("time", "monotonic"):
        monkeypatch.setattr(time, clock, lambda: now[0])
    items = [f"m{k:02}" for k in range(64)]

    def slow(subset):
        now[0] += 1.0
        return not {"m03", "m40"} <= subset

    found = localize(items, slow, strategy=strategy, max_seconds=3.0)
    assert found.runs == 3 and not found.exhausted and not found.conflicts
    assert found.stopped_because.endswith("max_seconds (3.0) reached")
    assert localize(items, slow, strategy=strategy, max_seconds=0).runs == 0


def test_an_answer_remembered_is_not_refused_for_want_of_budget():
    """Four runs of the rounds and one of the search say it all."""
    found = localize(
        "abc", lambda s: not {"a", "b"} <= s, strategy="two-round", max_runs=5
    )
    assert found.runs == 5 and found.interactions == [frozenset("ab")]


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("verdict", [Verdict.SKIPPED, Verdict.ERROR])
def test_no_answer_is_not_a_pass(strategy, verdict):
    calls = []

    def first_fails(subset):
        calls.append(subset)
        return Outcome(subset, Verdict.FAIL if len(calls) == 1 else verdict, note="max")

    found = localize("abcd", first_fails, strategy=strategy)
    assert found.error == "max" and not found.conflicts and len(calls) == 2


@pytest.mark.parametrize("needed", [("a", "b"), ["a", "b"], {"a", "b"}])
def test_several_prerequisites_are_refused(needed):
    with pytest.raises(ValueError, match="needs one other"):
        localize("abc", lambda s: True, depends_on={"c": needed})


def test_a_prerequisite_may_be_a_tuple():
    items = [("m", 1), ("m", 2), ("m", 3)]
    needs = {items[1]: items[0], items[2]: ("m", 9)}  # the last one is not an item here
    found = localize(items, lambda s: items[0] not in s, depends_on=needs)
    assert found.kept == {items[2]}
    # Neither names several items: a child, and a parent, that are not items here.
    for needs in ({"z": ["a", "b"]}, {"b": ("a", 9)}):
        assert localize("ab", lambda s: True, depends_on=needs).kept == frozenset("ab")


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_check_that_fails_on_nothing_blames_nobody(strategy):
    found = localize("abcd", lambda s: False, strategy=strategy)
    assert "no item at all" in found.error and not found.conflicts
    assert found.undecided == frozenset("abcd") and not found.exhausted


def test_the_empty_set_is_run_again_before_it_clears_everyone():
    """It failed once; ``a`` and ``b`` fail each time."""
    seen = []

    def flaky(subset):
        seen.append(subset)
        return not subset and seen.count(subset) > 1

    found = localize("ab", flaky, confirm=flaky)
    assert found.culprits == [frozenset("a"), frozenset("b")] and not found.error


def test_a_set_that_has_just_passed_with_its_prerequisite_is_not_run_again():
    again = iter([True, False, False])
    found = localize(
        "ab",
        lambda s: "b" not in s,
        depends_on={"b": "a"},
        strategy="conflicts",
        confirm=lambda s: next(again),
    )
    assert found.kept == frozenset("ab") and not found.conflicts


def test_a_set_that_has_just_passed_is_not_run_until_it_fails():
    again = iter([True, False])
    found = localize("a", lambda s: not s, confirm=lambda s: next(again))
    assert found.kept == frozenset("a") and not found.conflicts
    assert found.suspected_flakes == [frozenset("a")]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_every_run_is_told(strategy):
    told = []
    found = localize(
        "abcdefgh",
        lambda s: "c" not in s,
        strategy=strategy,
        use_cache=False,
        on_event=lambda name, payload: told.append(name),
    )
    assert sum(name in ("split_run", "evaluated") for name in told) == found.runs


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_a_wrong_argument_is_refused_before_any_run(strategy):
    def never(subset):
        raise AssertionError("it ran")

    with pytest.raises(ValueError, match="p is a probability"):
        localize("abc", never, strategy=strategy, p=5)
    with pytest.raises(ValueError, match="shrink is one of"):
        localize("abc", never, strategy=strategy, shrink="halves")
    found = localize("abc", lambda s: not {"a", "c"} <= s, shrink="halve")
    assert found.interactions == [frozenset("ac")]
