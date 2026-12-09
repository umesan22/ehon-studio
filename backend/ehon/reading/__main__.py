"""Command line entry point: python -m ehon.reading "<text>" [--dict <path>]."""

import argparse
import sys
from pathlib import Path

from ehon.reading.pipeline import generate_reading


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ehon.reading")
    parser.add_argument("text", help="Text of a page")
    parser.add_argument(
        "--dict",
        dest="dictionaries",
        type=Path,
        action="append",
        default=[],
        help="Dictionary file. Can be given more than once; later files win.",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    for path in args.dictionaries:
        if not path.is_file():
            parser.error(f"辞書のファイルが見つかりません: {path}")
    result = generate_reading(args.text, args.dictionaries)
    sys.stdout.write(result.model_dump_json(indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
