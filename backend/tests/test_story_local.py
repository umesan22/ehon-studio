import json
import random
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest

from ehon import __main__ as cli
from ehon.models import prompts, story_local
from ehon.models.age_rules import AGE_RULES, count_chars
from ehon.models.manager import ModelManager
from ehon.models.story_local import (
    PAGE_EXTRA_OUTPUT_CHARS,
    PLAN_OUTPUT_CHARS,
    PLAN_OUTPUT_CHARS_PER_PAGE,
    LocalStoryEngine,
    StoryError,
    extract_json,
    finish_image_prompt,
)
from ehon.reading import kana as reading_kana
from ehon.reading.llm_resolver import LLMResolver
from ehon.schemas import AgeRange, Book, Page

SUFFIX = (
    "anatomically correct body, correct number of legs, "
    "empty space at the bottom, no text, no letters"
)
REFERENCE_SUFFIX = (
    "full body, standing, front view, anatomically correct body, correct number of legs, "
    "plain white background, no text, no letters"
)


@dataclass
class Call:
    prompt: str
    max_new_tokens: int
    system: str


@dataclass
class ScriptedLLM:
    """Stands in for generate_text: returns the outputs in order and records the calls."""

    outputs: list[str]
    calls: list[Call] = field(default_factory=list)

    def __call__(
        self,
        prompt: str,
        max_new_tokens: int,
        on_token: Callable[[str], None] | None,
        system: str,
    ) -> str:
        self.calls.append(Call(prompt, max_new_tokens, system))
        output = self.outputs.pop(0)
        if on_token is not None:
            for piece in (output[i : i + 10] for i in range(0, len(output), 10)):
                on_token(piece)
        return output


def page_json(text: str, image_prompt: str = "A small red fox with a big blue hat") -> str:
    return json.dumps({"text": text, "image_prompt": image_prompt}, ensure_ascii=False)


def make_engine(outputs: list[str]) -> tuple[LocalStoryEngine, ScriptedLLM]:
    llm = ScriptedLLM(outputs)
    return LocalStoryEngine(manager=ModelManager(keep_loaded=False), generate_text=llm), llm


def make_book(age_range: str = "3-5") -> Book:
    return Book.model_validate(
        {
            "id": "0123abcd",
            "request_text": "キツネの絵本",
            "age_range": age_range,
            "character_sheet": "コン: a small orange fox, with a big green scarf",
            "synopsis": "1. コンが もりで どんぐりを みつける。",
        }
    )


def test_write_page_with_valid_json() -> None:
    engine, llm = make_engine([page_json("きつねの コンは どんぐりを みつけました。")])
    progress: list[tuple[int, int]] = []

    draft = engine.write_page(make_book(), 1, lambda done, total: progress.append((done, total)))

    assert draft.text == "きつねの コンは どんぐりを みつけました。"
    assert draft.image_prompt == f"A small red fox with a big blue hat, {SUFFIX}"
    assert len(llm.calls) == 1
    assert llm.calls[0].system == prompts.page_system_prompt("3-5")
    assert "キツネの絵本" in llm.calls[0].prompt
    assert "a big green scarf" in llm.calls[0].prompt
    assert "1ページ目" in llm.calls[0].prompt

    total = AGE_RULES["3-5"].max_chars + PAGE_EXTRA_OUTPUT_CHARS
    assert progress[0] == (10, total)
    assert progress[-1] == (total, total)
    assert [done for done, _ in progress] == sorted(done for done, _ in progress)


def test_write_page_progress_does_not_go_back_on_retry() -> None:
    engine, llm = make_engine(["x" * 25, page_json("コンは はしりました。")])
    progress: list[tuple[int, int]] = []

    engine.write_page(make_book(), 1, lambda done, total: progress.append((done, total)))

    assert len(llm.calls) == 2
    done_values = [done for done, _ in progress]
    assert done_values[:3] == [10, 20, 25]
    assert done_values[3] == 35
    assert done_values == sorted(done_values)


def test_write_page_retries_once_after_invalid_json() -> None:
    engine, llm = make_engine(
        [
            "きつねの コンは どんぐりを みつけました。",
            "```json\n" + page_json("コンは わらいました。") + "\n```",
        ]
    )

    draft = engine.write_page(make_book(), 1, None)

    assert draft.text == "コンは わらいました。"
    assert len(llm.calls) == 2
    retry = llm.calls[1].prompt
    assert retry.startswith(llm.calls[0].prompt)
    assert "JSON の形が正しくない" in retry
    assert "きつねの コンは どんぐりを みつけました。" in retry
    assert llm.calls[1].system == llm.calls[0].system


def test_write_page_retries_once_when_text_is_too_long() -> None:
    too_long = "あ" * 51
    engine, llm = make_engine([page_json(too_long), page_json("コンは はしりました。")])

    draft = engine.write_page(make_book(), 1, None)

    assert draft.text == "コンは はしりました。"
    assert len(llm.calls) == 2
    assert "51文字" in llm.calls[1].prompt
    assert "50文字" in llm.calls[1].prompt


