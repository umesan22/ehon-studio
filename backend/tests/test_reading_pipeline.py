import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ehon.reading.__main__ import main
from ehon.reading.analyzer import Token, analyze, to_hiragana
from ehon.reading.dictionary import Segment
from ehon.reading.pipeline import ReadingResult, build_reading, generate_reading
from ehon.schemas import Ruby


def write_dictionary(path: Path, entries: list[dict[str, str]]) -> Path:
    path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def kogitsune_dict(tmp_path: Path) -> Path:
    return write_dictionary(tmp_path / "book.json", [{"surface": "子狐", "kana": "こぎつね"}])


def test_acceptance_example(kogitsune_dict: Path) -> None:
    result = generate_reading("子狐は120杯のラーメンを作った。", [kogitsune_dict])
    assert result.reading == "こぎつねは ひゃくにじゅっぱいの ラーメンを つくった。"
    assert result.ruby[:2] == [
        Ruby(surface="子狐", kana="こぎつね"),
        Ruby(surface="120杯", kana="ひゃくにじゅっぱい"),
    ]
    assert result.warnings == []


def test_without_dictionary_reads_with_analyzer() -> None:
    result = generate_reading("子狐は120杯のラーメンを作った。")
    assert result.reading == "こぎつねは ひゃくにじゅっぱいの ラーメンを つくった。"
    assert result.ruby[0] == Ruby(surface="子狐", kana="こぎつね")


@pytest.mark.parametrize(
    ("text", "reading"),
    [
        # Suffixes right after a dictionary word.
        ("子狐くんたちと子狐君", "こぎつねくんたちと こぎつねくん"),
        # A suffix right after a number.
        ("120杯目のラーメン", "ひゃくにじゅっぱいめの ラーメン"),
        # A prefix right before a number.
        ("第3回", "だいさんかい"),
        # A counter noun right after a number.
        ("100%うれしい", "ひゃくぱーせんと うれしい"),
        ("3メートル", "さんメートル"),
    ],
)
def test_words_next_to_segments_keep_context(kogitsune_dict: Path, text: str, reading: str) -> None:
    assert generate_reading(text, [kogitsune_dict]).reading == reading


@pytest.mark.parametrize(
    ("text", "reading"),
    [
        ("1年生", "いちねんせい"),
        ("1年生まで", "いちねんせいまで"),
        ("1年生かな", "いちねんせいかな"),
        ("1年生になった", "いちねんせいに なった"),
        ("3時間目", "さんじかんめ"),
        ("3人組", "さんにんぐみ"),
        ("3人組になる", "さんにんぐみに なる"),
        ("2人組", "ふたりぐみ"),
        ("2年間", "にねんかん"),
        ("4時間", "よじかん"),
        ("9時間", "くじかん"),
        # A verb after the number keeps the one character counter.
        ("2000年生まれ", "にせんねん うまれ"),
        ("100年生きたねこ", "ひゃくねん いきた ねこ"),
        ("千年生きた木", "せんねん いきた き"),
        ("3年生えなかった", "さんねん はえなかった"),
        ("3人組んだ", "さんにん くんだ"),
        ("1年間違えた", "いちねん まちがえた"),
        # 違う after 年間 or 時間 keeps the long counter.
        ("3年間違う場所にいた", "さんねんかん ちがう ばしょに いた"),
        ("2時間違う", "にじかん ちがう"),
        # Single character counters read as before.
        ("3時", "さんじ"),
        ("1年", "いちねん"),
        ("3人", "さんにん"),
    ],
)
def test_long_counters_after_number(text: str, reading: str) -> None:
    assert generate_reading(text).reading == reading


@pytest.mark.parametrize(
    ("text", "reading"),
    [
        # The analyzer reads 人組 and 一時間 as one word across the number's end.
        ("3人組んで踊る", "さんにん くんで おどる"),
        ("一時間違えた", "いちじ まちがえた"),
    ],
)
def test_word_across_number_end_is_read_again(text: str, reading: str) -> None:
    assert generate_reading(text).reading == reading


def test_later_dictionary_wins(tmp_path: Path, kogitsune_dict: Path) -> None:
    other = write_dictionary(tmp_path / "other.json", [{"surface": "子狐", "kana": "こんちゃん"}])
    result = generate_reading("子狐が来た。", [kogitsune_dict, other])
    assert result.reading.startswith("こんちゃんが")


