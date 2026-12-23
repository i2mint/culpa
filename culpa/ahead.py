"""Ask a search's next questions before it asks them, when machines are idle.

A shrink (:func:`culpa.search.quickxplain`) runs one set, waits, and chooses the next one
from the answer. With several machines the wait matters more than the count, and the next
questions are not many: after this set, one set if it passes and another if it fails.
:func:`ask_ahead` runs them together, in one batch, and then walks to the end of what is
answered. Three answers ahead are at most 7 sets, so 7 machines make a shrink wait about
a third as often. The rest of the batch is the price: runs of the branch not taken.

It works on any function that asks its oracle in turn and is deterministic (given the
same answers, it asks the same questions), and gives back exactly what that function
would have given one set at a time: the choice of what to ask is still the function's.

>>> from culpa.base import as_oracle
>>> from culpa.rounds import one_by_one
>>> from culpa.search import quickxplain
>>> batches = []
>>> run = one_by_one(as_oracle(lambda s: not {'c03', 'c12'} <= s))
>>> many = lambda sets: batches.append(len(sets)) or run(sets)
>>> items = [f'c{i:02d}' for i in range(16)]
>>> find = lambda evaluate: quickxplain(evaluate, items)
>>> sorted(ask_ahead(find, many, at_once=1)), len(batches), sum(batches)
(['c03', 'c12'], 11, 11)
>>> batches.clear()
>>> sorted(ask_ahead(find, many, at_once=7)), len(batches), sum(batches)
(['c03', 'c12'], 4, 28)
"""

from __future__ import annotations

from collections import deque
from typing import Callable, Dict, List, Optional, Sequence, TypeVar

from culpa.base import Evaluate, ItemSet, Outcome, OutcomeLike, Verdict

T = TypeVar("T")

#: How many sets to run at once when neither the caller nor ``evaluate_many`` says: three
#: answers ahead.
AT_ONCE = 7

#: How many ways the answers may fall are followed, for each set of a batch, before a
#: smaller batch is run instead: different answers often lead to the same question.
_TRIES_PER_SET = 4


def ask_ahead(
    ask: Callable[[Evaluate], T],
    run_many: Callable[[Sequence[ItemSet]], Sequence[OutcomeLike]],
    *,
    at_once: int = AT_ONCE,
    known: Optional[Callable[[ItemSet], Optional[OutcomeLike]]] = None,
) -> T:
    """``ask(evaluate)``, with the sets it may ask for next run together.

    Args:
        ask: Any deterministic function of an oracle.
        run_many: Runs the sets of one batch, at most ``at_once``, and answers in order.
            The first set is certainly needed, the others only perhaps: it may answer
            fewer, from the first on, when a budget is short, and one that could not be
            run is asked again if it turns out to be needed.
        at_once: The most sets in one batch.
        known: ``set -> its outcome`` when that costs no run (a log has it), else ``None``.
    """
    if at_once < 1:
        raise ValueError(f"at_once is at least 1, not {at_once!r}.")
    answers: Dict[ItemSet, OutcomeLike] = {}

    def answered(subset: ItemSet) -> Optional[OutcomeLike]:
        if subset not in answers and known is not None:
            outcome = known(subset)
            if outcome is not None:
                answers[subset] = outcome
        return answers.get(subset)

    while True:
        batch = _next_questions(ask, answered, at_once=at_once)
        if not batch:
            return ask(lambda subset: answered(frozenset(subset)))
        outcomes = list(run_many(batch))
        if not outcomes:
            raise ValueError(
                "run_many answered nothing: it owes the first set at least."
            )
        for index, (subset, outcome) in enumerate(zip(batch, outcomes)):
            if index == 0 or outcome.verdict in (Verdict.PASS, Verdict.FAIL):
                answers[subset] = outcome


class _Unanswered(Exception):
    """Stops ``ask`` at the first set it has no answer for."""

    def __init__(self, subset: ItemSet):
        super().__init__(subset)
        self.subset = subset


def _next_questions(
    ask: Callable[[Evaluate], object],
    answered: Callable[[ItemSet], Optional[OutcomeLike]],
    *,
    at_once: int,
) -> List[ItemSet]:
    """The sets ``ask`` may want next, the nearest first; none when it can finish."""
    questions: List[ItemSet] = []
    suppositions = deque([{}])  # verdicts supposed, breadth first
    for _ in range(max(1, at_once * _TRIES_PER_SET)):
        if not suppositions or len(questions) >= at_once:
            break
        supposed = suppositions.popleft()

        def evaluate(subset: ItemSet) -> OutcomeLike:
            subset = frozenset(subset)
            if subset in supposed:
                return Outcome(subset, supposed[subset])
            outcome = answered(subset)
            if outcome is None:
                raise _Unanswered(subset)
            return outcome

        try:
            ask(evaluate)
        except _Unanswered as question:
            if question.subset not in questions:
                questions.append(question.subset)
            for verdict in (Verdict.FAIL, Verdict.PASS):
                suppositions.append({**supposed, question.subset: verdict})
    return questions
