"""Instructions given to the story LLM."""

import json
import re
from collections.abc import Sequence

from ehon.models.age_rules import AGE_RULES
from ehon.schemas import AgeRange, Book

IMAGE_PROMPT_SUFFIX = (
    "anatomically correct body, correct number of legs, "
    "empty space at the bottom, no text, no letters"
)
PLAN_MARKS = 3
# Kinds and colors of the marks of the main character. The app picks them for each
# book, because the model draws the same marks (a red hat) whatever the prompt says.
# They name no thing, so the model still thinks up the marks.
MARK_KINDS: tuple[str, ...] = ("体の模様", "体の形", "持ち物", "身に着ける物", "顔のまわりの特徴")
MARK_COLORS: tuple[str, ...] = (
    "紫",
    "水色",
    "黄緑",
    "オレンジ",
    "ピンク",
    "黄色",
    "紺",
    "白",
    "金色",
    "赤",
)
# Kinds of the sound of the name of an animal main character, picked for each book
# for the same reason. They give no name, so the model still thinks one up.
NAME_STYLES: tuple[str, ...] = (
    "同じ音を2回くり返す",
    "最後をのばす音にする",
    "食べ物やお菓子からとる",
    "見た目の色や形からとる",
    "動きやしぐさからとる",
)

# Rules on how a page text is written. The pauses of the narration depend on
# onomatopoeia and dialogue being separated by "。".
# 0 to 2 years: the page is built on onomatopoeia, so it gets an example.
_ONOMATOPOEIA_RULE_0_2 = (
    "- 擬音は地の文と句点「。」で区切り、ひとまとまりの文にする。"
    "擬音が続くときは読点でつなぎ、擬音を1つだけで1文にしない"
    "（例: 「きょうは あめ。ぽつぽつ、ざあざあ。」）。"
)
# 3 years and up: no example, so the model does not lean on onomatopoeia.
_ONOMATOPOEIA_RULE = (
    "- 擬音は使わなくてよい。使うときは1ページに1つまでにし、地の文と句点「。」で区切る。"
)
_COMMON_STYLE_RULES = [
    "- 会話文は「」で囲み、「」の直前で地の文を句点で終える"
    "（例: 「きつねが いいました。「いっしょに あそぼう。」」）。",
    "- 文は「〜した。」「〜です。」のように言い切る。「うたの こえ。」のように名詞で止めない。",
    "- 助詞の前に空白を入れない（「きつね は」ではなく「きつねは」）。",
    "- 1ページの中で、だれが何をして、何が起きたかが分かる文にする。",
]


def _word_rules(age_range: AgeRange) -> list[str]:
    """Rules on the words, for the page text and for the title, name and synopsis.

    No example words are given, because the model leans on the words of examples.
    """
    return [
        f"- 言葉は、{AGE_RULES[age_range].label}の子がふだんの会話で使う、やさしい言葉だけを使う。"
        "むずかしい言葉、古い言葉、書き言葉、意味のあいまいなたとえは使わない。",
        "- ない言葉を作らない。知っている言葉の形を変えない。",
    ]


def text_style_rules(age_range: AgeRange) -> str:
    """Rules on how a page text of ``age_range`` is written."""
    onomatopoeia = _ONOMATOPOEIA_RULE_0_2 if age_range == "0-2" else _ONOMATOPOEIA_RULE
    return "\n".join([onomatopoeia, *_COMMON_STYLE_RULES, *_word_rules(age_range)])


# For 0 to 5 years the model writes ordinary Japanese and the app turns it into
# kana afterwards (pipeline/page.py and pipeline/book.py), because a small model
# writes broken sentences when it has to write in kana only.
_KANJI_KANA_SCRIPT = (
    "ふつうの漢字かなまじりの文で書く。かなへの書き換えはアプリが行う。アルファベットは使わない。"
)
# What is told of AGE_RULES[...].script for 0 to 5 years. The kana part of it
# ("ひらがなのみ", "ひらがなとカタカナ") is the saved text, not what the model writes.
_KANA_AGE_SCRIPTS: dict[AgeRange, str] = {
    "0-2": f"擬音やくり返しを中心にする。{_KANJI_KANA_SCRIPT}",
    "3-5": _KANJI_KANA_SCRIPT,
}
_FURIGANA_NOTE = "ふりがなはアプリが付けるので、本文にかっこ書きの読みを書かない。"