def test_text_is_normalized_first() -> None:
    result = generate_reading("　１２０杯のラーメン　")
    assert result.reading == "ひゃくにじゅっぱいの ラーメン"
    assert result.ruby == [Ruby(surface="120杯", kana="ひゃくにじゅっぱい")]


def test_no_space_at_start_or_after_symbols() -> None:
    result = generate_reading("「一緒に遊ぼう」と、タヌキが言った。")
    assert result.reading == "「いっしょに あそぼう」と、タヌキが いった。"


def test_space_before_each_content_word() -> None:
    # 連体詞 この, 名詞 本, 副詞 とても, 形容詞 面白い, 接続詞 でも, 感動詞 ああ.
    result = generate_reading("この本はとても面白い。でも、ああ眠い。")
    assert result.reading == "この ほんは とても おもしろい。でも、ああ ねむい。"


@pytest.mark.parametrize(
    ("text", "reading"),
    [
        ("わたしはこれをたべた。", "わたしは これを たべた。"),
        ("とてもきれいな花。", "とても きれいな はな。"),
    ],
)
def test_space_before_pronoun_and_na_adjective(text: str, reading: str) -> None:
    assert generate_reading(text).reading == reading


def test_prefix_stays_joined_to_word() -> None:
    result = generate_reading("おじいさんとおばあさん")
    assert result.reading == "おじいさんと おばあさん"


def test_katakana_words_stay_katakana() -> None:
    result = generate_reading("ドンドンとラーメン")
    assert result.reading == "ドンドンと ラーメン"


def test_katakana_parts_of_compound_stay_katakana() -> None:
    result = generate_reading("アメリカ人とラーメン屋")
    assert result.reading == "アメリカじんと ラーメンや"
    assert result.ruby[0] == Ruby(surface="アメリカ人", kana="アメリカじん")


def test_ruby_has_only_parts_with_kanji_or_digits() -> None:
    result = generate_reading("ねこが3匹、木の上で寝た。")
    assert result.ruby == [
        Ruby(surface="3匹", kana="さんびき"),
        Ruby(surface="木", kana="き"),
        Ruby(surface="上", kana="うえ"),
        Ruby(surface="寝", kana="ね"),
    ]


def test_ruby_skips_words_without_reading() -> None:
    result = generate_reading("髙橋さん")
    assert result.reading == "髙橋さん"
    assert result.ruby == []


def test_generate_reading_from_many_threads() -> None:
    workers = 8
    barrier = threading.Barrier(workers)

    def run(_: int) -> str:
        barrier.wait(timeout=10)
        return generate_reading("子狐は120杯のラーメンを作った。").reading

    with ThreadPoolExecutor(max_workers=workers) as pool:
        readings = list(pool.map(run, range(workers * 4)))
    assert set(readings) == {"こぎつねは ひゃくにじゅっぱいの ラーメンを つくった。"}


def test_empty_text() -> None:
    assert generate_reading("   ") == ReadingResult(reading="")


def test_analyze_keeps_segments_with_reading() -> None:
    tokens = analyze([Segment("子狐", "こぎつね", "dict"), Segment("は走る")])
    assert tokens[0] == Token("子狐", "こぎつね", "名詞")
    assert [t.surface for t in tokens[1:]] == ["は", "走る"]
    assert tokens[2].kana == "はしる"


def test_build_reading_skips_space_after_symbol() -> None:
    tokens = [Token("「", "「", "補助記号"), Token("木", "き", "名詞"), Token("木", "き", "名詞")]
    assert build_reading(tokens) == "「き き"


def test_to_hiragana() -> None:
    assert to_hiragana("ヴァイオリン・ラーメン") == "ゔぁいおりん・らーめん"


def test_command_prints_json(kogitsune_dict: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(["子狐は120杯のラーメンを作った。", "--dict", str(kogitsune_dict)])
    output = json.loads(capsys.readouterr().out)
    assert output["reading"] == "こぎつねは ひゃくにじゅっぱいの ラーメンを つくった。"
    assert output["ruby"][0] == {"surface": "子狐", "kana": "こぎつね"}
    assert output["warnings"] == []


def test_command_rejects_missing_dictionary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(SystemExit) as exc:
        main(["本", "--dict", str(missing)])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert f"辞書のファイルが見つかりません: {missing}" in err
    assert "Traceback" not in err
