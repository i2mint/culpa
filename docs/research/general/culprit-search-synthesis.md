# Integrate everything, test once, localise on failure: research synthesis

*2026-12-20 · scope: adaptive and non-adaptive group testing with d unknown, delta debugging and its probabilistic variants, interactions, noisy oracles, tiers of unequal cost, CI batch testing, big bang versus incremental migration, oracles for a rewrite, LLM code translation error rates · requested for: the design of `culpa` and the decision rule its users apply when validating a bulk migration*

## Summary and recommendation

- **The problem is group testing, and the right search is adaptive splitting tuned to the failure rate.** For `n` items each broken with probability `p`, no adaptive search can need fewer than `n h(p)` runs on average (`h` the binary entropy). Generalised binary splitting with a pool size tuned to `p` comes within about 1.5% of that bound; optimal Dorfman pooling needs 1.3 to 3 times more; repeated halving of the whole remaining set is worse than Dorfman [1][2] (report 01). `culpa.split.split_culprits` implements the tuned splitter and measures on the bound (21.8, 67.8 and 237.2 runs at `n = 500`, `p` = 0.005, 0.02, 0.1, against a bound of 22.7, 70.7, 234.5).
- **Interactions are minimal failing sets of two or more, and need a different search.** Halving assumes items fail on their own; when both halves of a failing pool pass, the failure needs members of both. The "complex" model of group testing is learning a hidden hypergraph, whose edges are exactly the minimal unsatisfiable subsets, so a QuickXplain-style shrinker is the right tool for them [3][4] (reports 01, 03). `culpa.localize` runs the splitter for single culprits, then mergeset's conflict search (QuickXplain plus Reiter's hitting sets) on whatever still fails, and keeps only a set that passed as a whole.
- **Big bang or increments is the same question as pool size.** Validating `n` items in increments of `k` is pooling with pools of `k`: `k = n` is the big bang, `k = 1` a one-unit strangler. With an adaptive search the pool size barely matters below Ungar's ceiling `p ≈ 0.382` (the model is flat within a few percent from the pool where it fails half the time up to the whole set), and above the ceiling nothing beats one at a time [5]. Increments win only when a failing increment can be split only member by member (then the best `k ≈ 1 + 1/√p`, Dorfman [6]), when parallel machines make wall-clock time the cost [1], or when part of a run's cost grows with the pool (best `k ≈ √(ρ/p)` with `ρ` the fixed share of a run's cost, derived in report 02).
- **The lever is `p`, and cheap per-item tiers move it.** LLM translation of a class passes its tests only 8 to 29% of the time on a class-level benchmark (39 to 92% compile) [7], and 25% of method fragments were validated in a repository-level pipeline [8]: a raw `p` of 0.1 to 0.5, near or above the ceiling. A per-unit compile check and a per-unit differential test bring the residual `p` to where the big bang pays. Tests in a series should run in order of cost per probability of failing [9] (report 02).
- **One run of many scenarios is many tests.** An end-to-end suite of `m` scenarios is `m` pools at once, with the coverage matrix as the design. Items touched by a passing scenario are cleared (the COMP rule), a failing scenario with one uncleared item names it (the DD rule), and the Ochiai score ranks the rest; on real faults the choice among suspiciousness formulas makes little difference [10] (report 04). `culpa.read_spectrum` does this; on simulated worlds it cuts the localisation runs by about 40%.
- **Noise is one-sided by default, and ERROR is an erasure.** At scale a PASS is reliable and a FAIL can be a flake; Google's flake-aware culprit finder keeps a posterior with a "no culprit" hypothesis and reruns only to decide [11]. Infrastructure errors are a third outcome: under erasure noise adaptive search loses only the erased runs [1] (report 02). `culpa` stops on ERROR and confirms each minimal failing set once (`confirm=`); a Bayesian posterior is the next step (open questions).
- **No library covers this end to end**: picire is a binary ddmin engine, google-research/group_testing a JAX research code base, git_bayesect a linear-order bisector (reports 01-03, and the package gate). `culpa` writes the core, which is small, with no dependency.

## What `culpa` implements, and from where

| need | research | in culpa | status |
|---|---|---|---|
| single culprits near the bound | Hwang's generalised binary splitting [2], Aldridge's rate-tuned splitting [1] | `split.split_culprits`, `pooling` | done; for `d` unknown, `pool_size=` picks the rule: a coarse start that estimates from the first failing pool on (default), a Laplace estimate from the start, or a zig-zag |
| interactions (minimal failing sets of 2+) | QuickXplain [4], hypergraph learning [3], Reiter's duality [12] | `search.find_maximal_good_sets` (from mergeset), with `split=` for several culprits at once | done |
| what to keep | maximal good set, cheapest hitting set [12] | `Localization.kept`, run as a whole | done |
| unequal priors | ordered risk partitions [13], ProbDD [14] | `risk=`: risky items alone, the rest pooled by risk | done (simple rule) |
| tiers of unequal cost | series-system testing order `c/q` [9] | `tiered(...)`, `known_culprits=` | done; ordering is the caller's |
| one run, many scenarios | COMP and DD decoding [1], Ochiai [10] | `spectrum.read_spectrum` | done |
| flaky oracle | one-sided noise, confirmation [11] | `confirm=` | done (`until_sure`: reruns to a posterior); steering the search by it: open, [#19](https://github.com/i2mint/culpa/issues/19) |
| parallel machines | tests-versus-rounds menu [1] | not yet | open |
| expected cost, the decision | Dorfman [6], Ungar [5], Najafi et al. [15], information bound [1] | `plan.funnel`, `plan.big_bang_runs` | done |

## The decision rule, with the formulas

Symbols: `n` items, `p` the probability one is broken, `h(p) = -p log2 p - (1-p) log2(1-p)`, `C` the cost of one run of the expensive oracle, `c_t` and `q_t` the per-item cost and catch rate of a cheap tier `t`, `I` the expected number of interacting pairs.

1. **Residual rate after the cheap tiers:** `p' = p ∏_t (1 - q_t)`, at a cost of `n Σ_t c_t`.
2. **One at a time:** `n C`.
3. **Increments of `k`, a failing increment tested member by member (Dorfman):** `n C (1/k + 1 - (1-p')^k)`, best near `k = 1 + 1/√p'` [6]; with run cost `a + b k`, near `√(ρ/p')`, `ρ = a/(a+b)` (report 02, derived there).
4. **Big bang, then adaptive search:** `C (1 + n (h(p') + p'/2) + 2 I log2 n)`. The `n h(p')` term is the bound [1], `p'/2` a confirming run for each culprit the halving only deduced, `2 log2 n` per interaction is QuickXplain on a conflict of two [4]. This model is calibrated on `culpa`'s own search (within about 10% on random worlds) and is not a measurement on software: no study comparing big bang and incremental integration cost on real systems was found (report 04).
5. **Choose the cheapest, then check the conditions the formulas assume:** the oracle can run any subset (a swap seam), items fail independently (correlated failures: fix the shared cause first), the oracle's own noise is measured (run the original against itself, as Diffy does [16]).

**Worked example** (invented figures). A codebase of `n = 180` modules is translated to another language by an LLM. The behavioural failure rate per module is taken as `p = 0.35`, inside the 0.1 to 0.5 range of report 05. One run of the end-to-end suite takes 25 minutes.

- Without tiers, `p` is near the ceiling: one at a time costs 180 runs (4,500 minutes) and the big bang 202 runs (5,041 minutes). One at a time wins.
- With two per-module tiers, compile alone (1 minute, catches 40%) and a per-module differential test (6 minutes, catches 60% of the rest), the residual is `p' = 0.35 × 0.6 × 0.4 = 0.084`. The tiers cost 1,260 minutes. The big bang then needs 84.5 runs (89 measured on random worlds), 3,371 minutes in all. Increments of 4 cost 3,717 minutes, one at a time 5,760.
- With two interacting pairs, the big bang needs 114 runs (122 measured), 4,121 minutes in all.
- If the suite's scenarios come with coverage, reading the first failing run as a spectrum saves about 40% of the localisation runs again (`culpa.read_spectrum`).

So the tiers turn the answer from "one at a time" into "big bang": 25% fewer minutes than the best option without tiers, on fewer than half the end-to-end runs. The answer flips back when the tiers catch little, or when no swap seam lets the oracle run an arbitrary subset.

## Migration practice, and how it localises

- **Big bang versus strangler.** The field's default for a rewrite is incremental replacement behind a seam (the strangler fig) [17]. Its localisation is by construction: one unit changes per oracle call, which is one-at-a-time testing. The systems that translate whole repositories with models do the same: AlphaTrans runs each translated method inside the original program through a polyglot runtime, SACTOR links each translated function through FFI and runs the project's tests [8][18] (report 05). Translate everything and then bisect by swapping units back is the other direction. It pays only when the residual `p` is low (above).
- **The oracle for a rewrite is differential.** It compares the new system against the old, by golden master (characterisation tests), back-to-back testing, or replay of recorded traffic with the old system run against itself to learn its noise [16][19] (report 04). Each scenario's outcome is a pool test; its coverage is the pool.
- **Failures cluster.** Shared causes (a wrong type mapping, a global, a missing import) hit many units at once: 67.6% of the failures in one repository-level benchmark were dependency errors [20]. Nobody has measured the correlation (report 05). Pools along dependency-closed clusters, and a fix-the-shared-cause-then-rerun step, are the practical answer.

## Open questions

- A Bayesian posterior carried through the search (`until_sure` has one for each suspect it reruns), and information gain per unit cost as the next-test rule (report 02 gives the closed forms; Google's finder is the model [11]).
- The tests-versus-rounds menu for `M` parallel machines (report 01, §3).
- A pool-size rule with the proven competitive bound (1.431 times the optimum for a known `d`, report 01, §1): `'zigzag'` is a simplification without one.
- A learned clustered prior (beta-binomial, or latent shared causes along the dependency graph): `clusters=` takes groups the caller knows. And a measurement of how translation failures co-occur. No study reports one.
- The first measured comparison of big bang against increments on a real migration. Record runs, costs, `p` and catch rates per wave, and the formulas above become fitted rather than assumed.

## REFERENCES

Theme reports (each with its full reference list, every entry marked by how it was read): [01 group testing core](01-group-testing-core.md) (with [the script behind its numbers](01-group-testing-core-example.py)), [02 noisy, costly, Bayesian](02-noisy-costly-bayesian.md), [03 delta debugging, CI batching, culprit finding](03-dd-ci-culprit.md), [04 big bang versus incremental, oracles for a rewrite](04-migration-oracles.md), [05 LLM code translation](05-llm-translation.md). A source cited by two reports keeps the weaker of its two marks.

1. [Aldridge M, Johnson O, Scarlett J. Group testing: an information theory perspective. Found Trends Commun Inf Theory. 2019;15(3-4):196-392](https://arxiv.org/abs/1902.06002) (read)
2. [Hwang FK. A method for detecting all defective members in a population by group testing. J Am Stat Assoc. 1972;67(339):605-8](https://doi.org/10.1080/01621459.1972.10481257) (secondary: via [1])
3. Hidden hypergraph learning and complexes, as surveyed in [1], chapter 5 (secondary: via [1]); see report 01, §4.
4. [Junker U. QUICKXPLAIN: preferred explanations and relaxations for over-constrained problems. AAAI-04. 2004:167-72](https://cdn.aaai.org/AAAI/2004/AAAI04-027.pdf) (secondary: via mergeset's RESEARCH.md)
5. [Ungar P. The cutoff point for group testing. Commun Pure Appl Math. 1960;13(1):49-54](https://doi.org/10.1002/cpa.3160130105) (secondary: via report 01)
6. [Dorfman R. The detection of defective members of large populations. Ann Math Stat. 1943;14(4):436-40](https://doi.org/10.1214/aoms/1177731363) (secondary: via [1])
7. [Xue P, et al. ClassEval-T: evaluating large language models in class-level code translation. arXiv:2411.06145](https://arxiv.org/abs/2411.06145) (read)
8. [Ibrahimzada AR, et al. AlphaTrans: a neuro-symbolic compositional approach for repository-level code translation and validation. FSE 2025. arXiv:2410.24117](https://arxiv.org/abs/2410.24117) (read, via report 05)
9. [Ünlüyurt T. Sequential testing problem: a follow-up review. 2025. arXiv:2511.15742](https://arxiv.org/abs/2511.15742) (read, via report 02); and its 2004 review in Discrete Appl Math 142:189-205 (abstract)
10. [Pearson S, Campos J, Just R, et al. Evaluating and improving fault localization. ICSE 2017:609-20](https://homes.cs.washington.edu/~rjust/publ/fault_localization_effectiveness_icse_2017.pdf) (read)
11. [Henderson TAD, Dorward B, Nickell E, Johnston C, Kondareddy A. Flake aware culprit finding. ICST 2023 Industry Track](https://hackthology.com/flake-aware-culprit-finding.html) (read)
12. [Reiter R. A theory of diagnosis from first principles. Artif Intell. 1987;32(1):57-95](https://www.sciencedirect.com/science/article/pii/0004370287900622) (secondary: via mergeset's RESEARCH.md)
13. Ordered partitions for heterogeneous Dorfman testing, as cited in report 01 (§5) (secondary)
14. [Wang G, Shen R, Chen J, Xiong Y, Zhang L. Probabilistic delta debugging. ESEC/FSE 2021](https://xiongyingfei.github.io/papers/FSE21a.pdf) (read, via report 03)
15. [Najafi A, Rigby PC, Shang W. Bisecting commits and modeling commit risk during testing. ESEC/FSE 2019:279-89](https://doi.org/10.1145/3338906.3338944) (read)
16. [Diffy: testing services without writing tests. Twitter Engineering, 2015](https://blog.x.com/engineering/en_us/a/2015/diffy-testing-services-without-writing-tests) (abstract, via report 04)
17. [Fowler M. Strangler fig. 2024](https://martinfowler.com/bliki/StranglerFigApplication.html) (read, via report 04)
18. [SACTOR: LLM-driven correct and idiomatic C to Rust translation with static analysis and FFI-based verification. arXiv:2503.12511](https://arxiv.org/abs/2503.12511) (read, via report 05)
19. McKeeman WM. Differential testing for software. Digital Technical Journal. 1998;10(1):100-7 (secondary: citation only, via report 04; original not found online)
20. [RustRepoTrans: repository-level context code translation benchmark targeting Rust. arXiv:2411.13990](https://arxiv.org/abs/2411.13990) (read, via report 05)