def test_write_page_does_not_count_spaces() -> None:
    text = "あ " * 50
    engine, llm = make_engine([page_json(text)])

    draft = engine.write_page(make_book(), 1, None)

    assert draft.text == text.strip()
    assert len(llm.calls) == 1


def test_write_page_fails_after_two_unusable_outputs() -> None:
    engine, llm = make_engine(["not json", page_json("あ" * 101)])

    with pytest.raises(StoryError, match="上限"):
        engine.write_page(make_book(), 1, None)
    assert len(llm.calls) == 2


def test_write_page_retries_when_the_text_has_the_alphabet() -> None:
    engine, llm = make_engine(
        [page_json("コンは ABCを うたった。"), page_json("コンは うたった。")]
    )

    draft = engine.write_page(make_book(), 1, None)

    assert draft.text == "コンは うたった。"
    assert len(llm.calls) == 2
    assert "本文にアルファベットがある。アルファベットは使わない" in llm.calls[1].prompt


def test_write_page_fails_when_the_alphabet_stays() -> None:
    engine, llm = make_engine([page_json("コンは ABCを うたった。"), page_json("ｋｏｎは ねた。")])

    with pytest.raises(StoryError, match="アルファベット"):
        engine.write_page(make_book(), 1, None)
    assert len(llm.calls) == 2


def test_write_page_for_6_and_up_allows_the_alphabet() -> None:
    engine, llm = make_engine([page_json("コンは ABCを うたった。")])

    assert engine.write_page(make_book("6-8"), 1, None).text == "コンは ABCを うたった。"
    assert len(llm.calls) == 1


def test_write_page_for_0_to_2_retries_without_a_repeated_word() -> None:
    engine, llm = make_engine([page_json("あめが ふった。"), page_json("あめが ぽつぽつ。")])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert draft.text == "あめが ぽつぽつ。"
    assert len(llm.calls) == 2
    assert "擬音やくり返しの語がない。「ぽつぽつ」のような擬音を入れる" in llm.calls[1].prompt


def test_write_page_for_0_to_2_accepts_a_repeated_katakana_word() -> None:
    engine, llm = make_engine([page_json("いぬが ワンワン。")])

    assert engine.write_page(make_book("0-2"), 1, None).text == "いぬが ワンワン。"
    assert len(llm.calls) == 1


def test_write_page_for_0_to_2_uses_the_last_output_without_a_repeated_word() -> None:
    engine, llm = make_engine([page_json("あめが ふった。"), page_json("かさを さした。")])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert draft.text == "かさを さした。"
    assert len(llm.calls) == 2


def test_write_page_for_0_to_2_uses_the_first_output_when_the_last_has_the_alphabet() -> None:
    engine, llm = make_engine([page_json("あめが ふった。"), page_json("ABCが ぽつぽつ。")])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert draft.text == "あめが ふった。"
    assert len(llm.calls) == 2


def test_write_page_for_0_to_2_uses_the_first_output_when_the_last_is_far_too_long() -> None:
    engine, llm = make_engine([page_json("あめが ふった。"), page_json("ぽつぽつ" * 11)])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert draft.text == "あめが ふった。"
    assert len(llm.calls) == 2


def test_write_page_for_0_to_2_uses_the_first_output_within_the_limit() -> None:
    engine, llm = make_engine([page_json("あめが ふった。"), page_json("ぽつぽつ" * 6)])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert draft.text == "あめが ふった。"
    assert len(llm.calls) == 2


def test_write_page_for_0_to_2_uses_the_first_output_when_the_last_is_invalid() -> None:
    first = "ぽつぽつ" * 6
    engine, llm = make_engine([page_json(first), "not json"])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert count_chars(first) == 24
    assert draft.text == first
    assert len(llm.calls) == 2


def test_write_page_for_0_to_2_fails_when_both_outputs_have_the_alphabet() -> None:
    engine, llm = make_engine([page_json("ABCが ぽつぽつ。"), page_json("ｘが ころころ。")])

    with pytest.raises(StoryError, match="本文にアルファベットがある。アルファベットは使わない"):
        engine.write_page(make_book("0-2"), 1, None)
    assert len(llm.calls) == 2


def test_write_page_for_0_to_2_uses_the_retry_within_the_limit() -> None:
    first = "ぽつぽつ" * 5 + "あ"
    engine, llm = make_engine([page_json(first), page_json("ぽつぽつ あめが ふった。")])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert count_chars(first) == 21
    assert draft.text == "ぽつぽつ あめが ふった。"
    assert len(llm.calls) == 2
    assert "本文が21文字あり、上限の20文字を超えている" in llm.calls[1].prompt


@pytest.mark.parametrize(("first_chars", "last_chars"), [(21, 40), (40, 21)])
def test_write_page_for_0_to_2_uses_the_last_output_over_the_limit(
    first_chars: int, last_chars: int
) -> None:
    first, last = "ぽつぽつ" * 10, "ころころ" * 10
    engine, llm = make_engine([page_json(first[:first_chars]), page_json(last[:last_chars])])

    draft = engine.write_page(make_book("0-2"), 1, None)

    assert draft.text == last[:last_chars]
    assert len(llm.calls) == 2
    assert f"本文が{first_chars}文字あり、上限の20文字を超えている" in llm.calls[1].prompt


