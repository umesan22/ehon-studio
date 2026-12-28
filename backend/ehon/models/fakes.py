"""Dummy engines used with EHON_FAKE_MODELS=1. They need no GPU and no model files."""

import struct
import wave
import zlib
from pathlib import Path

from ehon.models.base import BookPlan, PageDraft, ProgressFn
from ehon.schemas import IMAGE_SIZES, AgeRange, ArtStyle, Aspect, Book

FAKE_TITLE = "コンと どんぐり"
FAKE_NAME = "コン"
FAKE_LOOK = "a small orange fox with a green scarf"
FAKE_PAGE_TEXT = "コンは もりで どんぐりを みつけました。"
FAKE_SYNOPSIS_LINE = "コンは もりで どんぐりを みつけた。"
FAKE_SCENE_PROMPT = "a small orange fox holds an acorn under a big tree in the forest"
FAKE_IMAGE_COLOR = (240, 228, 200)
FAKE_IMAGE_STEPS = 4
FAKE_AUDIO_SAMPLE_RATE = 24000
FAKE_AUDIO_SECONDS = 1


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def write_solid_png(out: Path, size: tuple[int, int], color: tuple[int, int, int]) -> Path:
    """Write an RGB PNG filled with one color, using only the standard library."""
    width, height = size
    row = b"\x00" + bytes(color) * width
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(row * height))
        + _png_chunk(b"IEND", b"")
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)
    return out


def write_silent_wav(out: Path, seconds: int, sample_rate: int) -> Path:
    """Write a mono 16-bit wav of silence."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * sample_rate * seconds)
    return out


class FakeStoryEngine:
    """Returns a fixed plan with ``page_count`` synopsis lines and a fixed page text."""

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        if on_progress is not None:
            on_progress(1, 1)
        return BookPlan(
            title=FAKE_TITLE,
            character_sheet=f"{FAKE_NAME}: {FAKE_LOOK}",
            synopsis="\n".join(f"{i}. {FAKE_SYNOPSIS_LINE}" for i in range(1, page_count + 1)),
            reference_prompt=f"{FAKE_LOOK}, standing, full body",
        )

    def plan_from_synopsis(
        self,
        synopsis: str,
        age_range: AgeRange,
        title: str,
        name: str,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        if on_progress is not None:
            on_progress(1, 1)
        return BookPlan(
            title=title or FAKE_TITLE,
            character_sheet=f"{name or FAKE_NAME}: {FAKE_LOOK}",
            synopsis=synopsis,
            reference_prompt=f"{FAKE_LOOK}, standing, full body",
        )

    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        if on_progress is not None:
            on_progress(1, 1)
        return PageDraft(
            text=FAKE_PAGE_TEXT,
            image_prompt="a small orange fox finds an acorn in the forest",
        )

    def write_image_prompt(
        self, book: Book, page_index: int, on_progress: ProgressFn | None
    ) -> str:
        if on_progress is not None:
            on_progress(1, 1)
        return FAKE_SCENE_PROMPT


class FakeImageEngine:
    """Writes a PNG of one color at IMAGE_SIZES[aspect] and reports four steps."""

    def generate(
        self,
        prompt: str,
        style: ArtStyle,
        reference: Path | None,
        out: Path,
        seed: int,
        on_step: ProgressFn | None,
        aspect: Aspect,
    ) -> Path:
        if on_step is not None:
            for step in range(1, FAKE_IMAGE_STEPS + 1):
                on_step(step, FAKE_IMAGE_STEPS)
        return write_solid_png(out, IMAGE_SIZES[aspect], FAKE_IMAGE_COLOR)


class FakeTTSEngine:
    """Writes one second of silence."""

    name = "fake"

    def is_available(self) -> bool:
        return True

    def synthesize(self, reading: str, out: Path, on_progress: ProgressFn | None) -> Path:
        write_silent_wav(out, FAKE_AUDIO_SECONDS, FAKE_AUDIO_SAMPLE_RATE)
        if on_progress is not None:
            on_progress(1, 1)
        return out
