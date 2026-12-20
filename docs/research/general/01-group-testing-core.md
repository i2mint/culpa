# Group testing for culprit localisation: adaptive, few-stage, interacting and heterogeneous

*2026-12-20 · combinatorial and probabilistic group testing (adaptive with d unknown, Dorfman and multistage pooling, non-adaptive and few-stage designs, complexes and thresholds, heterogeneous priors, libraries, a worked example) · requested for the design of the search strategies of a cost-aware culprit-localisation package*

## Summary and recommendation

- **Implement binary splitting with a group size tuned to the defect rate, not Dorfman and not "halve the whole set".** In the worked example (n = 500), Aldridge's fixed-size binary splitting (test the next m = 2^s items; on a positive, binary-search one defective) costs 22.8, 71.0 and 237.8 expected tests at p = 0.005, 0.02 and 0.1, within 0.4–1.4% of the entropy lower bound n·h(p) (22.7, 70.7, 234.5) and level with the exact optimal nested procedure (23.0, 71.1, 236.4). Optimal Dorfman needs 69.6, 137.1 and 297.0 (§2, §7, [1, 13, 20]).
- **When d (and p) are unknown, use a zig-zag or competitive rule, never repeated halving of the whole remaining set.** Repeated halving costs 432 tests at p = 0.1, worse than Dorfman. A simple zig-zag heuristic (grow the group after a negative, shrink after a positive) costs 7–14% more than the p-tuned splitter. Published competitive algorithms bound the worst case at 1.431× the d-known optimum [5]. Knowing d itself is worth only H(d) ≈ 2.6–4.8 tests here. The real price is not knowing p (§1).
- **Expose a tests-versus-rounds menu for parallel machines.** At p = 0.02 the options run from Dorfman (137 tests in 2 rounds) through Li's 3-stage scheme (105 tests in 3 rounds) and block-parallel splitting (74 tests in about 14 rounds) to sequential splitting (68–71 tests, fully sequential). Choose by machines M and wall-clock budget. Knowing nothing about d forces Ω(log d / log log d) stages [9] (§3).
- **Heterogeneous risk.** Sort components by prior p_i and pool contiguous runs: for Dorfman this ordered partition is provably optimal and found by an O(N²) DP [13, 35]. Group items of similar p_i before splitting (Hwang-type splitting for non-identical priors [1, 40, 41]). The benchmark is Σ h(p_i) (§5).
- **Interactions.** The "complex" model (a failure needs a set of components together) is learning a hidden hypergraph with edge-detecting queries [1, 27, 28]. Its minimal failing sets are exactly the MUSes, so keep a QuickXplain-style shrinker for them [32]. Threshold tests [29] stay monotone; inhibitors [30] break monotonicity and must be detected, not assumed away (§4).
- **Libraries.** None of the libraries found implements adaptive, cost-aware culprit search with an oracle seam. Write the core (it is small), study PoolPy and binGroup2 for designs, and do not depend on either (§6).

## 1. Adaptive group testing with d unknown

**Notation.** There are n items. U_i ∈ {0,1} marks item i as defective. Under the i.i.d. prior, U_i ~ Bernoulli(p) independently, with q = 1 − p. d = Σ U_i, and h(x) = −x log2 x − (1−x) log2(1−x). A test of pool S is positive iff S contains a defective.

**Lower bounds.**

- **d known (combinatorial prior):** any zero-error adaptive scheme needs ⌈log2 C(n,d)⌉ tests in the worst case [1, 3].
- **i.i.d. prior:** E[T] ≥ H(U) = n·h(p) [1].
- **Heterogeneous priors:** E[T] ≥ Σ_i h(p_i) [1 §5.6, 13]. The tighter benchmark is the expected length L of an optimal Huffman code over the 2^n outcomes, with H ≤ L ≤ H + 1. Computing L is exponential [13].

Under the binomial prior, n·h(p) = E[log2 C(n,d)] + H(d) exactly, by the chain rule of entropy (our derivation). So knowing d is worth H(d) ≈ ½ log2(2πe·np(1−p)) bits (normal approximation, our derivation): 2.7, 3.7 and 4.8 tests at n = 500 and p = 0.005, 0.02, 0.1, which the simulation confirms (§7).

**Binary splitting, d unknown** [1 Alg. 1.1, Thm 1.2]. Test the whole remaining set A. If positive, test half B of A: on a positive keep B, on a negative keep A \ B (and B is cleared). Repeat until one item remains, which is defective. Restart on the rest. This finds all d defectives with at most d·log2 n + O(d) tests and needs no knowledge of d. It is far from optimal once d is large: it spends one nearly-always-positive whole-set test per defective.

**Hwang's generalised binary splitting (GBS), d known** [2, 3]:

1. If n ≤ 2d − 2, test items individually.
2. Otherwise let l = n − d + 1 and α = ⌊log2(l/d)⌋, and test a group of 2^α items.
3. If negative, remove the group (n := n − 2^α).
4. If positive, binary-search one defective with α more tests, which also clears x items. Set n := n − 1 − x and d := d − 1, and repeat.

For d ≥ 2 it uses at most ⌈log2 Σ_{i≤d} C(n,i)⌉ + d − 1 tests [3, citing 2, 4]. Asymptotically that is d·log2(n/d) + O(d) [1]. Allemann's variant cuts the overhead to < 0.187d + 0.5 log2 d + 5.5 above the bound for n/d ≥ 38 and d ≥ 10 [3, 57].