def test_write_page_for_0_to_2_fails_when_both_outputs_are_over_twice_the_limit() -> None:
    engine, llm = make_engine([page_json("ぽ" * 41), page_json("こ" * 50)])

    with pytest.raises(StoryError, match="本文が50文字あり、上限の20文字を超えている"):
        engine.write_page(make_book("0-2"), 1, None)
    assert len(llm.calls) == 2
    assert "本文が41文字あり、上限の20文字を超えている" in llm.calls[1].prompt


def test_write_page_for_0_to_2_gives_the_limit_before_a_missing_repeated_word() -> None:
    first = "あめが ふって かさを さして おさんぽに いったよ。"
    engine, llm = make_engine([page_json(first), page_json("ぽつぽつ あめ。")])

    engine.write_page(make_book("0-2"), 1, None)

    retry = llm.calls[1].prompt
    assert f"本文が{count_chars(first)}文字あり、上限の20文字を超えている" in retry
    assert "擬音やくり返しの語がない" not in retry


def test_write_page_for_6_to_8_uses_the_last_output_over_the_limit() -> None:
    engine, llm = make_engine([page_json("あ" * 150), page_json("い" * 200)])

    draft = engine.write_page(make_book("6-8"), 1, None)

    assert draft.text == "い" * 200
    assert len(llm.calls) == 2
    assert "本文が150文字あり、上限の100文字を超えている" in llm.calls[1].prompt


def test_write_page_for_3_to_5_does_not_need_a_repeated_word() -> None:
    engine, llm = make_engine([page_json("あめが ふった。")])

    assert engine.write_page(make_book(), 1, None).text == "あめが ふった。"
    assert len(llm.calls) == 1


def test_write_page_rejects_missing_keys() -> None:
    engine, llm = make_engine(
        [json.dumps({"text": "コンは ねました。"}), json.dumps({"image_prompt": "a fox"})]
    )

    with pytest.raises(StoryError, match="（text）"):
        engine.write_page(make_book(), 1, None)


def test_write_page_retries_after_blank_text() -> None:
    engine, llm = make_engine([page_json("   "), page_json("コンは ねました。")])

    draft = engine.write_page(make_book(), 1, None)

    assert draft.text == "コンは ねました。"
    assert len(llm.calls) == 2
    assert "（text）" in llm.calls[1].prompt


def test_write_page_uses_the_age_rule() -> None:
    engine, llm = make_engine([page_json("あ" * 21), page_json("ぽつぽつ、ざあざあ。")])

    engine.write_page(make_book("0-2"), 1, None)

    assert llm.calls[0].system == prompts.page_system_prompt("0-2")
    assert "21文字" in llm.calls[1].prompt


def test_finish_image_prompt_adds_suffix_once() -> None:
    assert finish_image_prompt("a fox.") == f"a fox, {SUFFIX}"
    assert finish_image_prompt(f"a fox, {SUFFIX}.") == f"a fox, {SUFFIX}"
    assert finish_image_prompt(f"A fox. {SUFFIX.capitalize()}.") == f"A fox, {SUFFIX}"
    assert finish_image_prompt(f"a fox, {SUFFIX.upper()}") == f"a fox, {SUFFIX}"
    assert finish_image_prompt(SUFFIX) == SUFFIX


def test_extract_json_ignores_text_around() -> None:
    assert extract_json('ok\n```json\n{"a": 1}\n```') == '{"a": 1}'
    assert extract_json("no json") == "no json"


PLAN = {
    "title": "コンと どんぐり",
    "name": "コン",
    "appearance": "a small orange fox",
    "marks": ["a big green scarf", "a tall red hat", "shiny yellow boots"],
    "synopsis": [
        "コンが もりで どんぐりを みつける。",
        "どんぐりが ころころ ころがる。",
        "コンが どんぐりを おいかける。",
        "りすの ともだちに あう。",
        "ふたりで どんぐりを わける。",
    ],
}


def test_plan_book_from_one_word() -> None:
    engine, llm = make_engine([json.dumps(PLAN, ensure_ascii=False)])

    plan = engine.plan_book("キツネ", "3-5", 5)

    assert plan.title == "コンと どんぐり"
    assert plan.character_sheet == (
        "コン: a small orange fox, with a big green scarf, a tall red hat, shiny yellow boots"
    )
    assert plan.synopsis.splitlines() == [
        f"{i}. {line}" for i, line in enumerate(PLAN["synopsis"], 1)
    ]
    assert plan.reference_prompt.startswith("a small orange fox, with a big green scarf")
    assert "no text" in plan.reference_prompt
    assert llm.calls[0].system == prompts.plan_system_prompt("3-5", 5)
    assert "キツネ" in llm.calls[0].prompt


def test_reference_prompt_uses_the_look_of_the_character_sheet() -> None:
    sheet = "コン: a small orange fox, with a big green scarf"
    assert prompts.reference_prompt(sheet) == (
        f"a small orange fox, with a big green scarf, {REFERENCE_SUFFIX}"
    )
    assert prompts.reference_prompt(sheet).endswith(prompts.REFERENCE_PROMPT_SUFFIX)


