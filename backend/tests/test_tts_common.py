import wave
from pathlib import Path

import pytest

from ehon.models.tts_common import (
    COMMA_GAP_SECONDS,
    GAP_SECONDS,
    concat_wav,
    gap_after,
    split_sentences,
    synthesize_sentences,
)

RATE = 24000


def write_wav(path: Path, frames: int, rate: int = RATE, channels: int = 1) -> Path:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x01\x00" * frames * channels)
    return path


def read_wav(path: Path) -> tuple[int, int, int, bytes]:
    with wave.open(str(path), "rb") as wav:
        return (
            wav.getnchannels(),
            wav.getsampwidth(),
            wav.getframerate(),
            wav.readframes(wav.getnframes()),
        )


def test_splits_before_and_after_a_quote() -> None:
    reading = "「いちにちだけ、あそぼうよ」と、ぽんたが いいました。"

    assert split_sentences(reading) == [
        "「いちにちだけ、",
        "あそぼうよ」",
        "と、ぽんたが いいました。",
    ]


@pytest.mark.parametrize(
    ("reading", "expected"),
    [
        (
            "きょうは あめ。ぽつぽつ、ざあざあ。コンは かさを さしました。",
            ["きょうは あめ。", "ぽつぽつ、", "ざあざあ。", "コンは かさを さしました。"],
        ),
        ("むかしむかし、もりの おくに。", ["むかしむかし、", "もりの おくに。"]),
        # A comma piece of two kana or fewer is read wrongly alone, so it joins the next.
        ("と、ぽんたが いいました。", ["と、ぽんたが いいました。"]),
        ("でも、 コンは、 なきました。", ["でも、 コンは、", "なきました。"]),
        ("あめ、かぜ、ゆき。", ["あめ、かぜ、", "ゆき。"]),
        ("みっつ、ある。", ["みっつ、", "ある。"]),
        ("ねえ、「あそぼう」", ["ねえ、「あそぼう」"]),
        ("さて、", ["さて、"]),
        # A comma right before a closing bracket stays with it.
        ("「まって、」と いいました。", ["「まって、」", "と いいました。"]),
        ("わあ！ほんとう？うん。", ["わあ！", "ほんとう？", "うん。"]),
        # NFKC in the reading turns ！？ into !?.
        ("えっ!?コンは おどろきました。", ["えっ!?", "コンは おどろきました。"]),
        ("わあ!ほんとう?", ["わあ!", "ほんとう?"]),
        # A period inside a quote stays with its closing bracket.
        ("「あそぼう。」と いいました。", ["「あそぼう。」", "と いいました。"]),
        ("コンは いいました。「あそぼう」", ["コンは いいました。", "「あそぼう」"]),
        ("「おはよう」「こんにちは」", ["「おはよう」", "「こんにちは」"]),
        # Spaces around a piece are dropped; text without an end is one sentence.
        (" もりの おくに ", ["もりの おくに"]),
        ("", []),
        ("  ", []),
    ],
)
def test_split_sentences(reading: str, expected: list[str]) -> None:
    assert split_sentences(reading) == expected


def test_concat_wav_puts_silence_between_parts(tmp_path: Path) -> None:
    parts = [
        write_wav(tmp_path / "a.wav", 100),
        write_wav(tmp_path / "b.wav", 200),
        write_wav(tmp_path / "c.wav", 300),
    ]
    out = tmp_path / "audio" / "page.wav"

    assert concat_wav(parts, out) == out

    channels, width, rate, frames = read_wav(out)
    assert (channels, width, rate) == (1, 2, RATE)
    gap = round(RATE * GAP_SECONDS)
    assert gap == 7200
    assert len(frames) // 2 == 100 + 200 + 300 + 2 * gap
    # The silence sits between the parts.
    assert frames[200 : 200 + gap * 2] == b"\x00" * gap * 2


def test_concat_wav_keeps_the_rate_and_takes_the_gap(tmp_path: Path) -> None:
    parts = [write_wav(tmp_path / "a.wav", 10, 16000), write_wav(tmp_path / "b.wav", 20, 16000)]

    concat_wav(parts, tmp_path / "out.wav", gap_seconds=0.5)

    _, _, rate, frames = read_wav(tmp_path / "out.wav")
    assert rate == 16000
    assert len(frames) // 2 == 10 + 20 + 8000


