"""Speech engine that runs Kokoro-82M with the voice jf_gongitsune.

The kokoro package is not a dependency (docs/licenses.md): the model code is
copied into ``ehon.vendor.kokoro`` and the kana reading is turned into phonemes
with ``misaki.ja.JAG2P``, the same steps as kokoro's ``KPipeline(lang_code="j")``.

torch, misaki and huggingface_hub are in the optional ``models`` group, so they
are imported only inside the functions that need them.
"""

import importlib.util
import logging
import wave
from pathlib import Path
from typing import Any, Protocol

from ehon.models.base import ProgressFn
from ehon.models.manager import ModelManager
from ehon.models.tts_common import synthesize_sentences

logger = logging.getLogger(__name__)

MODEL_ID = "hexgrad/Kokoro-82M"
VOICE = "jf_gongitsune"
CONFIG_FILE = "config.json"
MODEL_FILE = "kokoro-v1_0.pth"
VOICE_FILE = f"voices/{VOICE}.pt"
MODEL_NAME = "tts"
# Kokoro's context is 512 tokens: the phonemes plus a start and an end token.
MAX_PHONEMES = 510
# Kokoro-82M always makes 24 kHz audio.
SAMPLE_RATE = 24000
# Modules that must be installed. misaki[ja]: misaki/ja.py imports pyopenjtalk,
# misaki/cutlet.py imports fugashi, jaconv and mojimoji, and fugashi uses unidic.
# The model's runtime: torch, transformers and huggingface_hub.
REQUIRED_MODULES = (
    "misaki",
    "pyopenjtalk",
    "fugashi",
    "jaconv",
    "mojimoji",
    "unidic",
    "torch",
    "transformers",
    "huggingface_hub",
)


class KokoroBackend(Protocol):
    """The parts that need torch or misaki. Tests replace them."""

    def download(self) -> None:
        """Download the model files and UniDic that are not downloaded yet."""
        ...

    def phonemize(self, text: str) -> str:
        """The phonemes of the kana ``text``."""
        ...

    def load_model(self) -> Any:
        """KModel on the device, in eval mode."""
        ...

    def load_voice(self) -> Any:
        """The voice pack: one style vector for each phoneme length."""
        ...

    def infer(self, model: Any, phonemes: str, style: Any) -> bytes:
        """Mono little-endian 16-bit samples of ``phonemes`` read with ``style``."""
        ...


