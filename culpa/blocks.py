"""Blocks split side by side: between two rounds and one set at a time.

:func:`culpa.rounds.split_in_two_rounds` takes two waits and many runs;
:func:`culpa.split.split_culprits` takes about the fewest runs, one wait each.
:func:`split_in_blocks` cuts the items into as many blocks as there are machines, and
splits each block on its own with :func:`~culpa.split.split_culprits`. The blocks move
together: every block's next run is asked in one batch, so a wait is the time of the
slowest block's next run. The runs are about those of splitting each block alone, and
the waits those of the slowest block.

What runs the blocks side by side is :func:`in_lockstep`: any searches written as plain
functions of an oracle, each in a thread of its own, one thread running at a time, and
each batch made of the next question of every search still running.

>>> from culpa.base import as_oracle
>>> from culpa.rounds import in_threads
>>> broken = {'c07', 'c31', 'c50'}
>>> check = as_oracle(lambda s: not broken & s)
>>> found = split_in_blocks([f'c{i:02d}' for i in range(64)], in_threads(check, workers=8))
>>> sorted(found.culprits), found.runs < 64, found.rounds < found.runs
(['c07', 'c31', 'c50'], True, True)
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from culpa.ahead import AT_ONCE
from culpa.base import (
    Evaluate,
    EvaluateMany,
    Item,
    ItemSet,
    Outcome,
    OutcomeLike,
    Verdict,
    ask_many,
    runs_of,
    runs_taken,
    why_unanswered,
)
from culpa.pooling import PoolSize, PoolState, as_pool_size
from culpa.prereq import Dependencies, edges_within, prerequisites_first, stack_roots
from culpa.rounds import one_by_one
from culpa.split import Split, check_risk, split_culprits

#: The fewest items in a block when nobody says how many blocks: smaller blocks need
#: more runs to clear (each pays its own first pool) for few fewer waits.
SMALLEST_BLOCK = 8

#: A search: given one oracle by name for each batch oracle, its answer.
Search = Callable[[Mapping[str, Evaluate]], Any]


class _Abandon(BaseException):
    """Ends a search whose batch could not be asked: the reason is raised by the caller."""


class _Turn:
    """A search running in a thread of its own, one step at a time."""

    def __init__(self, search: Search, names: Iterable[str]):
        self.go, self.paused = threading.Semaphore(0), threading.Semaphore(0)
        self.question: Optional[tuple] = None
        self.answer: Any = None
        self.result: Any = None
        self.error: Optional[BaseException] = None
        self.done = False
        oracles = {name: self._asker(name) for name in names}
        self.thread = threading.Thread(target=self._run, args=(search, oracles))
        self.thread.daemon = True

    def _asker(self, name: str) -> Evaluate:
        def ask(subset: ItemSet) -> OutcomeLike:
            self.question = (name, frozenset(subset))
            self.paused.release()
            self.go.acquire()
            if isinstance(self.answer, _Abandon):
                raise self.answer
            return self.answer

        return ask

    def _run(self, search: Search, oracles: Mapping[str, Evaluate]) -> None:
        self.go.acquire()
        try:
            self.result = search(oracles)
        except _Abandon:
            pass
        except BaseException as error:  # handed to the caller's thread
            self.error = error
        finally:
            self.done = True
            self.question = None
            self.paused.release()

    def step(self, answer: Any = None) -> None:
        """Let the search run until it asks its next question, or ends."""
        self.answer, self.question = answer, None
        self.go.release()
        self.paused.acquire()


def in_lockstep(
    searches: Sequence[Search],
    oracles: Mapping[str, EvaluateMany],
    *,
    before_batch: Optional[Callable[[str, List[ItemSet]], List[OutcomeLike]]] = None,
) -> List[Any]:
    """Run ``searches`` side by side, and return their answers in the same order.

    Each search is called with ``{name: oracle}``, one plain oracle for each batch oracle
    of ``oracles``, and runs in a thread of its own; only one runs at a time. Whenever
    every search still running has asked a question, the questions are asked together:
    one call of ``oracles[name]`` for those asked of ``name``, in the order of
    ``searches``. So the batches, and the answers, do not depend on how the threads are
    scheduled. ``before_batch(name, sets)``, when given, is asked in place of
    ``oracles[name]``: it may run fewer and answer the rest itself. An exception in a
    search, or in a batch, ends every search and is raised here.

    >>> from culpa.base import as_oracle
    >>> batches = []
    >>> def many(sets):
    ...     batches.append(sorted(''.join(sorted(s)) for s in sets))
    ...     return [as_oracle(lambda s: 'x' not in s)(s) for s in sets]
    >>> def first_failing(*names):
    ...     return lambda ask: next(n for n in names if not ask['run']({n}).ok)
    >>> in_lockstep([first_failing('a', 'x'), first_failing('x', 'b')], {'run': many})
    ['x', 'x']
    >>> batches
    [['a', 'x'], ['x']]
    """
    turns = [_Turn(search, oracles) for search in searches]
    for turn in turns:
        turn.thread.start()
        turn.step()
    try:
        while True:
            # Each search answered once a step, even one that asks again at once.
            asked = [(turn, turn.question) for turn in turns if not turn.done]
            if not asked:
                break
            for name in oracles:
                group = [turn for turn, (of, _) in asked if of == name]
                if not group:
                    continue
                sets = [subset for _, (of, subset) in asked if of == name]
                if before_batch is not None:
                    answers = before_batch(name, sets)
                else:
                    answers = ask_many(oracles[name], sets)
                for turn, answer in zip(group, answers):
                    turn.step(answer)
            failed = next((turn.error for turn in turns if turn.error), None)
            if failed is not None:
                raise failed
    except BaseException:
        for turn in turns:
            while not turn.done:
                turn.step(_Abandon())
        raise
    finally:
        for turn in turns:
            turn.thread.join()
    return [turn.result for turn in turns]


def blocks_of(
    items: Sequence[Item], count: int, *, depends_on: Optional[Dependencies] = None
) -> List[List[Item]]:
    """``items`` in at most ``count`` blocks of about the same size, in their order.

    A change and everything it needs, or that needs it, stay in one block, so a block
    never runs a change without what it is built on being judged there too.

    >>> blocks_of('abcdefg', 3)
    [['a', 'b', 'c'], ['d', 'e'], ['f', 'g']]
    >>> blocks_of('abcdef', 2, depends_on={'b': 'e'})
    [['a', 'e', 'b'], ['c', 'd', 'f']]
    """
    if count < 1:
        raise ValueError(f"count is at least 1, not {count!r}.")
    parents = edges_within(depends_on or {}, items)
    ordered = prerequisites_first(list(items), parents)
    if parents:
        stack_of = {i: stack for stack in stack_roots(parents, ordered) for i in stack}
        groups: Dict[ItemSet, List[Item]] = {}
        for item in ordered:
            groups.setdefault(stack_of[item], []).append(item)
        units = list(groups.values())
    else:
        units = [[item] for item in ordered]
    blocks: Dict[int, List[Item]] = {}
    placed = 0
    for unit in units:  # a unit goes where its first item falls in an even cut
        blocks.setdefault(placed * count // len(ordered), []).extend(unit)
        placed += len(unit)
    return list(blocks.values())


def shared_pool_size(rule: PoolSize, sizes: Sequence[int]) -> List[PoolSize]:
    """One pool-size rule for each block, all asking ``rule`` about every block at once.

    Each block's rule gives ``rule`` the items and the culprits of all the blocks, so the
    coarse start of :func:`~culpa.pooling.gallop` is that of all the items (a small
    block is first run whole), and a rate is estimated from all that was settled. A pool
    that failed in another block counts as one seen before this block's first.

    >>> from culpa.pooling import gallop
    >>> first, second = shared_pool_size(gallop, [12, 12])
    >>> first(PoolState(total=12, remaining=12)), gallop(PoolState(total=12, remaining=12))
    (2, 1)
    >>> first(PoolState(total=12, remaining=0, failures=(True,), culprits=1))
    4
    >>> second(PoolState(total=12, remaining=12))  # the rate the first block found
    4
    """
    states: Dict[int, PoolState] = {
        k: PoolState(total=size, remaining=size) for k, size in enumerate(sizes)
    }

    def for_block(k: int) -> PoolSize:
        def pool_size(state: PoolState) -> int:
            states[k] = state
            failed = state.failures
            if not any(failed) and any(any(s.failures) for s in states.values()):
                failed = (True,) + failed
            return rule(
                PoolState(
                    total=sum(s.total for s in states.values()),
                    remaining=sum(s.remaining for s in states.values()),
                    culprits=sum(s.culprits for s in states.values()),
                    failures=failed,
                )
            )

        return pool_size

    return [for_block(k) for k in range(len(sizes))]


def split_in_blocks(
    items: Iterable[Item],
    evaluate_many: EvaluateMany,
    *,
    blocks: Optional[int] = None,
    p: Optional[float] = None,
    pool_size: Any = None,
    risk: Optional[Mapping[Item, float]] = None,
    depends_on: Optional[Dependencies] = None,
    suspects: Any = None,
    confirm_many: Optional[EvaluateMany] = None,
    max_runs: Optional[int] = None,
    max_seconds: Optional[float] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Split:
    """Find the items that fail on their own, blocks of them split side by side.

    Args:
        items: The candidates.
        evaluate_many: The batch oracle: ``[set, ...] -> [outcome, ...]``. Its
            ``at_once`` says how many sets it runs at a time.
        blocks: How many blocks. Default: ``evaluate_many.at_once``, else
            :data:`culpa.ahead.AT_ONCE`; one when it runs one set at a time.
        p, pool_size, risk, suspects: As for :func:`culpa.split.split_culprits`, which
            splits each block.
        depends_on: ``item -> the item it needs``. A stack of changes stays in one
            block, and an item that needs a culprit goes to ``Split.blocked``.
        confirm_many: A batch oracle that really runs a set again (for flaky ones): each
            culprit is run alone through it once more before it is believed.
        max_runs, max_seconds: Budgets for all the blocks together, looked at before
            each batch; a batch that would pass ``max_runs`` is cut short.
        on_event: ``(event_name, payload)`` progress callback, as
            :func:`~culpa.split.split_culprits` calls it.

    Returns:
        A :class:`culpa.split.Split` of every block, with ``rounds`` the batches asked
        (``at_once`` sets at most to a wait).
    """
    items = list(items)
    risk = check_risk(risk)
    serial = getattr(evaluate_many, "one_by_one", False)
    at_once = 1 if serial else getattr(evaluate_many, "at_once", AT_ONCE)
    if blocks is None:  # one to a machine, unless they would be very small
        blocks = max(1, min(at_once, len(items) // SMALLEST_BLOCK))
    count = blocks
    if count < 1:
        raise ValueError(f"blocks is at least 1, not {count!r}.")
    many = {"run": evaluate_many}
    if confirm_many is not None:
        many["confirm"] = confirm_many
    result = Split()
    started = time.monotonic()
    stopped: List[str] = []  # why the batches stopped, and whether by an ERROR
    errored: List[bool] = []
    dearest = [1]  # the most runs one answer took

    def spent() -> Optional[str]:
        if max_runs is not None and result.runs >= max_runs:
            return f"max_runs ({max_runs}) reached"
        if max_seconds is not None and time.monotonic() - started >= max_seconds:
            return f"max_seconds ({max_seconds}) reached"
        return None

    def batch(name: str, sets: List[ItemSet]) -> List[OutcomeLike]:
        """Ask ``sets`` in batches of ``at_once``; once stopped, answer ERROR."""
        oracle = many[name]
        size = 1 if getattr(oracle, "one_by_one", False) else at_once
        outcomes: List[OutcomeLike] = []
        while len(outcomes) < len(sets):
            why = stopped[0] if stopped else spent()
            if why is not None:
                stopped[:1] = [why]
                rest = sets[len(outcomes) :]
                return outcomes + [Outcome(s, Verdict.ERROR, note=why) for s in rest]
            take = size
            if max_runs is not None:  # what the dearest answer took, each may take
                take = min(take, max(1, (max_runs - result.runs) // dearest[0]))
            chunk = sets[len(outcomes) : len(outcomes) + take]
            answers = ask_many(oracle, chunk)
            paid = [runs_of(answer) for answer in answers]
            dearest[0] = max(dearest[0], *map(runs_taken, answers))
            result.runs += sum(paid)
            result.rounds += max(paid)
            for answer in answers:
                if (why := why_unanswered(answer)) is not None and not stopped:
                    stopped.append(why)
                    errored.append(True)
            outcomes.extend(answers)
        return outcomes

    parts = blocks_of(items, count, depends_on=depends_on)
    sized = shared_pool_size(as_pool_size(pool_size, p=p), [len(b) for b in parts])

    def search(k: int, block: List[Item]) -> Search:
        def split(ask: Mapping[str, Evaluate]) -> Split:
            return split_culprits(
                block,
                ask["run"],
                pool_size=sized[k],
                risk=risk,
                depends_on=depends_on,
                suspects=suspects,
                confirm=ask.get("confirm"),
                on_event=on_event,
            )

        return split

    searches = [search(k, block) for k, block in enumerate(parts)]
    found = in_lockstep(searches, many, before_batch=batch)
    for part in found:
        result.culprits += part.culprits
        result.cleared += part.cleared
        result.unexplained += part.unexplained
        result.refuted += part.refuted
        result.blocked += part.blocked
    if stopped:
        result.error, result.errored = stopped[0], bool(errored)
    return result


def block_split(
    items: Iterable[Item],
    evaluate: Evaluate,
    *,
    evaluate_many: Optional[EvaluateMany] = None,
    confirm: Optional[Evaluate] = None,
    **options: Any,
) -> Split:
    """:func:`split_in_blocks`, called like :func:`culpa.split.split_culprits`.

    So it can be the ``split=`` of :func:`culpa.search.find_maximal_good_sets`, which
    hands it its own batch oracle. Without one, ``evaluate`` runs the sets one after
    the other, in one block: :func:`~culpa.split.split_culprits` itself.
    """
    return split_in_blocks(
        items,
        one_by_one(evaluate) if evaluate_many is None else evaluate_many,
        confirm_many=None if confirm is None else one_by_one(confirm),
        **options,
    )
