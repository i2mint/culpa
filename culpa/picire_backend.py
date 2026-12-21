"""An optional ``shrink=`` backend: delta debugging by `picire <https://github.com/renatahodovan/picire>`_.

Install with ``pip install culpa[picire]``. Nothing here imports picire until a shrink is
built, so culpa itself keeps no dependencies. Pick it by name (``shrink="picire"`` through
:data:`culpa.search.SHRINKS`) or build it with options::

    from culpa.picire_backend import picire_shrink
    find_maximal_good_sets(items, evaluate, shrink=picire_shrink(parallel=True, proc_num=4))

picire's ddmin is 1-minimal like culpa's own shrinks, but it needs about twice as many
evaluations as :func:`culpa.search.quickxplain` when run one at a time (measured on random
32-item worlds: 16.7 runs against 8.1). It pays only when evaluations can run in parallel
and wall-clock time matters more than the number of runs. ``parallel=True`` uses *threads*,
so ``evaluate`` must be thread-safe, and the search's own counters (evaluation count,
budget) are not locked: treat the parallel mode as experimental until culpa guards them.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence

from culpa.base import Item, ItemSet, Verdict
from culpa.search import Evaluate

INSTALL_HINT = "the picire backend needs picire: pip install 'culpa[picire]'"


def _import_picire():
    try:
        import picire
    except ImportError as e:  # pragma: no cover - exercised by monkeypatching
        raise ImportError(INSTALL_HINT) from e
    return picire


def picire_shrink(
    *, parallel: bool = False, proc_num: int | None = None, **dd_options: Any
) -> Callable[..., ItemSet]:
    """A culpa ``shrink`` function that runs picire's delta debugging.

    Args:
        parallel: Use ``picire.ParallelDD`` (threads; ``evaluate`` must be thread-safe).
        proc_num: Worker count for the parallel mode (picire's default when ``None``).
        **dd_options: Passed to picire's ``DD`` / ``ParallelDD`` constructor.

    Raises ``ImportError`` with the install hint when picire is missing.
    """
    picire = _import_picire()

    def shrink(
        evaluate: Evaluate,
        candidates: Sequence[Item],
        *,
        background: ItemSet = frozenset(),
    ) -> ItemSet:
        background = frozenset(background)
        candidates = list(candidates)
        if not candidates:
            return frozenset()

        raised: list = []  # the first exception any evaluation raised, from any thread

        def test(config, _content, _config_id):
            if raised:  # something already went wrong: stop spending evaluations
                return picire.Outcome.PASS
            try:
                verdict = evaluate(background | frozenset(config)).verdict
            except BaseException as e:  # noqa: BLE001 - re-raised below, whatever it is
                # Kept here, not left to picire: in parallel mode picire drops the
                # errors of workers still running when another one reports a failure.
                raised.append(e)
                return picire.Outcome.PASS
            return (
                picire.Outcome.FAIL if verdict is Verdict.FAIL else picire.Outcome.PASS
            )

        options = dict(dd_options)
        if parallel:
            if proc_num is not None:
                options["proc_num"] = proc_num
        dd_class = picire.ParallelDD if parallel else picire.DD
        dd = dd_class(test, cache=picire.CacheRegistry.registry["config"](), **options)
        try:
            result = frozenset(dd(candidates))
        except picire.ReductionError as e:
            if raised:
                raise raised[0] from None
            cause = e.__cause__
            # picire asserts that each run starts from a failing configuration;
            # quickxplain hands back the whole candidate set when it does not (a wrong
            # hint is how this happens), and so do we.
            if isinstance(cause, AssertionError) and "first configuration" in str(
                cause
            ):
                return frozenset(candidates)
            if cause is not None:
                raise cause from None
            raise
        if raised:
            raise raised[0]
        return result

    shrink.__name__ = "picire_shrink"
    return shrink


def lazy_picire_shrink(
    evaluate: Evaluate, candidates: Sequence[Item], *, background: ItemSet = frozenset()
) -> ItemSet:
    """The default-options picire shrink, importing picire on first use (the ``SHRINKS['picire']`` entry)."""
    return picire_shrink()(evaluate, candidates, background=background)