def test_reference_prompt_uses_a_sheet_without_a_name_whole() -> None:
    assert prompts.reference_prompt("a small orange fox named Kon") == (
        f"a small orange fox named Kon, {REFERENCE_SUFFIX}"
    )


def test_plan_reference_prompt_is_made_from_its_character_sheet() -> None:
    engine, _ = make_engine([json.dumps(PLAN, ensure_ascii=False)])

    plan = engine.plan_book("キツネ", "3-5", 5)

    assert plan.reference_prompt == (
        "a small orange fox, with a big green scarf, a tall red hat, shiny yellow boots, "
        f"{REFERENCE_SUFFIX}"
    )
    assert plan.reference_prompt == prompts.reference_prompt(plan.character_sheet)


def test_plan_book_reports_its_progress_without_going_back_on_retry() -> None:
    wrong = json.dumps({**PLAN, "marks": ["a big green scarf"]}, ensure_ascii=False)
    engine, llm = make_engine([wrong, json.dumps(PLAN, ensure_ascii=False)])
    progress: list[tuple[int, int]] = []

    engine.plan_book("キツネ", "3-5", 5, lambda done, total: progress.append((done, total)))

    assert len(llm.calls) == 2
    total = PLAN_OUTPUT_CHARS + PLAN_OUTPUT_CHARS_PER_PAGE * 5
    assert {t for _, t in progress} == {total}
    assert progress[0] == (10, total)
    assert progress[-1] == (total, total)
    done_values = [done for done, _ in progress]
    assert done_values == sorted(done_values)


def test_plan_book_lets_an_error_of_on_progress_out() -> None:
    engine, llm = make_engine([json.dumps(PLAN, ensure_ascii=False)] * 2)

    class Stopped(Exception):
        pass

    def on_progress(done: int, total: int) -> None:
        raise Stopped

    with pytest.raises(Stopped):
        engine.plan_book("キツネ", "3-5", 5, on_progress)
    # Not asked again.
    assert len(llm.calls) == 1


CHARACTER = {key: PLAN[key] for key in ("title", "name", "appearance", "marks")}
WRITTEN_SYNOPSIS = "1. 小丸が森に入る。\n2. 花を見つけた。\n3. 家に帰った。"


def test_plan_from_synopsis_keeps_the_synopsis() -> None:
    engine, llm = make_engine([json.dumps(CHARACTER, ensure_ascii=False)])
    progress: list[tuple[int, int]] = []

    plan = engine.plan_from_synopsis(
        WRITTEN_SYNOPSIS, "3-5", "", "", lambda done, total: progress.append((done, total))
    )

    assert plan.synopsis == WRITTEN_SYNOPSIS
    assert plan.title == "コンと どんぐり"
    assert plan.character_sheet == (
        "コン: a small orange fox, with a big green scarf, a tall red hat, shiny yellow boots"
    )
    assert plan.reference_prompt == prompts.reference_prompt(plan.character_sheet)
    assert llm.calls[0].system == prompts.synopsis_plan_system_prompt("3-5")
    assert WRITTEN_SYNOPSIS in llm.calls[0].prompt
    assert "このまま使う" not in llm.calls[0].prompt
    assert progress[-1][0] == progress[-1][1]


def test_plan_from_synopsis_uses_a_given_title_and_name() -> None:
    engine, llm = make_engine([json.dumps(CHARACTER, ensure_ascii=False)])

    plan = engine.plan_from_synopsis(WRITTEN_SYNOPSIS, "3-5", "森の花", "小丸")

    assert plan.title == "森の花"
    assert plan.character_sheet.startswith("小丸: a small orange fox")
    assert "題名: 森の花（このまま使う）" in llm.calls[0].prompt
    assert "主人公の名前: 小丸（このまま使う）" in llm.calls[0].prompt
    assert "名前の響き" not in llm.calls[0].prompt


def test_plan_from_synopsis_retries_without_marks() -> None:
    wrong = {**CHARACTER, "marks": []}
    engine, llm = make_engine(
        [json.dumps(wrong, ensure_ascii=False), json.dumps(CHARACTER, ensure_ascii=False)]
    )

    plan = engine.plan_from_synopsis(WRITTEN_SYNOPSIS, "6-8", "", "")

    assert plan.synopsis == WRITTEN_SYNOPSIS
    assert len(llm.calls) == 2
    assert "marks" in llm.calls[1].prompt


def test_plan_book_retries_when_marks_are_not_three() -> None:
    wrong = {**PLAN, "marks": ["a big green scarf"]}
    engine, llm = make_engine(
        [json.dumps(wrong, ensure_ascii=False), json.dumps(PLAN, ensure_ascii=False)]
    )

    plan = engine.plan_book("キツネ", "3-5", 5)

    assert plan.title == "コンと どんぐり"
    assert len(llm.calls) == 2
    assert "marks" in llm.calls[1].prompt


def test_plan_book_retries_after_an_empty_mark() -> None:
    wrong = {**PLAN, "marks": ["a big green scarf", "", "shiny yellow boots"]}
    engine, llm = make_engine(
        [json.dumps(wrong, ensure_ascii=False), json.dumps(PLAN, ensure_ascii=False)]
    )

    plan = engine.plan_book("キツネ", "3-5", 5)

    assert plan.character_sheet.endswith("a big green scarf, a tall red hat, shiny yellow boots")
    assert len(llm.calls) == 2
    assert "marks" in llm.calls[1].prompt


