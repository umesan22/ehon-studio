"""Command line entry point.

python -m ehon serve --port 8765
python -m ehon story "<theme>" --age 3-5
"""

import argparse
import json
import sys
from typing import get_args

import uvicorn

from ehon.api.app import create_app
from ehon.config import Settings
from ehon.models.base import StoryEngine
from ehon.schemas import AgeRange, Book

HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ehon")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve = subparsers.add_parser("serve", help="Start the generation server")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    story = subparsers.add_parser("story", help="Plan a book and write its first page")
    story.add_argument("theme", help="Theme of the book, such as キツネの絵本")
    story.add_argument("--age", choices=get_args(AgeRange), default="3-5")
    return parser


def _story_engine() -> StoryEngine:
    if Settings().fake_models:
        from ehon.models.fakes import FakeStoryEngine

        return FakeStoryEngine()
    from ehon.models.story_local import LocalStoryEngine

    return LocalStoryEngine()


def run_story(theme: str, age_range: AgeRange) -> None:
    """Print the plan of a book and the text and image prompt of its first page."""
    engine = _story_engine()
    plan = engine.plan_book(theme, age_range)
    book = Book(
        id="cli",
        request_text=theme,
        age_range=age_range,
        character_sheet=plan.character_sheet,
        synopsis=plan.synopsis,
    )
    page = engine.write_page(book, 1, None)
    result = {"plan": plan.model_dump(), "page": page.model_dump()}
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if args.command == "serve":
        uvicorn.run(create_app(), host=HOST, port=args.port)
    elif args.command == "story":
        run_story(args.theme, args.age)


if __name__ == "__main__":
    main()
