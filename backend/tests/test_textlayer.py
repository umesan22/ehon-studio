from pathlib import Path
from typing import Literal

import pytest
from PIL import Image, ImageChops

from ehon.reading.pipeline import generate_reading
from ehon.schemas import Ruby
from ehon.textlayer.__main__ import main
from ehon.textlayer.layout import (
    MAX_BAND_RATIO,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    NO_LINE_START,
    SIDE_MARGIN,
    SPACES,
    RubySpan,
    TextDoesNotFitError,
    break_lines,
    fit,
    locate_ruby,
)
from ehon.textlayer.render import RUBY_FONT_PATH, TEXT_FONT_PATH, measure_text, render_text_layer

SHORT_TEXT = "むかしむかし、ある山のおくに、健二という小さなきつねが住んでいました。"
SHORT_RUBY = [
    Ruby(surface="山", kana="やま"),
    Ruby(surface="健二", kana="けんじ"),
    Ruby(surface="小さな", kana="ちいさな"),
    Ruby(surface="住ん", kana="すん"),
]
LONG_TEXT = (
    "むかしむかし、ある山のおくに、健二という小さなきつねが住んでいました。"
    "健二は毎朝、森の泉まで水をくみに行きます。ある日、泉のそばで、羽をけがした"
    "青い鳥を見つけました。健二はそっと鳥をだきあげ、家までつれて帰りました。"
    "それから三日のあいだ、健二は木の実をあつめ、鳥にたべさせました。四日目の朝、"
    "鳥は元気になって空へとびたち、くるりと一回まわって、ありがとうと歌いました。"
    "健二はいつまでも手をふって、鳥を見おくりました。"
)


def make_image(path: Path, size: tuple[int, int] = (1024, 1024), mode: str = "RGB") -> Path:
    image = Image.new(mode, size)
    image.putdata(
        [
            ((x * 7) % 256, (y * 3) % 256, (x + y) % 256, 255)[: len(mode)]
            for y in range(size[1])
            for x in range(size[0])
        ]
    )
    image.save(path)
    return path


def band_rows(source: Path, out: Path) -> tuple[int, int]:
    """First and last row that differ between source and out."""
    with Image.open(source) as a, Image.open(out) as b:
        box = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()
    assert box is not None
    return box[1], box[3]


def char_width(text: str, size: int) -> float:
    return float(len(text) * size)