MARK_HINT = re.compile(
    r"目印の種類: 1つ目は(?P<k1>[^、]+)、2つ目は(?P<k2>[^、]+)、3つ目は(?P<k3>[^。]+)。"
    r"いちばん目立つ色は(?P<color>[^。]+)。"
)


def mark_hint(prompt: str) -> tuple[list[str], str]:
    found = MARK_HINT.search(prompt)
    assert found is not None
    return [found["k1"], found["k2"], found["k3"]], found["color"]


NAME_HINT = re.compile(r"名前の響き（主人公が動物や生き物、物のとき）: (?P<style>[^。]+)。")


def name_hint(prompt: str) -> str:
    found = NAME_HINT.search(prompt)
    assert found is not None
    return found["style"]


def make_engine_with_rng(outputs: list[str], seed: int) -> tuple[LocalStoryEngine, ScriptedLLM]:
    llm = ScriptedLLM(outputs)
    manager = ModelManager(keep_loaded=False)
    return LocalStoryEngine(manager=manager, generate_text=llm, rng=random.Random(seed)), llm


def test_plan_book_asks_for_the_kinds_and_the_color_of_the_marks() -> None:
    engine, llm = make_engine_with_rng([json.dumps(PLAN, ensure_ascii=False)], seed=1)
    engine.plan_book("キツネ", "3-5", 5)

    kinds, color = mark_hint(llm.calls[0].prompt)
    assert len(set(kinds)) == prompts.PLAN_MARKS
    assert set(kinds) <= set(prompts.MARK_KINDS)
    assert color in prompts.MARK_COLORS

    rng = random.Random(1)
    assert kinds == rng.sample(prompts.MARK_KINDS, prompts.PLAN_MARKS)
    assert color == rng.choice(prompts.MARK_COLORS)
    assert name_hint(llm.calls[0].prompt) == rng.choice(prompts.NAME_STYLES)


def test_plan_book_picks_the_marks_for_each_book() -> None:
    output = json.dumps(PLAN, ensure_ascii=False)
    engine, llm = make_engine_with_rng([output] * 20, seed=2)
    for _ in range(20):
        engine.plan_book("キツネ", "3-5", 5)
    assert len({str(mark_hint(call.prompt)) for call in llm.calls}) > 1
    assert len({name_hint(call.prompt) for call in llm.calls}) > 1


def test_plan_book_retry_keeps_the_kinds_and_the_color_of_the_marks() -> None:
    wrong = {**PLAN, "marks": ["a big green scarf"]}
    outputs = [json.dumps(wrong, ensure_ascii=False), json.dumps(PLAN, ensure_ascii=False)]
    engine, llm = make_engine_with_rng(outputs, seed=3)
    engine.plan_book("キツネ", "3-5", 5)

    assert len(llm.calls) == 2
    assert mark_hint(llm.calls[1].prompt) == mark_hint(llm.calls[0].prompt)
    assert name_hint(llm.calls[1].prompt) == name_hint(llm.calls[0].prompt)


def test_mark_kinds_and_colors_name_no_thing() -> None:
    assert len(prompts.MARK_KINDS) >= prompts.PLAN_MARKS
    for word in (*prompts.MARK_KINDS, *prompts.MARK_COLORS):
        assert "帽子" not in word
        assert "hat" not in word
        assert "scarf" not in word


def test_plan_prompt_says_to_follow_the_kinds_and_the_color() -> None:
    system = prompts.plan_system_prompt("3-5", 5)
    assert "依頼にある目印の種類の順に1つずつ作り、いちばん目立つ色をどれか1つ以上に使う" in system


def test_plan_user_prompt_has_the_kinds_the_color_and_the_name_style() -> None:
    user = prompts.plan_user_prompt(
        "キツネの絵本", "3-5", ["持ち物", "体の模様", "体の形"], "水色", "最後をのばす音にする"
    )
    assert user == (
        "依頼: キツネの絵本\n対象年齢: 3〜5歳\n"
        "目印の種類: 1つ目は持ち物、2つ目は体の模様、3つ目は体の形。いちばん目立つ色は水色。\n"
        "名前の響き（主人公が動物や生き物、物のとき）: 最後をのばす音にする。"
    )


def test_name_styles_give_no_name() -> None:
    assert len(prompts.NAME_STYLES) > 1
    for style in prompts.NAME_STYLES:
        assert "「" not in style


def test_plan_book_makes_one_synopsis_line_per_page() -> None:
    three = {**PLAN, "synopsis": PLAN["synopsis"][:3]}
    engine, llm = make_engine([json.dumps(three, ensure_ascii=False)])

    plan = engine.plan_book("キツネ", "3-5", 3)

    assert plan.synopsis.splitlines() == [
        f"{i}. {line}" for i, line in enumerate(PLAN["synopsis"][:3], 1)
    ]
    assert llm.calls[0].system == prompts.plan_system_prompt("3-5", 3)


