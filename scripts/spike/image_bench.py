# /// script
# requires-python = "==3.12.*"
# dependencies = [
#     "torch",
#     "diffusers>=0.43",
#     "transformers",
#     "accelerate",
#     "huggingface_hub",
#     "psutil",
#     "pillow",
# ]
# ///
"""Spike03: run FLUX.2 klein 4B with diffusers on the Mac and measure speed and memory.

Usage:
    uv run scripts/spike/image_bench.py --out scripts/spike/out/spike03
    uv run scripts/spike/image_bench.py --split --out scripts/spike/out/spike03

Makes 3 text-to-image pictures (1024x768, 4 steps, fixed seeds) and 1 picture that
uses the first one as the reference image. Writes PNGs and results.json (load seconds,
per-image seconds, per-step timestamps, peak memory) to <out>/<label>/.

--split loads the text encoder alone, encodes every prompt, frees it, and only then
loads the transformer and VAE, so the two large models are never in memory together.
"""

from __future__ import annotations

import argparse
import gc
import json
import platform
import threading
import time
from pathlib import Path
from typing import Any, Self

import psutil
import torch

REPO = "black-forest-labs/FLUX.2-klein-4B"
# The repo also ships a single-file checkpoint (7.75GB) that diffusers does not need.
ALLOW_PATTERNS = [
    "model_index.json",
    "scheduler/*",
    "text_encoder/*",
    "tokenizer/*",
    "transformer/*",
    "vae/*",
]
WIDTH, HEIGHT, STEPS = 1024, 768, 4
PROMPT = (
    "watercolor picture book illustration, a small fox in a forest, soft colors, "
    "empty space at the bottom"
)
REFERENCE_PROMPT = (
    "watercolor picture book illustration, the same small fox standing by "
    "a river, soft colors, empty space at the bottom"
)
SEEDS = [0, 1, 2]
# Reusing the reference picture's seed (0) just reproduces that picture.
REFERENCE_SEED = 3


class MemorySampler:
    """Samples process RSS and MPS driver memory in a background thread."""

    def __init__(self, interval: float = 0.2) -> None:
        self.interval = interval
        self.process = psutil.Process()
        self.peak_rss = 0
        self.peak_mps = 0
        self.peak_total = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _sample(self) -> None:
        rss = self.process.memory_info().rss
        mps = (
            torch.mps.driver_allocated_memory()
            if torch.backends.mps.is_available()
            else 0
        )
        self.peak_rss = max(self.peak_rss, rss)
        self.peak_mps = max(self.peak_mps, mps)
        self.peak_total = max(self.peak_total, rss + mps)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample()
            time.sleep(self.interval)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()
        self._sample()

    def snapshot(self) -> dict[str, float]:
        return {
            "peak_rss_gb": gb(self.peak_rss),
            "peak_mps_driver_gb": gb(self.peak_mps),
            "peak_rss_plus_mps_gb": gb(self.peak_total),
        }


def gb(n: int) -> float:
    return round(n / 1024**3, 2)


def sync(device: str) -> None:
    if device == "mps":
        torch.mps.synchronize()


