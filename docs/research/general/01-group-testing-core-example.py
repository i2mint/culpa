"""Worked example for the group-testing-core research report (theme 1).

Expected number of tests to classify n items, each defective independently with
probability p (the i.i.d. / binomial prior), under several classical strategies.
Exact dynamic programmes where they exist, closed forms where the literature gives
them, Monte Carlo for the adaptive splitting algorithms.

Validation: the dynamic programmes reproduce Table 1 of Malinovsky & Albert
(arXiv:2102.03652) for N = 100 (printed at the start).

Run: python -I 01-group-testing-core-example.py
"""

import math
import random
from functools import lru_cache

# ---------------------------------------------------------------- closed forms


def h2(p):
    """Binary entropy in bits."""
    return 0.0 if p in (0, 1) else -p * math.log2(p) - (1 - p) * math.log2(1 - p)


def dorfman_group_total(k, q):
    """Expected tests for one Dorfman group of size k (Dorfman 1943)."""
    return 1.0 if k == 1 else 1 + k * (1 - q**k)


def dorfman_prime_group_total(k, q):
    """Modified Dorfman D': skip the last individual when inferable (Sobel-Groll 1959)."""
    if k == 1:
        return 1.0
    return k * (1 - q**k) + 1 - (1 - q) * q ** (k - 1)


def sterrett_group_total(k, q):
    """Sterrett (1957) via the Sobel-Groll (1959) closed form, times k."""
    if k == 1:
        return 1.0
    return 2 * k - (k - 2) * q - (1 - q ** (k + 1)) / (1 - q)


def best_partition(N, group_total):
    """Optimal partition of N items into groups (DP over the last group size)."""
    best = [0.0] + [math.inf] * N
    arg = [0] * (N + 1)
    for n in range(1, N + 1):
        for k in range(1, n + 1):
            v = best[n - k] + group_total(k)
            if v < best[n]:
                best[n], arg[n] = v, k
    # recover sizes
    sizes, n = [], N
    while n:
        sizes.append(arg[n])
        n -= arg[n]
    return best[N], sorted(set(sizes))


def optimal_nested(N, p):
    """Sobel-Groll optimal nested procedure R1, exact DP, O(N^3).

    G[n]    : expected tests for n binomial items.
    H[m][n] : a 'defective set' of m items known to hold >= 1 defective, plus n binomial.
    """
    q = 1 - p
    G = [0.0] * (N + 1)
    H = {}  # (m, n) -> value

    def Hv(m, n):
        return G[n] if m == 1 else H[(m, n)]

    for t in range(1, N + 1):
        for m in range(2, t + 1):  # H with total t, increasing m
            n = t - m
            qm = q**m
            best = math.inf
            for x in range(1, m):
                a = (
                    q**x * (1 - q ** (m - x)) / (1 - qm)
                )  # P(x-subset negative | set positive)
                v = a * Hv(m - x, n) + (1 - a) * Hv(x, n + m - x)
                if v < best:
                    best = v
            H[(m, n)] = 1 + best
        best = math.inf
        for x in range(1, t + 1):
            v = q**x * G[t - x] + (1 - q**x) * Hv(x, t - x)
            if v < best:
                best = v
        G[t] = 1 + best
    return G[N]


def li_s_stage(p, s, kmax=400):
    """Li (1962) s-stage per-item cost, infinite population, nested groups.

    cost = 1/k1 + sum_{i=2..s} (1 - q^{k_{i-1}}) / k_i, with k_s = 1.
    Optimised over integers k1 > k2 > ... > k_{s-1} > 1 by coordinate descent.
    """
    q = 1 - p

    def cost(ks):
        ks = list(ks) + [1]
        c = 1 / ks[0]
        for i in range(1, len(ks)):
            c += (1 - q ** ks[i - 1]) / ks[i]
        return c

    if s == 1:
        return 1.0, []
    # geometric start: k_i = p^{-(s-i)/s}
    ks = [max(2, round(p ** (-(s - i) / s))) for i in range(1, s)]
    best = cost(ks)
    improved = True
    while improved:
        improved = False
        for j in range(len(ks)):
            for cand in range(2, kmax):
                trial = ks[:j] + [cand] + ks[j + 1 :]
                c = cost(trial)
                if c < best - 1e-12:
                    best, ks, improved = c, trial, True
    return best, ks


