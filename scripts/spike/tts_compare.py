# /// script
# requires-python = "==3.12.*"
# dependencies = [
#     "torch",
#     "numpy",
#     "soundfile",
#     "psutil",
#     "huggingface_hub",
#     "qwen-tts",
#     "kokoro",
#     "misaki[ja]",
# ]
# ///
"""Spike01: compare Qwen3-TTS (0.6B / 1.7B) and Kokoro-82M on the shared Japanese cases.

Usage:
    uv run scripts/spike/tts_compare.py --engine qwen-0.6b --out scripts/spike/out/spike01
    uv run scripts/spike/tts_compare.py --engine qwen-1.7b --out scripts/spike/out/spike01
    uv run scripts/spike/tts_compare.py --engine kokoro --voice jf_alpha --out scripts/spike/out/spike01

Writes <out>/<engine>[-<voice>]/case<N>.wav and results.json (load seconds,
per-sentence synthesis seconds, peak memory, device actually used).
"""  # noqa: E501 (usage lines are copy-pasteable commands)

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import soundfile as sf
import torch

CASES_PATH = Path(__file__).with_name("tts_cases.json")
QWEN_MODELS = {
    "qwen-0.6b": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
    "qwen-1.7b": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
}
QWEN_SPEAKER = "Ono_Anna"
KOKORO_REPO = "hexgrad/Kokoro-82M"
KOKORO_SAMPLE_RATE = 24000


class MemorySampler:
    """Samples process RSS and MPS driver memory in a background thread."""

    def __init__(self, interval: float = 0.2) -> None:
        self.interval = interval
        self.process = psutil.Process()
        self.peak_rss = 0
        self.peak_mps = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _sample(self) -> None:
        self.peak_rss = max(self.peak_rss, self.process.memory_info().rss)
        if torch.backends.mps.is_available():
            self.peak_mps = max(self.peak_mps, torch.mps.driver_allocated_memory())

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample()
            time.sleep(self.interval)

    def __enter__(self) -> MemorySampler:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()
        self._sample()


def gb(n: int) -> float:
    return round(n / 1024**3, 2)


def sync(device: str) -> None:
    if device == "mps":
        torch.mps.synchronize()


def load_qwen(repo: str, device: str) -> Callable[[str], tuple[np.ndarray, int]]:
    from qwen_tts import Qwen3TTSModel

    dtype = torch.bfloat16 if device == "mps" else torch.float32
    model = Qwen3TTSModel.from_pretrained(
        repo, device_map=device, dtype=dtype, attn_implementation="sdpa"
    )

    def synth(text: str) -> tuple[np.ndarray, int]:
        wavs, sr = model.generate_custom_voice(text=text, language="Japanese", speaker=QWEN_SPEAKER)
        return np.asarray(wavs[0], dtype=np.float32), int(sr)

    return synth


def load_kokoro(voice: str, device: str) -> Callable[[str], tuple[np.ndarray, int]]:
    from kokoro import KModel, KPipeline

    model = KModel(repo_id=KOKORO_REPO).to(device).eval()
    pipeline = KPipeline(lang_code="j", repo_id=KOKORO_REPO, model=model)
    pipeline.load_voice(voice)

    def synth(text: str) -> tuple[np.ndarray, int]:
        chunks = [
            np.asarray(result.audio, dtype=np.float32)
            for result in pipeline(text, voice=voice)
            if result.audio is not None
        ]
        return np.concatenate(chunks), KOKORO_SAMPLE_RATE

    return synth


def predownload(engine: str, voice: str | None) -> None:
    """Download weights before timing so load seconds exclude network time."""
    from huggingface_hub import hf_hub_download, snapshot_download

    if engine in QWEN_MODELS:
        snapshot_download(QWEN_MODELS[engine])
    else:
        for name in ("config.json", "kokoro-v1_0.pth", f"voices/{voice}.pt"):
            hf_hub_download(KOKORO_REPO, name)
        # misaki[ja] uses fugashi + UniDic; the unidic package ships without the dictionary.
        import unidic

        if not (Path(unidic.DICDIR) / "mecabrc").exists():
            subprocess.run([sys.executable, "-m", "unidic", "download"], check=True)


def run_on(
    device: str, engine: str, voice: str | None, cases: list[dict[str, Any]], out_dir: Path
) -> dict[str, Any]:
    torch.manual_seed(0)
    with MemorySampler() as mem:
        start = time.perf_counter()
        if engine in QWEN_MODELS:
            synth = load_qwen(QWEN_MODELS[engine], device)
        else:
            assert voice is not None
            synth = load_kokoro(voice, device)
        sync(device)
        load_seconds = time.perf_counter() - start

        sentences = []
        for case in cases:
            start = time.perf_counter()
            audio, sr = synth(case["text"])
            sync(device)
            seconds = time.perf_counter() - start
            wav = out_dir / f"case{case['id']}.wav"
            sf.write(wav, audio, sr, subtype="PCM_16")
            duration = len(audio) / sr
            sentences.append(
                {
                    "id": case["id"],
                    "text": case["text"],
                    "wav": wav.name,
                    "synth_seconds": round(seconds, 2),
                    "audio_seconds": round(duration, 2),
                    "realtime_factor": round(seconds / duration, 2) if duration else None,
                }
            )
            print(f"  case{case['id']}: {seconds:.1f}s for {duration:.1f}s of audio")

    synth_times = [s["synth_seconds"] for s in sentences]
    return {
        "device": device,
        "load_seconds": round(load_seconds, 2),
        "mean_synth_seconds": round(sum(synth_times) / len(synth_times), 2),
        "peak_rss_gb": gb(mem.peak_rss),
        "peak_mps_driver_gb": gb(mem.peak_mps),
        "sentences": sentences,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, choices=[*QWEN_MODELS, "kokoro"])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--voice", default="jf_alpha", help="Kokoro voice (kokoro only)")
    parser.add_argument("--device", choices=["auto", "mps", "cpu"], default="auto")
    args = parser.parse_args()

    voice = args.voice if args.engine == "kokoro" else None
    label = f"{args.engine}-{voice}" if voice else args.engine
    out_dir = args.out / label
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    predownload(args.engine, voice)

    if args.device == "auto":
        devices = ["mps", "cpu"] if torch.backends.mps.is_available() else ["cpu"]
    else:
        devices = [args.device]

    result: dict[str, Any] = {
        "engine": args.engine,
        "model": QWEN_MODELS.get(args.engine, KOKORO_REPO),
        "voice": voice or QWEN_SPEAKER,
        "machine": f"{platform.machine()} {platform.mac_ver()[0]}",
        "ram_gb": gb(psutil.virtual_memory().total),
        "torch": torch.__version__,
        "attempts": [],
    }
    for device in devices:
        print(f"[{label}] trying {device}")
        try:
            result.update(run_on(device, args.engine, voice, cases, out_dir))
            result["ok"] = True
            break
        except Exception as exc:  # record the failure and fall back to the next device
            result["attempts"].append(
                {
                    "device": device,
                    "error": f"{type(exc).__name__}: {exc}",
                    "traceback": traceback.format_exc(limit=5),
                }
            )
            print(f"[{label}] {device} failed: {exc}")
    else:
        result["ok"] = False

    (out_dir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "sentences"}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
