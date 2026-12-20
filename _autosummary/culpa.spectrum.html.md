# culpa.spectrum

Read one big run of many scenarios as many tests at once.

An end-to-end run executes `m` scenarios, and each scenario touches some of the
items (the modules its code path goes through, from coverage or traces). So one
run is `m` pooled tests, with the **coverage matrix** as the pooling design, and
its outcome is a vector, not a bit. Decoding that vector is non-adaptive group
testing and spectrum-based fault localisation at once:

- an item touched by a **passing** scenario does not fail on its own (the COMP rule
  of group testing): it is *cleared*;
- a **failing** scenario whose items are all cleared but one names that one: a
  *definite* culprit (the DD rule);
- every other item is ranked by the Ochiai score
  `failed(i) / sqrt(total_failed * (failed(i) + passed(i)))`, the suspiciousness
  measure that does as well as any on real faults (Pearson et al. 2017).

Use the ranking as a prior (`localize(risk=spectrum.as_risk(p))`), never as the answer, and the
definite culprits as `known_culprits`. Items with identical coverage columns form
an *ambiguity group*: no scenario run so far can tell them apart, so the next
scenario (or the adaptive search) should split the largest one.

Clearing assumes an item that is broken breaks every scenario that touches it. An
item that fails only in some paths, or only together with another item, can be
cleared wrongly; `clear=False` keeps the ranking and drops the clearing.

```pycon
>>> coverage = {'today': ['geo', 'ui'], 'radar': ['geo', 'tiles', 'ui'],
...             'alerts': ['push', 'ui'], 'week': ['tiles', 'models']}
>>> outcomes = {'today': True, 'radar': False, 'alerts': True, 'week': False}
>>> s = read_spectrum(coverage, outcomes)
>>> sorted(s.cleared), sorted(s.definite)
(['geo', 'push', 'ui'], ['tiles'])
>>> max(s.scores, key=s.scores.get)
'tiles'
```

### Functions

| [`read_spectrum`](#culpa.spectrum.read_spectrum)(coverage, outcomes, \*[, clear])   | Decode the outcomes of many scenarios, given which items each one touches.   |
|---------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------|

### Classes

| [`Spectrum`](#culpa.spectrum.Spectrum)([cleared, definite, scores, ...])   | What one run of many scenarios says about the items.   |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------|

### *class* culpa.spectrum.Spectrum(cleared=frozenset({}), definite=frozenset({}), scores=dict(), ambiguity_groups=list(), unexplained=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What one run of many scenarios says about the items.

#### ambiguity_groups *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)]*

Items no scenario so far tells apart (identical coverage), largest first.

#### as_risk(p, `*`, items=())

Probabilities for `localize(risk=...)`, calibrated from the scores.

Ochiai scores rank; they are not probabilities. This maps them onto the
prior `p`: a definite culprit gets 1, a cleared item 0, a suspect
`p * score / mean suspect score` (capped at 1), and any other item of
`items` keeps `p`. A heuristic, to be replaced by a fitted calibration
once failure histories exist.

```pycon
>>> s = read_spectrum({'x': ['a', 'b'], 'y': ['b', 'c']}, {'x': False, 'y': True})
>>> s.as_risk(0.2, items='abcd')
{'a': 1.0, 'b': 0.0, 'c': 0.0, 'd': 0.2}
```

* **Return type:**
  [`Dict`](https://docs.python.org/3/library/typing.html#typing.Dict)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`float`](https://docs.python.org/3/builtins/functions.html#float)]

#### cleared *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)* *= frozenset({})*

does not fail on its own.

* **Type:**
  Touched by a passing scenario

#### definite *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)* *= frozenset({})*

The only uncleared item of some failing scenario.

#### scores *: [Dict](https://docs.python.org/3/library/typing.html#typing.Dict)[[Hashable](https://docs.python.org/3/library/typing.html#typing.Hashable), [float](https://docs.python.org/3/builtins/functions.html#float)]*

Ochiai suspiciousness, in [0, 1], for every item touched by some scenario.

#### *property* suspects *: [frozenset](https://docs.python.org/3/builtins/stdtypes.html#frozenset)*

Items touched by a failing scenario and not cleared.

#### unexplained *: [List](https://docs.python.org/3/library/typing.html#typing.List)[[Hashable](https://docs.python.org/3/library/typing.html#typing.Hashable)]*

an interaction, a path the
coverage missed, or a flake.

* **Type:**
  Failing scenarios whose items were all cleared

### culpa.spectrum.read_spectrum(coverage, outcomes, `*`, clear=True)

Decode the outcomes of many scenarios, given which items each one touches.

* **Parameters:**
  * **coverage** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`Iterable`](https://docs.python.org/3/library/typing.html#typing.Iterable)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable)]]) – `scenario -> the items it touches`.
  * **outcomes** ([`Mapping`](https://docs.python.org/3/library/typing.html#typing.Mapping)[[`Hashable`](https://docs.python.org/3/library/typing.html#typing.Hashable), [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]) – `scenario -> True if it passed`. Scenarios missing here did not run.
  * **clear** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Clear items touched by a passing scenario (see the module docstring).
* **Return type:**
  [`Spectrum`](#culpa.spectrum.Spectrum)
