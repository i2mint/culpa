# Big-bang versus incremental migration, and oracles for a rewrite

*2026-12-20 · scope: decision rule big-bang vs incremental, equivalence oracles for a rewrite, fault localisation as a prior, production as a test bed · requested for the cost-aware culprit-localisation package (skill and design)*

## Summary and recommendation

- **A big-bang run is not one test, it is a whole pooling design.** One end-to-end run of the migrated system executes m scenarios, and each scenario touches a subset of components. That is m pools tested at once, with the coverage matrix as the pooling design. The package should take this matrix (scenario × component, from coverage or traces) as an input and treat "one oracle call" as returning a vector of m outcomes, not one bit. This is the main structural difference from the PR-merging case, where one call returns one bit.
- **Decoding the outcome vector is spectrum-based fault localisation (SBFL) and non-adaptive group testing at once.** Implement the exact decoder (components covered by any passing scenario are cleared, a classic group-testing rule, see §3) and the Ochiai ranking as the soft decoder. Real-fault evidence says the choice among Tarantula, Ochiai, DStar and Barinel does not matter [13], so implement Ochiai and stop.
- **Use the ranking as a prior, never as the answer.** SBFL scores are rankings, not probabilities. Turn them into per-component priors through a calibration seam, then feed the adaptive search (pool the low-risk, test the high-risk alone, as in Dorfman testing with heterogeneous risks). Components with identical coverage columns (an "ambiguity group") cannot be told apart by any scenario already run, so the next oracle call should be a scenario or build that splits the largest group.
- **Decision rule, big-bang vs incremental:** go big-bang when n·p is small enough that one run usually passes or the failure localises in about d·log2(n/d) follow-up runs (§1), and when staged integration needs a harness (stubs, facade) that costs more than those follow-ups. Go incremental (strangler style [1]) when components cannot be run in isolation cheaply anyway, when p per component is high, or when the oracle is so slow that the follow-up runs dominate. Both are one-parameter special cases of one cost model, so the package should expose the model, not the rule.
- **The expensive oracle is a differential oracle against the old system** (McKeeman [2], Scientist [8], Diffy [9]). Its noise (nondeterminism, timestamps, ids) must be measured by running the old system against itself, as Diffy does with its secondary instance [9]; that measured noise is the package's noise model.
- **Production as a test bed localises by exposure, not by search.** Canaries and flags localise a regression to a change only if changes ship one at a time or each carries its own flag. Treat a canary step as one more oracle tier with its own cost and noise, not as a different mechanism.
- **Evidence gap, stated plainly:** I found no quantitative empirical study of big-bang versus incremental integration localisation cost (§1). The package's model is derived from group-testing theory, not measured on software; label it that way in the skill.

## 1. Big-bang versus incremental: what is known and a cost model

**Qualitative consensus.** Fowler's account of the strangler fig says wholesale replacement "go[es] down in flames most of the time" while small components carry less risk and return value early [1] (read). A course reference states the localisation problem directly: under big-bang it "may be hard to tell in which subsystem the defect lies" [22] (snippet, qualitative claim, no data). Practitioner data-migration guides give the same trade-off: big bang concentrates risk in one cutover, phased migration relocates it into running two systems side by side and costs calendar time and bridging code [20] (snippets from vendor blogs, not studies). DORA lists working in small batches as a capability that predicts delivery performance, through shorter feedback and easier triage [19] (snippet; I found no quantitative defect-localisation figure there).

**Not found.** One search for empirical big-bang versus incremental integration studies returned only definitions and a fault-localisation study of integration testing [23]; the classic 1980s–90s integration-order experiments were not located and I did not run a second query for them. Do not claim a measured effect size.

**A model (derived here from group-testing results, an estimate, not measured on software).** Symbols: n components; p the probability that a component's translation is defective, independent (an assumption that fails in practice, see below); d ≈ n·p the number of defective components; c_B the cost of one big-bang oracle run; c_I the cost of one incremental step (usually cheaper, but with a harness cost c_H paid once).