def test_fonts_and_license_are_bundled() -> None:
    assert TEXT_FONT_PATH.is_file()
    assert RUBY_FONT_PATH.is_file()
    license_text = (TEXT_FONT_PATH.parent / "OFL.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE Version 1.1" in license_text


def test_output_has_same_size_and_source_is_unchanged(tmp_path: Path) -> None:
    source = make_image(tmp_path / "page_001.png", (1024, 768))
    before = source.read_bytes()
    out = render_text_layer(source, SHORT_TEXT, SHORT_RUBY, tmp_path / "page_001_text.png")
    assert out == tmp_path / "page_001_text.png"
    assert source.read_bytes() == before
    with Image.open(out) as image:
        assert image.size == (1024, 768)


@pytest.mark.parametrize("position", ["bottom", "top"])
def test_pixels_outside_band_are_unchanged(
    tmp_path: Path, position: Literal["bottom", "top"]
) -> None:
    source = make_image(tmp_path / "in.png")
    out = render_text_layer(source, SHORT_TEXT, SHORT_RUBY, tmp_path / "out.png", position=position)
    band_height = round(1024 * 0.25)
    with Image.open(source) as a, Image.open(out) as b:
        if position == "bottom":
            box = (0, 0, 1024, 1024 - band_height)
        else:
            box = (0, band_height, 1024, 1024)
        assert ImageChops.difference(a.crop(box), b.crop(box)).getbbox() is None
        # The band itself covers the whole width and changed.
        band = (
            (0, 1024 - band_height, 1024, 1024)
            if position == "bottom"
            else (0, 0, 1024, band_height)
        )
        assert ImageChops.difference(a.crop(band), b.crop(band)).getbbox() is not None
    top, bottom = band_rows(source, out)
    if position == "bottom":
        assert top >= 1024 - band_height
    else:
        assert bottom <= band_height


def test_band_is_70_percent_white(tmp_path: Path) -> None:
    source = tmp_path / "black.png"
    Image.new("RGB", (400, 400), (0, 0, 0)).save(source)
    out = render_text_layer(source, "", [], tmp_path / "out.png")
    with Image.open(out) as image:
        assert image.getpixel((0, 399)) == (178, 178, 178)
        assert image.getpixel((0, 299)) == (0, 0, 0)
        assert image.getpixel((0, 300)) == (178, 178, 178)


@pytest.mark.parametrize("size", [(1024, 1024), (1024, 768)])
@pytest.mark.parametrize("show_ruby", [True, False])
def test_200_characters_fit_in_band(tmp_path: Path, size: tuple[int, int], show_ruby: bool) -> None:
    # Real and fake pictures are 1024x768 (image_flux.WIDTH/HEIGHT, fakes.FAKE_IMAGE_SIZE).
    width, height = size
    text = LONG_TEXT[:200]
    assert len(text) == 200
    source = make_image(tmp_path / "in.png", size)
    layout = fit(text, locate_ruby(text, SHORT_RUBY), width, height, show_ruby, measure_text)
    assert MIN_FONT_SIZE <= layout.font_size <= MAX_FONT_SIZE
    assert layout.band_height <= height * MAX_BAND_RATIO
    assert "".join(text[line.start : line.end] for line in layout.lines) == text
    for line in layout.lines:
        assert (
            measure_text(text[line.start : line.end], layout.font_size) <= width - 2 * SIDE_MARGIN
        )
    out = render_text_layer(source, text, SHORT_RUBY, tmp_path / "out.png", show_ruby=show_ruby)
    top, _ = band_rows(source, out)
    assert top >= height - layout.band_height


WAKACHI_TEXT = (
    "むかし むかし、ある ところに 小さな きつねが すんで いました。"
    "きつねは まいあさ 森の 泉まで 水を くみに いきます。"
)


@pytest.mark.parametrize("space", [" ", "\u3000"])
def test_lines_do_not_start_or_end_with_spaces(space: str) -> None:
    text = WAKACHI_TEXT.replace(" ", space)
    layout = fit(text, [], 1024, 1024, True, measure_text)
    assert len(layout.lines) > 1
    for line in layout.lines:
        assert text[line.start] not in SPACES
        assert text[line.end - 1] not in SPACES
    joined = "".join(text[line.start : line.end] for line in layout.lines)
    assert [c for c in joined if c not in SPACES] == [c for c in text if c not in SPACES]


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_line_break_in_text_starts_new_line(newline: str) -> None:
    text = f"むかしむかし。{newline}ある山に、きつねがいました。{newline}{newline}おわり"
    lines = [text[line.start : line.end] for line in break_lines(text, [], 900, len)]
    assert lines == ["むかしむかし。", "ある山に、きつねがいました。", "おわり"]


def test_line_break_counts_toward_band_height() -> None:
    one = fit("むかしむかし。ある山に", [], 1024, 1024, False, measure_text)
    two = fit("むかしむかし。\nある山に", [], 1024, 1024, False, measure_text)
    assert len(one.lines) == 1
    assert len(two.lines) == 2


def test_render_with_line_break_keeps_ruby_on_its_word(tmp_path: Path) -> None:
    text = "むかしむかし。\nある山に、きつねがいました。"
    ruby = [Ruby(surface="山", kana="やま")]
    spans = locate_ruby(text, ruby)
    assert spans == [RubySpan(10, 11, "やま")]
    layout = fit(text, spans, 1024, 768, True, measure_text)
    assert [text[line.start : line.end] for line in layout.lines] == [
        "むかしむかし。",
        "ある山に、きつねがいました。",
    ]
    source = make_image(tmp_path / "in.png", (1024, 768))
    out = render_text_layer(source, text, ruby, tmp_path / "out.png")
    with Image.open(out) as image:
        assert image.size == (1024, 768)


def test_short_text_uses_largest_size() -> None:
    layout = fit("むかしむかし", [], 1024, 1024, True, measure_text)
    assert layout.font_size == MAX_FONT_SIZE
    assert layout.band_height == 256
    assert layout.ruby_size == round(MAX_FONT_SIZE * 0.45)
    assert layout.line_height == pytest.approx(MAX_FONT_SIZE * 1.9)
    assert fit("むかしむかし", [], 1024, 1024, False, measure_text).line_height == pytest.approx(
        MAX_FONT_SIZE * 1.5
    )


def test_size_shrinks_in_steps_of_2_before_band_grows() -> None:
    sizes = [fit("あ" * n, [], 1024, 1024, True, char_width).font_size for n in (20, 60, 90)]
    assert sizes[0] == MAX_FONT_SIZE
    assert all(size % 2 == 0 for size in sizes)
    assert sizes == sorted(sizes, reverse=True)
    # At 25% four lines of 24px with furigana fit; more text widens the band.
    grown = fit("あ" * 250, [], 1024, 1024, True, char_width)
    assert grown.font_size == MIN_FONT_SIZE
    assert 256 < grown.band_height <= 409


def test_text_too_long_raises() -> None:
    with pytest.raises(TextDoesNotFitError):
        fit("あ" * 1000, [], 1024, 1024, True, char_width)


def test_breaks_between_phrases() -> None:
    text = "わたしはきょうがっこうへいきます"
    lines = break_lines(text, [], 9, lambda s: float(len(s)))
    # BudouX phrases: わたしは / きょうがっこうへ / いきます
    assert [text[line.start : line.end] for line in lines] == [
        "わたしは",
        "きょうがっこうへ",
        "いきます",
    ]


def test_punctuation_never_starts_a_line() -> None:
    text = "あいうえおかきくけこ。さしすせそ、たちつてと"
    # Breaking between characters, a width of 10 would put 。 at a line start.
    lines = break_lines(text, [], 10, lambda s: float(len(s)))
    for line in lines[1:]:
        assert text[line.start] not in NO_LINE_START
    assert "".join(text[line.start : line.end] for line in lines) == text


def test_word_with_ruby_is_not_split() -> None:
    text = "あいうえお健二かきくけこ"
    spans = [RubySpan(start=5, end=7, kana="けんじ")]
    lines = break_lines(text, spans, 6, lambda s: float(len(s)))
    assert len(lines) > 1
    # 健二 (text[5:7]) sits whole in exactly one line.
    assert sum(1 for line in lines if line.start <= 5 and line.end >= 7) == 1
    assert "".join(text[line.start : line.end] for line in lines) == text


def test_locate_ruby_skips_okurigana_and_missing_words() -> None:
    text = "山へ行って、作った。"
    spans = locate_ruby(
        text,
        [
            Ruby(surface="山", kana="やま"),
            Ruby(surface="海", kana="うみ"),
            Ruby(surface="作っ", kana="つくっ"),
        ],
    )
    assert spans == [RubySpan(0, 1, "やま"), RubySpan(6, 7, "つく")]


def test_locate_ruby_finds_words_written_in_full_width() -> None:
    text = "3びきのこぶたは、１２月に100円のりんごを買いました。"
    spans = locate_ruby(text, generate_reading(text).ruby)
    month = text.index("１２月")
    assert RubySpan(month, month + 3, "じゅうにがつ") in spans
    assert text == "3びきのこぶたは、１２月に100円のりんごを買いました。"


def test_locate_ruby_skips_kana_only_words() -> None:
    text = "きつねが山にいました。"
    spans = locate_ruby(
        text, [Ruby(surface="きつね", kana="きつね"), Ruby(surface="山", kana="やま")]
    )
    assert spans == [RubySpan(4, 5, "やま")]


def test_ruby_is_drawn_only_when_shown(tmp_path: Path) -> None:
    source = make_image(tmp_path / "in.png")
    with_ruby = render_text_layer(
        source, "山", [Ruby(surface="山", kana="やま")], tmp_path / "a.png"
    )
    no_ruby = render_text_layer(
        source, "山", [Ruby(surface="山", kana="やま")], tmp_path / "b.png", show_ruby=False
    )
    with Image.open(with_ruby) as a, Image.open(no_ruby) as b:
        assert ImageChops.difference(a, b).getbbox() is not None


def test_keeps_alpha_channel(tmp_path: Path) -> None:
    source = make_image(tmp_path / "in.png", (300, 300), "RGBA")
    out = render_text_layer(source, "あ", [], tmp_path / "out.png")
    with Image.open(out) as image:
        assert image.mode == "RGBA"


def test_refuses_to_overwrite_source(tmp_path: Path) -> None:
    source = make_image(tmp_path / "in.png", (200, 200))
    with pytest.raises(ValueError):
        render_text_layer(source, "あ", [], source)


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = make_image(tmp_path / "in.png", (512, 512))
    out = tmp_path / "out.png"
    main([str(source), "健二は山へ行きました。", "--ruby", "--out", str(out)])
    assert capsys.readouterr().out.strip() == str(out)
    with Image.open(out) as image:
        assert image.size == (512, 512)


def test_command_line_missing_image(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main([str(tmp_path / "none.png"), "本文", "--out", str(tmp_path / "out.png")])