def aldridge_bs_rate(p, s):
    """Aldridge (2019) binary splitting with m = 2^s: E[T]/n ~ F/E (survey Thm 5.18)."""
    b, m = p, 2**s
    E = (1 + m * (1 - b) ** (m + 1) - (m + 1) * (1 - b) ** m) / b + m * (1 - b) ** m
    F = 1 + (1 - (1 - b) ** m) * s
    return F / E


# ---------------------------------------------------------------- simulations


def _find_one(group, is_def, counter):
    """Binary search inside a group known to be positive. Returns (defective, cleared)."""
    cleared = []
    A = list(group)
    while len(A) > 1:
        B = A[: len(A) // 2]
        counter[0] += 1
        if any(is_def[i] for i in B):
            A = B
        else:
            cleared.extend(B)
            A = A[len(A) // 2 :]
    return A[0], cleared


def hwang_gbs(n_items, is_def, d):
    """Hwang (1972) generalised binary splitting, d known (an oracle benchmark)."""
    counter = [0]
    U = list(range(n_items))
    while U and d > 0:
        n = len(U)
        if n <= 2 * d - 2:
            for idx, i in enumerate(U):
                if d == 0 or len(U) - idx == d:
                    break
                counter[0] += 1
                d -= is_def[i]
            return counter[0]
        l = n - d + 1
        alpha = int(math.floor(math.log2(l / d)))
        G = U[: 2**alpha]
        counter[0] += 1
        if not any(is_def[i] for i in G):
            U = U[2**alpha :]
        else:
            dfc, cleared = _find_one(G, is_def, counter)
            gone = set(cleared) | {dfc}
            U = [i for i in U if i not in gone]
            d -= 1
    return counter[0]


def repeated_bs(n_items, is_def):
    """Repeated binary splitting from the whole remaining set (d unknown): k log2 n + O(k)."""
    counter = [0]
    U = list(range(n_items))
    while U:
        counter[0] += 1
        if not any(is_def[i] for i in U):
            break
        dfc, cleared = _find_one(U, is_def, counter)
        gone = set(cleared) | {dfc}
        U = [i for i in U if i not in gone]
    return counter[0]


def fixed_m_bs(n_items, is_def, m):
    """Aldridge Algorithm 5.1: test the next m items; on positive, binary-search one defective."""
    counter = [0]
    U = list(range(n_items))
    while U:
        G = U[:m]
        counter[0] += 1
        if not any(is_def[i] for i in G):
            U = U[m:]
            continue
        dfc, cleared = _find_one(G, is_def, counter)
        gone = set(cleared) | {dfc}
        U = [i for i in U if i not in gone]
    return counter[0]


def zigzag_bs(n_items, is_def):
    """d unknown, p unknown: a simplified zig-zag-style heuristic (not a published algorithm).

    Group size 2^s; s goes up by one after a negative test and down by one after a
    positive group yields a defective, in the spirit of the zig-zag strategies of
    Cheng, Du and Xu (2014) and Wu et al. (arXiv:2310.09320). Starts with the whole set.
    """
    counter = [0]
    U = list(range(n_items))
    s = math.ceil(math.log2(max(n_items, 1)))
    while U:
        m = min(2**s, len(U))
        G = U[:m]
        counter[0] += 1
        if not any(is_def[i] for i in G):
            U = U[m:]
            s += 1
            continue
        dfc, cleared = _find_one(G, is_def, counter)
        gone = set(cleared) | {dfc}
        U = [i for i in U if i not in gone]
        s = max(s - 1, 0)
    return counter[0]


def simulate(n, p, reps=4000, seed=0):
    rng = random.Random(seed)
    s_best = min(range(0, 12), key=lambda s: aldridge_bs_rate(p, s))
    tot = {"gbs_known_d": 0, "repeated_bs": 0, "fixed_m_bs": 0, "zigzag": 0}
    for _ in range(reps):
        is_def = [rng.random() < p for _ in range(n)]
        d = sum(is_def)
        tot["gbs_known_d"] += hwang_gbs(n, is_def, d) if d else 1
        tot["repeated_bs"] += repeated_bs(n, is_def)
        tot["fixed_m_bs"] += fixed_m_bs(n, is_def, 2**s_best)
        tot["zigzag"] += zigzag_bs(n, is_def)
    return {k: v / reps for k, v in tot.items()}, 2**s_best


# ---------------------------------------------------------------- main


def main():
    print("Validation against Malinovsky & Albert 2021, Table 1 (N = 100):")
    for p in (0.01, 0.05, 0.10):
        q = 1 - p
        dp, _ = best_partition(100, lambda k: dorfman_prime_group_total(k, q))
        st, _ = best_partition(100, lambda k: sterrett_group_total(k, q))
        r1 = optimal_nested(100, p)
        print(f"  p={p}: D'={dp:.3f}  S={st:.3f}  R1={r1:.3f}  H={100 * h2(p):.3f}")

    n = 500
    print(f"\nWorked example, n = {n}")
    for p in (0.005, 0.02, 0.10):
        q = 1 - p
        d_bar = n * p
        dorf, dsz = best_partition(n, lambda k: dorfman_group_total(k, q))
        dprime, _ = best_partition(n, lambda k: dorfman_prime_group_total(k, q))
        ster, ssz = best_partition(n, lambda k: sterrett_group_total(k, q))
        k_samuels = 1 + int(p**-0.5)
        li = {s: li_s_stage(p, s) for s in (2, 3, 4, 5, 6)}
        s_li = min(li, key=lambda s: li[s][0])
        r1 = optimal_nested(n, p)
        sim, m_best = simulate(n, p)
        s_al = int(math.log2(m_best))
        print(f"\n p = {p}  (E[d] = {d_bar:g})")
        print(f"  one at a time                 : {n}")
        print(
            f"  Dorfman, optimal partition    : {dorf:.1f}  (group sizes {dsz}; Samuels k* in {{{k_samuels},{k_samuels + 1}}})"
        )
        print(f"  Dorfman approx n*2*sqrt(p)    : {n * 2 * math.sqrt(p):.1f}")
        print(f"  Dorfman D' optimal partition  : {dprime:.1f}")
        print(f"  Sterrett optimal partition    : {ster:.1f}  (group sizes {ssz})")
        for s in sorted(li):
            print(
                f"  Li {s}-stage (infinite pop.)   : {n * li[s][0]:.1f}  k={li[s][1]}"
            )
        print(
            f"  Li approx e*n*p*ln(1/p)       : {n * math.e * p * math.log(1 / p):.1f}  (best s found: {s_li}; ln(1/p) = {math.log(1 / p):.1f})"
        )
        print(
            f"  Aldridge BS m=2^s closed form : {n * aldridge_bs_rate(p, s_al):.1f}  (m = {m_best})"
        )
        print(f"  Aldridge BS m=2^s simulated   : {sim['fixed_m_bs']:.1f}")
        print(f"  Hwang GBS, d known (oracle)   : {sim['gbs_known_d']:.1f}")
        print(f"  repeated BS from whole set    : {sim['repeated_bs']:.1f}")
        print(f"  zig-zag-style, d and p unknown: {sim['zigzag']:.1f}")
        print(f"  optimal nested R1 (exact DP)  : {r1:.1f}")
        print(f"  lower bound n*h(p)            : {n * h2(p):.1f}")
        print(
            f"  log2 C(n, E[d])               : {math.log2(math.comb(n, round(d_bar))):.1f}"
        )
        e_lb = sum(
            math.comb(n, d) * p**d * q ** (n - d) * math.log2(math.comb(n, d))
            for d in range(n + 1)
        )
        print(f"  E_d[log2 C(n,d)] (d known)    : {e_lb:.1f}")


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------- parallel depth


def parallel_blocks_bs(n, p, m, reps=4000, seed=1):
    """Split n items into blocks of m; each block runs repeated binary splitting
    (test the block's remaining items, find one defective, repeat) on its own machine.
    Returns (mean total tests, mean rounds = max per-block sequential tests)."""
    rng = random.Random(seed)
    T = R = 0
    for _ in range(reps):
        is_def = [rng.random() < p for _ in range(n)]
        per_block = []
        for start in range(0, n, m):
            block = list(range(start, min(start + m, n)))
            sub = [is_def[i] for i in block]
            per_block.append(repeated_bs(len(block), sub))
        T += sum(per_block)
        R += max(per_block)
    return T / reps, R / reps


def parallel_main():
    n = 500
    print(
        "\nParallel blocks of m, repeated binary splitting inside each block (n = 500)"
    )
    for p in (0.005, 0.02, 0.10):
        for m in (8, 16, 32, 64, 128):
            t, r = parallel_blocks_bs(n, p, m)
            print(
                f"  p={p:<6} m={m:<4} blocks={math.ceil(n / m):<3} tests={t:6.1f}  rounds={r:5.1f}"
            )


if __name__ == "__main__":
    parallel_main()
