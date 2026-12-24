"""How big the next pool should be: the strategy generalised binary splitting is given.

Splitting tests a pool, clears it when it passes, and halves it when it fails. The one
free choice is the pool's size, and the best size depends on how many items are broken,
which nobody knows beforehand. A **pool-size rule** makes that choice from what has been
seen so far: any ``PoolState -> int`` is one (the answer is clamped to the items left).

- :func:`estimated`: Hwang's size for the rate of broken items estimated so far (a
  Laplace estimate). It assumes the worst at first, so it starts with single items.
- :func:`zigzag`: no estimate at all. Double the pool after a pass, halve it after a
  failure, starting from a quarter of the items [Cheng, Du & Xu 2014, simplified].
- :func:`gallop` (the default, :data:`DEFAULT_POOL_SIZE`): start from an eighth of the
  items and double until a pool fails, then estimate as :func:`estimated` does.

Which one, when items break independently of each other: ``gallop`` when little is
expected to be broken (up to about one item in ten), and it costs at most a few percent
more when much is; ``zigzag`` when it is a handful of items at most, whatever the total;
``estimated`` when much is known to be broken; and the known rate (``p=``) when there
is one. When the broken items are *neighbours* in the order they
are pooled (one package of modules sorted by name), an overall rate describes neither the
broken stretch nor the healthy rest, and ``zigzag``, which follows the last few pools,
is the cheapest: about 12% fewer runs for three in a row, half for twenty in 200.

Neither :func:`zigzag` nor :func:`gallop` carries the proven worst-case bound of the
published competitive algorithms, whose rules are more involved.

>>> state = PoolState(total=64, remaining=64)
>>> estimated(state), zigzag(state), gallop(state)
(1, 16, 8)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Dict, Tuple, Union

#: Where :func:`zigzag` and :func:`gallop` start: the whole set, halved this many times.
#: The set is only split once it failed as a whole, so testing it again says nothing.
ZIGZAG_HALVINGS = 2
GALLOP_HALVINGS = 3


@dataclass(frozen=True)
class PoolState:
    """What the splitting knows when it sizes its next pool.

    Items tested alone for their risk are not pooled, and are counted nowhere here.
    """

    #: Items there were to pool at the start, and how many are left.
    total: int
    remaining: int
    #: How many of the items no longer left are culprits. The others passed in some
    #: pool, or belong to a failing pool no single item explains.
    culprits: int = 0
    #: The pools so far, oldest first: did each one fail?
    failures: Tuple[bool, ...] = ()

    @property
    def settled(self) -> int:
        """Items no longer left to pool."""
        return self.total - self.remaining


#: A pool-size rule: what is known so far in, the size of the next pool out.
PoolSize = Callable[[PoolState], int]


def _hwang(remaining: int, defectives: float) -> int:
    """The pool size of generalised binary splitting for a number of defectives.

    >>> _hwang(100, 1), _hwang(100, 10), _hwang(10, 9)
    (64, 8, 1)
    """
    d = max(1.0, defectives)
    if remaining <= 2 * d - 2:
        return 1
    return 2 ** max(0, math.floor(math.log2((remaining - d + 1) / d)))


def at_rate(p: float) -> PoolSize:
    """Hwang's pool size when each item is broken with the known probability ``p``.

    >>> at_rate(0.1)(PoolState(total=100, remaining=100))
    8
    """

    def known_rate(state: PoolState) -> int:
        return _hwang(state.remaining, state.remaining * p)

    return known_rate


def estimated(state: PoolState) -> int:
    """Hwang's pool size for the rate of broken items seen so far (Laplace's estimate).

    >>> estimated(PoolState(total=100, remaining=80, culprits=1))
    8
    """
    rate = (state.culprits + 1) / (state.settled + 2)
    return _hwang(state.remaining, state.remaining * rate)


def _coarse(total: int, halvings: int) -> int:
    """The exponent of the largest power of two within ``total / 2**halvings``."""
    return max(0, total.bit_length() - 1 - halvings)


def zigzag(state: PoolState) -> int:
    """Twice the last pool after a pass, half of it after a failure; no estimate.

    >>> [zigzag(PoolState(64, 64, failures=f)) for f in [(), (False,), (True, True)]]
    [16, 32, 4]
    """
    exponent = _coarse(state.total, ZIGZAG_HALVINGS)
    top = _coarse(state.total, 0)
    for failed in state.failures:
        exponent = max(0, exponent - 1) if failed else min(top, exponent + 1)
    return 2**exponent


def gallop(state: PoolState) -> int:
    """Double from a coarse start until a pool fails, then :func:`estimated`.

    >>> [gallop(PoolState(64, 64, failures=f)) for f in [(), (False,), (False, False)]]
    [8, 16, 32]
    >>> gallop(PoolState(64, 40, culprits=1, failures=(False, False, True)))
    8
    """
    if any(state.failures):
        return estimated(state)
    return 2 ** (_coarse(state.total, GALLOP_HALVINGS) + len(state.failures))


#: The pool-size rules, by the name a CLI or a config gives them.
POOL_SIZES: Dict[str, PoolSize] = {
    "estimated": estimated,
    "zigzag": zigzag,
    "gallop": gallop,
}

#: The rule used when neither ``pool_size`` nor ``p`` is given. Little broken is the
#: usual case, where ``gallop`` saves runs; ``'estimated'`` was the default up to 0.0.17.
DEFAULT_POOL_SIZE = "gallop"


def as_pool_size(
    pool_size: Union[None, str, PoolSize] = None, *, p: Union[None, float] = None
) -> PoolSize:
    """The rule meant by ``pool_size`` (a name of :data:`POOL_SIZES`, or a rule) and ``p``.

    >>> as_pool_size() is gallop, as_pool_size('estimated') is estimated
    (True, True)
    >>> as_pool_size('zigzag', p=0.1)
    Traceback (most recent call last):
    ...
    ValueError: Give p (pools are sized for that rate) or pool_size, not both.
    """
    if pool_size is None:
        return POOL_SIZES[DEFAULT_POOL_SIZE] if p is None else at_rate(p)
    if p is not None:
        raise ValueError(
            "Give p (pools are sized for that rate) or pool_size, not both."
        )
    if callable(pool_size):
        return pool_size
    if pool_size not in POOL_SIZES:
        raise ValueError(
            f"pool_size is one of {sorted(POOL_SIZES)} or a function, not {pool_size!r}."
        )
    return POOL_SIZES[pool_size]


def next_pool_size(rule: PoolSize, state: PoolState) -> int:
    """The size ``rule`` gives, as a whole number between 1 and the items left.

    >>> next_pool_size(lambda state: 7.9, PoolState(total=10, remaining=5))
    5
    >>> next_pool_size(lambda state: None, PoolState(total=10, remaining=5))
    Traceback (most recent call last):
    ...
    ValueError: The pool_size rule <lambda> answered None, not a number of items.
    """
    answer = rule(state)
    try:
        size = int(answer)
    except (TypeError, ValueError, OverflowError):
        name = getattr(rule, "__name__", repr(rule))
        raise ValueError(
            f"The pool_size rule {name} answered {answer!r}, not a number of items."
        ) from None
    return max(1, min(size, state.remaining))
