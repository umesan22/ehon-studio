"""Command line entry point.

python -m ehon serve --port 8765
python -m ehon story "<theme>" --age 3-5
python -m ehon image "<prompt>" --style watercolor --out page.png
python -m ehon tts "<reading>" --engine kokoro --out page.wav
python -m ehon generate "<theme>" --age 3-5 --style watercolor --narration on
"""

import argparse
import json
import sys
from pathlib import Path
from typing import get_args

import uvicorn

from ehon.api.app import create_app
from ehon.config import Settings
from ehon.models.base import ImageEngine, StoryEngine, TTSEngine
from ehon.models.factory import get_engines
from ehon.pipeline.page import StageError, generate_page
from ehon.pipeline.progress import ProgressEvent
from ehon.schemas import DEFAULT_PAGE_COUNT, AgeRange, ArtStyle, Book
from ehon.storage.books import BookStore

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
TTS_ENGINES = ("kokoro",)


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
    tts = subparsers.add_parser("tts", help="Read a kana reading aloud into a wav")
    tts.add_argument("reading", help="Kana reading with a space before each word")
    tts.add_argument("--engine", choices=TTS_ENGINES, default="kokoro")
    tts.add_argument("--out", type=Path, required=True, help="wav file to write")
    generate = subparsers.add_parser("generate", help="Make a book and its first page")
    generate.add_argument("request_text", help="The book to make, such as キツネの絵本")
    generate.add_argument("--age", choices=get_args(AgeRange), default="3-5")
    generate.add_argument("--style", choices=get_args(ArtStyle), default="watercolor")
    generate.add_argument("--narration", choices=("on", "off"), default="on")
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


def _tts_engine(name: str) -> TTSEngine:
    if Settings().fake_models:
        from ehon.models.fakes import FakeTTSEngine

        return FakeTTSEngine()
    if name == "kokoro":
        from ehon.models.tts_kokoro import KokoroTTSEngine

        return KokoroTTSEngine()
    raise ValueError(f"unknown speech engine {name!r}")


def run_tts(reading: str, engine_name: str, out: Path) -> None:
    """Read ``reading`` into ``out``, printing each finished sentence to stderr."""

    def on_progress(done: int, total: int) -> None:
        sys.stderr.write(f"sentence {done}/{total}\n")

    path = _tts_engine(engine_name).synthesize(reading, out, on_progress)
    sys.stdout.write(f"{path}\n")


def run_image(prompt: str, style: ArtStyle, out: Path, seed: int, reference: Path | None) -> None:
    """Draw one landscape illustration to ``out``, printing each finished step to stderr."""

    def on_step(done: int, total: int) -> None:
        sys.stderr.write(f"step {done}/{total}\n")

    path = _image_engine().generate(prompt, style, reference, out, seed, on_step, "landscape")
    sys.stdout.write(f"{path}\n")


def run_story(theme: str, age_range: AgeRange) -> None:
    """Print the plan of a book and the text and image prompt of its first page."""
    engine = _story_engine()
    plan = engine.plan_book(theme, age_range, DEFAULT_PAGE_COUNT)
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


def format_event(event: ProgressEvent) -> str:
    """One line such as 絵を描いています 56%."""
    return f"{event.label} {event.overall_percent}%"


def run_generate(request_text: str, age_range: AgeRange, style: ArtStyle, narration: bool) -> None:
    """Make a book and its first page, printing each progress line and then the folder."""
    settings = Settings()
    store = BookStore(settings.data_dir)
    book = store.create(request_text, age_range, style, narration)
    last_line = ""

    def on_event(event: ProgressEvent) -> None:
        nonlocal last_line
        line = format_event(event)
        if line != last_line:
            sys.stdout.write(f"{line}\n")
            sys.stdout.flush()
            last_line = line

    try:
        generate_page(book.id, 1, store=store, engines=get_engines(settings), on_event=on_event)
    except StageError as error:
        sys.stderr.write(f"{error}\n")
        raise SystemExit(1) from error
    sys.stdout.write(f"{store.book_dir(book.id)}\n")


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if args.command == "serve":
        uvicorn.run(create_app(), host=HOST, port=args.port)
    elif args.command == "story":
        run_story(args.theme, args.age)
    elif args.command == "image":
        run_image(args.prompt, args.style, args.out, args.seed, args.reference)
    elif args.command == "tts":
        run_tts(args.reading, args.engine, args.out)
    elif args.command == "generate":
        run_generate(args.request_text, args.age, args.style, args.narration == "on")


if __name__ == "__main__":
    main()