_IMAGE_RULES = f"""\
- 英語で書く。
- 主人公の設定にある目印を大げさに入れ、どのページでも同じ目印を使う。
- 背景を必ず書く。そのページの場所（森、家の中、川べりなど）と、時間や天気が分かるものを入れる。\
主人公だけの絵にしない。
- 登場する動物や人は、種類ごとに数を書く（"one fox", "two rabbits"）。\
同じ主人公を1枚の中に2回描かせない。
- 主人公の姿勢は1つだけ書く（立つ、すわる、走るなど）。1枚の中に2つの動きを書かない。
- 主人公が動物のときは、設定にある足の数としっぽの数をそのまま書く。
- 絵の中に文字を描かせない。末尾は必ず「{IMAGE_PROMPT_SUFFIX}」で終える。"""


def _script_rule(age_range: AgeRange) -> str:
    if age_range in _KANA_AGE_SCRIPTS:
        return _KANA_AGE_SCRIPTS[age_range]
    return f"{AGE_RULES[age_range].script}。{_FURIGANA_NOTE}"


def _length_rule(age_range: AgeRange) -> str:
    rule = AGE_RULES[age_range]
    if rule.min_sentences == rule.max_sentences:
        sentences = f"{rule.max_sentences}文"
    else:
        sentences = f"{rule.min_sentences}〜{rule.max_sentences}文"
    return f"{sentences}、{rule.max_chars}文字まで（空白は数えない）。"


def page_system_prompt(age_range: AgeRange) -> str:
    """System instruction for writing one page."""
    rule = AGE_RULES[age_range]
    return f"""あなたは子ども向けの絵本作家です。指示された絵本の1ページ分を作ります。

出力は次の形の JSON だけにします。説明や前置き、コードブロックの記号は書きません。
{{"text": "ページの本文", "image_prompt": "挿絵のための英語の指示文"}}

本文（text）の決まり:
- 対象年齢は{rule.label}。{_length_rule(age_range)}
- 文字の使い方: {_script_rule(age_range)}
{text_style_rules(age_range)}

挿絵の指示文（image_prompt）の決まり:
{_IMAGE_RULES}"""


def page_user_prompt(book: Book, page_index: int) -> str:
    """User message for writing page ``page_index`` of ``book``.

    The text of the pages of ``book`` before ``page_index`` is given too, so the
    story goes on from them.
    """
    rule = AGE_RULES[book.age_range]
    character = book.character_sheet or "なし（自由に決めてよい）"
    synopsis = book.synopsis or "なし"
    earlier = [p for p in book.pages if p.index < page_index and p.text]
    story_so_far = "\n".join(f"{p.index}ページ目: {p.text}" for p in earlier) or "なし"
    page = f"{page_index}ページ目"
    if page_index == book.page_count:
        page += "（最後のページ。このページで話を終える）"
    return f"""テーマ: {book.request_text}
対象年齢: {rule.label}
主人公: {character}
絵本のあらすじ:
{synopsis}
これまでのページの本文:
{story_so_far}
書くページ: {page}"""


def scene_system_prompt() -> str:
    """System instruction for writing only the image prompt of a page whose text is given."""
    return f"""あなたは子ども向けの絵本の挿絵を考えます。
指示された絵本の1ページ分の挿絵の指示文を作ります。

出力は次の形の JSON だけにします。説明や前置き、コードブロックの記号は書きません。
{{"image_prompt": "挿絵のための英語の指示文"}}

挿絵の指示文（image_prompt）の決まり:
- そのページの本文に書かれた場面を描く。本文にないことは足さない。
{_IMAGE_RULES}"""