def test_plan_book_makes_a_line_break_in_a_synopsis_line_a_space() -> None:
    three = {**PLAN, "synopsis": ["コンが\nもりに いく。", "どんぐりを\r\nみつける。", "かえる。"]}
    engine, _ = make_engine([json.dumps(three, ensure_ascii=False)])

    plan = engine.plan_book("キツネ", "3-5", 3)

    assert plan.synopsis.split("\n") == [
        "1. コンが もりに いく。",
        "2. どんぐりを みつける。",
        "3. かえる。",
    ]


def test_plan_book_retries_when_the_synopsis_has_other_pages() -> None:
    engine, llm = make_engine(
        [
            json.dumps(PLAN, ensure_ascii=False),
            json.dumps({**PLAN, "synopsis": PLAN["synopsis"][:3]}, ensure_ascii=False),
        ]
    )

    plan = engine.plan_book("キツネ", "3-5", 3)

    assert len(plan.synopsis.splitlines()) == 3
    assert len(llm.calls) == 2
    assert "synopsis が5つある。3つにする" in llm.calls[1].prompt


def test_plan_book_fails_when_the_synopsis_never_has_the_pages() -> None:
    output = json.dumps(PLAN, ensure_ascii=False)
    engine, _ = make_engine([output, output])

    with pytest.raises(StoryError):
        engine.plan_book("キツネ", "3-5", 12)


@pytest.mark.parametrize("page_count", [3, 5, 12])
def test_plan_prompt_asks_for_the_pages_and_an_ending(page_count: int) -> None:
    system = prompts.plan_system_prompt("3-5", page_count)
    assert f"{page_count}ページの絵本の設定を決めます" in system
    assert f"synopsis は{page_count}つ" in system
    assert f"{page_count}ページ目のあらすじ" in system
    assert f"{page_count + 1}ページ目のあらすじ" not in system
    assert "始まり、出来事、終わりのある話にする" in system
    assert f"最後の{page_count}ページ目で話を終える（結末にする）" in system


def test_page_prompt_says_the_last_page_ends_the_story() -> None:
    book = Book(id="0000000a", request_text="キツネの えほん", page_count=3)
    assert "書くページ: 3ページ目（最後のページ。このページで話を終える）" in (
        prompts.page_user_prompt(book, 3)
    )
    assert prompts.page_user_prompt(book, 2).endswith("書くページ: 2ページ目")


def test_page_prompt_has_dialogue_rules() -> None:
    for age_range in AGE_RULES:
        system = prompts.page_system_prompt(age_range)
        assert "会話文は「」で囲み、「」の直前で地の文を句点で終える" in system
        assert "言い切る" in system
        assert "助詞の前に空白を入れない" in system
        assert "何が起きたかが分かる" in system
        assert SUFFIX in system


def test_page_prompt_for_0_to_2_has_the_onomatopoeia_example() -> None:
    system = prompts.page_system_prompt("0-2")
    assert "擬音は地の文と句点「。」で区切り" in system
    assert "擬音を1つだけで1文にしない" in system
    assert "「きょうは あめ。ぽつぽつ、ざあざあ。」" in system
    assert "擬音やくり返しを中心にする" in system
    assert "ひらがなのみ" not in system
    assert "擬音は使わなくてよい" not in system


def test_page_prompt_for_3_and_up_has_no_onomatopoeia_example() -> None:
    for age_range in ("3-5", "6-8", "9-11", "12+"):
        system = prompts.page_system_prompt(age_range)
        assert "ぽつぽつ" not in system
        assert "擬音は使わなくてよい。使うときは1ページに1つまでにし" in system
        assert "擬音やくり返しを中心にする" not in system


KANA_AGES: tuple[AgeRange, ...] = ("0-2", "3-5")


def kana_age_prompts(age_range: AgeRange) -> list[str]:
    return [prompts.page_system_prompt(age_range), prompts.plan_system_prompt(age_range, 5)]


def test_prompts_for_0_to_5_ask_for_kanji_and_kana() -> None:
    for age_range in KANA_AGES:
        for system in kana_age_prompts(age_range):
            assert "漢字、数字、アルファベットは使わない" not in system
            assert "ふつうの漢字かなまじりの文で書く" in system
            assert "かなへの書き換えはアプリが行う" in system
            assert "アルファベットは使わない" in system
            assert "ひらがなとカタカナ" not in system


def test_plan_prompt_for_0_to_2_has_onomatopoeia_but_not_hiragana_only() -> None:
    system = prompts.plan_system_prompt("0-2", 5)
    assert "擬音やくり返しを中心にする" in system
    assert "ひらがなのみ" not in system


def test_kana_age_scripts_cover_the_kana_ages() -> None:
    assert set(prompts._KANA_AGE_SCRIPTS) == reading_kana.KANA_AGES


def test_prompts_for_6_and_up_keep_the_script_rule() -> None:
    for age_range in ("6-8", "9-11", "12+"):
        rule = f"文字の使い方: {AGE_RULES[age_range].script}。ふりがなはアプリが付けるので"
        for system in kana_age_prompts(age_range):
            assert rule in system
            assert "漢字かなまじり" not in system


