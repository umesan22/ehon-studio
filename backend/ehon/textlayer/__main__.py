"""Command line entry point.

python -m ehon.textlayer <image> "<text>" [--ruby] [--position bottom|top] --out <path>
"""

import argparse
import sys
from pathlib import Path

from ehon.reading.pipeline import generate_reading
from ehon.textlayer.render import render_text_layer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ehon.textlayer")
    parser.add_argument("image", type=Path, help="Picture without text")
    parser.add_argument("text", help="Text of a page")
    parser.add_argument(
        "--ruby", action="store_true", help="Draw furigana made by reading generation"
    )
    parser.add_argument("--position", choices=["bottom", "top"], default="bottom")
    parser.add_argument("--out", type=Path, required=True, help="Picture with text to write")
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.image.is_file():
        parser.error(f"画像のファイルが見つかりません: {args.image}")
    ruby = generate_reading(args.text).ruby if args.ruby else []
    try:
        out = render_text_layer(
            args.image, args.text, ruby, args.out, position=args.position, show_ruby=args.ruby
        )
    except ValueError as error:
        parser.error(str(error))
    sys.stdout.write(f"{out}\n")


if __name__ == "__main__":
    main()