def _installed(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _cached_file(filename: str) -> str | None:
    """The local path of ``filename`` of MODEL_ID when it is downloaded."""
    from huggingface_hub import try_to_load_from_cache

    path = try_to_load_from_cache(MODEL_ID, filename)
    return path if isinstance(path, str) else None


def _unidic_dir() -> Path | None:
    """The folder ``python -m unidic download`` puts the UniDic dictionary in.

    The unidic package comes with misaki[ja] and is not a direct dependency, so it
    is found without importing it. Its dictionary folder is ``unidic/dicdir``.
    """
    spec = importlib.util.find_spec("unidic")
    if spec is None or spec.origin is None:
        return None
    return Path(spec.origin).parent / "dicdir"


def _unidic_ready() -> bool:
    dicdir = _unidic_dir()
    return dicdir is not None and (dicdir / "mecabrc").exists()


def _download_file(filename: str) -> None:
    from huggingface_hub import hf_hub_download

    # An interrupted download continues where it stopped.
    hf_hub_download(MODEL_ID, filename)


def _download_unidic() -> None:
    from unidic.download import download_version

    download_version()


def download_missing() -> None:
    """Download the files of MODEL_ID and the UniDic dictionary that are missing.

    The first-run setup downloads only the story and image models (Task22), so
    the speech model is downloaded the first time a page is read aloud.
    """
    for filename in (CONFIG_FILE, MODEL_FILE, VOICE_FILE):
        if _cached_file(filename) is None:
            logger.info("downloading %s/%s", MODEL_ID, filename)
            _download_file(filename)
    if not _unidic_ready():
        logger.info("downloading the UniDic dictionary")
        _download_unidic()


def _local_file(filename: str) -> str:
    """The downloaded ``filename`` of MODEL_ID. Never downloads it.

    download_missing() downloads it before the first sentence is read.
    """
    path = _cached_file(filename)
    if path is None:
        raise FileNotFoundError(f"{MODEL_ID}/{filename} is not downloaded")
    return path


class TorchKokoroBackend:
    """KokoroBackend with the copied KModel and misaki's JAG2P."""

    def __init__(self) -> None:
        self._g2p: Any = None

    def download(self) -> None:
        download_missing()

    def phonemize(self, text: str) -> str:
        if self._g2p is None:
            from misaki import ja

            self._g2p = ja.JAG2P()
        phonemes, _tokens = self._g2p(text)
        return phonemes or ""

    def load_model(self) -> Any:
        from ehon.models.image_flux import select_device
        from ehon.vendor.kokoro import KModel

        model = KModel(
            repo_id=MODEL_ID, config=_local_file(CONFIG_FILE), model=_local_file(MODEL_FILE)
        )
        return model.to(select_device()).eval()

    def load_voice(self) -> Any:
        import torch

        return torch.load(_local_file(VOICE_FILE), weights_only=True)

    def infer(self, model: Any, phonemes: str, style: Any) -> bytes:
        import torch

        # KModel returns float samples in [-1, 1] on the CPU.
        audio = model(phonemes, style)
        pcm = (audio.clamp(-1.0, 1.0) * 32767).to(torch.int16)
        # wav samples are little-endian, as torch is on the Macs and PCs this app runs on.
        return pcm.numpy().tobytes()


def write_pcm16(pcm: bytes, out: Path, sample_rate: int = SAMPLE_RATE) -> Path:
    """Write mono little-endian 16-bit samples to ``out`` as a wav."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return out


class KokoroTTSEngine:
    """TTSEngine that reads a kana reading with Kokoro-82M (voice jf_gongitsune).

    Pass ``backend`` to replace the model and misaki, for example in tests.
    """

    name = "kokoro"

    def __init__(
        self, manager: ModelManager | None = None, backend: KokoroBackend | None = None
    ) -> None:
        self._manager = manager if manager is not None else ModelManager()
        self._backend: KokoroBackend = backend if backend is not None else TorchKokoroBackend()
        self._voice: Any = None
        self._downloaded = False

    def is_available(self) -> bool:
        """True when misaki[ja] is installed and the model, the voice and UniDic are downloaded."""
        if not all(_installed(module) for module in REQUIRED_MODULES):
            return False
        if any(_cached_file(name) is None for name in (CONFIG_FILE, MODEL_FILE, VOICE_FILE)):
            return False
        return _unidic_ready()

    def synthesize_one(self, sentence: str, out: Path) -> Path | None:
        """Read one sentence into ``out``. None when it has no phonemes."""
        phonemes = self._backend.phonemize(sentence)
        if not phonemes:
            return None
        if len(phonemes) > MAX_PHONEMES:
            logger.warning("truncating %d phonemes to %d", len(phonemes), MAX_PHONEMES)
            phonemes = phonemes[:MAX_PHONEMES]
        if self._voice is None:
            self._voice = self._backend.load_voice()
        with self._manager.use(MODEL_NAME, self._backend.load_model) as model:
            pcm = self._backend.infer(model, phonemes, self._voice[len(phonemes) - 1])
            del model
        return write_pcm16(pcm, out)

    def synthesize(self, reading: str, out: Path, on_progress: ProgressFn | None) -> Path:
        """Read ``reading`` one sentence at a time into the mono 16-bit wav ``out``.

        The model, the voice and UniDic are downloaded first when they are missing.
        """
        if not self._downloaded:
            self._backend.download()
            self._downloaded = True
        return synthesize_sentences(reading, out, self.synthesize_one, on_progress)