def test_plan_prompt_has_the_name_rule() -> None:
    for age_range in AGE_RULES:
        system = prompts.plan_system_prompt(age_range, 5)
        assert "主人公の名前は、その動物や人物に合う、呼びやすい名前にする" in system
        assert "ほかの動物の鳴き声（「にゃ」「わん」など）を名前に入れない" in system


def test_plan_prompt_has_the_pet_name_rule() -> None:
    for age_range in AGE_RULES:
        system = prompts.plan_system_prompt(age_range, 5)
        assert (
            "主人公が動物や生き物、物のときは、人の名前にせず、"
            "ペットにつけるような短くてかわいい名前にし、依頼にある名前の響きに従う。"
        ) in system
        assert "主人公が人のときは、人らしい名前にする。" in system


def test_page_prompt_has_the_background_rule() -> None:
    for age_range in AGE_RULES:
        system = prompts.page_system_prompt(age_range)
        assert "背景を必ず書く" in system
        assert "そのページの場所（森、家の中、川べりなど）" in system
        assert "時間や天気が分かるものを入れる。主人公だけの絵にしない。" in system


def test_page_prompt_uses_the_marks_of_the_character_sheet() -> None:
    for age_range in AGE_RULES:
        system = prompts.page_system_prompt(age_range)
        assert "帽子" not in system
        assert "主人公の設定にある目印を大げさに入れ、どのページでも同じ目印を使う" in system


def test_plan_prompt_has_no_example_of_the_marks() -> None:
    for age_range in AGE_RULES:
        system = prompts.plan_system_prompt(age_range, 5)
        assert "帽子" not in system
        assert "scarf" not in system
        assert "この絵本の依頼と主人公に合わせて、この絵本のために新しく考える" in system
        assert "色、形、模様、持ち物、体の特徴などから、種類の違うものを選ぶ" in system
        assert "どれも大げさで目立つものにする" in system
        assert '"a small orange fox with four legs and one tail"' in system


def test_plan_prompt_has_the_legs_and_tail_rule() -> None:
    for age_range in AGE_RULES:
        system = prompts.plan_system_prompt(age_range, 5)
        assert (
            "- appearance は主人公がどんな姿かを英語の短い句で書く。"
            "動物のときは、足の数としっぽの数も書く"
            '（例: "a small orange fox with four legs and one tail"）。'
        ) in system
        assert "人や物のときは、足の数を書かない。" in system
        assert '"a small orange fox"' not in system


def test_page_prompt_has_the_body_shape_rules() -> None:
    for age_range in AGE_RULES:
        system = prompts.page_system_prompt(age_range)
        assert (
            '登場する動物や人は、種類ごとに数を書く（"one fox", "two rabbits"）。'
            "同じ主人公を1枚の中に2回描かせない。"
        ) in system
        assert (
            "主人公の姿勢は1つだけ書く（立つ、すわる、走るなど）。1枚の中に2つの動きを書かない。"
        ) in system
        assert "主人公が動物のときは、設定にある足の数としっぽの数をそのまま書く。" in system


def test_page_prompt_keeps_the_no_text_rule() -> None:
    for age_range in AGE_RULES:
        system = prompts.page_system_prompt(age_range)
        assert f"絵の中に文字を描かせない。末尾は必ず「{SUFFIX}」で終える。" in system


def word_rules(age_range: AgeRange) -> list[str]:
    return [
        f"言葉は、{AGE_RULES[age_range].label}の子がふだんの会話で使う、やさしい言葉だけを使う。"
        "むずかしい言葉、古い言葉、書き言葉、意味のあいまいなたとえは使わない。",
        "ない言葉を作らない。知っている言葉の形を変えない。",
    ]


def test_page_prompt_has_the_word_rules() -> None:
    for age_range in AGE_RULES:
        system = prompts.page_system_prompt(age_range)
        for rule in word_rules(age_range):
            assert rule in system
    assert "0〜2歳の子がふだんの会話で使う" in prompts.page_system_prompt("0-2")
    assert "3〜5歳の子がふだんの会話で使う" in prompts.page_system_prompt("3-5")
    assert "6〜8歳の子がふだんの会話で使う" in prompts.page_system_prompt("6-8")


def test_plan_prompt_has_the_word_rules() -> None:
    for age_range in AGE_RULES:
        system = prompts.plan_system_prompt(age_range, 5)
        assert "題名と名前とあらすじは、この年齢の子が読める言葉で書く。" in system
        for rule in word_rules(age_range):
            assert rule in system


def test_page_prompt_has_age_rule() -> None:
    assert "3〜5歳。1〜2文、50文字まで" in prompts.page_system_prompt("3-5")
    assert "0〜2歳。1文、20文字まで" in prompts.page_system_prompt("0-2")
    assert "12歳〜。4〜5文、200文字まで" in prompts.page_system_prompt("12+")


def test_age_rules_table() -> None:
    table = {
        age: (rule.min_sentences, rule.max_sentences, rule.max_chars)
        for age, rule in AGE_RULES.items()
    }
    assert table == {
        "0-2": (1, 1, 20),
        "3-5": (1, 2, 50),
        "6-8": (2, 3, 100),
        "9-11": (3, 4, 150),
        "12+": (4, 5, 200),
    }
    assert AGE_RULES["3-5"].script == "ひらがなとカタカナ"
    assert count_chars("きょうは あめ。\nぽつぽつ") == 11


