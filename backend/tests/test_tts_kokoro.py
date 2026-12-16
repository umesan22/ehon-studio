import re
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from ehon import __main__ as cli
from ehon.models import tts_kokoro
from ehon.models.base import TTSEngine
from ehon.models.manager import ModelManager
from ehon.models.tts_common import COMMA_GAP_SECONDS, GAP_SECONDS
from ehon.models.tts_kokoro import (
    CONFIG_FILE,
    MAX_PHONEMES,
    MODEL_FILE,
    MODEL_ID,
    MODEL_NAME,
    SAMPLE_RATE,
    VOICE,
    VOICE_FILE,
    KokoroTTSEngine,
)

VENDOR = Path(tts_kokoro.__file__).parents[1] / "vendor" / "kokoro"
# Frames written for each phoneme by FakeBackend.
FRAMES_PER_PHONEME = 3


@dataclass
class FakeBackend:
    """KokoroBackend without torch and misaki: phonemes are the text without spaces."""

    events: list[str] = field(default_factory=list)
    # The phonemes and the style passed to each infer.
    calls: list[tuple[str, str]] = field(default_factory=list)
    # Phonemes returned for these texts instead of the text itself.
    phonemes: dict[str, str] = field(default_factory=dict)

    def download(self) -> None:
        self.events.append("download")

    def phonemize(self, text: str) -> str:
        self.events.append(f"phonemize:{text}")
        return self.phonemes.get(text, text.replace(" ", ""))

    def load_model(self) -> str:
        self.events.append("load_model")
        return "model"

    def load_voice(self) -> list[str]:
        self.events.append("load_voice")
        return [f"style{length}" for length in range(1, MAX_PHONEMES + 1)]

    def infer(self, model: Any, phonemes: str, style: Any) -> bytes:
        assert model == "model"
        self.calls.append((phonemes, style))
        return b"\x01\x00" * FRAMES_PER_PHONEME * len(phonemes)


def make_engine() -> tuple[KokoroTTSEngine, FakeBackend, ModelManager]:
    backend = FakeBackend()
    manager = ModelManager(keep_loaded=False)
    return KokoroTTSEngine(manager=manager, backend=backend), backend, manager


def read_wav(path: Path) -> tuple[int, int, int, int]:
    with wave.open(str(path), "rb") as wav:
        return wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()


def test_is_a_tts_engine_named_kokoro() -> None:
    engine: TTSEngine = make_engine()[0]

    assert engine.name == "kokoro"
    assert MODEL_ID == "hexgrad/Kokoro-82M"
    assert VOICE == "jf_gongitsune"
    assert VOICE_FILE == "voices/jf_gongitsune.pt"


