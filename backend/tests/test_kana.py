from ehon.reading.kana import has_kanji, kana_lines, kana_text, space_words, to_kana
from ehon.schemas import Ruby


def test_kanji_and_digits_are_replaced_with_their_furigana() -> None:
    ruby = [Ruby(surface="森", kana="もり"), Ruby(surface="3", kana="さん")]

    assert to_kana("森に りんごが 3こ。", ruby, False) == "もりに りんごが さんこ。"


def test_the_same_word_twice_is_replaced_in_order() -> None:
    ruby = [Ruby(surface="上", kana="うえ"), Ruby(surface="上", kana="かみ")]

    assert to_kana("上の 上。", ruby, False) == "うえの かみ。"


def test_a_surface_before_the_previous_one_is_not_replaced_again() -> None:
    ruby = [Ruby(surface="花", kana="はな"), Ruby(surface="森", kana="もり")]

    assert to_kana("森の 花。", ruby, False) == "森の はな。"


def test_hiragana_only_turns_katakana_into_hiragana() -> None:
    ruby = [Ruby(surface="食べ", kana="たべ")]

    assert to_kana("パンを 食べた。", ruby, True) == "ぱんを たべた。"
    assert to_kana("パンを 食べた。", ruby, False) == "パンを たべた。"


def test_a_full_width_digit_matches_its_furigana() -> None:
    assert to_kana("りんごが ３こ。", [Ruby(surface="3", kana="さん")], False) == (
        "りんごが さんこ。"
    )


def test_spaces_go_at_word_breaks_next_to_kanji() -> None:
    assert space_words("まるが 森に入りました。") == "まるが 森に 入りました。"
    # No space after a prefix, after a symbol or between words without kanji.
    assert space_words("。お花をみつけた。") == "。お花をみつけた。"
    assert space_words("花みつけた。") == "花 みつけた。"
    assert space_words("きつねがはしった。") == "きつねがはしった。"


def test_kana_text_writes_the_example_of_the_issue() -> None:
    text = "まるが 森に入りました。お花を みつけました。"

    assert kana_text(text, "3-5") == "まるが もりに はいりました。おはなを みつけました。"
    assert kana_text("パンが 3こ。", "0-2") == "ぱんが さんこ。"
    assert kana_text(text, "6-8") == text


def test_kana_lines_keeps_the_page_numbers() -> None:
    synopsis = "1. まるが森に入る。\n2. 花を見つけた。"

    assert kana_lines(synopsis, "3-5") == "1. まるが もりに はいる。\n2. はなを みつけた。"


def test_has_kanji() -> None:
    assert has_kanji("龘が いた。")
    assert not has_kanji("きつねが いた。")