**Expected cost under an i.i.d. prior (Aldridge's form of GBS)** [1 Alg. 5.1, Thm 5.18; 20]:

- Repeatedly test the next m = 2^s unclassified items. If the test is negative, m items are cleared. If positive, binary-search one defective in s more tests.
- With b = p, one round classifies E items on average: E = [1 + m(1−b)^(m+1) − (m+1)(1−b)^m]/b + m(1−b)^m.
- One round costs F = 1 + (1 − (1−b)^m)·s tests on average.
- So E[T] ≈ n·F/E, minimised over the integer s. This is the closed form to implement as the planner. It matched our simulation to within 0.3 tests (§7).
- Its achievable rate is ≥ 0.95 for all p ≤ ½ [1].
- With m = 2 it beats individual testing iff p < (3−√5)/2 ≈ 0.382. That is also the point where individual testing becomes optimal under the i.i.d. prior (Ungar; Fischer–Klasner–Wegener) [1, 13, 15, 21].
- Under the combinatorial worst case, individual testing is optimal for d ≥ 0.369n (Riccio–Colbourn), and conjecturally for d ≥ n/3 (Hu–Hwang–Wang) [1, 22].

**Competitive group testing (d unknown, worst case)** [5, 6, 7, 8, 10]. Algorithm A is c-competitive if M_A(d|n) ≤ c·M(d,n) + a for all 0 ≤ d < n, where M(d,n) is the d-known minimax number of tests [5]. The ratio has fallen over time:

| year | ratio c | authors |
|---|---|---|
| 1993 | 2.75 | Du and Hwang |
| 1994 | 2 | Bar-Noy, Hwang, Kessler and Kutten |
| 1994 | 1.65 | Du, Xue, Sun and Cheng |
| 2005 | 1.5 + ε | Schlaghoff and Triesch |
| 2023 | 1.452 | Scheidweiler and Triesch |
| 2023/2025 | 1.431 | Wu, Cheng, Yang, Chu and He |

Additive ("strongly competitive") bounds, all as reported by [5]:

- Du–Park: d·log2(n/d) + 4d.
- Schlaghoff–Triesch: ⌈log2 C(n,d)⌉ + 2d.
- Cheng–Du–Xu zig-zag: d·log2(n/d) + 3d + O(log² d).

The zig-zag mechanism [5]: test a set of size a_k, starting from the whole set. On a negative, raise k (bigger next pool). On a positive, run a split to extract one defective and lower k. **A cheaper alternative is to estimate d first.** A four-stage adaptive procedure gets a (1 ± η)-accurate estimate of d with about log2 log2 d tests, and this is essentially optimal [1 §5.3, 11]. That is negligible next to d·log2(n/d).

**Implication for the package.** Under a prior, use a Bayesian or plug-in p̂ in the Aldridge planner. Without one, use a zig-zag rule. Both need only "next pool size" as their strategy state.

## 2. Dorfman and multistage pooling (closed forms)

The break-even and the optimal pool size are already established, so this section only restates them. Dorfman's scheme tests pools of k and then every member of each positive pool:

- Tests per item are E_D(k,p) = 1/k + 1 − q^k [12, 13].
- It beats individual testing iff p < 1 − 3^(−1/3) ≈ 0.307 (at k = 3) [1].
- The optimal k is 1 + ⌊p^(−1/2)⌋ or 2 + ⌊p^(−1/2)⌋, and 1 above that break-even (Samuels) [13, 14]. Hence k ≈ 1/√p, valid for p ≲ 0.3.
- At the optimum, E_D ≈ 2√p per item for small p. This follows from minimising 1/k + kp (our derivation from the formula). In the example it is 1–6% pessimistic (§7).
- The universal ceiling is p ≥ (3−√5)/2 ≈ 0.382, above which no procedure beats one-at-a-time (Ungar) [13, 15].

New closed forms, all for a group of size k and expected tests per item [13]:

- **Modified Dorfman D′** (skip the last individual when its status can be inferred; Sobel–Groll): E_D′(k,p) = 1 − q^k + 1/k − (1/k)(1−q)q^(k−1). Its optimal k is conjectured to be ⌊p^(−1/2)⌋ or ⌈p^(−1/2)⌉ [13, 19].
- **Sterrett** (in a positive pool, test individuals until the first positive, then re-pool the rest; closed form by Sobel–Groll): E_S(k,p) = (1/k)·[2k − (k−2)q − (1 − q^(k+1))/(1 − q)]. Its optimal k is about √(2/p): ⌊√(2/p)⌋ + {0, 1, 2}, conjectured and empirically verified. Asymptotically E_D/E_S → √2 as p → 0 [13, 16, 17, 19].
- **Finite n.** Choose a partition n_1 + … + n_I = n by DP over the last group size. For D the optimal group sizes differ by at most one (conjectured by Lee–Sobel); this was proved for D′ (Gilstein) and S (Malinovsky–Albert) [13].
- **Hierarchical and nested optima.** The optimal hierarchical procedure (Sobel–Groll R3, O(N²) DP) and the optimal nested procedure (R1, O(N³) DP) are both computable [13]. Our implementation of R1 reproduces the published N = 100 table to within 0.001 (§7).

**Li's s-stage scheme** [3, 18]:

- Stage 1 tests pools of size k_1. Stage i re-pools the items of positive stage-(i−1) pools into pools of size k_i, with k_s = 1.
- Tests per item: c_s = 1/k_1 + Σ_{i=2..s} (1 − q^(k_{i−1}))/k_i. This is our transcription of the scheme for nested pools in an infinite population. Dorfman is s = 2.
- With geometric sizes k_i ≈ p^(−(s−i)/s) and p·k_i ≪ 1, every stage costs about p^(1−1/s), so c_s ≈ s·p^(1−1/s) (our derivation).
- This is minimised at s ≈ ln(1/p), giving c ≈ e·p·ln(1/p). That agrees with the published count of (e/log2 e)·d·log2(n/d) = e·d·ln(n/d) tests [3]. So Li's scheme is a factor e·ln 2 ≈ 1.88 above the d·log2(n/d) of binary splitting.

## 3. Non-adaptive and few-stage designs for parallel execution

**One stage** [1 §1.6, §2]:

- **Zero error** needs a d-disjunct (or d-separable) matrix: T ≥ min{(d+1)(d+2)/2, n}, and Ω(d² log n / log d) in general. T ≲ e(d+1)² ln n suffices (Bernoulli design).
- **Small error** (COMP with a Bernoulli design) needs T ≈ (1+η)·e·d·ln n. Better decoders (DD, SCOMP, SSS) and near-constant column weight raise the rate. Rate 1 is attainable non-adaptively only for d = O(n^0.409).
- **At n = 500, d = 10:** zero-error disjunct designs are worse than testing individually, and COMP needs about e·10·ln 500 ≈ 169 tests (our arithmetic from the formula).

**Two stages** [1 §5.2, 9, 23, 24, 25]:

- "Trivial" (conservative) two-stage designs use stage 1 to shortlist O(d) candidates and test the candidates individually in stage 2. This gives zero error with E[T] ≈ e·d·ln(n/d), a rate of 1/(e ln 2) ≈ 0.531, when d = Θ(n^α) with α ≤ ½. For α > ½ it gives d·log2(n/d)/ln 2 ≈ 1.44·d·log2(n/d) (Mézard–Toninelli).
- Cheng and Du reach 1.9·d·log2(n/d), and 1.44·d·log2(n/d) for large d [9, 25].
- Two stages with small error, and four stages with zero error, both achieve rate 1, i.e. the adaptive optimum [1, 24].
- In the linear regime (p fixed), a conservative two-stage scheme with a doubly regular first stage (L tests per item, m items per test) has E[T] ~ n·[L/m + p + (1−p)(1 − (1−p)^(m−1))^L]. As p → 0 this tends to n·p·ln(1/p)/ln 2, a rate of ln 2 [1 Thm 5.16].

**d unknown in few stages** [9]: with O(d log n) pools, Ω(log d / log log d) stages are needed, and O(log d) stages suffice: double the assumed d every other stage. A randomized strategy uses O(d·log(n/d)) pools in 3 stages, or 2 with extra measures.

**k machines and a wall-clock budget.** Let stage j hold w_j tests of duration τ_j. Wall-clock time is W = Σ_j ⌈w_j / M⌉·τ_j and cost is Σ_j w_j·c_j (our formulation). Li's geometric scheme spreads about n·p^(1−1/s) tests over each of its s stages (our derivation above). So:

- If M ≥ n·p^(1−1/s), every stage fits on the machines, W = s·τ, and fewer stages win. Dorfman wins once M ≥ n·√p.
- If machines are scarce, total tests dominate. Then move towards s ≈ ln(1/p) or full adaptivity.

Measured trade-off at n = 500. Each block of m items runs repeated binary splitting on its own machine; rounds = the slowest block (simulation, 4,000 worlds; §7):

| p | Dorfman (tests / rounds) | best Li s-stage | blocks m = 8 | m = 16 | m = 32 | sequential p-tuned splitting |
|---|---|---|---|---|---|---|
| 0.02 | 137 / 2 | 99 / 4 (105 / 3) | 101 / 6.6 | 80 / 9.6 | 74 / 13.8 | 71 / ~71 |
| 0.10 | 297 / 2 | 296 / 3 | 244 / 11.7 | 257 / 19.7 | 280 / 33.6 | 238 / ~238 |

At p = 0.1, Li's extra stages buy nothing over Dorfman. Small parallel blocks recover most of the adaptive saving in about 12 rounds.

## 4. Interactions: complexes, thresholds, inhibitors, and monotonicity

**Complexes.** In the complex model a test is positive iff the pool contains a whole "complex", a set of items whose co-presence is defective (Torney's sets pooling designs). The model is equivalent to learning a hidden hypergraph with edge-detecting queries [1 §5.10.3, 26, 27, 28].

- **Pairs (a hidden graph with m edges):** a deterministic adaptive algorithm uses O(m log n) queries and parallelises into O(log² n) non-adaptive rounds [27]. These figures come from secondary summaries; secondary sources also report 4 rounds when m is known and 5 when it is not.
- **r-uniform hypergraphs:** about 2^r·m·poly(r, log n) queries in O(min(2^r (log m + r)², (log m + r)³)) rounds [28].
- **Lower bound (our derivation):** learning m pairs needs log2 C(C(n,2), m) ≈ 2m·log2 n bits, about twice the cost per culprit of single defectives. A complex is also invisible to singleton tests.

**The link to MUS and delta debugging.** For a monotone oracle (every superset of a failing set fails), the minimal failing sets are the MUSes, i.e. the hyperedges of the complex model.

- QuickXplain finds one minimal conflict of size k in at most 2k·log2(n/k) + 2k checks (best case log2(n/k) + 2k) [32].
- ddmin returns a 1-minimal failing subset: removing any single element makes it pass. It needs a logarithmic number of tests in the best case and up to ∝ n² in the worst [33, 34].
- Under monotonicity, 1-minimal equals subset-minimal, i.e. a MUS: if every single deletion passes, every proper subset passes, since subsets of passing sets pass (our one-line argument). Without monotonicity, 1-minimal is weaker.
- A cheap interaction detector follows from monotonicity (our derivation): if a failing set's two halves both pass, the culprit is a complex that spans both halves. Hand it to the MUS shrinker rather than recursing.

**Threshold group testing** (Damaschke) [29]:

- A pool is positive if it contains ≥ u defectives and negative if it contains ≤ l. In between the answer is arbitrary. The gap is g = u − l − 1, and classical testing is l = 0, u = 1.
- The defectives can be found up to g misclassifications, which is unavoidable in the worst case.
- With g = 0 the test count is O(d log n) for fixed u, as in classical testing, and the algorithms need no bound on d.
- The motivating example is "disorders appear only if various bad factors come together" [29]. This is the right model when a scenario fails only after enough translated modules drift, e.g. accumulated numeric tolerance.

**Inhibitors** (Farach et al.) [1, 30, 31]: a test is positive iff it holds ≥ 1 defective and no inhibitor. The software analogue is a component whose presence masks a failure: a fix carried in another change, a swallowed exception, a feature flag. The oracle is then non-monotone, and every inference that propagates verdicts through the subset lattice can be wrong. Detect it from contradictions in the evaluation log, and fall back to complement-testing (ddmin-style) search there.

**Generalised and dilution models** [1, 13]: a pool's probability of being positive can be an arbitrary increasing function of its number of defectives. Sensitivity can also fall with pool size ("dilution", Hwang 1976). This is the analogue of failure masking in big integrations.

## 5. Heterogeneous priors (components of different risk)

**Model** [1 Def. 5.1]: item i is defective independently with known p_i. The benchmark is H_n = Σ h(p_i).

- **Dorfman with unequal p_i.** An optimal partition is *ordered*: sort by p_i and pool contiguous runs (Hwang 1975). It is found by an O(N²) DP [13, 35]. Ordered partitions are not optimal for D′ or Sterrett [13, 37]. A risk-based Dorfman scheme that minimises expected tests is tractable, and extends to objectives with misclassification and equity (a constrained shortest-path formulation) [38]. Informative Dorfman screening reports gains from risk-based pools [39].
- **Nested procedures for a fixed order of p_i** have an optimal DP (Kurtz–Sidi). With p_i drawn from a Beta distribution with mean p, the optimal nested procedure stays within 0.6–3.4% of Σ h(p_i) at N = 100 for p = 0.01–0.3 (but 57% above it at p = 0.001, where the entropy bound is loose) (e.g. 25.797 against 25.653 at p = 0.05) [13, 36].
- **Adaptive splitting for unequal priors** (Li et al.'s Laminar algorithm; Kealy–Johnson–Piechocki):
  - Discard items of negligible probability.
  - Group the rest into search sets whose p_i differ by at most a factor Γ, with total probability ≥ ½ where possible.
  - Binary-split each set.
  - Under technical conditions this attains about H_n tests, i.e. rate 1 [1 §5.6, 40, 41].
- **The Huffman view.** Balanced splits (≈ ½ probability on each branch) are the group-testing analogue of Huffman coding [1, 13]. Garey–Hwang treat isolating a single defective under unequal priors [43]. Under the i.i.d. prior, fixed-size splitting with a Huffman-coded binary search (m any integer, not only 2^s) is optimal among nested algorithms (Zaman–Pippenger) [1, 42].
- **Incomplete identification** (Bar-Lev et al.). The goal can be to *obtain a required number of good items* at minimum cost, with random test durations and a deadline, rather than to classify everything. Explicit cost distributions and optimal group sizes are derived [44, 45]. This is the "land the largest good set" objective rather than "name every culprit".

**Practical rule** (our synthesis, to be validated): derive p_i from size and complexity, sort, and pool contiguous runs of similar risk with group size from §1 applied to each run's p. Test individually any item whose p_i is near or above about 0.38: that is the i.i.d. cutoff, used here only as a heuristic for single items.

## 6. Libraries

| library | language | licence | status (GitHub, 2026-12) | what it has | verdict |
|---|---|---|---|---|---|
| PoolPy [49] | Python | no licence file in repository | active (pushed 2026-11) | 10 non-adaptive / hierarchical designs (matrix, multi-dimensional, Chinese-remainder, random), binary and LASSO decoders, web app | study (designs, decoders); cannot depend without a licence |
| binGroup2 [51] | R | GPL ≥ 3 | CRAN 1.3.4, 2026-09-17 | Dorfman / hierarchical / array testing, informative (risk-based) designs, misclassification | study (formulas, test fixtures) |
| google-research/group_testing [50] | Python (JAX) | Apache-2.0 | archived (2020) | noisy Bayesian adaptive pooling (SMC posterior, mutual-information pool choice) | study; borrow the information-gain chooser idea |
| WGS-TB/GroupTesting [55] | Python | GPL-3.0 | inactive (2021) | non-adaptive design and decoding experiments | skip |
| picire [52] | Python | BSD-3-Clause | active | parallel ddmin (complement testing, caching) | study; possible optional adapter for non-monotone search |
| MARCO [53] | Python | MIT | active (2026) | MUS/MSS enumeration over constraint systems | borrow idea (already borrowed by MUS-based tools) |
| PySAT [54] | Python | MIT | active | SAT-based MUS/MCS enumerators | optional dependency only, for large n |
| shrinkray [56] | Python | MIT | active | multi-format test-case reducer | skip (input reduction, not component culprits) |

We found no Python library offering adaptive splitting with unknown d, a cost model, or an oracle seam. That rests on one targeted web search, the repositories above and the survey's references, so it is not exhaustive. The GBS, Aldridge and zig-zag core is about 100 lines (see the companion script).

## 7. Worked example: n = 500

Exact DPs (optimal partitions; optimal nested R1), closed forms, and Monte Carlo (4,000 worlds) for the splitting algorithms. Reproduce with `python -I 01-group-testing-core-example.py`, next to this report. The DPs reproduce the published N = 100 table [13] (D′ 19.470, Sterrett 15.181 and R1 8.320 at p = 0.01). Values are expected numbers of tests.

| strategy | p = 0.005 (E[d] = 2.5) | p = 0.02 (E[d] = 10) | p = 0.1 (E[d] = 50) | source of formula |
|---|---|---|---|---|
| one at a time | 500 | 500 | 500 | |
| Dorfman, optimal partition | 69.6 (k = 14–15) | 137.1 (k = 7–8) | 297.0 (k = 4) | [12, 13] |
| ≈ 2n√p | 70.7 | 141.4 | 316.2 | our approximation |
| Sterrett, optimal partition | 52.7 (k = 20–21) | 109.8 (k = 10–11) | 261.4 (k = 5) | [13, 16, 17] |
| Li s-stage, best s | 34.1 (s = 5) | 99.0 (s = 4) | 295.5 (s = 3) | [18], our transcription |
| Aldridge splitting, m = 2^s (closed form / simulated) | 22.8 / 23.1 (m = 128) | 71.0 / 71.1 (m = 32) | 237.8 / 238.2 (m = 8) | [1, 20] |
| Hwang GBS, d known (oracle) | 20.4 | 67.7 | 233.3 | [2, 3] |
| zig-zag-style, d and p unknown (our heuristic) | 24.3 | 79.3 | 270.2 | in the spirit of [5, 10] |
| repeated halving of the whole set, d unknown | 24.5 | 90.3 | 432.0 | [1 Alg. 1.1] |
| optimal nested procedure R1 (exact DP) | 23.0 | 71.1 | 236.4 | [13, 17] |
| lower bound n·h(p) | 22.7 | 70.7 | 234.5 | [1] |
| E[log2 C(n,d)] (bound if d were known) | 20.1 | 67.0 | 229.7 | [1] |

Readings:

- Dorfman costs 1.9–3.1× the bound at low p and 1.27× at p = 0.1.
- Rate-tuned splitting and the optimal nested procedure sit within 1.5% of the bound.
- The d-known GBS beats n·h(p) only because knowing d is extra information worth H(d) (§1).
- Naive halving is fine when d is tiny, but at p = 0.1 it is 1.8× the bound and worse than Dorfman.

## Method comparison

| method | tests (sparse, d ≪ n) | stages | needs | handles | verdict |
|---|---|---|---|---|---|
| one at a time | n | 1 | nothing | anything, including complexes if run as "all but i" | implement (fallback above p ≈ 0.38) |
| Dorfman / D′ / Sterrett | ≈ 2√p·n / less | 2 / 2 / sequential within pools | p | single defectives | implement (closed forms + partition DP) |
| Li s-stage | ≈ e·p·ln(1/p)·n | s | p | single defectives | implement as the few-stage option |
| repeated binary splitting | d·log2 n + O(d) | ~d·log2 n | nothing | single defectives | implement only as a referee |
| Hwang GBS / Aldridge rate-tuned splitting | d·log2(n/d) + O(d) ≈ n·h(p) | sequential | d or p | single defectives | **implement (default)** |
| zig-zag / competitive | ≤ 1.431× d-known optimum (worst case) | sequential | nothing | single defectives | **implement (d, p unknown)** |
| optimal nested DP (Sobel–Groll R1, Kurtz–Sidi) | ≈ n·h(p) | sequential | p or p_i (fixed order) | single defectives | implement as offline planner / benchmark (O(n³)) |
| conservative two-stage (Mézard–Toninelli, doubly regular) | 1.44–1.88·d·log2(n/d) | 2 | d or p | single defectives | borrow idea (parallel mode) |
| non-adaptive COMP / DD | ≈ e·d·ln n (small error) | 1 | d | single defectives | skip for n ≲ 10³; borrow for massive parallelism |
| zero-error disjunct matrices | Θ(d² log n) | 1 | d | single defectives | skip |
| ordered-partition Dorfman for p_i | DP O(N²) | 2 | p_i | single defectives | implement |
| Laminar / non-identical GBS | ≈ Σ h(p_i) | sequential | p_i | single defectives | implement (risk-aware default) |
| QuickXplain / MUS enumeration | ≤ 2k·log2(n/k) + 2k per conflict | sequential | monotone oracle | complexes | keep / implement |
| hidden-graph learning (Angluin–Chen) | O(m log n) | O(log² n) rounds | monotone oracle | pairwise complexes | borrow idea (parallel interaction search) |
| threshold GT (Damaschke) | O(d log n) at g = 0 | sequential | thresholds l, u | count-based failures | borrow idea (model option) |
| ddmin / picire | log … n² | sequential / parallel | deterministic oracle | non-monotone oracles | borrow idea; optional adapter |

## Standard terminology

- **Defective / positive item; pool (group); test outcome.**
- **Adaptive / non-adaptive / s-stage (multistage); conservative ("trivial") two-stage.**
- **Combinatorial (hypergeometric) prior / i.i.d. (binomial) prior / prior defectivity model (non-identical p_i).**
- **Zero-error versus small-error recovery; exact versus approximate recovery.**
- **Counting bound; rate (log2 C(n,d)/T, or H(U)/E[T] in the "variable-T" setting); capacity.**
- **Sparse regime d = Θ(n^α) versus linear regime d = βn.**
- **d-disjunct, d-separable; superimposed code, cover-free family.**
- **Decoders:** COMP, DD, SCOMP, SSS.
- **Nested procedure** (Sobel–Groll R1); **hierarchical procedure** (R3).
- **Generalised group testing problem** (heterogeneous p_i); informative testing.
- **Competitive and strongly competitive group testing; defective counting.**
- **Complex model / sets pooling; edge-detecting queries / hidden (hyper)graph learning.**
- **Threshold group testing** (thresholds l, u; gap g).
- **Inhibitors.**
- **Dilution.**
- **Incomplete identification.**
- **Graph-constrained group testing.**
- **MUS/MCS; 1-minimality.**

## What we were not asked but matters

- **Unequal test costs.** When positive (failing) tests cost more than negative ones, deterministic splitting (fewer total tests) and stochastic splitting (fewer positive tests) trade places. The optimal initial group size depends on both prevalence and the cost ratio [47]. The package's cost model should price outcomes, not only tests.
- **Pool feasibility.** Pools may have to be connected in a dependency graph. In a migration, a subset of translated modules must compile and interoperate with the untranslated rest. Graph-constrained group testing gives O(d²·T(n)²·log(n/d)) non-adaptive tests, with T(n) the mixing time [46]. An "untestable pool" outcome must exist (delta debugging's *unresolved*).
- **Engineering precedent.** Built-in self-test diagnosis in chips adopted batching heuristics for unknown d [9, citing 48].
- **Noise** is the subject of another theme. Note only that under constant per-test noise, exact recovery needs Θ(n log n) tests even adaptively in the linear regime, and adaptivity buys a large constant [1 §5.5.4].

## Open questions

1. How do the competitive algorithms' worst-case guarantees translate into expected cost under a prior? Our zig-zag heuristic is not one of them. The 1.431-competitive algorithm [5] should be simulated on the §7 grid.
2. What is the best few-stage design when d is unknown *and* machines are bounded? The theory gives orders [9], not constants usable at n ≈ 500.
3. How should cost-weighted splitting work: a pool's cost depends on its content (big modules cost more to build), and failing and passing runs cost differently? We found no closed form. An information-per-cost greedy is the natural candidate and is unverified.
4. For complexes plus single defectives together (the realistic mix), is there an expected-cost analysis comparable to §1? We found worst-case query bounds only [27, 28].
5. How robust are ordered-partition and Laminar schemes to *mis-specified* p_i, given that risk scores from size and complexity are noisy? Minimax Dorfman for unknown p exists [13]; we found nothing for heterogeneous p.
6. Some values could not be checked: Hwang's exact piecewise GBS count (the term "p" in Wikipedia's formula is undefined there), and the Du–Hwang and Bar-Noy primary papers, which were not read.

## REFERENCES

1. Aldridge M, Johnson O, Scarlett J. Group testing: an information theory perspective. Found Trends Commun Inf Theory. 2019;15(3-4):196-392 (arXiv v4). [arXiv:1902.06002](https://arxiv.org/abs/1902.06002) (read)
2. Hwang FK. A method for detecting all defective members in a population by group testing. J Am Stat Assoc. 1972;67(339):605-8. [doi:10.1080/01621459.1972.10481257](https://doi.org/10.1080/01621459.1972.10481257) (secondary: via [1], [3])
3. Wikipedia contributors. Group testing (sections "Generalised binary-splitting algorithm", "Adaptive algorithms"). [en.wikipedia.org](https://en.wikipedia.org/wiki/Group_testing) (read)
4. Du DZ, Hwang FK. Combinatorial group testing and its applications. Singapore: World Scientific; 1993 (2nd ed. 2000). [doi:10.1142/4252](https://doi.org/10.1142/4252) (secondary: via [3])
5. Wu J, Cheng Y, Yang Z, Chu F, He J. A 1.431-competitive algorithm for combinatorial group testing. arXiv preprint, v3 2025. [arXiv:2310.09320](https://arxiv.org/abs/2310.09320) (read: introduction and related work)
6. Du DZ, Hwang FK. Competitive group testing. Discrete Appl Math. 1993;45:221-32. [Bell Labs record](https://www.nokia.com/bell-labs/publications-and-media/publications/competitive-group-testing/) (secondary: via [5])
7. Bar-Noy A, Hwang FK, Kessler H, Kutten S. A new competitive algorithm for group testing. Discrete Appl Math. 1994;52:29-38. [doi:10.1016/0166-218X(92)00185-O](https://doi.org/10.1016/0166-218X(92)00185-O) (secondary: via [5], [9]; DOI checked against Crossref)
8. Schlaghoff J, Triesch E. Improved results for competitive group testing. Comb Probab Comput. 2005;14:191-202. [doi:10.1017/S0963548304006649](https://doi.org/10.1017/S0963548304006649) (secondary: via [5], [9]; DOI checked against Crossref)
9. Damaschke P, Muhammad AS. Competitive group testing and learning hidden vertex covers with minimum adaptivity. Extended version of FCT 2009, LNCS 5699:84-95. [PDF](https://www.cse.chalmers.se/~ptr/gtadaptj.pdf) (read: abstract, background, references)
10. Cheng Y, Du DZ, Xu Y. A zig-zag approach for competitive group testing. INFORMS J Comput. 2014;26(4):677-89. [doi:10.1287/ijoc.2014.0591](https://doi.org/10.1287/ijoc.2014.0591) (secondary: via [5]; DOI checked against Crossref)
11. Falahatgar M, Jafarpour A, Orlitsky A, Pichapati V, Suresh AT. Estimating the number of defectives with group testing. In: Proc IEEE ISIT 2016. p. 1376-80. [doi:10.1109/ISIT.2016.7541524](https://doi.org/10.1109/ISIT.2016.7541524) (secondary: via [1])
12. Dorfman R. The detection of defective members of large populations. Ann Math Stat. 1943;14(4):436-40. [doi:10.1214/aoms/1177731363](https://doi.org/10.1214/aoms/1177731363) (secondary: via [1], [13])
13. Malinovsky Y, Albert PS. Nested group testing procedures for screening. arXiv preprint, 2021. [arXiv:2102.03652](https://arxiv.org/abs/2102.03652) (read)
14. Samuels SM. The exact solution to the two-stage group-testing problem. Technometrics. 1978;20(4):497-500. [doi:10.1080/00401706.1978.10489706](https://doi.org/10.1080/00401706.1978.10489706) (secondary: via [13])
15. Ungar P. The cutoff point for group testing. Commun Pure Appl Math. 1960;13(1):49-54. [doi:10.1002/cpa.3160130105](https://doi.org/10.1002/cpa.3160130105) (secondary: via [13])
16. Sterrett A. On the detection of defective members of large populations. Ann Math Stat. 1957;28(4):1033-6. [doi:10.1214/aoms/1177706807](https://doi.org/10.1214/aoms/1177706807) (secondary: via [1], [13])
17. Sobel M, Groll PA. Group testing to eliminate efficiently all defectives in a binomial sample. Bell Syst Tech J. 1959;38:1179-252. [doi:10.1002/j.1538-7305.1959.tb03914.x](https://doi.org/10.1002/j.1538-7305.1959.tb03914.x) (secondary: via [13]; DOI checked against Crossref)
18. Li CH. A sequential method for screening experimental variables. J Am Stat Assoc. 1962;57(298):455-77. [doi:10.1080/01621459.1962.10480672](https://doi.org/10.1080/01621459.1962.10480672) (secondary: via [1], [3])
19. Malinovsky Y, Albert PS. Revisiting nested group testing procedures: new results, comparisons, and robustness. Am Stat. 2019;73:117-25. [arXiv:1608.06330](https://arxiv.org/abs/1608.06330) (secondary: via [13])
20. Aldridge M. Rates of adaptive group testing in the linear regime. In: Proc IEEE ISIT 2019. p. 236-40. [doi:10.1109/ISIT.2019.8849712](https://doi.org/10.1109/ISIT.2019.8849712) (secondary: via [1], whose statement of its formulas was read)
21. Fischer P, Klasner N, Wegener I. On the cut-off point for combinatorial group testing. Discrete Appl Math. 1999;91:83-92. [doi:10.1016/S0166-218X(98)00119-X](https://doi.org/10.1016/S0166-218X(98)00119-X) (secondary: via [1]; DOI checked against Crossref)
22. Riccio L, Colbourn CJ. Sharper bounds in adaptive group testing. Taiwanese J Math. 2000;4(4):669-73. [doi:10.11650/twjm/1500407300](https://doi.org/10.11650/twjm/1500407300) (secondary: via [1], [3])
23. Mézard M, Toninelli C. Group testing with random pools: optimal two-stage algorithms. IEEE Trans Inf Theory. 2011;57(3):1736-45. [doi:10.1109/TIT.2010.2103752](https://doi.org/10.1109/TIT.2010.2103752) (secondary: via [1])
24. Damaschke P, Muhammad AS. Randomized group testing both query-optimal and minimal adaptive. In: SOFSEM 2012, LNCS 7147. p. 214-25. [doi:10.1007/978-3-642-27660-6_18](https://doi.org/10.1007/978-3-642-27660-6_18) (secondary: via [1])
25. Cheng Y, Du DZ. New constructions of one- and two-stage pooling designs. J Comput Biol. 2008;15:195-205. [doi:10.1089/cmb.2007.0195](https://doi.org/10.1089/cmb.2007.0195) (secondary: via [9]; DOI checked against Crossref)
26. Torney DC. Sets pooling designs. Ann Comb. 1999;3(1):95-101. [doi:10.1007/BF01609879](https://doi.org/10.1007/BF01609879) (secondary: via [1])
27. Angluin D, Chen J. Learning a hidden graph using O(log n) queries per edge. J Comput Syst Sci. 2008;74(4):546-56. [doi:10.1016/j.jcss.2007.06.006](https://doi.org/10.1016/j.jcss.2007.06.006) (abstract: via secondary summaries; [1], [9])
28. Angluin D, Chen J. Learning a hidden hypergraph. J Mach Learn Res. 2006;7:2215-36. [jmlr.org](https://www.jmlr.org/papers/v7/angluin06a.html) (abstract)
29. Damaschke P. Threshold group testing. In: General Theory of Information Transfer and Combinatorics, LNCS 4123. Springer; 2006. p. 707-18. [doi:10.1007/11889342_45](https://doi.org/10.1007/11889342_45) · [PDF](https://www.cse.chalmers.se/~ptr/thrgt.pdf) (read: abstract, introduction)
30. Farach M, Kannan S, Knill E, Muthukrishnan S. Group testing problems with sequences in experimental molecular biology. In: Proc Compression and Complexity of Sequences 1997. p. 357-67. [doi:10.1109/SEQUEN.1997.666930](https://doi.org/10.1109/SEQUEN.1997.666930) (secondary: via [1])
31. De Bonis A, Vaccaro U. Improved algorithms for group testing with inhibitors. Inf Process Lett. 1998;67(2):57-64. [doi:10.1016/S0020-0190(98)00088-X](https://doi.org/10.1016/S0020-0190(98)00088-X) (secondary: via [1])
32. Junker U. QuickXplain: preferred explanations and relaxations for over-constrained problems. In: Proc AAAI-04. 2004. p. 167-72. [PDF](https://cdn.aaai.org/AAAI/2004/AAAI04-027.pdf) (read: Table 4)
33. Zeller A, Hildebrandt R. Simplifying and isolating failure-inducing input. IEEE Trans Softw Eng. 2002;28(2):183-200. [doi:10.1109/32.988498](https://doi.org/10.1109/32.988498) (secondary: via [34])
34. Zeller A. Reducing failure-inducing inputs. In: The Debugging Book. CISPA; 2025. [debuggingbook.org](https://www.debuggingbook.org/html/DeltaDebugger.html) (read)
35. Hwang FK. A generalized binomial group testing problem. J Am Stat Assoc. 1975;70(352):923-6. [doi:10.1080/01621459.1975.10480324](https://doi.org/10.1080/01621459.1975.10480324) (secondary: via [13])
36. Kurtz D, Sidi M. Multiple access algorithms via group testing for heterogeneous population of users. IEEE Trans Commun. 1988;36:1316-23. [doi:10.1109/26.8945](https://doi.org/10.1109/26.8945) (secondary: via [13]; DOI checked against Crossref)
37. Malinovsky Y. Sterrett procedure for the generalized group testing problem. Methodol Comput Appl Probab. 2019;21:829-40. [doi:10.1007/s11009-017-9601-4](https://doi.org/10.1007/s11009-017-9601-4) (secondary: via [13]; DOI checked against Crossref)
38. Aprahamian H, Bish DR, Bish EK. Optimal risk-based group testing. Manage Sci. 2019;65(9):4365-84. [doi:10.1287/mnsc.2018.3138](https://doi.org/10.1287/mnsc.2018.3138) (abstract)
39. McMahan CS, Tebbs JM, Bilder CR. Informative Dorfman screening. Biometrics. 2012;68(1):287-96. [doi:10.1111/j.1541-0420.2011.01644.x](https://doi.org/10.1111/j.1541-0420.2011.01644.x) (memory, unverified)
40. Kealy T, Johnson O, Piechocki R. The capacity of non-identical adaptive group testing. In: Proc Allerton 2014. p. 101-8. [doi:10.1109/ALLERTON.2014.7028442](https://doi.org/10.1109/ALLERTON.2014.7028442) (secondary: via [1])
41. Li T, Chan CL, Huang W, Kaced T, Jaggi S. Group testing with prior statistics. In: Proc IEEE ISIT 2014. p. 2346-50. [doi:10.1109/ISIT.2014.6875253](https://doi.org/10.1109/ISIT.2014.6875253) (secondary: via [1])
42. Zaman N, Pippenger N. Asymptotic analysis of optimal nested group-testing procedures. Probab Eng Inf Sci. 2016;30(4):547-52. [doi:10.1017/S0269964816000267](https://doi.org/10.1017/S0269964816000267) (secondary: via [1], [13])
43. Garey MR, Hwang FK. Isolating a single defective using group testing. J Am Stat Assoc. 1974;69(345):151-3. [doi:10.2307/2285514](https://doi.org/10.2307/2285514) (secondary: via [1])
44. Bar-Lev SK, Stadje W, van der Duyn Schouten FA. Group testing models with processing times and incomplete identification. Methodol Comput Appl Probab. 2004;6. [Tilburg record](https://research.tilburguniversity.edu/en/publications/group-testing-models-with-processing-times-and-incomplete-identif/) (abstract)
45. Bar-Lev SK, Boneh A, Perry D. Incomplete identification models for group-testable items. Nav Res Logist. 1990;37:647-59. [doi:10.1002/1520-6750(199010)37:5<647::AID-NAV3220370505>3.0.CO;2-6](https://doi.org/10.1002/1520-6750(199010)37:5%3C647::AID-NAV3220370505%3E3.0.CO;2-6) (secondary: via [13]; DOI checked against Crossref)
46. Cheraghchi M, Karbasi A, Mohajer S, Saligrama V. Graph-constrained group testing. IEEE Trans Inf Theory. 2012 (conference version ISIT 2010). [arXiv:1001.1445](https://arxiv.org/abs/1001.1445) (abstract)
47. Clarfeld LA, Eppstein MJ. Group testing for efficiently sampling hypergraphs when tests have variable costs. arXiv preprint, 2020. [arXiv:2010.09205](https://arxiv.org/abs/2010.09205) (abstract)
48. Kahng AB, Reda S. New and improved BIST diagnosis methods from combinatorial group testing theory. IEEE Trans Comput-Aided Des Integr Circuits Syst. 2006;25:533-43. [doi:10.1109/TCAD.2005.854635](https://doi.org/10.1109/TCAD.2005.854635) (secondary: via [9]; DOI checked against Crossref)
49. Trouillon lab. PoolPy: a Python package to design pooling strategies. [github.com/trouillon-lab/PoolPy](https://github.com/trouillon-lab/PoolPy) (read: README and repository metadata)
50. Google Research. group_testing (archived), companion to Cuturi M et al., Noisy adaptive group testing using Bayesian sequential experimental design, 2020. [github.com/google-research/group_testing](https://github.com/google-research/group_testing) · [arXiv:2004.12508](https://arxiv.org/abs/2004.12508) (read: repository metadata; paper: memory, unverified)
51. Bilder CR, et al. binGroup2: statistical methods for group testing. CRAN, version 1.3.4. [cran.r-project.org](https://cran.r-project.org/web/packages/binGroup2/index.html) (read: CRAN page)
52. Hodován R, Kiss Á. picire: parallel delta debugging framework. [github.com/renatahodovan/picire](https://github.com/renatahodovan/picire) (read: repository metadata, licence header)
53. Liffiton MH. MARCO: MUS/MSS enumeration. [github.com/liffiton/MARCO](https://github.com/liffiton/MARCO) (read: repository metadata, licence)
54. Ignatiev A, Morgado A, Marques-Silva J. PySAT. [github.com/pysathq/pysat](https://github.com/pysathq/pysat) (read: repository metadata)
55. WGS-TB. GroupTesting. [github.com/WGS-TB/GroupTesting](https://github.com/WGS-TB/GroupTesting) (read: repository metadata)
56. MacIver DR. shrinkray. [github.com/DRMacIver/shrinkray](https://github.com/DRMacIver/shrinkray) (read: repository metadata)
57. Allemann A. An efficient algorithm for combinatorial group testing. In: Information Theory, Combinatorics, and Search Theory, LNCS 7777. Springer; 2013. p. 569-96. [doi:10.1007/978-3-642-36899-8_29](https://doi.org/10.1007/978-3-642-36899-8_29) (secondary: via [1], [3])