def _synopsis_line(synopsis: str, page_index: int) -> str:
    """Line ``page_index`` of a synopsis of "N. ..." lines, without its page number."""
    lines = synopsis.split("\n") if synopsis else []
    if not 1 <= page_index <= len(lines):
        return ""
    return re.sub(r"^\d+\.\s?", "", lines[page_index - 1]).strip()


def scene_user_prompt(book: Book, page_index: int) -> str:
    """User message for writing the image prompt of page ``page_index`` of ``book``.

    The page must be in ``book.pages``: its text is what the picture shows.
    """
    rule = AGE_RULES[book.age_range]
    character = book.character_sheet or "なし（自由に決めてよい）"
    page = next(p for p in book.pages if p.index == page_index)
    line = _synopsis_line(book.synopsis, page_index) or "なし"
    return f"""テーマ: {book.request_text}
対象年齢: {rule.label}
主人公: {character}
このページのあらすじ: {line}
このページの本文: {page.text}
描くページ: {page_index}ページ目"""


def _character_rules(age_range: AgeRange, written: str) -> list[str]:
    """Rules on the title, the name and the look of the main character of a plan.

    ``written`` names what the model writes in Japanese, such as "題名と名前".
    """
    rule = AGE_RULES[age_range]
    return [
        f"- 対象年齢は{rule.label}。{written}は、この年齢の子が読める言葉で書く。"
        f"文字の使い方: {_script_rule(age_range)}",
        *_word_rules(age_range),
        "- 主人公の名前は、その動物や人物に合う、呼びやすい名前にする。"
        "主人公が動物や生き物、物のときは、人の名前にせず、"
        "ペットにつけるような短くてかわいい名前にし、依頼にある名前の響きに従う。"
        "主人公が人のときは、人らしい名前にする。"
        "ほかの動物の鳴き声（「にゃ」「わん」など）を名前に入れない。",
        "- appearance は主人公がどんな姿かを英語の短い句で書く。"
        "動物のときは、足の数としっぽの数も書く"
        '（例: "a small orange fox with four legs and one tail"）。'
        "人や物のときは、足の数を書かない。",
        f"- marks は、どのページの挿絵でも主人公だと分かる見た目の目印を{PLAN_MARKS}つ、"
        "英語の短い句で書く。marks は、この絵本の依頼と主人公に合わせて、"
        "この絵本のために新しく考える。色、形、模様、持ち物、体の特徴などから、"
        "種類の違うものを選ぶ。どれも大げさで目立つものにする。"
        "依頼にある目印の種類の順に1つずつ作り、いちばん目立つ色をどれか1つ以上に使う。",
    ]


def _character_shape() -> dict[str, object]:
    return {
        "title": "題名",
        "name": "主人公の名前",
        "appearance": "主人公の見た目（英語）",
        "marks": [f"目印{i}（英語）" for i in range(1, PLAN_MARKS + 1)],
    }


def plan_system_prompt(age_range: AgeRange, page_count: int) -> str:
    """System instruction for planning a whole book of ``page_count`` pages."""
    shape = json.dumps(
        {
            **_character_shape(),
            "synopsis": [f"{i}ページ目のあらすじ" for i in range(1, page_count + 1)],
        },
        ensure_ascii=False,
    )
    rules = "\n".join(
        [
            *_character_rules(age_range, "題名と名前とあらすじ"),
            f"- synopsis は{page_count}つ。1ページに1つ、そのページで何が起きるかを1文で書く。",
            "- 始まり、出来事、終わりのある話にする。"
            f"最後の{page_count}ページ目で話を終える（結末にする）。"
            "話の途中で終わらせたり、続きがあるように終わらせたりしない。",
        ]
    )
    role = (
        "あなたは子ども向けの絵本作家です。"
        f"依頼をもとに、{page_count}ページの絵本の設定を決めます。"
    )
    return f"""{role}
依頼が一言だけでも、足りない設定は自分で決めます。

出力は次の形の JSON だけにします。説明や前置き、コードブロックの記号は書きません。
{shape}

決まり:
{rules}"""


