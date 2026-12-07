# /// script
# requires-python = "==3.12.*"
# dependencies = [
#     "torch",
#     "transformers",
#     "accelerate",
#     "huggingface_hub",
#     "psutil",
#     "sentencepiece",
#     "protobuf",
# ]
# ///
"""Spike04: compare small local LLMs for picture-book page text (theme "キツネの絵本", age 3-5).

Usage:
    uv run scripts/spike/llm_bench.py --model qwen3-4b --out scripts/spike/out/spike04
    uv run scripts/spike/llm_bench.py --model sarashina2.2-3b --out scripts/spike/out/spike04
    uv run scripts/spike/llm_bench.py --model llm-jp-3-3.7b --out scripts/spike/out/spike04

Generates the page JSON 5 times (seeds 0-4) and writes <out>/<model>/results.json with
load seconds, per-run seconds, generated tokens, peak memory, whether the output parsed
as JSON, and whether the text met the 3-5 rule (50 chars or fewer, hiragana/katakana only).
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import threading
import time
from pathlib import Path
from typing import Any, Self

import psutil
import torch

MODELS = {
    "qwen3-4b": "Qwen/Qwen3-4B-Instruct-2507",
    "sarashina2.2-3b": "sbintuitions/sarashina2.2-3b-instruct-v0.1",
    "llm-jp-3-3.7b": "llm-jp/llm-jp-3-3.7b-instruct",
}
SEEDS = [0, 1, 2, 3, 4]
MAX_NEW_TOKENS = 256
MAX_CHARS = 50
# Same sampling for every model so the comparison is fair.
SAMPLING = {"do_sample": True, "temperature": 0.7, "top_p": 0.9}

SYSTEM_PROMPT = """あなたは子ども向けの絵本作家です。指示された絵本の1ページ分を作ります。

出力は次の形の JSON だけにします。説明や前置き、コードブロックの記号は書きません。
{"text": "ページの本文", "image_prompt": "挿絵のための英語の指示文"}

本文（text）の決まり:
- 対象年齢は3〜5歳。1〜2文、50文字まで。
- ひらがなとカタカナだけで書く。漢字、数字、アルファベットは使わない。
- 擬音は地の文と句点「。」で区切り、ひとまとまりの文にする。擬音が続くときは読点でつなぎ、擬音を1つだけで1文にしない（例: 「きょうは あめ。ぽつぽつ、ざあざあ。」）。
- 会話文は「」で囲み、「」の直前で地の文を句点で終える。

