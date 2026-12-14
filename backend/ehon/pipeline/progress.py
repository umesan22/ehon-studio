"""Progress of one page: the percent of each stage and of the whole page.

The overall percent is the sum of each stage's share times its own percent.
It never goes back, even when a stage starts again after a failure.
The "plan" stage runs only before the first page of a book and takes PLAN_SHARE.
"""

from collections.abc import Callable, Sequence
from fractions import Fraction
from math import floor
from typing import Literal

from pydantic import BaseModel

Stage = Literal["plan", "story", "reading", "image", "textlayer", "tts"]
# "download" is sent only by model download jobs, never by a page.
EventStage = Literal[
    "plan",
    "story",
    "reading",
    "image",
    "textlayer",
    "tts",
    "loading",
    "download",
    "done",
    "failed",
]

# The stages of every page. "plan" comes before them only when the book is not planned yet.
STAGES: tuple[Stage, ...] = ("story", "reading", "image", "textlayer", "tts")
PLAN_STAGE: Stage = "plan"
PLAN_SHARE = 15
STAGE_WEIGHTS: dict[Stage, int] = {
    "story": 10,
    "reading": 5,
    "image": 55,
    "textlayer": 5,
    "tts": 25,
}
STAGE_LABELS: dict[Stage, str] = {
    "plan": "主人公を考えています",
    "story": "おはなしを考えています",
    "reading": "読み方を確認しています",
    "image": "絵を描いています",
    "textlayer": "文字を入れています",
    "tts": "読み上げを録音しています",
}
# Stages that load a model. Loading has no progress, so only the label is shown.
# "plan" has none: it is shown with its own label while its models load.
LOADING_LABELS: dict[Stage, str] = {
    "story": "おはなしのモデルを準備しています",
    "image": "絵のモデルを準備しています",
    "tts": "声のモデルを準備しています",
}
DONE_LABEL = "できあがりました"
FAILED_LABEL = "うまく作れませんでした"


class ProgressEvent(BaseModel):
    """One progress report sent to the screen."""

    stage: EventStage
    label: str
    stage_percent: int
    overall_percent: int
    message: str = ""


EventFn = Callable[[ProgressEvent], None]


def stage_shares(stages: Sequence[Stage]) -> dict[Stage, Fraction]:
    """Share of each stage in the whole, summing to 100.

    "plan" takes PLAN_SHARE. The other stages share the rest in the ratio of
    STAGE_WEIGHTS.
    """
    planned = PLAN_STAGE in stages
    rest = Fraction(100 - PLAN_SHARE if planned else 100)
    total = sum(STAGE_WEIGHTS[stage] for stage in stages if stage != PLAN_STAGE)
    if total == 0:
        raise ValueError("no stage to run besides plan")
    return {
        stage: Fraction(PLAN_SHARE) if stage == PLAN_STAGE else rest * STAGE_WEIGHTS[stage] / total
        for stage in stages
    }


def _percent(done: int, total: int) -> Fraction:
    if total <= 0:
        return Fraction(0)
    return Fraction(min(max(done, 0), total) * 100, total)


class ProgressTracker:
    """Turns the progress of each stage into ProgressEvents.

    ``stages`` are the stages that will run, in order. An event equal to the
    previous one is not sent again.
    """

    def __init__(self, stages: Sequence[Stage], on_event: EventFn | None) -> None:
        self._shares = stage_shares(stages)
        self._starts: dict[Stage, Fraction] = {}
        start = Fraction(0)
        for stage in stages:
            self._starts[stage] = start
            start += self._shares[stage]
        self._on_event = on_event
        self._overall = 0
        self._last: ProgressEvent | None = None

    @property
    def overall_percent(self) -> int:
        return self._overall

    def _emit(self, stage: EventStage, label: str, stage_percent: int, message: str = "") -> None:
        event = ProgressEvent(
            stage=stage,
            label=label,
            stage_percent=stage_percent,
            overall_percent=self._overall,
            message=message,
        )
        if event == self._last:
            return
        self._last = event
        if self._on_event is not None:
            self._on_event(event)

    def update(self, stage: Stage, done: int, total: int) -> None:
        """Report that ``done`` of ``total`` units of ``stage`` are finished."""
        percent = _percent(done, total)
        overall = self._starts[stage] + self._shares[stage] * percent / 100
        self._overall = max(self._overall, floor(overall))
        self._emit(stage, STAGE_LABELS[stage], floor(percent))

    def start(self, stage: Stage) -> None:
        """Report that ``stage`` starts (again) at 0 percent."""
        self.update(stage, 0, 1)

    def finish(self, stage: Stage) -> None:
        """Report that ``stage`` is finished."""
        self.update(stage, 1, 1)

    def loading(self, stage: Stage) -> None:
        """Report that the model of ``stage`` is being loaded. The percent stays."""
        self._emit("loading", LOADING_LABELS[stage], 0)

    def done(self, message: str = "") -> None:
        """Report that every stage is finished."""
        self._overall = 100
        self._emit("done", DONE_LABEL, 100, message)

    def failed(self, stage: Stage, message: str) -> None:
        """Report that ``stage`` failed and the page was not finished."""
        self._emit("failed", FAILED_LABEL, 0, f"{stage}: {message}")
