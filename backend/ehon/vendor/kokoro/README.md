# kokoro（取り込んだコード）

Kokoro-82M を動かすコードを、PyPI の kokoro パッケージから取り込んだもの。
kokoro のパッケージは日本語だけで使っても GPL-3.0 と LGPL-2.1 の部品を読み込むため、依存には入れない（`docs/licenses.md`）。

- 取得元: https://github.com/hexgrad/kokoro
- 版: 0.9.4（PyPI の `kokoro-0.9.4.tar.gz`）
- ライセンス: Apache License 2.0（`LICENSE` は上流の全文）

## 取り込んだファイル

`kokoro/model.py`、`kokoro/modules.py`、`kokoro/istftnet.py`、`kokoro/custom_stft.py`。
`pipeline.py` と `__main__.py` は取り込まない（英語用の部品を読み込むため）。読みを音素にする処理は `misaki[ja]` を直接使う（`ehon/models/tts_kokoro.py`）。

## 変更点

- `istftnet.py`: `from kokoro.custom_stft import CustomSTFT` を相対の import（`from .custom_stft import CustomSTFT`）にした。
- `model.py`: `from loguru import logger` を消し、標準の `logging` のロガー（`logging.getLogger(__name__)`）に置き換えた。
- `custom_stft.py`: 使われていない `from attr import attr` を消した。attrs は依存にないため。
- `__init__.py`: 上流のものは loguru の設定と `pipeline.py` の読み込みを含むので使わず、`__version__` と `KModel` だけを公開するものに書き直した。

ほかの整形や型注釈は足していない。上流との差を小さく保つため、ruff の整形と検査の対象から外している（リポジトリ直下の `ruff.toml`）。
