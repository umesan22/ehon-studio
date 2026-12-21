import struct
import wave
import zlib
from pathlib import Path

import pytest

from ehon.config import Settings
from ehon.models.factory import Engines, get_engines
from ehon.models.fakes import FakeImageEngine, FakeStoryEngine, FakeTTSEngine
from ehon.schemas import Aspect, Book


def test_fake_story_engine() -> None:
    engine = FakeStoryEngine()
    plan_progress: list[tuple[int, int]] = []
    plan = engine.plan_book(
        "キツネの えほん", "3-5", 3, lambda done, total: plan_progress.append((done, total))
    )
    assert plan_progress == [(1, 1)]
    assert plan.title
    assert plan.reference_prompt
    assert plan.synopsis.splitlines() == [
        "1. コンは もりで どんぐりを みつけた。",
        "2. コンは もりで どんぐりを みつけた。",
        "3. コンは もりで どんぐりを みつけた。",
    ]

    progress: list[tuple[int, int]] = []
    book = Book(id="0123abcd", request_text="キツネの えほん")
    draft = engine.write_page(book, 1, lambda done, total: progress.append((done, total)))

    assert draft.text == "コンは もりで どんぐりを みつけました。"
    assert draft.image_prompt
    assert progress == [(1, 1)]


def read_idat(png: bytes) -> bytes:
    """Join the data of every IDAT chunk of a PNG."""
    idat = b""
    offset = 8
    while offset < len(png):
        (length,) = struct.unpack(">I", png[offset : offset + 4])
        kind = png[offset + 4 : offset + 8]
        if kind == b"IDAT":
            idat += png[offset + 8 : offset + 8 + length]
        offset += 12 + length
    return idat


@pytest.mark.parametrize(
    ("aspect", "size"), [("landscape", (1024, 768)), ("portrait", (768, 1024))]
)
def test_fake_image_engine_writes_png(
    tmp_path: Path, aspect: Aspect, size: tuple[int, int]
) -> None:
    steps: list[tuple[int, int]] = []
    out = tmp_path / "images" / "page_001.png"

    result = FakeImageEngine().generate(
        "a fox",
        "watercolor",
        None,
        out,
        0,
        lambda done, total: steps.append((done, total)),
        aspect,
    )

    assert result == out
    data = out.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == size

    pixels = zlib.decompress(read_idat(data))
    row_size = 1 + 3 * width
    assert len(pixels) == row_size * height
    color = pixels[1:4]
    expected_row = b"\x00" + color * width
    for y in range(height):
        assert pixels[y * row_size : (y + 1) * row_size] == expected_row
    assert steps == [(1, 4), (2, 4), (3, 4), (4, 4)]


def test_fake_tts_engine_writes_one_second_wav(tmp_path: Path) -> None:
    engine = FakeTTSEngine()
    out = tmp_path / "audio" / "page_001.wav"
    assert engine.name == "fake"
    assert engine.is_available()

    result = engine.synthesize("こんは もりで どんぐりを みつけました。", out, None)

    assert result == out
    with wave.open(str(out), "rb") as wav:
        assert wav.getnframes() / wav.getframerate() == 1.0
        assert set(wav.readframes(wav.getnframes())) == {0}


def test_get_engines_returns_fakes() -> None:
    engines = get_engines(Settings(fake_models=True))

    assert isinstance(engines, Engines)
    assert isinstance(engines.story, FakeStoryEngine)
    assert isinstance(engines.image, FakeImageEngine)
    assert isinstance(engines.tts, FakeTTSEngine)


def test_get_engines_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EHON_FAKE_MODELS", "1")

    engines = get_engines(Settings())

    assert isinstance(engines.tts, FakeTTSEngine)


def test_get_engines_without_fakes_returns_real_engines_sharing_one_manager() -> None:
    from ehon.models.image_flux import FluxImageEngine
    from ehon.models.story_local import LocalStoryEngine
    from ehon.models.tts_kokoro import KokoroTTSEngine

    engines = get_engines(Settings(fake_models=False, keep_models_loaded=False))

    assert isinstance(engines.story, LocalStoryEngine)
    assert isinstance(engines.image, FluxImageEngine)
    assert isinstance(engines.tts, KokoroTTSEngine)
    managers = {id(engine._manager) for engine in (engines.story, engines.image, engines.tts)}
    assert len(managers) == 1
    assert engines.image._manager.keep_loaded is False
