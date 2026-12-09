"""Step 2 of reading generation: replace registered words with their kana."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter, field_validator

from ehon.reading.normalize import normalize

SegmentSource = Literal["dict", "number", "analyzer", "ambiguous"]

DEFAULT_DICTIONARY_PATH = Path(__file__).with_name("default_dictionary.json")


@dataclass(frozen=True)
class Segment:
    """A piece of text. kana is None until a later step decides it."""

    surface: str
    kana: str | None = None
    source: SegmentSource | None = None


class DictionaryEntry(BaseModel):
    """One line of a dictionary file."""

    surface: str
    kana: str
    note: str = ""

    @field_validator("surface", "kana")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        # Drop surrounding spaces so they never reach the text passed to speech synthesis.
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


_ENTRIES = TypeAdapter(list[DictionaryEntry])


class UserDictionary:
    """Words with fixed readings, such as character names and coined words."""

    def __init__(self, entries: dict[str, DictionaryEntry] | None = None) -> None:
        self.entries: dict[str, DictionaryEntry] = dict(entries or {})

    @classmethod
    def load(cls, paths: list[Path]) -> "UserDictionary":
        """Read dictionary files in order. A later file overrides an earlier one."""
        entries: dict[str, DictionaryEntry] = {}
        for path in paths:
            for entry in _ENTRIES.validate_json(path.read_bytes()):
                # Match against normalized text, so store normalized surfaces.
                surface = normalize(entry.surface)
                entries[surface] = entry.model_copy(update={"surface": surface})
        return cls(entries)

    def apply(self, text: str) -> list[Segment]:
        """Split text into dictionary words and the rest, trying longer words first.

        text must already have gone through normalize.
        """
        if not text:
            return []
        segments = [Segment(text)]
        for surface in sorted(self.entries, key=len, reverse=True):
            kana = self.entries[surface].kana
            next_segments: list[Segment] = []
            for segment in segments:
                if segment.source is not None or surface not in segment.surface:
                    next_segments.append(segment)
                    continue
                parts = segment.surface.split(surface)
                for i, part in enumerate(parts):
                    if i > 0:
                        next_segments.append(Segment(surface, kana, "dict"))
                    if part:
                        next_segments.append(Segment(part))
            segments = next_segments
        return segments
