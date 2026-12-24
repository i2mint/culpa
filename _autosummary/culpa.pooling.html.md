# culpa.pooling

How big the next pool should be: the strategy generalised binary splitting is given.

Splitting tests a pool, clears it when it passes, and halves it when it fails. The one
free choice is the pool’s size, and the best size depends on how many items are broken,
which nobody knows beforehand. A **pool-size rule** makes that choice from what has been
seen so far: any `PoolState -> int` is one (the answer is clamped to the items left).

- [`estimated()`](#culpa.pooling.estimated): Hwang’s size for the rate of broken items estimated so far (a
  Laplace estimate). It assumes the worst at first, so it starts with single items.
- [`zigzag()`](#culpa.pooling.zigzag): no estimate at all. Double the pool after a pass, halve it after a
  failure, starting from a quarter of the items [Cheng, Du & Xu 2014, simplified].
- [`gallop()`](#culpa.pooling.gallop) (the default, [`DEFAULT_POOL_SIZE`](#culpa.pooling.DEFAULT_POOL_SIZE)): start from an eighth of the
  items and double until a pool fails, then estimate as [`estimated()`](#culpa.pooling.estimated) does.

Which one, when items break independently of each other: `gallop` when little is
expected to be broken (up to about one item in ten), and it costs at most a few percent
more when much is; `zigzag` when it is a handful of items at most, whatever the total;
`estimated` when much is known to be broken; and the known rate (`p=`) when there
is one. When the broken items are *neighbours* in the order they
are pooled (one package of modules sorted by name), an overall rate describes neither the
broken stretch nor the healthy rest, and `zigzag`, which follows the last few pools,
is the cheapest: about 12% fewer runs for three in a row, half for twenty in 200.

Neither [`zigzag()`](#culpa.pooling.zigzag) nor [`gallop()`](#culpa.pooling.gallop) carries the proven worst-case bound of the
published competitive algorithms, whose rules are more involved.

```pycon
>>> state = PoolState(total=64, remaining=64)
>>> estimated(state), zigzag(state), gallop(state)
(1, 16, 8)
```

### Module Attributes

| [`ZIGZAG_HALVINGS`](#culpa.pooling.ZIGZAG_HALVINGS)   | the whole set, halved this many times.                         |
|--------------------------------------------------------------------|----------------------------------------------------------------|
| [`PoolSize`](#culpa.pooling.PoolSize)          | what is known so far in, the size of the next pool out.        |
| [`POOL_SIZES`](#culpa.pooling.POOL_SIZES)        | The pool-size rules, by the name a CLI or a config gives them. |
| [`DEFAULT_POOL_SIZE`](#culpa.pooling.DEFAULT_POOL_SIZE) | The rule used when neither `pool_size` nor `p` is given.       |

### Functions

| [`as_pool_size`](#culpa.pooling.as_pool_size)([pool_size, p])   | The rule meant by `pool_size` (a name of [`POOL_SIZES`](#culpa.pooling.POOL_SIZES), or a rule) and `p`.   |
|---------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| [`at_rate`](#culpa.pooling.at_rate)(p)                     | Hwang's pool size when each item is broken with the known probability `p`.                                                  |
| [`estimated`](#culpa.pooling.estimated)(state)               | Hwang's pool size for the rate of broken items seen so far (Laplace's estimate).                                            |
| [`gallop`](#culpa.pooling.gallop)(state)                  | Double from a coarse start until a pool fails, then [`estimated()`](#culpa.pooling.estimated).           |
| [`next_pool_size`](#culpa.pooling.next_pool_size)(rule, state)    | The size `rule` gives, as a whole number between 1 and the items left.                                                      |
| [`zigzag`](#culpa.pooling.zigzag)(state)                  | Twice the last pool after a pass, half of it after a failure; no estimate.                                                  |

### Classes

| [`PoolState`](#culpa.pooling.PoolState)(total, remaining[, culprits, failures])   | What the splitting knows when it sizes its next pool.   |
|------------------------------------------------------------------------------------------------------|---------------------------------------------------------|

### culpa.pooling.DEFAULT_POOL_SIZE *= 'gallop'*

The rule used when neither `pool_size` nor `p` is given. Little broken is the
usual case, where `gallop` saves runs; `'estimated'` was the default up to 0.0.17.

### culpa.pooling.POOL_SIZES *: [Dict](https://docs.python.org/3/library/typing.html#typing.Dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/typing.html#typing.Callable)[[[PoolState](#culpa.pooling.PoolState)], [int](https://docs.python.org/3/builtins/functions.html#int)]]* *= {'estimated': <function estimated>, 'gallop': <function gallop>, 'zigzag': <function zigzag>}*

The pool-size rules, by the name a CLI or a config gives them.

### culpa.pooling.PoolSize

what is known so far in, the size of the next pool out.

* **Type:**
  A pool-size rule

alias of `Callable`[[[`PoolState`](#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### *class* culpa.pooling.PoolState(total, remaining, culprits=0, failures=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the splitting knows when it sizes its next pool.

Items tested alone for their risk are not pooled, and are counted nowhere here.

#### culprits *: [int](https://docs.python.org/3/builtins/functions.html#int)* *= 0*

How many of the items no longer left are culprits. The others passed in some
pool, or belong to a failing pool no single item explains.

#### failures *: [Tuple](https://docs.python.org/3/library/typing.html#typing.Tuple)[[bool](https://docs.python.org/3/builtins/functions.html#bool), ...]* *= ()*

did each one fail?

* **Type:**
  The pools so far, oldest first

#### *property* settled *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Items no longer left to pool.

#### total *: [int](https://docs.python.org/3/builtins/functions.html#int)*

Items there were to pool at the start, and how many are left.

### culpa.pooling.ZIGZAG_HALVINGS *= 2*

the whole set, halved this many times.
The set is only split once it failed as a whole, so testing it again says nothing.

* **Type:**
  Where [`zigzag()`](#culpa.pooling.zigzag) and [`gallop()`](#culpa.pooling.gallop) start

### culpa.pooling.as_pool_size(pool_size=None, `*`, p=None)

The rule meant by `pool_size` (a name of [`POOL_SIZES`](#culpa.pooling.POOL_SIZES), or a rule) and `p`.

```pycon
>>> as_pool_size() is gallop, as_pool_size('estimated') is estimated
(True, True)
>>> as_pool_size('zigzag', p=0.1)
Traceback (most recent call last):
...
ValueError: Give p (pools are sized for that rate) or pool_size, not both.
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.pooling.at_rate(p)

Hwang’s pool size when each item is broken with the known probability `p`.

```pycon
>>> at_rate(0.1)(PoolState(total=100, remaining=100))
8
```

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`PoolState`](#culpa.pooling.PoolState)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### culpa.pooling.estimated(state)

Hwang’s pool size for the rate of broken items seen so far (Laplace’s estimate).

```pycon
>>> estimated(PoolState(total=100, remaining=80, culprits=1))
8
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.pooling.gallop(state)

Double from a coarse start until a pool fails, then [`estimated()`](#culpa.pooling.estimated).

```pycon
>>> [gallop(PoolState(64, 64, failures=f)) for f in [(), (False,), (False, False)]]
[8, 16, 32]
>>> gallop(PoolState(64, 40, culprits=1, failures=(False, False, True)))
8
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.pooling.next_pool_size(rule, state)

The size `rule` gives, as a whole number between 1 and the items left.

```pycon
>>> next_pool_size(lambda state: 7.9, PoolState(total=10, remaining=5))
5
>>> next_pool_size(lambda state: None, PoolState(total=10, remaining=5))
Traceback (most recent call last):
...
ValueError: The pool_size rule <lambda> answered None, not a number of items.
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### culpa.pooling.zigzag(state)

Twice the last pool after a pass, half of it after a failure; no estimate.

```pycon
>>> [zigzag(PoolState(64, 64, failures=f)) for f in [(), (False,), (True, True)]]
[16, 32, 4]
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)