def synopsis_plan_system_prompt(age_range: AgeRange) -> str:
    """System instruction for deciding the title and the main character from a synopsis."""
    shape = json.dumps(_character_shape(), ensure_ascii=False)
    rules = "\n".join(
        [
            *_character_rules(age_range, "題名と名前"),
            "- 主人公は、あらすじの中心になる人物や動物にする。"
            "あらすじに主人公の名前があるときは、その名前にする。",
            "- 題名は、あらすじの話に合うものにする。",
            "- 依頼に「このまま使う」とある題名や名前は、そのまま書く。",
        ]
    )
    return f"""あなたは子ども向けの絵本作家です。
あらすじが決まっている絵本の、題名と主人公を決めます。

出力は次の形の JSON だけにします。説明や前置き、コードブロックの記号は書きません。
{shape}

決まり:
{rules}"""


REFERENCE_PROMPT_SUFFIX = (
    "full body, standing, front view, anatomically correct body, correct number of legs, "
    "plain white background, no text, no letters"
)


def reference_prompt(character_sheet: str) -> str:
    """Prompt of the reference picture of the main character, from the character sheet.

    The character sheet is "name: look", with the look in English. Only the look is
    used. A sheet without ": " is used whole as the look.
    """
    _, colon, look = character_sheet.partition(": ")
    if not colon:
        look = character_sheet
    return f"{look.strip()}, {REFERENCE_PROMPT_SUFFIX}"


def plan_user_prompt(
    request_text: str,
    age_range: AgeRange,
    mark_kinds: Sequence[str],
    mark_color: str,
    name_style: str,
) -> str:
    """User message for planning a book from the request.

    ``mark_kinds`` (one for each mark, in order) and ``mark_color`` are what the
    marks of the main character are made from. ``name_style`` is the sound of the
    name when the main character is not a person.
    """
    ordinals = "、".join(f"{i}つ目は{kind}" for i, kind in enumerate(mark_kinds, start=1))
    return (
        f"依頼: {request_text}\n対象年齢: {AGE_RULES[age_range].label}\n"
        f"目印の種類: {ordinals}。いちばん目立つ色は{mark_color}。\n"
        f"名前の響き（主人公が動物や生き物、物のとき）: {name_style}。"
    )


def synopsis_plan_user_prompt(
    synopsis: str,
    age_range: AgeRange,
    title: str,
    name: str,
    mark_kinds: Sequence[str],
    mark_color: str,
    name_style: str,
) -> str:
    """User message for deciding the title and the main character from ``synopsis``.

    A ``title`` or ``name`` that is not empty is given to be used as it is. The
    other arguments are as in plan_user_prompt.
    """
    ordinals = "、".join(f"{i}つ目は{kind}" for i, kind in enumerate(mark_kinds, start=1))
    lines = [f"あらすじ:\n{synopsis}", f"対象年齢: {AGE_RULES[age_range].label}"]
    if title:
        lines.append(f"題名: {title}（このまま使う）")
    if name:
        lines.append(f"主人公の名前: {name}（このまま使う）")
    lines.append(f"目印の種類: {ordinals}。いちばん目立つ色は{mark_color}。")
    if not name:
        lines.append(f"名前の響き（主人公が動物や生き物、物のとき）: {name_style}。")
    return "\n".join(lines)


RESOLVER_SYSTEM_PROMPT = """あなたは日本語の読み方を判断します。
文の中の語の読み方を、候補の中から1つ選びます。
選んだ読み方のひらがなだけを答えます。説明や記号は書きません。"""


def resolver_user_prompt(word: str, sentence: str, candidates: list[str]) -> str:
    """User message asking which reading of ``word`` fits ``sentence``."""
    return f"文: {sentence}\n語: {word}\n候補: {'、'.join(candidates)}"


def retry_user_prompt(user_prompt: str, previous_output: str, reason: str) -> str:
    """User message asking again after an output that could not be used."""
    return f"""{user_prompt}

前の答え:
{previous_output}

前の答えは使えません。理由: {reason}
決まりを守って、JSON だけを出力し直してください。"""
