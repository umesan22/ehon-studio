# ehon-studio のライセンス

このアプリと、アプリに入っている部品のライセンスの一覧です。
場所は、Mac では `ehon-studio.app/Contents/` から、Windows ではインストール先のフォルダからの位置で書いています。

| 部品 | ライセンス | ライセンスの文書 |
| --- | --- | --- |
| ehon-studio（このアプリ） | MIT | `Resources/licenses/LICENSE`（Windows は `resources/licenses/LICENSE`） |
| Electron | MIT | Mac は `Resources/LICENSE.electron.txt`、Windows は `LICENSE.electron.txt` |
| Chromium の部品（Electron に入っているもの） | BSD-3-Clause を中心に多数 | Mac は `Resources/LICENSES.chromium.html`、Windows は `LICENSES.chromium.html` |
| FFmpeg（Electron に入っているもの） | LGPL-2.1 を含む | `Resources/licenses/LGPL-2.1.txt`（Windows は `resources/licenses/LGPL-2.1.txt`）。下の「FFmpeg」を見てください |
| uv | MIT または Apache 2.0（MIT を選ぶ） | `Resources/licenses/uv-LICENSE-MIT.txt`（Windows は `resources/licenses/uv-LICENSE-MIT.txt`） |
| 画面の部品（React、React Router など） | MIT | `Resources/licenses/frontend-licenses.txt`（Windows は `resources/licenses/frontend-licenses.txt`） |
| kokoro から取り込んだコード | Apache 2.0 | `Resources/backend/ehon/vendor/kokoro/LICENSE`（Windows は `resources/backend/ehon/vendor/kokoro/LICENSE`） |
| M PLUS Rounded 1c（フォント） | SIL Open Font License 1.1 | `Resources/backend/ehon/assets/fonts/OFL.txt`（Windows は `resources/backend/ehon/assets/fonts/OFL.txt`） |

## FFmpeg

Electron は、動画と音声の再生に FFmpeg を使います。FFmpeg は LGPL-2.1 を含むライセンスで配布されていて、このアプリでは別のファイルのまま入っています。このファイルは差し替えられます。

- Mac: `Frameworks/Electron Framework.framework/Versions/A/Libraries/libffmpeg.dylib`
- Windows: `ffmpeg.dll`

Electron が使う FFmpeg のソースは、Chromium のリポジトリで公開されています。

https://chromium.googlesource.com/chromium/third_party/ffmpeg/

## 初回の起動でダウンロードするもの

Python の本体、Python の部品、画像・文章・音声のモデルは、アプリには入っていません。初回の起動のときに、利用者の PC が Python の配布元、PyPI、Hugging Face から直接ダウンロードします。それぞれのライセンスは、それぞれの配布元に従います。
