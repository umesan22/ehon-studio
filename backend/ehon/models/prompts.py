"""Instructions given to the story LLM."""

import json

from ehon.models.age_rules import AGE_RULES
from ehon.schemas import AgeRange, Book

IMAGE_PROMPT_SUFFIX = "empty space at the bottom, no text, no letters"
PLAN_PAGES = 5
PLAN_MARKS = 3

# Rules on how a page text is written. The pauses of the narration depend on
# onomatopoeia and dialogue being separated by "。".
TEXT_STYLE_RULES = "\n".join(
    [
        "- 擬音は地の文と句点「。」で区切り、ひとまとまりの文にする。"
        "擬音が続くときは読点でつなぎ、擬音を1つだけで1文にしない"
        "（例: 「きょうは あめ。ぽつぽつ、ざあざあ。」）。",
        "- 会話文は「」で囲み、「」の直前で地の文を句点で終える"
        "（例: 「きつねが いいました。「いっしょに あそぼう。」」）。",
        "- 文は「〜した。」「〜です。」のように言い切る。「うたの こえ。」のように名詞で止めない。",
        "- 助詞の前に空白を入れない（「きつね は」ではなく「きつねは」）。",
        "- 1ページの中で、だれが何をして、何が起きたかが分かる文にする。",
    ]
)

_NO_KANJI_SCRIPT = "漢字、数字、アルファベットは使わない。"
_FURIGANA_NOTE = "ふりがなはアプリが付けるので、本文にかっこ書きの読みを書かない。"

_IMAGE_RULES = f"""\
- 英語で書く。
- 主人公の服の色や帽子などの目印を大げさに入れ、どのページでも同じ目印を使う。
- 絵の中に文字を描かせない。末尾は必ず「{IMAGE_PROMPT_SUFFIX}」で終える。"""


def _script_rule(age_range: AgeRange) -> str:
    rule = AGE_RULES[age_range]
    if age_range in ("0-2", "3-5"):
        return f"{rule.script}。{_NO_KANJI_SCRIPT}"
    return f"{rule.script}。{_FURIGANA_NOTE}"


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
{TEXT_STYLE_RULES}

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
    return f"""テーマ: {book.request_text}
対象年齢: {rule.label}
主人公: {character}
絵本のあらすじ:
{synopsis}
これまでのページの本文:
{story_so_far}
書くページ: {page_index}ページ目"""


def plan_system_prompt(age_range: AgeRange) -> str:
    """System instruction for planning a whole book."""
    rule = AGE_RULES[age_range]
    shape = json.dumps(
        {
            "title": "題名",
            "name": "主人公の名前",
            "appearance": "主人公の見た目（英語）",
            "marks": [f"目印{i}（英語）" for i in range(1, PLAN_MARKS + 1)],
            "synopsis": [f"{i}ページ目のあらすじ" for i in range(1, PLAN_PAGES + 1)],
        },
        ensure_ascii=False,
    )
    rules = "\n".join(
        [
            f"- 対象年齢は{rule.label}。題名と名前とあらすじは、この年齢の子が読める言葉で書く。"
            f"文字の使い方: {_script_rule(age_range)}",
            '- appearance は主人公がどんな姿かを英語の短い句で書く（例: "a small orange fox"）。',
            f"- marks は、どのページの挿絵でも主人公だと分かる見た目の目印を{PLAN_MARKS}つ、"
            "英語の短い句で書く。服や帽子の色など、大げさで目立つものにする"
            '（例: "a big bright green scarf"）。',
            f"- synopsis は{PLAN_PAGES}つ。1ページに1つ、そのページで何が起きるかを1文で書く。"
            "始まり、出来事、終わりのある話にする。",
        ]
    )
    role = (
        "あなたは子ども向けの絵本作家です。"
        f"依頼をもとに、{PLAN_PAGES}ページの絵本の設定を決めます。"
    )
    return f"""{role}
依頼が一言だけでも、足りない設定は自分で決めます。

出力は次の形の JSON だけにします。説明や前置き、コードブロックの記号は書きません。
{shape}

決まり:
{rules}"""


def plan_user_prompt(request_text: str, age_range: AgeRange) -> str:
    """User message for planning a book from the request."""
    return f"依頼: {request_text}\n対象年齢: {AGE_RULES[age_range].label}"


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