- Incremental, one component per step: E[cost] ≈ c_H + n·c_I.
- Big-bang, then split on failure: a run passes with probability (1−p)^n. If it fails, adaptive group testing finds d defectives in about d·log2(n/d) + O(d) further runs (Hwang's generalised binary splitting [21], memory, unverified), against the information bound log2 C(n,d) ≈ n·H2(p) with H2 the binary entropy [21]. So E[cost] ≈ c_B + (1−(1−p)^n)·(d·log2(n/d) + O(d))·c_B′, where c_B′ is the cost of a follow-up run (cheaper than c_B if follow-ups build and test only a subset).
- Big-bang wins when that sum is below c_H + n·c_I. With n = 500, p = 2% (d = 10) the information bound is about 500·0.14 ≈ 71 runs, against 500 steps; a realisable adaptive search is within a small multiple of it. These numbers illustrate the formula; they are not a measurement.
- Ceiling: no adaptive scheme beats testing one at a time once p ≥ (3−√5)/2 ≈ 0.382 (Ungar [21], memory, unverified; the same figure appears in the package's existing research). Above it, big-bang followed by splitting is worse than incremental by theory.

**Where the model is optimistic.** (1) Defects are correlated: translated components share runtime idioms, so a bad translation rule fails many components at once. Independence of failures is routinely false even among independently written versions [3] (secondary), and false conflicts rise with concurrency in merge queues (the package's existing research quotes a figure). A shared root cause makes d small but not independent; it helps splitting, hurts the priors. (2) A defect may be masked: a scenario never reaches it, so it passes. (3) Failures cascade: a broken base component fails every scenario that depends on it, which swamps the spectrum. (4) Incremental order is constrained by the call graph, so "n steps" is not freely reorderable.

**Rule to teach.** Estimate p and d from a pilot on a few components (cheap tier), compute both costs, include c_H, and choose; re-decide after each tier. Good practice regardless of choice: translate in big chunks but keep each chunk separately buildable so splitting is possible.

## 2. Oracles for equivalence of a rewrite

| Oracle | What it needs | Localisation power | Source |
|---|---|---|---|
| Differential / back-to-back | old system runnable, inputs | which scenario differs; map to components through coverage | McKeeman [2] (secondary: record only); same idea as back-to-back testing of versions [3] |
| N-version | independent versions | agreement vote; failures are correlated, so agreement is weaker evidence than independence implies | Knight and Leveson [3] (secondary) |
| Record and replay / shadow traffic | captured inputs and outputs, scrubbing of side effects | per-request diff, group by endpoint | Diffy [9], Scientist [8] (snippets) |
| Equivalence checking / translation validation | formal semantics of both sides, structure-preserving transformation | exact, per function or per pass, when it applies | Pnueli, Siegel and Singerman [4]; Necula [5] (abstracts) |
| Metamorphic relations | relations known on the domain | tells that the new code violates a relation, not which output is right; useful where no reference exists | Chen, Cheung and Yiu [6]; survey [7] (abstracts) |

- **Differential oracles.** Scientist runs the old code as "control" and the new as "candidate" in production, returns only the control's result, compares them, randomises order, supports sampling and a custom comparator, and treats the same exception on both sides as a match [8] (snippet). Diffy runs a primary and a secondary instance of the known-good code plus a candidate, and treats differences between the two good instances as noise [9] (snippet; the exact flagging rule is my inference). **The package should adopt this noise estimate:** run the reference against itself on the same scenarios, record which fields differ, and mask or down-weight them; that gives the noise model, and its false-fail rate sets the cost of a wrong "fail".
- **Translation validation** checks one translation run against its source instead of proving the translator correct [4], and Necula reports a validator for a production compiler with about the effort of one compiler pass, but limited to structure-preserving transformations [5] (abstract; limitation per a later paper's summary). For a cross-language rewrite, structure is not preserved wholesale, so full equivalence checking is realistic only for small pure functions (arithmetic, string formatting, date rules). Verdict: borrow the idea per function, skip as a general oracle.
- **Metamorphic testing** addresses programs with no oracle by checking relations between executions [6][7]. In a migration there is a reference, so it is a complement: relations such as idempotence or round-trip give extra cheap checks per component, without needing the old system running.
- **Bug-for-bug compatibility.** When the goal is behavioural equivalence with the old system, defects included, a differential oracle gives that for free, a metamorphic or spec-based one does not.

## 3. From a golden-master diff back to components

A differential run gives, per scenario s, pass or fail. With coverage cov(s) ⊆ {components} the data is exactly a group-testing outcome vector, with non-adaptive pools given by the coverage rows.

- **Exact rule (monotone, noiseless).** If scenario s passes, every component in cov(s) is cleared; the defective set must hit cov(s) for every failing s. This is the "definitely not defective" step of group testing and of Zeller's delta debugging, which narrows failure-inducing change sets by testing subsets [15] (snippet). Components never cleared and covered by a failure are the candidates; minimal hitting sets of the failing coverage rows are the multi-defect explanations, already in the package's existing machinery.
- **Soft rule (SBFL).** For each component let e_f, e_p be the failing and passing scenarios that cover it, and n_f, n_p those that do not. Tarantula [10] (secondary: formula as restated in surveys) is (e_f/(e_f+n_f)) / (e_f/(e_f+n_f) + e_p/(e_p+n_p)). Ochiai, borrowed from biology and found best in the original comparison, is e_f / sqrt((e_f+n_f)(e_f+e_p)) [11] (abstract). Barinel adds a Bayesian model for multiple faults with intermittent failures and needs a prior per component [12] (abstract).
- **Accuracy: how good is it?** On the Siemens benchmark about 20% of a program still had to be inspected after diagnosis [11] (abstract; mean figure from the search summary). On 310 real faults in six programs the differences between Tarantula, Ochiai, DStar and Barinel were negligible, and results on artificial faults did not predict real-fault results at all [13] (read, the parts on real faults). So: SBFL localises roughly, not exactly, and its formula choice is not where the accuracy is. The accuracy depends on suite diversity: ambiguity groups, and the number of failing scenarios (more failing tests generally helps localisation in integration testing [23], abstract).
- **Granularity matters more than the formula.** Component-level coverage is coarser than statement-level, so ambiguity groups are larger; that is why the next oracle call should split groups.
- **Multiple faults degrade SBFL** (snippet-level source [14] for a survey; not read). Iterative remedies exist, but in this package the adaptive search replaces them.

## 4. SBFL as a cheap prior for the group-testing search

Uses, in order of cost:

1. **Prior.** From the first big-bang run compute per-component suspicion s_i (Ochiai). Map to a probability with a calibration function p_i = g(s_i), fitted to past runs, or set p_i = a + (1−a)·rank-normalised s_i with a floor a so no component is ruled out (my construction; label as estimate). Feed p_i into pooled search: test the highest-p_i alone, pool the rest (Hwang's results on unequal risks; ProbDD likewise keeps a per-element probability and picks the subset maximising expected gain, updating on each failure [16], snippet). A caveat from ProbDD's own follow-up analysis: its probability machinery may not be what makes it work [16] (abstract), so keep the prior seam optional and measure it.
2. **Pool choice.** Choose the next pool to split the largest ambiguity group, or to maximise expected information gain given p_i.
3. **Pool reuse.** Scenarios already run are free pools; a new build that stubs the suspected half back to the old implementation is a "pool" with its own cost (the old component is available; this is the migration form of bisection).

Failure mode to design against: the prior is fitted on the same run it will be used on. Keep a held-out check by comparing predicted against confirmed culprits and recalibrating.

## 5. Production as a test bed

- Google's workbook presents canarying as an A/B process whose goal is detecting defects fast with little impact, valuable when it flags bad releases with high confidence and no false positives [17] (snippet; chapter text not read). Google's canary analysis service takes a canary and a control population and returns pass/fail over metrics [17] (snippet). A related post suggests steps of 1%, 10%, 100% and at least 50 time-series points per metric [17] (snippet).
- Attribution of a regression to a flag or feature is automated in at least one large rollout system [18] (snippet), and another case shows aggregate metrics barely moving while one tenant was hurt, which needed per-tenant detection [18] (snippet). Vendors record each flag change as a tracking event for correlation [18] (vendor docs, unverified).
- **Localisation power:** a canary localises to "the changes in this exposure step", so it equals a pool of the changes shipped in that step; N changes in one step is the same problem as N in one batch. Per-change flags make a pool of one. The package should model a canary or flag as an oracle tier with high cost (time, user exposure), non-trivial noise (the control comparison), and an irreversibility cost for a wrong "pass".
- Production is the only tier that sees real inputs; the cheapest honest use is shadow comparison (Scientist, Diffy) rather than live exposure, because the user sees only the control's output [8].

## Comparison and verdicts

| Method | Verdict |
|---|---|
| Coverage-matrix outcome decoder (exact clearing rule) | implement |
| Ochiai ranking as soft decoder and prior | implement (formulas are small; a dependency is not needed) |
| Tarantula, DStar, Barinel | skip as options (negligible difference on real faults [13]); Barinel's Bayesian idea for multiple intermittent faults: borrow idea |
| Ambiguity-group splitting for pool choice | implement |
| Noise estimate by running the reference against itself (Diffy) | implement |
| Differential oracle against the old system (Scientist, Diffy shape) | implement as the oracle interface; do not depend on those libraries |
| Translation validation, equivalence checking | borrow idea (per pure function only) |
| Metamorphic relations | borrow idea as an extra cheap tier |
| N-version agreement as proof | skip (correlated failures [3]) |
| Canary or flag as an oracle tier | implement as a cost-model entry |
| Big-bang versus incremental decision | implement as a cost calculator, not a hard threshold |

## Standard terminology

differential testing, back-to-back testing, N-version programming, golden master / characterisation test / approval test, test oracle problem, metamorphic relation, translation validation, equivalence checking, strangler fig pattern, big-bang integration, stubs and drivers, spectrum-based fault localisation (SBFL), coverage spectrum / program spectrum, suspiciousness score, EXAM score, ambiguity group, hit spectrum, delta debugging, failure-inducing change, shadow traffic / dark launch, canary release, progressive delivery, feature flag, noise / flaky test, group testing, pooled testing, non-adaptive versus adaptive, hitting set.

## Open questions

- What is the measured p per migrated component, and how correlated are defects (shared translation rules)? A pilot should estimate both before the choice in §1.
- How well do component-level coverage spectra localise cross-language translation defects? The evidence base [13] is on statement-level, same-language faults.
- How to calibrate g(s) cheaply with few past runs, and whether the calibration generalises between projects.
- Cascade handling: when a base component fails, scenarios depending on it are uninformative about the rest; the decoder needs a "dependency masks" input.
- Noise: how stable is the reference's self-diff across environments, and who maintains the mask rules.
- Not run (budget or no hit): a second search for empirical big-bang integration studies; an academic data-migration cutover study (one search returned only vendor guides); a search for group testing applied to SBFL by name returned nothing relevant, which is not proof that none exists; Hwang, Ungar, Dorfman, Aldridge et al. were not re-opened this session.

## Not asked, but important

- **Cascading and masking** (§1, §3) break the independence assumption more than the choice of formula does.
- **Test-suite diagnosability** matters: the coverage matrix's diversity (density, entropy, a "DDU" metric appears in results I did not open) determines how much one run can tell; consider choosing which scenarios to run first by that, not only by business priority.
- **Noise sets the price of a false fail.** In the cost matrix, a wrongly blamed component costs a manual diff; a missed culprit ships a regression. Keep these as data, per tier.

## REFERENCES

Status marks: (read) full text or the cited part read this session; (abstract) abstract, snippet or catalogue record only; (secondary: via X) through another source; (memory, unverified).

1. Fowler M. [Strangler Fig](https://martinfowler.com/bliki/StranglerFigApplication.html). 2024. (read)
2. McKeeman WM. Differential testing for software. Digital Technical Journal 10(1):100–107, 1998. (secondary: citation only, via a Wikipedia reference list and a [variational-analysis paper](https://ar5iv.arxiv.org/html/1706.09357); original not found)
3. Knight JC, Leveson NG. [An experimental evaluation of the assumption of independence in multiversion programming](https://www.kth.se/social/files/564df871f2765419e306178d/KnightLeveson.pdf). IEEE TSE 12(1):96–109, 1986. (secondary: search summaries; not read)
4. Pnueli A, Siegel M, Singerman E. [Translation validation](https://doi.org/10.1007/BFb0054170). TACAS 1998, LNCS 1384:151–166. (abstract)
5. Necula GC. [Translation validation for an optimizing compiler](https://bibtex.github.io/PLDI-2000-Necula.html). PLDI 2000, doi 10.1145/349299.349314. (abstract)
6. Chen TY, Cheung SC, Yiu SM. [Metamorphic testing: a new approach for generating next test cases](https://arxiv.org/abs/2002.12543). HKUST-CS98-01, 1998. (abstract)
7. Segura S, Fraser G, Sánchez AB, Ruiz-Cortés A. [A survey on metamorphic testing](https://eprints.whiterose.ac.uk/110335/). IEEE TSE 42(9):805–824, 2016. (abstract)
8. [Scientist: measure twice, cut once](https://github.blog/engineering/infrastructure/scientist/), GitHub Engineering; and the [library README](https://github.com/github/scientist). (abstract: search snippets)
9. [Diffy: testing services without writing tests](https://blog.x.com/engineering/en_us/a/2015/diffy-testing-services-without-writing-tests), Twitter Engineering, 2015. (abstract: search snippets)
10. Jones JA, Harrold MJ. [Empirical evaluation of the Tarantula automatic fault-localization technique](https://faculty.cc.gatech.edu/~harrold/6340/cs6340_fall2009/Readings/jones05.pdf). ASE 2005. (secondary: formula as restated by later papers; not read)
11. Abreu R, Zoeteweij P, van Gemund AJC. [On the accuracy of spectrum-based fault localization](https://repository.tudelft.nl/record/uuid:c55a4e80-9ce8-4b5b-af80-217f7ed32a6b). TAIC PART 2007:89–98. (abstract)
12. Abreu R, Zoeteweij P, van Gemund AJC. [Spectrum-based multiple fault localization](https://webarchive.di.uminho.pt/haslab.uminho.pt/ruimaranhao/files/ase09-1.pdf). ASE 2009:88–99. (abstract)
13. Pearson S, Campos J, Just R, Fraser G, Abreu R, Ernst MD, Pang D, Keller B. [Evaluating and improving fault localization](https://homes.cs.washington.edu/~rjust/publ/fault_localization_effectiveness_icse_2017.pdf). ICSE 2017:609–620. (read: abstract, introduction, real-fault section)
14. Wong WE, Gao R, Li Y, Abreu R, Wotawa F. [A survey on software fault localization](https://arxiv.org/abs/1607.04347) (SBFL part; the TSE version is doi 10.1109/TSE.2016.2521368). IEEE TSE 42(8):707–740, 2016. (abstract)
15. Zeller A. [Yesterday, my program worked. Today, it does not. Why?](https://www.st.cs.uni-saarland.de/publications/files/zeller-esec-1999.pdf) ESEC/FSE 1999. (abstract: search snippet)
16. Wang G, Shen R, Chen J, Xiong Y, Zhang L. [Probabilistic delta debugging](https://xiongyingfei.github.io/papers/FSE21a.pdf). ESEC/FSE 2021; and [Toward a better understanding of probabilistic delta debugging](https://arxiv.org/abs/2408.04735), 2024. (abstract)
17. [Canarying releases](https://sre.google/workbook/canarying-releases/), Site Reliability Workbook ch. 16; [Canary analysis service](https://cacm.acm.org/practice/canary-analysis-service); Google Cloud blog, [Canary analysis: lessons learned](https://cloud.google.com/blog/products/devops-sre/canary-analysis-lessons-learned-and-best-practices-from-google-and-waze). (abstract: search snippets)
18. Uber Engineering, [Autonomous rollouts regression analysis](https://www.uber.com/au/en/blog/autonomous-rollouts-regression-analysis/); Atlassian, [Catching and mitigating performance regressions at scale in Jira Cloud](https://www.atlassian.com/blog/how-we-build/catching-and-mitigating-performance-regressions-at-scale-in-jira-cloud). (abstract: search snippets)
19. DORA, [Working in small batches](https://dora.dev/capabilities/working-in-small-batches/). (abstract)
20. [Data migration strategy: big bang, phased or parallel](https://www.rocketlane.com/blogs/data-migration-strategy); [Data migration best practices](https://redwerk.com/blog/data-migration-best-practices/). Vendor blogs. (abstract: snippets)
21. Dorfman R. The detection of defective members of large populations. Ann Math Stat 14:436–440, 1943; Ungar P. The cutoff point for group testing. Comm Pure Appl Math 13:49–54, 1960; Hwang FK. A method for detecting all defective members in a population by group testing. JASA 67:605–608, 1972; Aldridge M, Johnson O, Scarlett J. [Group testing: an information theory perspective](https://arxiv.org/abs/1902.06002), 2019. (memory, unverified; not opened this session)
22. University of Ottawa, [Big bang testing](https://site.uottawa.ca/~tcl/factguru1/oose/bigbangtesting_table.html), course fact table. (abstract: snippet)
23. Tse TH et al. [Information and Software Technology 54(7):739–758, 2012](https://www.cs.hku.hk/~tse/Papers/2010s/bjhowwel2IST.html): effect of more failed test cases on fault localisation in integration. (abstract)
