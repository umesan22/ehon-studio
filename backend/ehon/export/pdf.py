"""Make a PDF of a finished book: a cover, then one A4 sheet per page.

Each page is its picture with text (page_NNN_text.png) as it is. The sheet is
A4, landscape for a wide picture and portrait for a tall one, and the picture
fills it inside the margins without changing its aspect ratio.
"""

import io
from pathlib import Path

from PIL import Image, ImageDraw

from ehon.schemas import Book
from ehon.textlayer.layout import break_lines
from ehon.textlayer.render import TEXT_COLOR, text_font

DPI = 150
# A4 in millimeters, long side first.
A4_MM = (297, 210)
MARGIN_MM = 10
JPEG_QUALITY = 90

TITLE_MAX_FONT_SIZE = 96
TITLE_MIN_FONT_SIZE = 48
TITLE_FONT_SIZE_STEP = 4
TITLE_MAX_LINES = 2
TITLE_LINE_HEIGHT = 1.4
# Space between the title and the picture, as a share of the font size.
TITLE_GAP = 0.6
ELLIPSIS = "…"


class BookNotReadyError(ValueError):
    """The book has no pages, or a page that is not done or has no picture with text."""


def _px(mm: float) -> int:
    return round(mm / 25.4 * DPI)


def _sheet_size(landscape: bool) -> tuple[int, int]:
    long_side, short_side = _px(A4_MM[0]), _px(A4_MM[1])
    return (long_side, short_side) if landscape else (short_side, long_side)


def _open_rgb(path: Path) -> Image.Image:
    with Image.open(path) as image:
        image.load()
        if image.mode == "RGB":
            return image.copy()
        rgba = image.convert("RGBA")
    background = Image.new("RGB", rgba.size, "white")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def _paste_fitted(sheet: Image.Image, image: Image.Image, box: tuple[int, int, int, int]) -> None:
    """Scale image to the largest size inside box, keeping its aspect ratio, and center it."""
    left, top, right, bottom = box
    scale = min((right - left) / image.width, (bottom - top) / image.height)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    resized = image.resize(size, Image.Resampling.LANCZOS)
    x = left + (right - left - size[0]) // 2
    y = top + (bottom - top - size[1]) // 2
    sheet.paste(resized, (x, y))


def _shorten(text: str, max_width: int, font_size: int) -> str:
    """text cut at the end so that it with an ellipsis fits max_width."""
    font = text_font(font_size)
    while text and font.getlength(text + ELLIPSIS) > max_width:
        text = text[:-1]
    return text + ELLIPSIS


def _title_lines(title: str, max_width: int) -> tuple[int, list[str]]:
    """The largest font size whose lines fit max_width in TITLE_MAX_LINES, and the lines.

    When even the smallest size needs more lines, the title is cut to
    TITLE_MAX_LINES lines and the last one ends with an ellipsis. A line that is
    still too wide, such as a long run of punctuation that break_lines does not
    break, is cut with an ellipsis too. So the cover always keeps room for the picture.
    """
    size = TITLE_MAX_FONT_SIZE
    while True:
        font = text_font(size)
        lines = break_lines(title, [], max_width, font.getlength)
        texts = [title[line.start : line.end] for line in lines]
        fits = all(font.getlength(text) <= max_width for text in texts)
        if (fits and len(texts) <= TITLE_MAX_LINES) or size <= TITLE_MIN_FONT_SIZE:
            break
        size -= TITLE_FONT_SIZE_STEP
    if len(texts) > TITLE_MAX_LINES:
        texts = texts[:TITLE_MAX_LINES]
        texts[-1] = _shorten(texts[-1], max_width, size)
    return size, [
        text if font.getlength(text) <= max_width else _shorten(text, max_width, size)
        for text in texts
    ]


def _check_ready(book: Book, folder: Path) -> list[Path]:
    """The pictures with text of every page in page order. Raises BookNotReadyError."""
    if not book.pages:
        raise BookNotReadyError("ページがありません")
    paths: list[Path] = []
    for page in sorted(book.pages, key=lambda p: p.index):
        if page.status != "done" or page.image_with_text is None:
            raise BookNotReadyError(f"{page.index} ページ目ができていません")
        path = folder / page.image_with_text
        if not path.is_file():
            raise BookNotReadyError(f"{page.index} ページ目の絵がありません")
        paths.append(path)
    return paths


def _cover(book: Book, picture: Path | None, size: tuple[int, int]) -> Image.Image:
    """The title at the top and the picture of the main character under it."""
    sheet = Image.new("RGB", size, "white")
    margin = _px(MARGIN_MM)
    left, right = margin, size[0] - margin
    top, bottom = margin, size[1] - margin

    title = (book.title or book.request_text).strip()
    if title:
        font_size, lines = _title_lines(title, right - left)
        font = text_font(font_size)
        line_height = font_size * TITLE_LINE_HEIGHT
        draw = ImageDraw.Draw(sheet)
        for i, text in enumerate(lines):
            middle = top + line_height * (i + 0.5)
            draw.text((size[0] / 2, middle), text, font=font, fill=TEXT_COLOR, anchor="mm")
        top += round(line_height * len(lines) + font_size * TITLE_GAP)

    if picture is not None:
        _paste_fitted(sheet, _open_rgb(picture), (left, top, right, bottom))
    return sheet


def _cover_picture(book: Book, folder: Path) -> Path | None:
    """reference.png, or the picture without text of the first page when it is missing."""
    names = [book.reference_image, min(book.pages, key=lambda p: p.index).image]
    for name in names:
        if name is not None and (folder / name).is_file():
            return folder / name
    return None


def build_book_pdf(book: Book, folder: Path) -> bytes:
    """Return a PDF of the book in folder: a cover, then each page's picture with text.

    Raises BookNotReadyError when the book has no pages, or a page that is not
    done or whose picture with text is missing.
    """
    pages = _check_ready(book, folder)
    pictures = [_open_rgb(path) for path in pages]
    first = pictures[0]
    size = _sheet_size(landscape=first.width >= first.height)
    margin = _px(MARGIN_MM)
    inside = (margin, margin, size[0] - margin, size[1] - margin)

    sheets = [_cover(book, _cover_picture(book, folder), size)]
    for picture in pictures:
        sheet = Image.new("RGB", size, "white")
        _paste_fitted(sheet, picture, inside)
        sheets.append(sheet)

    out = io.BytesIO()
    sheets[0].save(
        out,
        "PDF",
        save_all=True,
        append_images=sheets[1:],
        resolution=float(DPI),
        quality=JPEG_QUALITY,
        title=book.title or book.request_text,
    )
    return out.getvalue()
