"""Parts shared by the speech engines: splitting a reading into sentences and joining wavs.

An engine reads one sentence at a time and puts a short silence between the
sentences (docs/decisions/0002-tts-reading-mode.md). Kokoro does not pause at a
period or a comma inside one synthesis, so the pauses come from the split and the
silence. The split is also made after each 、 for that reason, except after a
piece too short to read alone.
"""

import re
import tempfile
import unicodedata
import wave
from collections.abc import Callable
from pathlib import Path

from ehon.models.base import ProgressFn

GAP_SECONDS = 0.3
# A comma is a shorter pause than the end of a sentence or a quote.
COMMA_GAP_SECONDS = 0.15
# A piece ending in 、 with this many kana or fewer, such as 「と、」, is read wrongly
# alone (「とぉー」), so it is joined to the next piece instead.
MAX_SHORT_COMMA_KANA = 2
# 。！？、 and the half-width !?: the reading's NFKC normalization turns ！？ into !?.
BREAK_AFTER = "。！？!?、"
# Split after a run of BREAK_AFTER (so 「えっ!?」 stays whole and 「。」」 keeps its 」),
# right before 「 and right after 」.
_BOUNDARY = re.compile(
    rf"(?<=[{BREAK_AFTER}])(?![{BREAK_AFTER}」])|(?=「)|(?<=」)(?![{BREAK_AFTER}」])"
)

SynthesizeOne = Callable[[str, Path], Path | None]
"""Reads one sentence into the wav at the given path. None when it makes no sound."""


def _kana_count(text: str) -> int:
    """Characters of ``text`` other than spaces, punctuation and symbols."""
    return sum(1 for ch in text if not ch.isspace() and unicodedata.category(ch)[0] not in "PS")


def _is_short_comma_piece(piece: str) -> bool:
    piece = piece.strip()
    return piece.endswith("、") and _kana_count(piece) <= MAX_SHORT_COMMA_KANA


def split_sentences(reading: str) -> list[str]:
    """Split ``reading`` after 。！？!?、, right before 「 and right after 」.

    A piece ending in 、 with MAX_SHORT_COMMA_KANA kana or fewer is joined to
    the next piece. Pieces are stripped of surrounding spaces, and empty pieces
    are dropped.
    """
    pieces: list[str] = []
    pending = ""
    for piece in _BOUNDARY.split(reading):
        pending += piece
        if not _is_short_comma_piece(pending):
            pieces.append(pending)
            pending = ""
    pieces.append(pending)
    return [piece.strip() for piece in pieces if piece.strip()]


def gap_after(sentence: str) -> float:
    """Seconds of silence after ``sentence``: shorter after a comma."""
    return COMMA_GAP_SECONDS if sentence.endswith("、") else GAP_SECONDS


def concat_wav(
    parts: list[Path],
    out: Path,
    gap_seconds: float = GAP_SECONDS,
    *,
    gaps: list[float] | None = None,
) -> Path:
    """Join the wavs in ``parts`` into ``out`` with ``gap_seconds`` of silence between them.

    ``gaps`` gives the silence of each join instead, one fewer than ``parts``.
    Every part must have the same channels, sample width and sample rate.
    """
    if not parts:
        raise ValueError("concat_wav needs at least one wav")
    if gaps is None:
        gaps = [gap_seconds] * (len(parts) - 1)
    elif len(gaps) != len(parts) - 1:
        raise ValueError(f"{len(parts)} wavs need {len(parts) - 1} gaps, got {len(gaps)}")
    frames: list[bytes] = []
    params: tuple[int, int, int] | None = None
    for part in parts:
        with wave.open(str(part), "rb") as wav:
            part_params = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
            if params is None:
                params = part_params
            elif part_params != params:
                raise ValueError(
                    f"{part} has (channels, sample width, rate) {part_params}, expected {params}"
                )
            frames.append(wav.readframes(wav.getnframes()))
    assert params is not None
    channels, sample_width, rate = params
    joined = [frames[0]]
    for gap, part_frames in zip(gaps, frames[1:], strict=True):
        joined.append(b"\x00" * (round(rate * gap) * channels * sample_width))
        joined.append(part_frames)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(sample_width)
        wav.setframerate(rate)
        wav.writeframes(b"".join(joined))
    return out


def synthesize_sentences(
    reading: str,
    out: Path,
    synthesize_one: SynthesizeOne,
    on_progress: ProgressFn | None,
) -> Path:
    """Read ``reading`` one sentence at a time and join the sentences into ``out``.

    The silence after each sentence comes from ``gap_after``.
    ``on_progress(finished sentences, all sentences)`` is called after each sentence.
    """
    sentences = split_sentences(reading)
    if not sentences:
        raise ValueError("the reading has no sentence to read")
    with tempfile.TemporaryDirectory(prefix="ehon-tts-") as tmp:
        parts: list[Path] = []
        gaps: list[float] = []
        for index, sentence in enumerate(sentences, start=1):
            part = synthesize_one(sentence, Path(tmp) / f"{index:04d}.wav")
            if part is not None:
                parts.append(part)
                gaps.append(gap_after(sentence))
            if on_progress is not None:
                on_progress(index, len(sentences))
        if not parts:
            raise ValueError(f"no sentence made a sound: {reading!r}")
        # The gap after the last sentence is not used.
        return concat_wav(parts, out, gaps=gaps[:-1])