def test_concat_wav_takes_a_gap_for_each_join(tmp_path: Path) -> None:
    parts = [write_wav(tmp_path / f"{i}.wav", 10) for i in range(3)]

    concat_wav(parts, tmp_path / "out.wav", gaps=[0.15, 0.3])

    frames = read_wav(tmp_path / "out.wav")[3]
    assert len(frames) // 2 == 30 + 3600 + 7200
    assert frames[20 : 20 + 3600 * 2] == b"\x00" * 3600 * 2
    assert frames[20 + 3600 * 2 + 20 : -20] == b"\x00" * 7200 * 2


def test_concat_wav_needs_one_gap_for_each_join(tmp_path: Path) -> None:
    parts = [write_wav(tmp_path / f"{i}.wav", 10) for i in range(3)]

    with pytest.raises(ValueError, match="2 gaps"):
        concat_wav(parts, tmp_path / "out.wav", gaps=[0.3])


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("むかしむかし、", 0.15),
        ("ぽつぽつ、", 0.15),
        ("もりの おくに。", 0.3),
        ("えっ!?", 0.3),
        ("あそぼうよ」", 0.3),
        ("「まって、」", 0.3),
        ("もりの おくに", 0.3),
    ],
)
def test_gap_after(sentence: str, expected: float) -> None:
    assert gap_after(sentence) == expected
    assert COMMA_GAP_SECONDS == 0.15


def test_puts_a_short_gap_after_a_comma(tmp_path: Path) -> None:
    out = synthesize_sentences(
        "むかしむかし、もりの おくに。", tmp_path / "out.wav", lambda s, p: write_wav(p, 10), None
    )

    assert len(read_wav(out)[3]) // 2 == 20 + round(RATE * COMMA_GAP_SECONDS)


def test_concat_wav_of_one_part_has_no_silence(tmp_path: Path) -> None:
    concat_wav([write_wav(tmp_path / "a.wav", 50)], tmp_path / "out.wav")

    assert len(read_wav(tmp_path / "out.wav")[3]) // 2 == 50


def test_concat_wav_rejects_different_formats(tmp_path: Path) -> None:
    parts = [write_wav(tmp_path / "a.wav", 10, 24000), write_wav(tmp_path / "b.wav", 10, 22050)]

    with pytest.raises(ValueError, match="b.wav"):
        concat_wav(parts, tmp_path / "out.wav")


def test_concat_wav_needs_a_part(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        concat_wav([], tmp_path / "out.wav")


def test_synthesizes_each_sentence_and_reports_progress(tmp_path: Path) -> None:
    read: list[str] = []
    progress: list[tuple[int, int]] = []

    def synthesize_one(sentence: str, out: Path) -> Path:
        read.append(sentence)
        # One frame for each character, so the length shows what was read.
        return write_wav(out, len(sentence))

    reading = "「いちにちだけ、あそぼうよ」と、ぽんたが いいました。コンは わらいました。"
    out = tmp_path / "page.wav"

    result = synthesize_sentences(
        reading, out, synthesize_one, lambda done, total: progress.append((done, total))
    )

    assert result == out
    assert read == [
        "「いちにちだけ、",
        "あそぼうよ」",
        "と、ぽんたが いいました。",
        "コンは わらいました。",
    ]
    assert progress == [(1, 4), (2, 4), (3, 4), (4, 4)]
    gap = round(RATE * GAP_SECONDS)
    comma_gap = round(RATE * COMMA_GAP_SECONDS)
    # 0.15 s after 「いちにちだけ、, 0.3 s after あそぼうよ」 and いいました。
    assert len(read_wav(out)[3]) // 2 == sum(len(s) for s in read) + comma_gap + 2 * gap


def test_skips_sentences_without_sound(tmp_path: Path) -> None:
    progress: list[tuple[int, int]] = []

    def synthesize_one(sentence: str, out: Path) -> Path | None:
        return None if sentence == "「」" else write_wav(out, 10)

    synthesize_sentences(
        "あ。「」い。", tmp_path / "out.wav", synthesize_one, lambda d, t: progress.append((d, t))
    )

    assert progress == [(1, 3), (2, 3), (3, 3)]
    assert len(read_wav(tmp_path / "out.wav")[3]) // 2 == 20 + round(RATE * GAP_SECONDS)


def test_works_without_progress_callback(tmp_path: Path) -> None:
    out = synthesize_sentences("あ。い。", tmp_path / "out.wav", lambda s, p: write_wav(p, 5), None)

    assert out.exists()


def test_fails_without_sentences_or_sound(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        synthesize_sentences(" ", tmp_path / "out.wav", lambda s, p: write_wav(p, 5), None)
    with pytest.raises(ValueError):
        synthesize_sentences("あ。", tmp_path / "out.wav", lambda s, p: None, None)
    assert not (tmp_path / "out.wav").exists()
