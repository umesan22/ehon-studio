"""Command line entry point.

python -m ehon serve --port 8765
python -m ehon story "<theme>" --age 3-5
python -m ehon image "<prompt>" --style watercolor --out page.png
"""

import argparse
import json
import sys
from pathlib import Path
from typing import get_args

import uvicorn

from ehon.api.app import create_app
from ehon.config import Settings
from ehon.models.base import ImageEngine, StoryEngine
from ehon.schemas import AgeRange, ArtStyle, Book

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
    image = subparsers.add_parser("image", help="Draw one illustration")
    image.add_argument("prompt", help="What to draw, in English")
    image.add_argument("--style", choices=get_args(ArtStyle), default="watercolor")
    image.add_argument("--out", type=Path, required=True, help="PNG file to write")
    image.add_argument("--seed", type=int, default=0)
    image.add_argument("--reference", type=Path, help="Picture of the main character")
    return parser


def _story_engine() -> StoryEngine:
    if Settings().fake_models:
        from ehon.models.fakes import FakeStoryEngine

        return FakeStoryEngine()
    from ehon.models.story_local import LocalStoryEngine

    return LocalStoryEngine()


def _image_engine() -> ImageEngine:
    if Settings().fake_models:
        from ehon.models.fakes import FakeImageEngine

        return FakeImageEngine()
    from ehon.models.image_flux import FluxImageEngine

    return FluxImageEngine()


def run_image(prompt: str, style: ArtStyle, out: Path, seed: int, reference: Path | None) -> None:
    """Draw one illustration to ``out``, printing each finished step to stderr."""

    def on_step(done: int, total: int) -> None:
        sys.stderr.write(f"step {done}/{total}\n")

    path = _image_engine().generate(prompt, style, reference, out, seed, on_step)
    sys.stdout.write(f"{path}\n")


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
    elif args.command == "image":
        run_image(args.prompt, args.style, args.out, args.seed, args.reference)


if __name__ == "__main__":
    main()