def generate(
    pipe: Any,
    device: str,
    seed: int,
    prompt: str,
    image: Any = None,
    prompt_embeds: torch.Tensor | None = None,
) -> tuple[Any, dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    start = time.perf_counter()

    def on_step_end(
        _pipe: Any, step: int, _timestep: Any, callback_kwargs: dict[str, Any]
    ) -> dict[str, Any]:
        sync(device)
        steps.append(
            {"step": step + 1, "seconds": round(time.perf_counter() - start, 2)}
        )
        print(f"    step {step + 1}/{STEPS}: {steps[-1]['seconds']}s")
        return callback_kwargs

    result = pipe(
        image=image,
        prompt=None if prompt_embeds is not None else prompt,
        prompt_embeds=prompt_embeds,
        width=WIDTH,
        height=HEIGHT,
        num_inference_steps=STEPS,
        guidance_scale=1.0,
        generator=torch.Generator(device="cpu").manual_seed(seed),
        callback_on_step_end=on_step_end,
    )
    sync(device)
    seconds = round(time.perf_counter() - start, 2)
    return result.images[0], {
        "seed": seed,
        "prompt": prompt,
        "seconds": seconds,
        "steps": steps,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--split",
        action="store_true",
        help="encode prompts first, free the text encoder, then load the rest",
    )
    args = parser.parse_args()

    from diffusers import Flux2KleinPipeline
    from huggingface_hub import snapshot_download

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    label = "diffusers-bf16-split" if args.split else "diffusers-bf16"
    out_dir = args.out / label
    out_dir.mkdir(parents=True, exist_ok=True)

    # Download before timing so load seconds exclude network time.
    snapshot_download(REPO, allow_patterns=ALLOW_PATTERNS)

    result: dict[str, Any] = {
        "model": REPO,
        "label": label,
        "device": device,
        "machine": f"{platform.machine()} {platform.mac_ver()[0]}",
        "ram_gb": gb(psutil.virtual_memory().total),
        "torch": torch.__version__,
        "size": f"{WIDTH}x{HEIGHT}",
        "steps": STEPS,
        "images": [],
    }
    import diffusers

    result["diffusers"] = diffusers.__version__

    embeds: dict[str, torch.Tensor | None] = {PROMPT: None, REFERENCE_PROMPT: None}
    with MemorySampler() as mem:
        if args.split:
            start = time.perf_counter()
            encoder = Flux2KleinPipeline.from_pretrained(
                REPO, transformer=None, vae=None, torch_dtype=torch.bfloat16
            ).to(device)
            sync(device)
            result["text_encoder_load_seconds"] = round(time.perf_counter() - start, 2)
            start = time.perf_counter()
            with torch.no_grad():
                for prompt in embeds:
                    embeds[prompt] = encoder.encode_prompt(prompt, device=device)[0]
            sync(device)
            result["encode_seconds"] = round(time.perf_counter() - start, 2)
            result["after_encode"] = mem.snapshot()
            print(
                f"encoded prompts: load {result['text_encoder_load_seconds']}s, "
                f"encode {result['encode_seconds']}s  {result['after_encode']}"
            )
            del encoder
            gc.collect()
            torch.mps.empty_cache()

        start = time.perf_counter()
        if args.split:
            pipe = Flux2KleinPipeline.from_pretrained(
                REPO, text_encoder=None, tokenizer=None, torch_dtype=torch.bfloat16
            )
        else:
            pipe = Flux2KleinPipeline.from_pretrained(REPO, torch_dtype=torch.bfloat16)
        pipe.to(device)
        sync(device)
        result["load_seconds"] = round(time.perf_counter() - start, 2)
        result["after_load"] = mem.snapshot()
        print(f"loaded in {result['load_seconds']}s  {result['after_load']}")

        first = None
        for seed in SEEDS:
            print(f"  text-to-image seed {seed}")
            image, record = generate(
                pipe, device, seed, PROMPT, prompt_embeds=embeds[PROMPT]
            )
            name = f"fox-forest-seed{seed}.png"
            image.save(out_dir / name)
            record.update({"kind": "text", "file": name, "memory": mem.snapshot()})
            result["images"].append(record)
            print(f"  -> {record['seconds']}s  {record['memory']}")
            if first is None:
                first = image

        print(f"  reference image (seed 0 picture), seed {REFERENCE_SEED}")
        image, record = generate(
            pipe,
            device,
            REFERENCE_SEED,
            REFERENCE_PROMPT,
            image=first,
            prompt_embeds=embeds[REFERENCE_PROMPT],
        )
        name = f"fox-river-ref-seed{REFERENCE_SEED}.png"
        image.save(out_dir / name)
        record.update(
            {
                "kind": "reference",
                "reference": "fox-forest-seed0.png",
                "file": name,
                "memory": mem.snapshot(),
            }
        )
        result["images"].append(record)
        print(f"  -> {record['seconds']}s  {record['memory']}")

    result["peak"] = mem.snapshot()
    (out_dir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "images"},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