挿絵の指示文（image_prompt）の決まり:
- 英語で書く。主人公の服の色や帽子などの目印を大げさに入れる。"""

USER_PROMPT = """テーマ: キツネの絵本
対象年齢: 3〜5歳
前のページまでのあらすじ: なし（1ページ目）"""

# Hiragana, katakana, the long-vowel mark, and the punctuation the rules allow.
KANA_ONLY = re.compile(r"[ぁ-ゖァ-ヺー・、。！？「」\s]+")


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

    def __enter__(self) -> Self:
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


def parse_json(output: str) -> tuple[bool, bool, dict[str, Any] | None]:
    """Return (whole output is JSON, a JSON object is found in it, the object)."""
    stripped = output.strip()
    try:
        obj = json.loads(stripped)
        return (
            isinstance(obj, dict),
            isinstance(obj, dict),
            obj if isinstance(obj, dict) else None,
        )
    except json.JSONDecodeError:
        pass
    start = stripped.find("{")
    if start < 0:
        return False, False, None
    try:
        obj, _ = json.JSONDecoder().raw_decode(stripped[start:])
    except json.JSONDecodeError:
        return False, False, None
    return False, isinstance(obj, dict), obj if isinstance(obj, dict) else None


def check(obj: dict[str, Any] | None) -> dict[str, Any]:
    text = obj.get("text") if obj else None
    image_prompt = obj.get("image_prompt") if obj else None
    has_keys = isinstance(text, str) and isinstance(image_prompt, str)
    chars = len(re.sub(r"\s", "", text)) if isinstance(text, str) else None
    kana_only = bool(isinstance(text, str) and text and KANA_ONLY.fullmatch(text))
    within = chars is not None and chars <= MAX_CHARS
    english = (
        isinstance(image_prompt, str) and image_prompt.isascii() and bool(image_prompt)
    )
    return {
        "has_keys": has_keys,
        "chars": chars,
        "within_max_chars": within,
        "kana_only": kana_only,
        "text_ok": has_keys and within and kana_only,
        "image_prompt_english": english,
    }


def build_inputs(tokenizer: Any, device: str) -> tuple[dict[str, Any], str]:
    """Apply the chat template; return the tensors and where the system prompt went."""
    from jinja2.exceptions import TemplateError

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": USER_PROMPT},
    ]
    placement = "system"
    try:
        rendered = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=False
        )
    except TemplateError:
        rendered = ""
    # Some templates reject the system role, and some silently replace it with their own
    # fixed text (llm-jp-3). Either way, fold the instructions into the user turn.
    if SYSTEM_PROMPT not in rendered:
        placement = "user"
        merged = [{"role": "user", "content": f"{SYSTEM_PROMPT}\n\n{USER_PROMPT}"}]
        rendered = tokenizer.apply_chat_template(
            merged, add_generation_prompt=True, tokenize=False
        )
    ids = tokenizer(rendered, return_tensors="pt", add_special_tokens=False)
    return {k: v.to(device) for k, v in ids.items()}, placement


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=list(MODELS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    import transformers
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer

    repo = MODELS[args.model]
    out_dir = args.out / args.model
    out_dir.mkdir(parents=True, exist_ok=True)
    device = "mps" if torch.backends.mps.is_available() else "cpu"

    # Download before timing so load seconds exclude network time.
    snapshot_download(
        repo,
        allow_patterns=[
            "*.json",
            "*.safetensors",
            "*.model",
            "*.txt",
            "*.jinja",
            "*.tiktoken",
        ],
    )

    result: dict[str, Any] = {
        "model": repo,
        "device": device,
        "machine": f"{platform.machine()} {platform.mac_ver()[0]}",
        "ram_gb": gb(psutil.virtual_memory().total),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "sampling": SAMPLING,
        "max_new_tokens": MAX_NEW_TOKENS,
        "runs": [],
    }

    with MemorySampler() as mem:
        start = time.perf_counter()
        tokenizer = AutoTokenizer.from_pretrained(repo)
        model = (
            AutoModelForCausalLM.from_pretrained(repo, dtype=torch.bfloat16)
            .to(device)
            .eval()
        )
        sync(device)
        result["load_seconds"] = round(time.perf_counter() - start, 2)
        result["after_load_mps_gb"] = gb(mem.peak_mps)
        print(f"[{args.model}] loaded in {result['load_seconds']}s")

        inputs, result["system_prompt_in"] = build_inputs(tokenizer, device)
        prompt_len = inputs["input_ids"].shape[1]
        for seed in SEEDS:
            torch.manual_seed(seed)
            start = time.perf_counter()
            with torch.no_grad():
                generated = model.generate(
                    **inputs,
                    max_new_tokens=MAX_NEW_TOKENS,
                    pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
                    **SAMPLING,
                )
            sync(device)
            seconds = time.perf_counter() - start
            new_tokens = generated[0, prompt_len:]
            output = tokenizer.decode(new_tokens, skip_special_tokens=True)
            strict, found, obj = parse_json(output)
            record = {
                "seed": seed,
                "seconds": round(seconds, 2),
                "new_tokens": int(new_tokens.shape[0]),
                "tokens_per_second": round(int(new_tokens.shape[0]) / seconds, 1),
                "json_strict": strict,
                "json_found": found,
                "parsed": obj,
                **check(obj),
                "output": output,
            }
            result["runs"].append(record)
            print(
                f"  seed {seed}: {record['seconds']}s  json={found} strict={strict} "
                f"text_ok={record['text_ok']} chars={record['chars']}  {output!r}"
            )

    runs = result["runs"]
    result["summary"] = {
        "json_strict": sum(r["json_strict"] for r in runs),
        "json_found": sum(r["json_found"] for r in runs),
        "json_with_keys": sum(r["has_keys"] for r in runs),
        "text_ok": sum(r["text_ok"] for r in runs),
        "mean_seconds": round(sum(r["seconds"] for r in runs) / len(runs), 2),
        "peak_rss_gb": gb(mem.peak_rss),
        "peak_mps_driver_gb": gb(mem.peak_mps),
    }
    (out_dir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "runs"},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
