import pytest

from ehon.reading.normalize import normalize


def test_full_width_digits_become_half_width() -> None:
    assert normalize("１２０杯") == "120杯"


def test_full_width_alphabet_and_half_width_katakana() -> None:
    assert normalize("ＡＢＣのｶﾀｶﾅ") == "ABCのカタカナ"


def test_strips_surrounding_spaces() -> None:
    assert normalize("　 むかしむかし \n") == "むかしむかし"


@pytest.mark.parametrize(
    "text",
    [
        "そして…",
        "そして……",
        "そして...",
        "そして......",
        "そして・・・",
        "そして…・・・",
    ],
)
def test_ellipses_become_one(text: str) -> None:
    assert normalize(text) == "そして…"


def test_short_runs_of_dots_are_kept() -> None:
    text = "1.5ばい、1..2、ぽん・ぽん、ぽん・・ぽん"
    assert normalize(text) == text


@pytest.mark.parametrize("wave", ["～", "~", "〜", "∼"])
def test_wave_dash_becomes_one_form(wave: str) -> None:
    assert normalize(f"わあ{wave}い") == "わあ〜い"


def test_wavy_dash_is_kept() -> None:
    assert normalize("わあ〰い") == "わあ〰い"


def test_empty_text() -> None:
    assert normalize("  ") == ""
