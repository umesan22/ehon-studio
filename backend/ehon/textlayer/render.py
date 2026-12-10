"""Draw a page's text and furigana on a translucent band over the picture."""

from functools import cache
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont

from ehon.schemas import Ruby
from ehon.textlayer.layout import SIDE_MARGIN, Layout, RubySpan, fit, locate_ruby

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
TEXT_FONT_PATH = FONT_DIR / "MPLUSRounded1c-Bold.ttf"
RUBY_FONT_PATH = FONT_DIR / "MPLUSRounded1c-Regular.ttf"

TEXT_COLOR = "#222222"
BAND_COLOR = (255, 255, 255)
BAND_OPACITY = 0.7


@cache
def text_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(TEXT_FONT_PATH, size)


@cache
def ruby_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(RUBY_FONT_PATH, size)


def measure_text(text: str, size: int) -> float:
    return text_font(size).getlength(text)


def _draw_text(
    band: Image.Image, text: str, spans: list[RubySpan], layout: Layout, show_ruby: bool
) -> None:
    draw = ImageDraw.Draw(band)
    body = text_font(layout.font_size)
    small = ruby_font(layout.ruby_size)
    block_top = (band.height - len(layout.lines) * layout.line_height) / 2
    for i, line in enumerate(layout.lines):
        line_top = block_top + i * layout.line_height
        line_text = text[line.start : line.end]
        x = (band.width - body.getlength(line_text)) / 2
        if show_ruby:
            content = layout.ruby_size + layout.font_size
            ruby_middle = line_top + (layout.line_height - content) / 2 + layout.ruby_size / 2
            text_middle = ruby_middle + layout.ruby_size / 2 + layout.font_size / 2
        else:
            text_middle = line_top + layout.line_height / 2
        draw.text((x, text_middle), line_text, font=body, fill=TEXT_COLOR, anchor="lm")
        if not show_ruby:
            continue
        for span in spans:
            if span.start < line.start or span.end > line.end:
                continue
            left = x + body.getlength(text[line.start : span.start])
            center = left + body.getlength(text[span.start : span.end]) / 2
            half = small.getlength(span.kana) / 2
            # Long furigana must not run past the side margins.
            center = min(max(center, SIDE_MARGIN + half), band.width - SIDE_MARGIN - half)
            draw.text((center, ruby_middle), span.kana, font=small, fill=TEXT_COLOR, anchor="mm")


def render_text_layer(
    image: Path,
    text: str,
    ruby: list[Ruby],
    out: Path,
    position: Literal["bottom", "top"] = "bottom",
    show_ruby: bool = True,
) -> Path:
    """Write a copy of image with text on a white band at the bottom or top.

    The source image is left as it is. Only pixels inside the band change, and
    the output has the same size as the source.
    """
    if out.resolve() == image.resolve():
        raise ValueError("出力先が元の画像と同じです。元の画像は書き換えません")
    text = text.strip()
    with Image.open(image) as source:
        source.load()
        picture = source.convert("RGBA" if "A" in source.getbands() else "RGB")
    spans = locate_ruby(text, ruby) if show_ruby else []
    layout = fit(text, spans, picture.width, picture.height, show_ruby, measure_text)

    top = 0 if position == "top" else picture.height - layout.band_height
    box = (0, top, picture.width, top + layout.band_height)
    band = picture.crop(box).convert("RGBA")
    overlay = Image.new("RGBA", band.size, (*BAND_COLOR, round(255 * BAND_OPACITY)))
    band = Image.alpha_composite(band, overlay)
    _draw_text(band, text, spans, layout, show_ruby)
    picture.paste(band.convert(picture.mode), box)

    out.parent.mkdir(parents=True, exist_ok=True)
    picture.save(out)
    return out