def test_reads_each_sentence_and_joins_them(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()
    progress: list[tuple[int, int]] = []
    out = tmp_path / "audio" / "page_001.wav"

    result = engine.synthesize(
        "「いちにちだけ、あそぼうよ」と、ぽんたが いいました。",
        out,
        lambda done, total: progress.append((done, total)),
    )

    assert result == out
    phonemes = ["「いちにちだけ、", "あそぼうよ」", "と、ぽんたがいいました。"]
    assert [p for p, _ in backend.calls] == phonemes
    assert progress == [(1, 3), (2, 3), (3, 3)]
    channels, width, rate, frames = read_wav(out)
    assert (channels, width, rate) == (1, 2, SAMPLE_RATE)
    gap = round(SAMPLE_RATE * GAP_SECONDS)
    comma_gap = round(SAMPLE_RATE * COMMA_GAP_SECONDS)
    assert frames == FRAMES_PER_PHONEME * sum(len(p) for p in phonemes) + comma_gap + gap


def test_passes_the_style_for_the_phoneme_length(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()

    engine.synthesize("あい。うえお。", tmp_path / "out.wav", None)

    # pack[len(phonemes) - 1], as KPipeline.infer does.
    assert backend.calls == [("あい。", "style3"), ("うえお。", "style4")]


def test_truncates_phonemes_over_510(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()
    backend.phonemes["ながい。"] = "a" * (MAX_PHONEMES + 20)

    engine.synthesize("ながい。", tmp_path / "out.wav", None)

    ((phonemes, style),) = backend.calls
    assert len(phonemes) == MAX_PHONEMES == 510
    assert style == "style510"


def test_skips_sentences_without_phonemes(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()
    backend.phonemes["「」"] = ""
    progress: list[tuple[int, int]] = []

    engine.synthesize("あ。「」い。", tmp_path / "out.wav", lambda d, t: progress.append((d, t)))

    assert [p for p, _ in backend.calls] == ["あ。", "い。"]
    assert progress == [(1, 3), (2, 3), (3, 3)]


def test_loads_the_model_and_the_voice_once(tmp_path: Path) -> None:
    engine, backend, manager = make_engine()

    engine.synthesize("あ。い。う。", tmp_path / "a.wav", None)
    engine.synthesize("え。", tmp_path / "b.wav", None)

    assert backend.events.count("load_model") == 1
    assert backend.events.count("load_voice") == 1
    assert manager.loaded == [MODEL_NAME]


def test_downloads_before_the_first_sentence_once(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()

    engine.synthesize("あ。い。", tmp_path / "a.wav", None)
    engine.synthesize("う。", tmp_path / "b.wav", None)

    assert backend.events[:2] == ["download", "phonemize:あ。"]
    assert backend.events.count("download") == 1


def test_reloads_the_model_after_release(tmp_path: Path) -> None:
    engine, backend, manager = make_engine()

    engine.synthesize("あ。", tmp_path / "a.wav", None)
    manager.release_all()
    engine.synthesize("い。", tmp_path / "b.wav", None)

    assert backend.events.count("load_model") == 2


def test_runs_without_torch_and_misaki(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # None in sys.modules makes an import fail, even after another test imported the module.
    for name in ("torch", "misaki"):
        monkeypatch.setitem(sys.modules, name, None)
    engine, _, _ = make_engine()

    engine.synthesize("むかしむかし、もりの おくに。", tmp_path / "out.wav", None)


@pytest.fixture
def everything_ready(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Make every availability check pass; return the UniDic folder."""
    dicdir = tmp_path / "dicdir"
    dicdir.mkdir()
    (dicdir / "mecabrc").write_text("", encoding="utf-8")
    monkeypatch.setattr(tts_kokoro, "_installed", lambda module: True)
    monkeypatch.setattr(tts_kokoro, "_cached_file", lambda name: f"/cache/{name}")
    monkeypatch.setattr(tts_kokoro, "_unidic_dir", lambda: dicdir)
    return dicdir


def test_is_available_when_everything_is_ready(everything_ready: Path) -> None:
    assert make_engine()[0].is_available()


@pytest.mark.parametrize(
    "missing", ["misaki", "pyopenjtalk", "fugashi", "jaconv", "mojimoji", "unidic", "torch"]
)
def test_not_available_without_a_module(
    everything_ready: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setattr(tts_kokoro, "_installed", lambda module: module != missing)

    assert not make_engine()[0].is_available()


@pytest.mark.parametrize("missing", [CONFIG_FILE, MODEL_FILE, VOICE_FILE])
def test_not_available_without_a_model_file(
    everything_ready: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setattr(
        tts_kokoro, "_cached_file", lambda name: None if name == missing else f"/cache/{name}"
    )

    assert not make_engine()[0].is_available()


def test_not_available_without_unidic_dictionary(everything_ready: Path) -> None:
    (everything_ready / "mecabrc").unlink()

    assert not make_engine()[0].is_available()


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record what download_missing downloads instead of downloading it."""
    done: list[str] = []
    monkeypatch.setattr(tts_kokoro, "_download_file", lambda name: done.append(name))
    monkeypatch.setattr(tts_kokoro, "_download_unidic", lambda: done.append("unidic"))
    return done


def test_download_missing_downloads_nothing_when_ready(
    everything_ready: Path, downloads: list[str]
) -> None:
    tts_kokoro.download_missing()

    assert downloads == []


def test_download_missing_downloads_only_the_missing_files(
    everything_ready: Path, downloads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        tts_kokoro, "_cached_file", lambda name: None if name == MODEL_FILE else f"/cache/{name}"
    )
    (everything_ready / "mecabrc").unlink()

    tts_kokoro.download_missing()

    assert downloads == [MODEL_FILE, "unidic"]


def test_download_missing_without_unidic_package(
    everything_ready: Path, downloads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tts_kokoro, "_cached_file", lambda name: None)
    monkeypatch.setattr(tts_kokoro, "_unidic_dir", lambda: None)

    tts_kokoro.download_missing()

    assert downloads == [CONFIG_FILE, MODEL_FILE, VOICE_FILE, "unidic"]


def test_local_file_never_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tts_kokoro, "_cached_file", lambda name: None)

    with pytest.raises(FileNotFoundError, match=MODEL_FILE):
        tts_kokoro._local_file(MODEL_FILE)

    monkeypatch.setattr(tts_kokoro, "_cached_file", lambda name: f"/cache/{name}")
    assert tts_kokoro._local_file(VOICE_FILE) == f"/cache/{VOICE_FILE}"


def test_unidic_dir_is_inside_the_unidic_package(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = type("Spec", (), {"origin": "/site-packages/unidic/__init__.py"})()
    monkeypatch.setattr(tts_kokoro.importlib.util, "find_spec", lambda name: spec)

    assert tts_kokoro._unidic_dir() == Path("/site-packages/unidic/dicdir")


def test_tts_command_with_fake_models(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("EHON_FAKE_MODELS", "1")
    out = tmp_path / "a.wav"

    cli.main(["tts", "むかしむかし、もりの おくに。", "--engine", "kokoro", "--out", str(out)])

    assert read_wav(out)[:2] == (1, 2)
    captured = capsys.readouterr()
    assert captured.out.strip() == str(out)
    assert "sentence 1/1" in captured.err


def test_vendor_has_the_kokoro_files() -> None:
    names = {path.name for path in VENDOR.iterdir() if path.is_file()}

    assert {
        "__init__.py",
        "model.py",
        "modules.py",
        "istftnet.py",
        "custom_stft.py",
        "LICENSE",
        "README.md",
    } <= names
    assert "Apache License" in (VENDOR / "LICENSE").read_text(encoding="utf-8")
    readme = (VENDOR / "README.md").read_text(encoding="utf-8")
    assert "https://github.com/hexgrad/kokoro" in readme
    assert "0.9.4" in readme


def test_vendor_imports_only_relative_kokoro_and_no_loguru() -> None:
    for path in VENDOR.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+kokoro\b", source, re.MULTILINE), path
        assert "loguru" not in source, path
        assert "pipeline" not in re.findall(r"^from \.(\w+)", source, re.MULTILINE), path