def test_runs_without_transformers_and_torch(monkeypatch: pytest.MonkeyPatch) -> None:
    # None in sys.modules makes an import fail, even after another test imported the module.
    for name in ("transformers", "torch"):
        monkeypatch.setitem(sys.modules, name, None)
    engine, _ = make_engine([page_json("コンは ねました。")])

    engine.write_page(make_book(), 1, None)


def test_llm_resolver_picks_the_answer() -> None:
    llm = ScriptedLLM([" こんにち\n"])

    reading = LLMResolver(llm).resolve("今日", "今日は、よい天気ですね。", ["きょう", "こんにち"])

    assert reading == "こんにち"
    assert llm.calls[0].system == prompts.RESOLVER_SYSTEM_PROMPT
    assert "今日は、よい天気ですね。" in llm.calls[0].prompt
    assert "きょう、こんにち" in llm.calls[0].prompt


def test_llm_resolver_falls_back_to_first_candidate() -> None:
    llm = ScriptedLLM(["わかりません"])

    assert LLMResolver(llm).resolve("今日", "今日は はれ。", ["きょう", "こんにち"]) == "きょう"


@dataclass
class StandInModel:
    """Stands in for the loaded model returned by load_story_model."""

    calls: list[tuple[str, str, int]] = field(default_factory=list)

    def generate(
        self,
        system: str,
        prompt: str,
        max_new_tokens: int,
        on_token: Callable[[str], None] | None,
    ) -> str:
        self.calls.append((system, prompt, max_new_tokens))
        return page_json("コンは ねました。")


def test_default_generate_text_uses_the_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    # None in sys.modules makes an import fail, even after another test imported the module.
    for name in ("torch", "transformers"):
        monkeypatch.setitem(sys.modules, name, None)
    model = StandInModel()
    monkeypatch.setattr(story_local, "load_story_model", lambda: model)
    manager = ModelManager(keep_loaded=False)
    engine = LocalStoryEngine(manager=manager)
    book = make_book()

    draft = engine.write_page(book, 1, None)

    assert draft.text == "コンは ねました。"
    assert [(system, prompt) for system, prompt, _ in model.calls] == [
        (prompts.page_system_prompt("3-5"), prompts.page_user_prompt(book, 1))
    ]
    assert manager.loaded == ["story"]


def test_story_command_prints_plan_and_page(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EHON_FAKE_MODELS", "1")

    cli.main(["story", "キツネの絵本", "--age", "3-5"])

    result = json.loads(capsys.readouterr().out)
    assert result["plan"]["title"]
    assert result["page"]["text"]
    assert result["page"]["image_prompt"]


def scene_book(age_range: str = "3-5") -> Book:
    book = make_book(age_range)
    book.synopsis = "1. コンが もりで どんぐりを みつける。\n2. コンが かわで さかなに あう。"
    book.page_count = 2
    book.pages = [
        Page(index=1, text="コンは どんぐりを ひろいました。"),
        Page(index=2, text="コンは かわで さかなと はなしました。"),
    ]
    return book


def test_write_image_prompt_gives_the_synopsis_line_and_the_text() -> None:
    output = json.dumps({"image_prompt": "A small fox talks to a fish by a river"})
    engine, llm = make_engine([output])
    progress: list[tuple[int, int]] = []

    image_prompt = engine.write_image_prompt(
        scene_book(), 2, lambda done, total: progress.append((done, total))
    )

    assert image_prompt == f"A small fox talks to a fish by a river, {SUFFIX}"
    assert len(llm.calls) == 1
    assert llm.calls[0].system == prompts.scene_system_prompt()
    prompt = llm.calls[0].prompt
    assert "このページのあらすじ: コンが かわで さかなに あう。" in prompt
    assert "このページの本文: コンは かわで さかなと はなしました。" in prompt
    assert "どんぐり" not in prompt
    assert "a big green scarf" in prompt
    assert progress[-1] == (PAGE_EXTRA_OUTPUT_CHARS, PAGE_EXTRA_OUTPUT_CHARS)


def test_write_image_prompt_retries_once_after_invalid_json() -> None:
    output = json.dumps({"image_prompt": "A small fox by a river"})
    engine, llm = make_engine(['{"text": "コン"}', output])

    image_prompt = engine.write_image_prompt(scene_book(), 2, None)

    assert image_prompt == f"A small fox by a river, {SUFFIX}"
    assert len(llm.calls) == 2
    assert "JSON の形が正しくない" in llm.calls[1].prompt


def test_write_image_prompt_fails_after_two_unusable_outputs() -> None:
    engine, _ = make_engine(["no json", "still no json"])

    with pytest.raises(StoryError):
        engine.write_image_prompt(scene_book(), 2, None)


def test_scene_user_prompt_without_a_synopsis_line() -> None:
    book = scene_book()
    book.synopsis = ""

    assert "このページのあらすじ: なし" in prompts.scene_user_prompt(book, 1)
