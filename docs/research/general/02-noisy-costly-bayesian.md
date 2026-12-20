# Noisy oracles, tests of unequal cost, and Bayesian expected-cost test selection for culprit localisation

*2026-12-20 · scope: noisy group testing, noisy binary search and flake-aware culprit finding, rerun policy, sequential testing of series systems, pool-size-dependent cost and error, information-per-cost test selection (GBS, adaptive submodularity, EC²), probabilistic delta debugging, online expected-cost formulas, libraries · requested for: a generic, cost-aware adaptive culprit-localisation package over an expensive oracle*

## Summary and recommendation

- **Model noise as a channel, one-sided by default.** The group-testing literature writes any noise model as a transition function p(y | m, ℓ): the probability of outcome y from a pool of m items of which ℓ are bad [1]. Software culprit finding at scale assumes a PASS is reliable and only a FAIL can be spurious [2], which is the group-testing "addition noise" model [1]. Infrastructure errors (timeouts, a runner that died) should be a third outcome, an *erasure*, not a FAIL: under erasure noise, adaptive group testing loses only the erased fraction of tests, by simply repeating them [1]. The noise-model seam should therefore be `p(outcome | pool_size, n_bad)` with outcomes {PASS, FAIL, ERROR}, defaulting to one-sided flakes with a per-test rate.
- **Keep a posterior, not a set of verdicts.** The flake-aware culprit finder used at Google keeps a posterior over the suspects plus a "no culprit" (flake) hypothesis, updates it with the one-sided likelihood, and picks the next probe at quantiles of the posterior CDF (k parallel probes at i/(k+1)) [2]. This is a few dozen lines and is the right default for the single-culprit, ordered case (commit ranges, ordered chunks). For unordered components with several culprits, use a factorised posterior with belief propagation as the decoder [1] [3].
- **Re-test only what decides something, and decide by expected cost.** Two closed forms cover it: rerun a failing pool before localising inside it iff c(S) < (1−π_S)(1−φ_S)·V_F(S) (F4 below, derived here from the one-sided model), and confirm a final culprit with x = ⌈log(1−C)/log f̂⌉ reruns (Google's verifier [2]). Blanket reruns cost a lot and buy little: bisection with k reruns plateaus in accuracy while its cost grows linearly [2].
- **Order tiers by cost per failure probability, and batch only the fixed part of the cost.** For checks that must all pass (a series system), testing in non-decreasing order of c_t/q_t is optimal when tiers are independent [4] [5]. Pooling saves only the part of a run's cost that does not grow with the pool: with run cost a + b·k the Dorfman-optimal pool is k* ≈ √(ρ/p), ρ = a/(a+b) (F6, derived here; it reduces to the classical 1/√p when b = 0).
- **Choose the next probe by information per unit cost, with the decision as the target.** Greedy "maximise expected information gain divided by cost" is the standard heuristic, and generalized binary search has a (ln(1/p_min)+1) guarantee in the noiseless case [6]. With noise, GBS and even plain information gain can do arbitrarily badly; the EC² edge-cutting objective is provably near-optimal and stops when the *decision* (land, revert, re-translate) is fixed rather than when the culprit is known exactly [6]. Implement IG/cost as the default selector and EC² as an optional strategy.
- **Borrow ProbDD's size rule, not its machinery.** ProbDD's per-element probabilities act as round counters; a counter-based version (CDD) matches it on 76 benchmarks with ≈52% fewer queries than ddmin, and its subset size is argmax_s s(1−p_r)^s [7]. That is a one-line pool-size rule for "remove chunks that turn out to be irrelevant".
- **No library covers this end to end.** The closest are an archived Apache-2.0 research code base for Bayesian noisy group testing [8] and an MIT-licensed Bayesian bisect CLI [9]; both are worth reading, neither is worth depending on. Implement the core in plain Python (NumPy optional).

## Standard terminology

Group testing / pooled testing; item, defective (culprit), pool, test; adaptive vs non-adaptive, stage; Dorfman two-stage procedure; binary splitting (Hwang's generalized binary splitting); COMP, DD, SCOMP decoders; "only defects matter" property; noisy defective channel; binary symmetric noise (ρ), addition noise or reverse Z-channel (false positives, φ), Z-channel and dilution noise (false negatives, ϑ), erasure noise (ξ) [1]; sensitivity Se(k) and specificity Sp(k), differential misclassification (error depends on pool size) [10]; noisy binary search, probabilistic bisection algorithm (PBA), Horstein scheme, twenty questions with noise [11] [12]; culprit finding, flaky test, deflaking, rerun, verifier [2]; optimal decision tree, generalized binary search (GBS), splitting, adaptive submodularity, equivalence class determination, EC², value of information [6] [13] [14]; sequential testing problem, series (AND) and parallel (OR) systems, k-out-of-n systems, batch testing, stochastic Boolean function evaluation [4]; probabilistic delta debugging (ProbDD), expected reduction gain, 1-minimality [7].

## 1. Noisy oracles

### 1.1 Noise models and what they map to

The survey by Aldridge, Johnson and Scarlett defines a test's outcome through p(y | m, ℓ), conditionally independent across tests given the defective set (their Definition 3.1) [1]. The cases that matter here, with "positive" meaning FAIL:

| Model [1] | p(FAIL ∣ ℓ ≥ 1) | p(FAIL ∣ ℓ = 0) | Software reading |
|---|---|---|---|
| noiseless | 1 | 0 | deterministic oracle |
| addition (reverse Z), φ | 1 | φ | flaky failures, PASS reliable (Google's assumption [2]) |
| Z channel, ϑ | 1 − ϑ | 0 | a real breakage sometimes passes (intermittent bug) |
| binary symmetric, ρ | 1 − ρ | ρ | both; also the setting of classical noisy binary search |
| dilution, ϑ | 1 − ϑ^ℓ | 0 | a bug that shows only in some scenarios; more culprits, likelier FAIL |
| erasure, ξ | ? w.p. ξ | ? w.p. ξ | infrastructure error, timeout |

The general binary channel has p(1 | ℓ≥1) = 1 − ρ10 and p(1 | ℓ=0) = ρ01 [1]. Pool-size dependence (m in p(y | m, ℓ)) is what the biostatistics literature calls differential misclassification: Se(k), Sp(k) depending on pool size k [10]; Hwang's dilution model (1976) is the classical case (secondary, via [10]) [15]. In software, a flake rate that grows with the size of the integrated set is the natural analogue (estimate, see F7). Interactions (a pair that fails only together) violate the OR model itself, not just the noise model; the survey notes that without the "only defects matter" property some noise models admit no positive rate at all [1].

### 1.2 Noisy group testing: decoders and the price of noise

- **Capacity bound.** If the noise acts as a channel on the noiseless outcome, the group-testing rate (bits learned per test) cannot exceed that channel's Shannon capacity, adaptive or not (Theorem 3.1); for symmetric noise C ≤ 1 − h(ρ), h the binary entropy [1]. So, as a rule of thumb (estimate), noise multiplies the number of tests by at least 1/(1 − h(ρ)): ×1.4 at ρ = 0.05, ×2.0 at ρ = 0.11.
- **Erasures are cheap.** Adaptive capacity under erasure noise is exactly 1 − ξ when the number of defectives is o(n), achieved by repeating erased tests (Theorem 3.2) [1]. This is the formal argument for reporting infrastructure errors as ERROR and re-running them, rather than recording them as FAIL.
- **Adaptive noisy group testing.** Scarlett showed that the conjecture "adaptive capacity equals channel capacity" holds for Z-channel noise but fails for symmetric and addition noise when the number of defectives grows fast enough, and gave two- and three-stage schemes: approximate recovery, then a noisy non-adaptive clean-up, then testing each candidate Θ(log k) times (secondary, via [1]) [16]. Teo and Scarlett reach the same rate with a noisy counterpart of Hwang's generalized binary splitting, at the price of full adaptivity (secondary, via [1]) [17].
- **Decoders.** NCOMP declares item i bad if the fraction of its tests that are positive is ≥ 1 − ρ(1 + Δ) (eq. 3.23), or in the improved variant if the count of negative tests containing i is < γ·Tν/k (eq. 3.25) [1] [18]. Noisy DD (Scarlett and Johnson) thresholds twice: ND = {i : T_neg(i) > γ1·Tν/k}, then K̂ = {i ∈ PD : T̃_pos(i) > γ2·Tνe^(−ν)/k}; under addition noise negatives are reliable so γ1 = 0, under Z noise γ2 = 0 [1] [19]. Separate decoding sums per-test log-likelihood ratios log2[P(y_t | x_ti, u_i=1)/P(y_t)] against a threshold γ = log2((n−k)/δ) (eqs. 3.27, 3.33) [1]. Loopy belief propagation passes item→test and test→item messages (eqs. 3.18–3.22), with closed-form messages for the combined addition-dilution model p(1 | m, ℓ) = 1 − (1−φ)ϑ^ℓ (eq. 3.20) [1]. The empirical literature finds BP accurate and simple (abstract only) [20].

For the package, the decoders matter less than the posterior they approximate: in the adaptive setting with tens to a few hundred components, an exact or factorised Bayesian posterior updated after each probe (below) subsumes COMP/DD, and BP is the scalable approximation.

### 1.3 Noisy binary search (single culprit, ordered components)

- **Probabilistic bisection (Horstein).** Query the posterior median X_n = F_n^(−1)(1/2); with p the probability that an answer is correct and q = 1 − p, multiply the density by 2p on the side the answer points to and by 2q on the other [11]. Horstein (1963) is the origin and Burnashev and Zigangirov (1974) treated the discrete case (both secondary, via [11]) [21] [22]. Waeber, Frazier and Henderson (2013) showed the posterior medians converge to the root at an exponential rate, with p known (secondary, via [11]) [23]; the extended PBA with unknown, location-dependent error rates still converges exponentially in the number of power-one tests [11].
- **How many queries.** Ben-Or and Hassidim prove that the Bayesian learner, which partitions the list so both parts hold posterior mass ≈ ½, needs (log n)/I(p) + O(log log n · log(1/δ)/I(p)) expected queries for failure probability δ, with I(p) = 1 − H(p), and that (log n − log(1/(1−τ)))/I(p) is a lower bound [12]. Gretta and Price sharpen the constant for the model where each probe point has its own monotone probability (a flake rate that changes along the history) to (1/C_{τ,ε})·(lg n + O(log^(2/3) n · log^(1/3)(1/δ) + log(1/δ))) (abstract only) [24].
- **Entropy-greedy is optimal for one target.** For locating a single target under entropy loss, the greedy policy that minimises expected posterior entropy is optimal over the whole horizon (Jedynak, Frazier and Sznitman, secondary via [11]) [25].

### 1.4 Flake-aware culprit finding and Bayesian bisect tools

**FACF (Henderson et al., ICST 2023)** [2]. Suspects s_1..s_n (ordered), hypotheses C_1..C_n plus C_{n+1} = "no culprit, the original failure was a flake"; prior uniform 1/(n+1) or, in production, from build-graph distance between each suspect's changed files and the test, and from the historical breakage-to-flake ratio. One-sided likelihood with per-test flake rate f̂_t: Pr[PASS at i | C_j] = 1 − f̂_t if i < j, else 0; Pr[FAIL at i | C_j] = f̂_t if i < j, else 1. Updates: after PASS at k, Pr[P_k] = Σ_{j>k}(1 − f̂_t)Pr[C_j] and the posterior is (1 − f̂_t)Pr[C_i]/Pr[P_k] for i > k, 0 otherwise; after FAIL at k, Pr[F_k] = Σ_{j≤k}Pr[C_j] + Σ_{j>k} f̂_t Pr[C_j], and the posterior is f̂_t Pr[C_i]/Pr[F_k] for i > k, Pr[C_i]/Pr[F_k] otherwise. (The paper's sums stop at n, so the likelihood of the "no culprit" hypothesis is not written out; treat it as a suspect beyond the end of the range.) Probe selection: the first suspect whose cumulative posterior is ≥ ½; for k parallel probes, the thresholds i/(k+1), i = 1..k; plus a tweak that first probes the suspect just before the likely culprit, to establish the last pass. An information-gain variant of the thresholds made no significant difference. f̂_t comes from the test's historical failure rate, floored at 0.1 in production. Results on 13,600 breakages (≈ 40% of them flakes): every FACF variant beat every bisect variant on accuracy (97.5% against 96.1% for bisect with one rerun when a culprit exists), at a higher but comparable build cost; confirming a flake at significance 10^(−4) with f̂ = 0.2 costs about 6 extra runs.

**Successors.** SafeRevert (ICST 2024) shows why the *decision* needs its own error model: a culprit finder about 99.54% accurate per test was only about 77% accurate per change, so automatic reverts are gated by a classifier tuned to a bad-revert rate below 1%; it recovered 55.7% of culprits at a 0.5% bad-revert rate [26]. Transition prediction (ICST 2025) chooses which tests to run speculatively from cheap metadata (target history, commit attributes, build-graph distance), with 85% recall at a 25% budget, cutting median detection time from 107 to 37 minutes [27]; it is a source of priors, not a search algorithm.

**Open-source Bayesian bisect.** git_bayesect (MIT) generalises bisect to an unknown change in failure probability: Beta(α, β) priors on the failure rates before and after the change point B, closed-form marginal likelihood P(D | B = b) = [Beta(α_new + y_new(b), β_new + n_new(b))/Beta(α_new, β_new)]·[Beta(α_old + y_old(b), β_old + n_old(b))/Beta(α_old, β_old)] (y, n the yes/no counts on each side of b), and probe selection by greedy minimisation of expected posterior entropy, computable in linear time with prefix sums; the author publishes no benchmark and notes greedy is not optimal in general [9]. A 2024 blog post gives the same one-sided update for a rare flake (multiply P_i by (1 − p) for i ≤ j on a pass; zero out i > j on a fail) and seeds p by rerunning the last commit until it fails [28].

### 1.5 How many repeats are worth it

- **Empirical.** For non-order-dependent flaky Python tests, one rerun gave 95% confidence that a specific failure was flaky, whereas confirming that a *passing* test is not flaky needed 170 reruns on average [29]; 28% of flaky Python tests were caused by test infrastructure [29]. A Java study recommends ≤ 5 reruns to check whether a failure is a flake (abstract and search snippet only) [30].
- **Google's verifier.** x = ⌈log(1 − C)/log f̂_t⌉ reruns all failing gives confidence C that a failure is real [2]. Computed here: f̂ = 0.02 → 2 reruns for C = 0.99, 3 for 0.9999; f̂ = 0.2 → 3 and 6.
- **Selection bias.** Groce and Holmes show that reduction under a noisy predicate behaves like publication bias: among thousands of predicate evaluations some will be wrong, the search cannot backtrack, and it ends "stuck" on a false positive; their fix is to require M replicated positive verdicts of N samples each before accepting a step, much cheaper than one large sample [31]. A 2026 preprint adapts delta debugging to flaky cyber-physical executions with repeated runs and statistical failure analysis (abstract only) [32]. The lesson for the package: replicate *accepting* verdicts that the search will never revisit, not every verdict.

## 2. Costly and tiered tests

### 2.1 Sequential testing of series systems

The sequential testing problem: a Boolean function of n independent components, component i works with probability p_i (q_i = 1 − p_i) and costs c_i to inspect; find a strategy (a decision tree) of minimum expected cost [4] [33]. For a series system (all must work), inspecting in non-decreasing order of c_i/q_i is optimal; for a parallel system, non-decreasing c_i/p_i; the follow-up review attributes the rule to Butterworth (1972) [4] [5]. Mitten (1960) is commonly credited with the same least-cost testing sequence (memory, unverified) [34]. k-out-of-n systems have polynomial optimal algorithms; general precedence constraints make it NP-complete, out-trees are polynomial (Garey 1973) (secondary, via [4]). Imperfect tests and "repeat a test at most once" are studied but only for specific structures (secondary, via [4]).

**Batch testing** is the closest classical model to "one CI run validates several things at once": a batch has a fixed cost plus a per-test cost; Daldal et al. gave a constant-factor approximation and Segev and Shaposhnik a PTAS for series systems (both secondary, via [4]) [35]. Harris, Nagarajan and Tan generalise to any subadditive set cost, with a (4ρ + γ)-approximation given a γ-approximate cost oracle and a ρ-approximate minimum cost-to-failure-probability ratio oracle (abstract only) [36]. Caveat: in these models a batch reveals each component's state; in group testing a pool reveals only the OR. The ratio idea transfers; the guarantees do not.

### 2.2 Cost and error that depend on pool size

With sensitivity Se(k) and specificity Sp(k) for a pool of k, P(pool positive) = Se(k) − (Se(k) + Sp(k) − 1)(1 − p)^k and Dorfman's expected tests per item is E(T) = Se(k) − (Se(k) + Sp(k) − 1)(1 − p)^k + 1/k [10]. Haber, Malinovsky and Albert argue that minimising E(T) alone picks pools with unacceptable sensitivity when Se depends on k, and propose minimising E(T) subject to Se(k) ≥ δ1, Sp(k) ≥ δ2 [10]. Earlier work priced misclassification explicitly: Graff and Roeloffs (1972) minimised a linear combination of expected tests and weighted false positives and negatives, and Hwang (1976) optimised Dorfman under dilution (both secondary, via [10]) [37] [15]. I found no paper dedicated to group testing whose *cost* per test depends on pool size (one search); F6 below is derived here.

### 2.3 Cheap sound filters before expensive tests

A tier that can only fail when the expensive tier would fail (compile, type check, unit tests before end-to-end) makes validation a series system of tiers. With independent tiers the optimal order is non-decreasing c_t/q_t, q_t the probability that tier t fails [4]; in practice tiers are correlated (a compile error makes every later tier fail), so use q_t = P(tier t fails | earlier tiers passed), estimated online, and treat the ratio order as a heuristic (estimate). Sound filters also change the search: the cheap tier can run the whole localisation, and the expensive tier only confirms what the cheap one cannot see (abstraction-refinement, in the same spirit as the Z/addition split of §1.2: a reliable outcome need not be repeated).

### 2.4 Choosing the next test by information per unit cost

- **Bayesian experimental design** picks the experiment that maximises expected information gain; Cuturi et al. do this for noisy pooled testing, approximating the posterior with sequential Monte Carlo or loopy BP and choosing a whole wave of pools greedily (forward-backward) under mutual information or an AUC criterion [8] [3].
- **Generalized binary search and splitting.** For the noiseless optimal decision tree, information gain and GBS (maximise expected reduction of version-space mass, divided by cost) coincide, and GBS satisfies c(π_GBS) ≤ c(π*)(ln(1/p_min) + 1) [6]. Dasgupta's analysis of this greedy rule is the origin of the "splitting" view (abstract only) [14]; Nowak gives geometric conditions for O(log N) queries and a noise-tolerant GBS (abstract only) [38].
- **Adaptive submodularity.** If the objective's expected marginal gain can only shrink as observations accumulate (adaptive submodular) and observations never hurt (strongly adaptive monotone), the cost-weighted adaptive greedy policy is within a logarithmic factor of the optimal policy (abstract; the bound as quoted in [6]) [13].
- **EC² for noise and decisions.** With noise, GBS "can perform very poorly", and greedy information gain over equivalence classes can cost Ω(n/log n) times the optimum [6]. EC² groups hypotheses (including their noise realisations) into equivalence classes, one per decision; puts an edge of weight P(h)P(h′) between hypotheses in different classes; and picks t* = argmax_t Δ_EC(t | x_A)/c(t), the expected weight of edges cut per unit cost. It is adaptive submodular and satisfies c(π_EC) ≤ (2 ln(1/p_min) + 1)c(π*) (Theorem 3) [6]. The decision framing fits both target uses: the merge tool needs "which set lands", not a full diagnosis; the migration needs "which modules to re-translate", not the exact faulty line.

## 3. Probabilistic delta debugging

ProbDD (Wang et al., ESEC/FSE 2021) gives every element a probability p_i of being essential (initial p0, e.g. the expected fraction that survives), deletes the subset S that maximises the expected reduction gain E(s) = s·∏_{l∈S}(1 − p_l), and after a failed deletion updates p_i ← p_i/(1 − ∏_{l∈S}(1 − p_l)) for i ∈ S (eqs. 1 and 3 as restated in [7]) (secondary, via [7]) [39]. Zhang et al. (ICSE 2025) show that with equal probabilities the optimal size is s_r = argmax_s s(1 − p_r)^s ≈ −1/ln(1 − p_r) and that probabilities grow per round as p_r ≈ p0/(1 − e^(−1))^r ≈ 1.582^r·p0 (Lemmas III.2–III.3), so the probabilities are in effect round counters [7]. Their counter-based CDD precomputes s from r and p0, and matched ProbDD on 76 benchmarks (no significant difference in size, time or queries) while using 52.04% fewer queries and 29.91% less time than ddmin; ProbDD's gain comes from never trying complements or revisiting tried subsets, and both give up 1-minimality (1.1% of ProbDD runs on one suite were not 1-minimal), which iterating to a fixpoint mitigates [7]. Two remarks for the package: the deletion objective s(1−p)^s is Dorfman's logic in reverse (remove a chunk that probably contains nothing essential), with optimum s ≈ 1/p rather than Dorfman's 1/√p because a failed deletion costs nothing extra to "decode" (estimate); and neither paper models a noisy oracle.

## 4. Expected-cost formulas for online strategy choice

Symbols: S a candidate set of k components; p_i the prior probability that component i is bad (independent); P_S = 1 − ∏_{i∈S}(1 − p_i); φ_S the probability that a clean S FAILs (flake); one-sided noise, a set containing a culprit always FAILs (as in [2]); c(S) the oracle cost on S at a given tier; V_F(S) the expected cost to localise inside S once S is believed to fail; h(x) = −x log2 x − (1−x) log2(1−x).

- **F1, probability of an observed FAIL.** P(F_S) = P_S + (1 − P_S)φ_S. Source: Haber et al.'s P(y(k)=1) with Se = 1, Sp = 1 − φ [10].
- **F2, posterior that a FAIL is real.** π_S = P_S/(P_S + (1 − P_S)φ_S); each further FAIL multiplies the odds π/(1−π) by 1/φ_S; one PASS sets π_S = 0. Source: Bayes' rule with the FACF likelihood [2].
- **F3, reruns to confirm a culprit at confidence C.** x = ⌈log(1 − C)/log f̂⌉ [2].
- **F4, rerun before localising (derived here).** Rerunning S once costs c(S) and, if it passes (probability (1 − π_S)(1 − φ_S)), saves V_F(S). Rerun iff c(S) < (1 − π_S)(1 − φ_S)·V_F(S). Computed example with V_F = 7 runs: p = 0.05, k = 8, φ = 0.02 gives π = 0.96 and a saving of 0.26 runs (do not rerun); φ = 0.10 gives 1.04 runs (break-even); p = 0.01, k = 8, φ = 0.026 gives 1.6 runs (rerun). Low prior risk and high flake rates favour a rerun; it is a per-pool decision, not a global flag.
- **F5, test the pool first or split now (derived here).** Test S first iff c(S) + P(F_S)·V_F(S) ≤ V_split(S), where V_split(S) is the expected cost of resolving S without the pool test. For Dorfman (split = test every component, cost Σ_i c({i})): c(S)/Σ_i c({i}) ≤ (1 − P_S)(1 − φ_S). With c constant and φ = 0 this reduces to 1/k ≤ (1 − p)^k, Dorfman's break-even.
- **F6, pool size with a fixed-plus-linear run cost (derived here).** With c(S) = a + b·k, individual cost a + b, ρ = a/(a + b), the Dorfman cost per component is g(k) = (a + bk)/k + (a + b)[1 − (1 − p)^k(1 − φ)]. For small p and φ, k* ≈ √(ρ/p), reducing to the classical 1/√p when b = 0. Checked numerically: p = 0.05 gives exact k* = 5, 3, 1 for ρ = 1, 0.5, 0.1 (approximation 4.5, 3.2, 1.4). Pooling saves only the fixed part a; an oracle whose cost scales with the number of components (b ≫ a) gains nothing from pools, while an end-to-end suite whose cost is per scenario (a ≫ b) gains the most.
- **F7, flake rate that grows with the pool (an assumption to fit, not a sourced law).** φ(k) = 1 − (1 − φ_0)(1 − φ_1)^k, a base rate φ_0 plus φ_1 per component, by analogy with differential misclassification [10]; plug into F1–F6. Fit φ_0 and φ_1 from the evaluation log (passes after fails on identical inputs).
- **F8, information per unit cost (derived from I(X;Y) = H(Y) − H(Y|X)).** For a probe on S, IG(S) = h(P(F_S)) − (1 − P_S)·h(φ_S); choose argmax_S IG(S)/c(S). With φ = 0 this is h(P_S), maximised by the pool with P_S = ½; computed: with φ = 0.05 the best P_S is ≈ 0.53, with φ = 0.2 it is ≈ 0.56, so noise favours slightly larger pools. Greedy IG is the default; use EC² when the stopping rule is a decision [6].
- **F9, tier order.** Run tiers in non-decreasing c_t/q_t [4] [5], with q_t conditional on earlier tiers passing (see §2.3).
- **F10, wrong-decision cost.** Before acting on a culprit (revert, drop, re-translate), keep confirming while (1 − π)·L_wrong > c(probe), with L_wrong the cost of acting on an innocent; this is the decision-theoretic stopping rule behind EC² [6] and the reason SafeRevert gates reverts separately from culprit finding [26]. L_wrong is a domain input and belongs in the cost model as data.

## 5. Libraries

| Library | Language, licence | What it has | Verdict |
|---|---|---|---|
| google-research/group_testing [8] | Python (JAX), Apache-2.0, archived 2020 | SMC and loopy-BP posteriors, Bayesian wave selection by mutual information; clean wet_lab / sampler / policy split | borrow idea (the three-way seam maps onto oracle / posterior / strategy) |
| git_bayesect [9] | Python, MIT, CLI | Beta-Bernoulli change-point posterior, entropy-greedy probe on a commit line | borrow idea (unknown flake rates); its formula fits in ~50 lines |
| grouptesting (PyPI) [40] | Python, GPL-3, 0.1.0 | SARS-CoV-2 pooling schemes (metadata only read) | skip (licence, scope) |
| binGroup2 [41] | R, GPL ≥ 3 | operating characteristics of hierarchical and array designs with Se/Sp | skip as dependency; useful to cross-check F1/F5 numbers |
| picire / picireny [42] | Python, BSD-3 | parallel ddmin, hierarchical DD | depend optionally for input reduction; no cost or noise model |
| perses (CDD/ProbDD artefacts) [7] | Java, GPL-3.0 (licence from GitHub API) | ProbDD and CDD implementations | borrow idea (size rule); do not depend |

No Python library was found that implements flake-aware culprit finding, EC², or cost-weighted information-gain pooling as a reusable component (two library searches plus PyPI lookups; absence is not proof).

## 6. Comparison of methods

| Method | Model it keeps | Handles | Verdict |
|---|---|---|---|
| Bisect with fixed k reruns | none | flakes, crudely | skip as default; keep as baseline |
| FACF posterior bisection [2] | posterior over ordered suspects + "no culprit" | one-sided flakes, priors, k-parallel probes | implement (default for ordered, single culprit) |
| Bayesian bisect with unknown rates [9] | Beta posteriors on failure rates | unknown or changing flake rate | implement as an option of the same strategy |
| PBA / Ben-Or–Hassidim [11] [12] | posterior, symmetric noise | two-sided noise | borrow idea (same code path with a symmetric likelihood) |
| NCOMP / noisy DD / separate decoding [1] | counts per item | non-adaptive pools | skip for v1 (adaptive setting); revisit for parallel one-shot waves |
| Loopy BP / SMC posterior [1] [3] | factorised or sampled posterior over bad sets | many culprits, noise, any pools | implement BP-style factorised posterior when n is too large for exact enumeration |
| IG-per-cost greedy (F8) | posterior | costs, noise | implement (default selector) |
| EC² [6] | hypotheses grouped by decision | noise, costs, decision-level stopping | implement as optional strategy |
| c/q tier ordering [4] | per-tier cost and failure probability | tiers | implement |
| Batch-testing approximations [35] [36] | individual outcomes per batch | setup costs | borrow idea only (pools reveal an OR) |
| ProbDD / CDD [7] | per-round counter | input reduction | borrow the size rule s* = argmax s(1−p)^s |
| Replicated acceptance [31] | none | selection bias under noise | implement as a wrapper on accepting verdicts |

## 7. Important and not asked

- **Infrastructure errors are erasures, not flakes.** Capacity loss is only ξ when they are repeated [1], and 28% of flaky Python tests come from infrastructure [29]. The oracle contract needs a third outcome.
- **Flakes are not independent.** All the formulas above assume independent reruns; an infrastructure outage or an order-dependent test fails every rerun in a window. Order dependency caused 59% of flaky Python tests [29]. Space reruns, vary the runner or the order, and treat the independence assumption as a parameter (estimate).
- **Per-test accuracy is not per-decision accuracy.** 99.54% per test became ≈ 77% per change at Google [26]; error costs compound across a search, so the cost model needs a wrong-decision cost per action, not a single accuracy target.
- **Speculation and priors are a separate seam.** Cheap metadata (history, build-graph distance) predicts breakages well enough to choose what to run first [27] and to set priors [2]; the package should accept priors from outside rather than learn them.
- **Monotone change in flake rate is its own target.** "A slightly flaky test became very flaky" is a change-point in a Bernoulli rate, handled by Beta-Bernoulli bisection [9] and analysed by Gretta and Price [24]; it matters for migrations, where a translated module can be "mostly right".

## Open questions

- What are φ_0 and φ_1 (F7) for golden-master and end-to-end UI oracles after normalising non-deterministic output? No source found; this must be measured.
- Is the one-sided assumption (PASS reliable) true for a migration oracle? A golden-master comparison with a tolerance can PASS a broken translation (a Z-channel error); if so, the likelihood must be two-sided and FACF's zeroing rule is unsafe.
- How do EC² and BP posteriors scale to n in the hundreds with pairwise interactions? The EC² cost is O(N n) per step over N hypotheses [6]; with interactions N grows as n², which is not covered by any source read here.
- Does the c/q tier order still help when tiers are strongly correlated? The optimality proof assumes independence [4]; a simulation on real tier logs is needed.
- The guarantee constant for cost-weighted adaptive greedy in the adaptive-submodularity paper was not verified from its full text (only as quoted in [6]).

## REFERENCES

1. Aldridge M, Johnson O, Scarlett J. Group testing: an information theory perspective. Found Trends Commun Inf Theory. 2019;15(3-4):196-392. [arXiv:1902.06002](https://arxiv.org/abs/1902.06002) (read: ch. 3, §3.1 Thms 3.1-3.2, §4.6, §5.2.2)
2. Henderson TAD, Dorward B, Nickell E, Johnston C, Kondareddy A. Flake aware culprit finding. ICST 2023 Industry Track. IEEE; 2023. [Author's full-text page](https://hackthology.com/flake-aware-culprit-finding.html) (read)
3. Cuturi M, Teboul O, Berthet Q, Doucet A, Vert JP. Noisy adaptive group testing using Bayesian sequential experimental design. 2020. [arXiv:2004.12508](https://arxiv.org/abs/2004.12508) (secondary: via [8])
4. Ünlüyurt T. Sequential testing problem: a follow-up review. 2025. [arXiv:2511.15742](https://arxiv.org/abs/2511.15742) (read)
5. Butterworth R. Some reliability fault-testing models. Oper Res. 1972;20(2):335-43. [doi:10.1287/opre.20.2.335](https://doi.org/10.1287/opre.20.2.335) (secondary: via [4]; DOI from memory, unverified)
6. Golovin D, Krause A, Ray D. Near-optimal Bayesian active learning with noisy observations. NeurIPS 2010. [arXiv:1010.3091](https://arxiv.org/abs/1010.3091) (read: §§2-4, Theorem 3)
7. Zhang M, Xu Z, Tian Y, Cheng X, Sun C. Toward a better understanding of probabilistic delta debugging. ICSE 2025. [arXiv:2408.04735](https://arxiv.org/abs/2408.04735) (read)
8. Google Research. group_testing: Bayesian noisy group testing code (Apache-2.0, archived). [github.com/google-research/group_testing](https://github.com/google-research/group_testing) (read: README and licence)
9. hauntsaninja (GitHub handle). Git bayesect. 2026. [Blog post](https://hauntsaninja.github.io/git_bayesect.html) and [repository, MIT](https://github.com/hauntsaninja/git_bayesect) (read)
10. Haber G, Malinovsky Y, Albert PS. Is group testing ready for prime-time in disease identification? 2021 (arXiv v3). [arXiv:2004.04837](https://arxiv.org/abs/2004.04837) (read: §§3-5)
11. Frazier PI, Henderson SG, Waeber R. Probabilistic bisection converges almost as quickly as stochastic approximation. 2016-2019. [arXiv:1612.03964](https://arxiv.org/abs/1612.03964) (read)
12. Ben-Or M, Hassidim A. The Bayesian learner is optimal for noisy binary search (and pretty good for quantum as well). FOCS 2008:221-30. [arXiv:quant-ph/0703231](https://arxiv.org/abs/quant-ph/0703231) (read: Theorems 1.1, 2.6)
13. Golovin D, Krause A. Adaptive submodularity: theory and applications in active learning and stochastic optimization. J Artif Intell Res. 2011;42:427-86. [arXiv:1003.3967](https://arxiv.org/abs/1003.3967) (abstract)
14. Dasgupta S. Analysis of a greedy active learning strategy. NIPS 17; 2004. [Proceedings page](https://papers.nips.cc/paper_files/paper/2004/hash/c61fbef63df5ff317aecdc3670094472-Abstract.html) (abstract)
15. Hwang FK. Group testing with a dilution effect. Biometrika. 1976;63(3):671-80. [doi:10.1093/biomet/63.3.671](https://doi.org/10.1093/biomet/63.3.671) (secondary: via [10]; DOI from memory, unverified)
16. Scarlett J. Noisy adaptive group testing: bounds and algorithms. IEEE Trans Inf Theory. 2019;65(6):3646-61. [doi:10.1109/TIT.2018.2883604](https://doi.org/10.1109/TIT.2018.2883604) (secondary: via [1])
17. Teo B, Scarlett J. Noisy adaptive group testing via noisy binary search. IEEE Trans Inf Theory. 2022;68(5):3340-53. [doi:10.1109/TIT.2022.3140604](https://doi.org/10.1109/TIT.2022.3140604) (secondary: via [1])
18. Chan CL, Che PH, Jaggi S, Saligrama V. Non-adaptive probabilistic group testing with noisy measurements: near-optimal bounds with efficient algorithms. Allerton 2011:1832-9. [arXiv:1107.4540](https://arxiv.org/abs/1107.4540) (secondary: via [1])
19. Scarlett J, Johnson O. Noisy non-adaptive group testing: a (near-)definite defectives approach. 2018. [arXiv:1808.09143](https://arxiv.org/abs/1808.09143) (secondary: via [1])
20. Efficient and accurate group testing via belief propagation: an empirical study. 2021. [arXiv:2105.07882](https://arxiv.org/abs/2105.07882) (abstract: title and search snippet only; authors not checked)
21. Horstein M. Sequential transmission using noiseless feedback. IEEE Trans Inf Theory. 1963;9(3):136-43. [doi:10.1109/TIT.1963.1057832](https://doi.org/10.1109/TIT.1963.1057832) (secondary: via [11])
22. Burnashev MV, Zigangirov KS. An interval estimation problem for controlled observations. Probl Inf Transm. 1974;10:223-31. (secondary: via [11]; no link verified)
23. Waeber R, Frazier PI, Henderson SG. Bisection search with noisy responses. SIAM J Control Optim. 2013;51(3). [doi:10.1137/120861898](https://doi.org/10.1137/120861898) (secondary: via [11])
24. Gretta L, Price E. Sharp noisy binary search with monotonic probabilities. 2023. [arXiv:2311.00840](https://arxiv.org/abs/2311.00840) (abstract)
25. Jedynak B, Frazier PI, Sznitman R. Twenty questions with noise: Bayes optimal policies for entropy loss. J Appl Probab. 2012;49(1):114-36. [doi:10.1239/jap/1331216837](https://doi.org/10.1239/jap/1331216837) (secondary: via [11] and its search snippet)
26. Henderson TAD, Kondareddy A, Azad S, Nickell E. SafeRevert: when can breaking changes be automatically reverted? ICST 2024 Industry Track. [Author's full-text page](https://hackthology.com/saferevert-when-can-breaking-changes-be-automatically-reverted.html) (read)
27. Kondareddy A, Azad S, Singh A, Henderson TAD. Speculative testing at Google with transition prediction. ICST 2025 Industry Track. [Author's full-text page](https://hackthology.com/speculative-testing-at-google-with-transition-prediction.html) (read)
28. Turner DC. Bayesian bisection. 2024. [Blog post](https://davecturner.github.io/2024/11/11/bayesian-bisection.html) (read)
29. Gruber M, Lukasczyk S, Kroiß F, Fraser G. An empirical study of flaky tests in Python. 2021 (venue from memory: ICST 2021). [arXiv:2101.09077](https://arxiv.org/abs/2101.09077) (read: abstract, RQ3)
30. Lam W, Winter S, Wei A, Xie T, Marinov D, Bell J. Understanding reproducibility and characteristics of flaky tests through test reruns in Java projects. ISSRE 2020. [PDF](https://cs.gmu.edu/~winglam/publications/2020/LamETAL20ISSRE.pdf) (abstract: search snippet; the PDF did not parse; author list from memory, unverified)
31. Groce A, Holmes J. Practical automatic lightweight nondeterminism and flaky test detection and debugging for Python. QRS 2020. [PDF](https://agroce.github.io/qrs20-2.pdf) (read: §III)
32. Valle P, Ali S, Arrieta A. Delta debugging for cyber-physical systems with flaky test executions. 2026. [arXiv:2607.25695](https://arxiv.org/abs/2607.25695) (abstract)
33. Ünlüyurt T. Sequential testing of complex systems: a review. Discrete Appl Math. 2004;142(1-3):189-205. [doi:10.1016/j.dam.2002.08.001](https://doi.org/10.1016/j.dam.2002.08.001) (abstract: bibliographic record only)
34. Mitten LG. An analytic solution to the least cost testing sequence problem. J Ind Eng. 1960;11(1):17. (memory, unverified)
35. Segev D, Shaposhnik Y. A polynomial-time approximation scheme for sequential batch testing of series systems. Oper Res. 2022;70(2):1153-65. [doi:10.1287/opre.2019.1967](https://doi.org/10.1287/opre.2019.1967) (secondary: via [4]; DOI from memory, unverified)
36. Harris B, Nagarajan V, Tan R. Sequential testing with subadditive costs. 2025. [arXiv:2501.18010](https://arxiv.org/abs/2501.18010) (abstract)
37. Graff LE, Roeloffs R. Group testing in the presence of test error; an extension of the Dorfman procedure. Technometrics. 1972;14(1):113-22. [doi:10.1080/00401706.1972.10488888](https://doi.org/10.1080/00401706.1972.10488888) (secondary: via [10]; DOI from memory, unverified)
38. Nowak RD. The geometry of generalized binary search. 2009-2013. [arXiv:0910.4397](https://arxiv.org/abs/0910.4397) (abstract)
39. Wang G, Shen R, Chen J, Xiong Y, Zhang L. Probabilistic delta debugging. ESEC/FSE 2021. ACM. [doi:10.1145/3468264.3468625](https://doi.org/10.1145/3468264.3468625) (secondary: via [7]; DOI from memory, unverified)
40. grouptesting 0.1.0 (PyPI metadata). [pypi.org/project/grouptesting](https://pypi.org/project/grouptesting/) (read: metadata only)
41. Hitt B, et al. binGroup2: identification and estimation using group testing. R package 1.3.4, GPL (≥ 3). [CRAN](https://cran.r-project.org/package=binGroup2) (read: CRAN page only)
42. Hodovan R, Kiss A. picire: parallel delta debugging framework. BSD-3-Clause. [github.com/renatahodovan/picire](https://github.com/renatahodovan/picire) (read: licence and PyPI metadata)
