import re
from pathlib import Path

import pytest
from PIL import Image

from ehon.export.pdf import (
    ELLIPSIS,
    MARGIN_MM,
    TITLE_MAX_LINES,
    BookNotReadyError,
    _px,
    _sheet_size,
    _title_lines,
    build_book_pdf,
)
from ehon.schemas import Book, Page, PageStatus
from ehon.textlayer.render import text_font

# A4 in points, long side first.
A4_PT = (841.89, 595.28)


def save_picture(path: Path, size: tuple[int, int], mode: str = "RGB") -> str:
    Image.new(mode, size, "skyblue").save(path)
    return path.name


def done_page(folder: Path, index: int, size: tuple[int, int] = (1024, 768)) -> Page:
    image = save_picture(folder / f"page_{index:03d}.png", size)
    with_text = save_picture(folder / f"page_{index:03d}_text.png", size)
    return Page(index=index, text="きつね", image=image, image_with_text=with_text, status="done")


def make_book(pages: list[Page], title: str = "", reference_image: str | None = None) -> Book:
    return Book(
        id="abcd1234",
        request_text="キツネの絵本",
        pages=pages,
        title=title,
        reference_image=reference_image,
    )


def media_boxes(pdf: bytes) -> list[tuple[float, float]]:
    return [
        (float(w), float(h)) for w, h in re.findall(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", pdf)
    ]


def page_count(pdf: bytes) -> int:
    match = re.search(rb"/Count (\d+)", pdf)
    assert match is not None
    return int(match.group(1))


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the files Image.open opens, in order."""
    names: list[str] = []
    original = Image.open

    # pdf.py opens each file with a path only.
    def spy(path: Path) -> Image.Image:
        names.append(path.name)
        return original(path)

    monkeypatch.setattr(Image, "open", spy)
    return names


def assert_a4(box: tuple[float, float], landscape: bool) -> None:
    expected = A4_PT if landscape else A4_PT[::-1]
    assert box == pytest.approx(expected, abs=1.0)


def test_pdf_has_a_cover_and_one_sheet_per_page(tmp_path: Path) -> None:
    pages = [done_page(tmp_path, i) for i in (1, 2, 3)]
    reference = save_picture(tmp_path / "reference.png", (1024, 768))
    book = make_book(pages, title="きつねの さんぽ", reference_image=reference)

    pdf = build_book_pdf(book, tmp_path)

    assert pdf.startswith(b"%PDF")
    assert page_count(pdf) == 4
    boxes = media_boxes(pdf)
    assert len(boxes) == 4
    for box in boxes:
        assert_a4(box, landscape=True)


def test_tall_pictures_make_portrait_sheets(tmp_path: Path) -> None:
    book = make_book([done_page(tmp_path, 1, (768, 1024))])

    boxes = media_boxes(build_book_pdf(book, tmp_path))

    assert len(boxes) == 2
    for box in boxes:
        assert_a4(box, landscape=False)


def test_pages_are_put_in_page_order(tmp_path: Path, opened: list[str]) -> None:
    pages = [done_page(tmp_path, i) for i in (2, 1, 3)]

    build_book_pdf(make_book(pages), tmp_path)

    assert opened[:3] == ["page_001_text.png", "page_002_text.png", "page_003_text.png"]


def test_cover_uses_the_reference_picture(tmp_path: Path, opened: list[str]) -> None:
    pages = [done_page(tmp_path, i) for i in (1, 2)]
    reference = save_picture(tmp_path / "reference.png", (1024, 768))

    build_book_pdf(make_book(pages, reference_image=reference), tmp_path)

    assert "reference.png" in opened
    assert "page_001.png" not in opened


def test_cover_uses_the_first_picture_without_a_reference(
    tmp_path: Path, opened: list[str]
) -> None:
    pages = [done_page(tmp_path, i) for i in (1, 2)]

    pdf = build_book_pdf(make_book(pages, reference_image="reference.png"), tmp_path)

    assert "page_001.png" in opened
    assert page_count(pdf) == 3


def test_book_without_title_or_cover_picture_still_has_a_cover(tmp_path: Path) -> None:
    page = done_page(tmp_path, 1)
    page.image = None
    book = Book(id="abcd1234", request_text="  ", pages=[page])

    assert page_count(build_book_pdf(book, tmp_path)) == 2


def test_very_long_title_is_cut_with_an_ellipsis() -> None:
    max_width = 1600
    size, lines = _title_lines("ながい" * 200, max_width)

    assert len(lines) <= TITLE_MAX_LINES
    assert all(text_font(size).getlength(line) <= max_width for line in lines)
    assert lines[-1].endswith(ELLIPSIS)


@pytest.mark.parametrize("landscape", [True, False])
def test_long_run_of_punctuation_fits_the_width(landscape: bool) -> None:
    max_width = _sheet_size(landscape)[0] - 2 * _px(MARGIN_MM)
    size, lines = _title_lines("。" * 500, max_width)

    assert 1 <= len(lines) <= TITLE_MAX_LINES
    assert all(text_font(size).getlength(line) <= max_width for line in lines)


def test_title_that_fits_in_two_lines_is_not_cut() -> None:
    title = "きつねの さんぽ " * 6
    size, lines = _title_lines(title, 1600)

    assert 1 <= len(lines) <= TITLE_MAX_LINES
    assert not any(line.endswith(ELLIPSIS) for line in lines)
    assert "".join(lines).replace(" ", "") == title.replace(" ", "")


def test_long_title_leaves_room_for_the_cover_picture(tmp_path: Path) -> None:
    book = make_book([done_page(tmp_path, 1)], title="ながい" * 200)

    assert page_count(build_book_pdf(book, tmp_path)) == 2


def test_transparent_pictures_are_put_on_white(tmp_path: Path) -> None:
    page = done_page(tmp_path, 1)
    save_picture(tmp_path / "page_001_text.png", (1024, 768), mode="RGBA")

    assert page_count(build_book_pdf(make_book([page]), tmp_path)) == 2


def test_book_without_pages_is_not_ready(tmp_path: Path) -> None:
    with pytest.raises(BookNotReadyError):
        build_book_pdf(make_book([]), tmp_path)


@pytest.mark.parametrize("status", ["pending", "running", "failed"])
def test_book_with_a_page_that_is_not_done_is_not_ready(tmp_path: Path, status: PageStatus) -> None:
    second = done_page(tmp_path, 2)
    second.status = status
    book = make_book([done_page(tmp_path, 1), second])

    with pytest.raises(BookNotReadyError):
        build_book_pdf(book, tmp_path)


def test_book_with_a_missing_picture_is_not_ready(tmp_path: Path) -> None:
    page = done_page(tmp_path, 1)
    (tmp_path / "page_001_text.png").unlink()

    with pytest.raises(BookNotReadyError):
        build_book_pdf(make_book([page]), tmp_path)


def test_page_without_a_picture_with_text_is_not_ready(tmp_path: Path) -> None:
    page = done_page(tmp_path, 1)
    page.image_with_text = None

    with pytest.raises(BookNotReadyError):
        build_book_pdf(make_book([page]), tmp_path)
