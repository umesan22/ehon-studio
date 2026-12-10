"""Chooses the engines from the settings."""

from dataclasses import dataclass

from ehon.config import Settings
from ehon.models.base import ImageEngine, StoryEngine, TTSEngine
from ehon.models.fakes import FakeImageEngine, FakeStoryEngine, FakeTTSEngine
from ehon.models.manager import ModelManager


@dataclass(frozen=True)
class Engines:
    """The story, image and speech engines used by the pipeline."""

    story: StoryEngine
    image: ImageEngine
    tts: TTSEngine


def get_engines(settings: Settings) -> Engines:
    """Return the dummy engines when EHON_FAKE_MODELS is true, else the real ones.

    The real engines share one ModelManager, so loading one model releases the
    others. Making them loads no model: each model is loaded on first use.
    """
    if settings.fake_models:
        return Engines(story=FakeStoryEngine(), image=FakeImageEngine(), tts=FakeTTSEngine())
    from ehon.models.image_flux import FluxImageEngine
    from ehon.models.story_local import LocalStoryEngine
    from ehon.models.tts_kokoro import KokoroTTSEngine

    manager = ModelManager(keep_loaded=settings.keep_models_loaded)
    return Engines(
        story=LocalStoryEngine(manager),
        image=FluxImageEngine(manager),
        tts=KokoroTTSEngine(manager),
    )
