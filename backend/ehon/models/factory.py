"""Chooses the engines from the settings."""

from dataclasses import dataclass

from ehon.config import Settings
from ehon.models.base import ImageEngine, StoryEngine, TTSEngine
from ehon.models.fakes import FakeImageEngine, FakeStoryEngine, FakeTTSEngine


@dataclass(frozen=True)
class Engines:
    """The story, image and speech engines used by the pipeline."""

    story: StoryEngine
    image: ImageEngine
    tts: TTSEngine


def get_engines(settings: Settings) -> Engines:
    """Return the dummy engines when EHON_FAKE_MODELS is true."""
    if settings.fake_models:
        return Engines(story=FakeStoryEngine(), image=FakeImageEngine(), tts=FakeTTSEngine())
    # Real engines arrive with Task09 (story), Task10 (image) and Task12 (speech).
    raise NotImplementedError("real engines are not implemented yet; set EHON_FAKE_MODELS=1")
