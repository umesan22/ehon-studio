"""Progress of one page or of a whole book: the percent of each stage and of the whole.

The overall percent is the sum of each stage's share times its own percent.
It never goes back, even when a stage starts again after a failure.
The "plan" stage runs only before the first page of a book and takes PLAN_SHARE.

When the pages of a book are made together (pipeline/book.py), each stage runs
on every page before the next stage starts. A stage's percent is then the share
of its pages that are finished, and the reference picture counts as one more
picture of the "image" stage, before the first page.
"""

from collections.abc import Callable, Sequence
from fractions import Fraction
from math import floor
from typing import Literal

from pydantic import BaseModel

Stage = Literal["plan", "story", "reading", "scene", "image", "textlayer", "tts"]
# "download" is sent only by model download jobs, never by a page.
EventStage = Literal[
    "plan",
    "story",
    "reading",
    "scene",
    "image",
    "textlayer",
    "tts",
    "loading",
    "download",
    "done",
    "failed",
    "canceled",
]

# The stages of every page. "plan" comes before them only when the book is not planned yet.
STAGES: tuple[Stage, ...] = ("story", "reading", "image", "textlayer", "tts")
PLAN_STAGE: Stage = "plan"
# "scene" writes only the image prompt of a page, from its synopsis line and its text.
# It is not one of STAGES: it runs only when a picture is made again to fit the text.
SCENE_STAGE: Stage = "scene"
# The order of every stage but "plan", for pages that do not all run the same stages.
STAGE_ORDER: tuple[Stage, ...] = ("story", "reading", SCENE_STAGE, "image", "textlayer", "tts")
PLAN_SHARE = 15
STAGE_WEIGHTS: dict[Stage, int] = {
    "story": 10,
    "reading": 5,
    "scene": 10,
    "image": 55,
    "textlayer": 5,
    "tts": 25,
}
STAGE_LABELS: dict[Stage, str] = {
    "plan": "主人公を考えています",
    "story": "おはなしを考えています",
    "reading": "読み方を確認しています",
    "scene": "絵の場面を考えています",
    "image": "絵を描いています",
    "textlayer": "文字を入れています",
    "tts": "読み上げを録音しています",
}
# Stages that load a model. Loading has no progress, so only the label is shown.
# "plan" has none: it is shown with its own label while its models load.
LOADING_LABELS: dict[Stage, str] = {
    "story": "おはなしのモデルを準備しています",
    "scene": "おはなしのモデルを準備しています",
    "image": "絵のモデルを準備しています",
    "tts": "声のモデルを準備しています",
}
REFERENCE_LABEL = "主人公の絵を描いています"
DONE_LABEL = "できあがりました"
FAILED_LABEL = "うまく作れませんでした"
CANCELED_LABEL = "やめました"


class ProgressEvent(BaseModel):
    """One progress report sent to the screen."""

    stage: EventStage
    label: str
    stage_percent: int
    overall_percent: int
    message: str = ""
    # The page being made and the pages of the book, when the pages of a book are made together.
    page: int | None = None
    pages: int | None = None


EventFn = Callable[[ProgressEvent], None]


def stage_shares(stages: Sequence[Stage]) -> dict[Stage, Fraction]:
    """Share of each stage in the whole, summing to 100.

    "plan" takes PLAN_SHARE. The other stages share the rest in the ratio of
    STAGE_WEIGHTS. "plan" alone, as when only the synopsis is made, takes 100.
    """
    planned = PLAN_STAGE in stages
    if planned and all(stage == PLAN_STAGE for stage in stages):
        return {PLAN_STAGE: Fraction(100)}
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

    ``pages`` is the number of pages when every stage runs on the pages of a
    whole book. The ``page`` given to update and the other methods is then the
    page being made, or None for "plan" and the reference picture. Without
    ``pages``, ``page`` is ignored.
    """

    def __init__(
        self, stages: Sequence[Stage], on_event: EventFn | None, pages: int | None = None
    ) -> None:
        if pages is not None and pages < 1:
            raise ValueError("pages must be 1 or more")
        self._pages = pages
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

    def _page(self, page: int | None) -> int | None:
        return page if self._pages is not None else None

    def _fraction(self, stage: Stage, page: int | None, percent: Fraction) -> Fraction:
        """How much of ``stage`` is finished, from 0 to 1."""
        part = percent / 100
        if self._pages is None or stage == PLAN_STAGE:
            return part
        if stage == "image":
            # Slot 0 is the reference picture; page n is slot n.
            slot = page if page is not None else 0
            return (slot + part) / (self._pages + 1)
        if page is None:
            return part
        return (page - 1 + part) / self._pages

    def _label(self, label: str, page: int | None) -> str:
        if self._pages is None or page is None:
            return label
        return f"{label}（{page}/{self._pages}ページ）"

    def _emit(
        self,
        stage: EventStage,
        label: str,
        stage_percent: int,
        message: str = "",
        page: int | None = None,
    ) -> None:
        event = ProgressEvent(
            stage=stage,
            label=label,
            stage_percent=stage_percent,
            overall_percent=self._overall,
            message=message,
            page=self._page(page),
            pages=self._pages,
        )
        if event == self._last:
            return
        self._last = event
        if self._on_event is not None:
            self._on_event(event)

    def update(self, stage: Stage, done: int, total: int, page: int | None = None) -> None:
        """Report that ``done`` of ``total`` units of ``stage`` (on ``page``) are finished."""
        percent = _percent(done, total)
        fraction = self._fraction(stage, page, percent)
        overall = self._starts[stage] + self._shares[stage] * fraction
        self._overall = max(self._overall, floor(overall))
        if self._pages is not None and stage == "image" and page is None:
            label = REFERENCE_LABEL
        else:
            label = self._label(STAGE_LABELS[stage], page)
        self._emit(stage, label, floor(percent), page=page)

    def start(self, stage: Stage, page: int | None = None) -> None:
        """Report that ``stage`` (on ``page``) starts (again) at 0 percent."""
        self.update(stage, 0, 1, page)

    def finish(self, stage: Stage, page: int | None = None) -> None:
        """Report that ``stage`` (on ``page``) is finished."""
        self.update(stage, 1, 1, page)

    def loading(self, stage: Stage, page: int | None = None) -> None:
        """Report that the model of ``stage`` is being loaded. The percent stays."""
        self._emit("loading", LOADING_LABELS[stage], 0, page=page)

    def done(self, message: str = "") -> None:
        """Report that every stage is finished."""
        self._overall = 100
        self._emit("done", DONE_LABEL, 100, message)

    def failed(self, stage: Stage, message: str) -> None:
        """Report that ``stage`` failed and the page was not finished."""
        self._emit("failed", FAILED_LABEL, 0, f"{stage}: {message}")

    def canceled(self, stage: Stage) -> None:
        """Report that the job was stopped before ``stage`` was finished."""
        self._emit("canceled", CANCELED_LABEL, 0, f"{stage}: ")
