# /// script
# requires-python = "==3.12.*"
# dependencies = [
#     "torch",
#     "numpy",
#     "soundfile",
#     "huggingface_hub",
#     "kokoro",
#     "misaki[ja]",
# ]
# ///
"""Spike02: reading mode and sentence splitting for Kokoro-82M (jf_gongitsune).

Usage:
    # Step 1: the 5 shared cases in text / kana / hybrid (15 wavs)
    uv run scripts/spike/tts_reading_mode.py modes --out scripts/spike/out/spike02
    # Step 2: splitting and pauses, using the reading mode chosen in step 1 (10 wavs)
    uv run scripts/spike/tts_reading_mode.py split --mode hybrid --out scripts/spike/out/spike02

Writes wavs and results.json under <out>/modes/ or <out>/split-<mode>/.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
import torch

CASES_PATH = Path(__file__).with_name("tts_cases.json")
KOKORO_REPO = "hexgrad/Kokoro-82M"
VOICE = "jf_gongitsune"
SAMPLE_RATE = 24000
MODES = ("text", "kana", "hybrid")

# Case 3 with each onomatopoeia closed by a period (pause check).
CASE3_ONOMATOPOEIA = {
    "text": "今日は雨。ぽつぽつ。ざあざあ。コンは上手に葉っぱのかさをさしました。",
    "kana": "きょうは あめ。ぽつぽつ。ざあざあ。コンは じょうずに はっぱの かさを さしました。",
    "hybrid": "きょうは雨。ぽつぽつ。ざあざあ。コンはじょうずに葉っぱのかさをさしました。",
}

SENTENCE_END = re.compile(r"(?<=[。！？])")
QUOTE_BOUNDARY = re.compile(r"(?=「)|(?<=」)")


def split_by_period(text: str) -> list[str]:
    """Split right after 。！？ (sentence ends)."""
    return [p for p in SENTENCE_END.split(text) if p.strip()]


def split_with_quotes(text: str) -> list[str]:
    """Split after 。！？, right before 「 and right after 」."""
    parts: list[str] = []
    for piece in split_by_period(text):
        parts.extend(p for p in QUOTE_BOUNDARY.split(piece) if p.strip())
    return parts


def prepare() -> None:
    from huggingface_hub import hf_hub_download

    for name in ("config.json", "kokoro-v1_0.pth", f"voices/{VOICE}.pt"):
        hf_hub_download(KOKORO_REPO, name)
    import unidic

    if not (Path(unidic.DICDIR) / "mecabrc").exists():
        subprocess.run([sys.executable, "-m", "unidic", "download"], check=True)


def load() -> Callable[[str], np.ndarray]:
    from kokoro import KModel, KPipeline

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model = KModel(repo_id=KOKORO_REPO).to(device).eval()
    pipeline = KPipeline(lang_code="j", repo_id=KOKORO_REPO, model=model)
    pipeline.load_voice(VOICE)

    def synth(text: str) -> np.ndarray:
        chunks = [
            np.asarray(r.audio, dtype=np.float32)
            for r in pipeline(text, voice=VOICE)
            if r.audio is not None
        ]
        return np.concatenate(chunks)

    return synth


def synth_joined(
    synth: Callable[[str], np.ndarray], parts: list[str], gap_seconds: float
) -> np.ndarray:
    gap = np.zeros(int(SAMPLE_RATE * gap_seconds), dtype=np.float32)
    pieces: list[np.ndarray] = []
    for i, part in enumerate(parts):
        if i:
            pieces.append(gap)
        pieces.append(synth(part))
    return np.concatenate(pieces)


def write(out_dir: Path, name: str, audio: np.ndarray, record: dict[str, Any]) -> None:
    sf.write(out_dir / f"{name}.wav", audio, SAMPLE_RATE, subtype="PCM_16")
    record.update({"wav": f"{name}.wav", "audio_seconds": round(len(audio) / SAMPLE_RATE, 2)})
    print(f"  {name}: {record['audio_seconds']}s  {record.get('parts', record.get('input'))}")


def run_modes(synth: Callable[[str], np.ndarray], out_dir: Path) -> list[dict[str, Any]]:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    records = []
    for case in cases:
        for mode in MODES:
            record: dict[str, Any] = {"case": case["id"], "mode": mode, "input": case[mode]}
            start = time.perf_counter()
            audio = synth(case[mode])
            record["synth_seconds"] = round(time.perf_counter() - start, 2)
            write(out_dir, f"case{case['id']}-{mode}", audio, record)
            records.append(record)
    return records


def run_split(synth: Callable[[str], np.ndarray], mode: str, out_dir: Path) -> list[dict[str, Any]]:
    cases = {c["id"]: c for c in json.loads(CASES_PATH.read_text(encoding="utf-8"))}
    # (name, input text, splitter, gap seconds); gap None means one-shot synthesis.
    plans: list[tuple[str, str, Callable[[str], list[str]], float | None]] = [
        ("case3-whole", cases[3][mode], split_by_period, None),
        ("case3-split-0.3", cases[3][mode], split_by_period, 0.3),
        ("case5-whole", cases[5][mode], split_by_period, None),
        ("case5-split-0.3", cases[5][mode], split_by_period, 0.3),
        ("case3onoma-whole", CASE3_ONOMATOPOEIA[mode], split_by_period, None),
        ("case3onoma-split-0.3", CASE3_ONOMATOPOEIA[mode], split_by_period, 0.3),
        ("case3onoma-split-0.6", CASE3_ONOMATOPOEIA[mode], split_by_period, 0.6),
        ("case4-whole", cases[4][mode], split_with_quotes, None),
        ("case4-split-0.3", cases[4][mode], split_with_quotes, 0.3),
        ("case4-split-0.6", cases[4][mode], split_with_quotes, 0.6),
    ]
    records = []
    for name, text, splitter, gap in plans:
        parts = [text] if gap is None else splitter(text)
        record: dict[str, Any] = {
            "name": name,
            "mode": mode,
            "input": text,
            "parts": parts,
            "gap_seconds": gap,
        }
        audio = synth(text) if gap is None else synth_joined(synth, parts, gap)
        write(out_dir, name, audio, record)
        records.append(record)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_modes = sub.add_parser("modes", help="5 cases x text/kana/hybrid")
    p_modes.add_argument("--out", required=True, type=Path)
    p_split = sub.add_parser("split", help="splitting and pause variants")
    p_split.add_argument("--mode", required=True, choices=MODES)
    p_split.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    prepare()
    torch.manual_seed(0)
    synth = load()
    if args.command == "modes":
        out_dir = args.out / "modes"
        out_dir.mkdir(parents=True, exist_ok=True)
        records = run_modes(synth, out_dir)
    else:
        out_dir = args.out / f"split-{args.mode}"
        out_dir.mkdir(parents=True, exist_ok=True)
        records = run_split(synth, args.mode, out_dir)

    result = {
        "engine": "kokoro",
        "model": KOKORO_REPO,
        "voice": VOICE,
        "torch": torch.__version__,
        "records": records,
    }
    (out_dir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
