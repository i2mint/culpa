# culpa.confidence

How sure a failure is: run a set again until flakes are an unlikely explanation.

A flaky check fails now and then on a set with nothing wrong in it. Running a suspect once
more catches most of these, not all. [`until_sure()`](#culpa.confidence.until_sure) wraps an oracle into one that runs
the set again until it knows, for the `confirm=` argument of the searches:

- **a PASS is trusted**, and remembered: whatever is broken fails every time, so one pass
  settles a set and its subsets. Where broken items sometimes pass, this is the wrong tool:
  each run is one more chance of a lucky pass, and more of them are kept;
- **each FAIL makes a flake less likely**. With a share `f` of flaky failures, `k`
  failures in a row happen to a good set with probability `f**k`, so the odds that the
  failure is real are multiplied by `1 / f` each time (Bayes’ rule; Henderson et al.,
  ICST 2023, for culprit finding);
- **it stops** when the probability that the failure is real reaches `confidence`.

The share of flaky failures is seldom known. It is learned: a set that failed and then
passed has shown its flakes, and [`FlakeRate`](#culpa.confidence.FlakeRate) keeps the count. In simulations the
confidence holds up to about 20% flaky failures. Of the “99% sure” ones up to 2% were wrong
at 30%, and 7% at 50% (more with fewer than 30 items): ask for more confidence there, and
at 50% give `flake_rate=` too.

```pycon
>>> from culpa import localize
>>> from culpa.sim import World
>>> world = World.random(40, p=0.05, false_fail=0.15, seed=1)
>>> found = localize(world.items, world.oracle, confirm=until_sure(world.oracle))
>>> found.dropped == world.culprits, min(found.confidence.values()) > 0.99
(True, True)
```

### Functions

| [`chance_real`](#culpa.confidence.chance_real)(prior, all_fail)                | The probability that a failure is real, when a good set shows it with `all_fail`.   |
|----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`until_sure`](#culpa.confidence.until_sure)(evaluate, \*[, confidence, ...]) | An oracle that runs a set until a failure is `confidence` sure to be real.          |

### Classes

| [`Confirmed`](#culpa.confidence.Confirmed)(subset, verdict[, duration, note, ...])   | The answer of [`until_sure()`](#culpa.confidence.until_sure): a verdict, how sure it is, and what it took.   |
|------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| [`FlakeRate`](#culpa.confidence.FlakeRate)([flakes, passes])                         | What is known of how often a good set fails: a Beta distribution.                                                           |

### *class* culpa.confidence.Confirmed(subset, verdict, duration=0.0, note='', suspects=None, cached=False, confidence=None, runs=1, flakes=None, last=None)

Bases: [`Outcome`](culpa.base.html.md#culpa.base.Outcome)

The answer of [`until_sure()`](#culpa.confidence.until_sure): a verdict, how sure it is, and what it took.

Anything else asked of it is asked of `last`, the wrapped oracle’s own outcome.

#### confidence *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[float](https://docs.python.org/3/builtins/functions.html#float)]* *= None*

The probability that the set really fails, given its runs.

#### flakes *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[FlakeRate](#culpa.confidence.FlakeRate)]* *= None*

What is known of the flakes after it.

#### last *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[OutcomeLike](culpa.base.html.md#culpa.base.OutcomeLike)]* *= None*

The outcome of the last run, or `None` when the set was known to pass.

#### runs *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 1*

How many runs of the oracle it took.

### *class* culpa.confidence.FlakeRate(flakes=1.0, passes=4.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What is known of how often a good set fails: a Beta distribution.

`flakes` and `passes` are counts of runs of good sets, imagined ones at first: the
default, 1 in 5, is a cautious guess that a few dozen real runs outweigh.

```pycon
>>> rate = FlakeRate()
>>> rate.mean, round(rate.all_fail(2), 4)
(0.2, 0.0667)
>>> rate.seen(flakes=0, passes=45).mean
0.02
```

#### all_fail(runs)

The probability that a good set fails `runs` times in a row.

More than `mean ** runs`: failing twice also says that flakes may be common.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### *property* mean *: [float](https://docs.python.org/3/builtins/functions.html#float)*

The expected share of runs of a good set that fail.

#### seen(`*`, flakes, passes)

This, after so many more runs of good sets.

* **Return type:**
  [`FlakeRate`](#culpa.confidence.FlakeRate)

### culpa.confidence.chance_real(prior, all_fail)

The probability that a failure is real, when a good set shows it with `all_fail`.

```pycon
>>> round(chance_real(0.5, 0.15 ** 2), 3)
0.978
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### culpa.confidence.until_sure(evaluate, `*`, confidence=0.99, flake_rate=None, prior=None, max_reruns=10)

An oracle that runs a set until a failure is `confidence` sure to be real.

Make one for each search: it remembers what passed, and is not for several threads.

* **Parameters:**
  * **evaluate** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]) – The oracle (`set -> outcome`, or `set -> bool`). It should really run
    each time: an answer from a log (`cached`) is no new evidence, and ends the
    reruns of that set.
  * **confidence** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Stop, and answer FAIL, at this probability that the set really fails.
  * **flake_rate** ([`Union`](https://docs.python.org/3/library/typing.html#typing.Union)[[`None`](https://docs.python.org/3/builtins/constants.html#None), [`float`](https://docs.python.org/3/builtins/functions.html#float), [`FlakeRate`](#culpa.confidence.FlakeRate)]) – The share of runs of a good set that fail, when it is known.
    `None`: learned from the sets that passed after failing. A
    [`FlakeRate`](#culpa.confidence.FlakeRate): learned from there on (`answer.flakes` is one).
  * **prior** ([`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`float`](https://docs.python.org/3/builtins/functions.html#float)]) – The probability that a set asked about really fails, before it is run.
    `None`: even at first, then lower when many of the sets asked about pass.
  * **max_reruns** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Runs of one set at most, each time it is asked about. When they are
    used up the answer is still FAIL, with the confidence reached, which is then
    lower than asked.
* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)], [`OutcomeLike`](culpa.base.html.md#culpa.base.OutcomeLike)]
* **Returns:**
  An oracle for the `confirm=` of `culpa.localize.localize()`. It answers
  a [`Confirmed`](#culpa.confidence.Confirmed), whose `runs` the searches count.

```pycon
>>> sure = until_sure(lambda s: 'x' not in s, flake_rate=0.15)
>>> answer = sure(frozenset('x'))
>>> answer.verdict.value, answer.runs, round(answer.confidence, 3)
('fail', 3, 0.997)
>>> [sure(frozenset('ab')).runs, sure(frozenset('a')).runs]
[1, 0]
```
