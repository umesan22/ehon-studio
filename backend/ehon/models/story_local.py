"""Story engine that runs a local LLM with transformers inside the app's Python.

transformers and torch are in the optional ``models`` group, so they are imported
only inside the functions that load and run the model.
"""

import random
import re
from collections.abc import Callable
from typing import Annotated, Any, Protocol

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from ehon.models import prompts
from ehon.models.age_rules import AGE_RULES, count_chars
from ehon.models.base import BookPlan, PageDraft, ProgressFn
from ehon.models.manager import ModelManager
from ehon.reading.kana import HIRAGANA_AGES, KANA_AGES
from ehon.schemas import AgeRange, Book

MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
MODEL_NAME = "story"
SAMPLING: dict[str, Any] = {"do_sample": True, "temperature": 0.7, "top_p": 0.9}

PAGE_MAX_NEW_TOKENS = 512
PLAN_MAX_NEW_TOKENS = 1024
# One request and at most one retry.
MAX_ATTEMPTS = 2
# A page text longer than this many times the limit cannot be used: it does not fit
# in the text layer. A text between the limit and this is used with a retry asked.
MAX_CHARS_FACTOR = 2
# Characters of the output besides the page text (JSON keys and the image prompt).
# Used only to report progress.
PAGE_EXTRA_OUTPUT_CHARS = 400
# Expected characters of a plan: the title, the character sheet and the marks,
# then one synopsis line per page. Used only to report progress.
PLAN_OUTPUT_CHARS = 400
PLAN_OUTPUT_CHARS_PER_PAGE = 60


class GenerateText(Protocol):
    """Generates text from a system instruction and a user message.

    ``on_token`` gets each piece of the output as it is generated.
    """

    def __call__(
        self,
        prompt: str,
        max_new_tokens: int,
        on_token: Callable[[str], None] | None,
        system: str,
    ) -> str: ...


class StoryError(RuntimeError):
    """The LLM did not return a usable output, even after asking again."""


class _InvalidOutput(ValueError):
    """An output that cannot be used. The message is shown to the LLM on retry."""


# Half width and full width letters. Furigana cannot turn them into kana.
_ALPHABET = re.compile(r"[A-Za-zＡ-Ｚａ-ｚ]")
# The same two or more kana twice in a row, such as ぽつぽつ or ワンワン.
_REPEATED_KANA = re.compile(r"([ぁ-ゖァ-ヺ][ぁ-ゖァ-ヺー]+)\1")


# A string that is not empty after leading and trailing whitespace is removed.
_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _PageOutput(BaseModel):
    text: _Text
    image_prompt: _Text


class _SceneOutput(BaseModel):
    image_prompt: _Text


class _CharacterOutput(BaseModel):
    title: _Text
    name: _Text
    appearance: _Text
    marks: list[_Text] = Field(min_length=prompts.PLAN_MARKS, max_length=prompts.PLAN_MARKS)


class _PlanOutput(_CharacterOutput):
    # One line per page. The number of pages is checked in _parse_plan.
    synopsis: list[_Text] = Field(min_length=1)


def extract_json(output: str) -> str:
    """The JSON object in ``output``, without code fences or text around it."""
    start = output.find("{")
    end = output.rfind("}")
    if start < 0 or end < start:
        return output.strip()
    return output[start : end + 1]


def _validate[M: BaseModel](model: type[M], output: str) -> M:
    try:
        return model.model_validate_json(extract_json(output))
    except ValidationError as error:
        fields = ", ".join(sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]}))
        detail = f"（{fields}）" if fields else ""
        raise _InvalidOutput(f"JSON の形が正しくない{detail}") from error


def finish_image_prompt(image_prompt: str) -> str:
    """The image prompt ending with IMAGE_PROMPT_SUFFIX exactly once.

    A suffix already at the end is replaced even when its case differs.
    """
    suffix = prompts.IMAGE_PROMPT_SUFFIX
    body = image_prompt.strip().rstrip(" ,.")
    if body.lower().endswith(suffix.lower()):
        body = body[: -len(suffix)].rstrip(" ,.")
    if not body:
        return suffix
    return f"{body}, {suffix}"


def _parse_page(output: str, age_range: AgeRange) -> PageDraft:
    page = _validate(_PageOutput, output)
    text = page.text
    limit = AGE_RULES[age_range].max_chars
    chars = count_chars(text)
    if chars > limit * MAX_CHARS_FACTOR:
        raise _InvalidOutput(_too_long_reason(chars, limit))
    draft = PageDraft(text=text, image_prompt=finish_image_prompt(page.image_prompt))
    if age_range not in KANA_AGES:
        return draft
    if _ALPHABET.search(text):
        raise _InvalidOutput("本文にアルファベットがある。アルファベットは使わない")
    return draft


def _parse_scene(output: str) -> str:
    return finish_image_prompt(_validate(_SceneOutput, output).image_prompt)


def _too_long_reason(chars: int, limit: int) -> str:
    return f"本文が{chars}文字あり、上限の{limit}文字を超えている"


def _page_shortfall(draft: PageDraft, age_range: AgeRange) -> str | None:
    """Why a usable page should still be written again, or None when it is fine.

    A text over the length limit is the reason given first.
    """
    limit = AGE_RULES[age_range].max_chars
    chars = count_chars(draft.text)
    if chars > limit:
        return _too_long_reason(chars, limit)
    if age_range in HIRAGANA_AGES and not _REPEATED_KANA.search(draft.text):
        return "擬音やくり返しの語がない。「ぽつぽつ」のような擬音を入れる"
    return None


def _within_limit(draft: PageDraft, age_range: AgeRange) -> bool:
    return count_chars(draft.text) <= AGE_RULES[age_range].max_chars


def _prefer_page(new: PageDraft, kept: PageDraft, age_range: AgeRange) -> bool:
    """Whether ``new`` replaces ``kept``: unless only ``kept`` is within the limit."""
    return _within_limit(new, age_range) or not _within_limit(kept, age_range)


def _character_plan(character: _CharacterOutput, synopsis: str) -> BookPlan:
    look = f"{character.appearance}, with {', '.join(character.marks)}"
    character_sheet = f"{character.name}: {look}"
    return BookPlan(
        title=character.title,
        character_sheet=character_sheet,
        synopsis=synopsis,
        reference_prompt=prompts.reference_prompt(character_sheet),
    )


def _parse_plan(output: str, page_count: int) -> BookPlan:
    plan = _validate(_PlanOutput, output)
    if len(plan.synopsis) != page_count:
        raise _InvalidOutput(f"synopsis が{len(plan.synopsis)}つある。{page_count}つにする")
    # One line for each page: a line break in an item would add a page to the synopsis.
    lines = (" ".join(line.splitlines()) for line in plan.synopsis)
    synopsis = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    return _character_plan(plan, synopsis)


def _parse_synopsis_plan(output: str, synopsis: str, title: str, name: str) -> BookPlan:
    """The plan of ``output``, with ``synopsis`` and the ``title`` and ``name`` given, if any."""
    character = _validate(_CharacterOutput, output)
    character = character.model_copy(
        update={"title": title or character.title, "name": name or character.name}
    )
    return _character_plan(character, synopsis)


class _LoadedModel:
    """A tokenizer and a causal LM on one device."""

    def __init__(self, tokenizer: Any, model: Any, device: str) -> None:
        self.tokenizer = tokenizer
        self.model = model
        self.device = device

    def generate(
        self,
        system: str,
        prompt: str,
        max_new_tokens: int,
        on_token: Callable[[str], None] | None,
    ) -> str:
        import torch
        from transformers import TextStreamer

        class _TokenStreamer(TextStreamer):
            def on_finalized_text(self, text: str, stream_end: bool = False) -> None:
                if text and on_token is not None:
                    on_token(text)

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        rendered = self.tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=False
        )
        inputs = self.tokenizer(rendered, return_tensors="pt", add_special_tokens=False)
        inputs = {key: value.to(self.device) for key, value in inputs.items()}
        streamer = None
        if on_token is not None:
            streamer = _TokenStreamer(self.tokenizer, skip_prompt=True, skip_special_tokens=True)
        with torch.no_grad():
            generated = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                pad_token_id=self.tokenizer.pad_token_id or self.tokenizer.eos_token_id,
                streamer=streamer,
                **SAMPLING,
            )
        new_tokens = generated[0, inputs["input_ids"].shape[1] :]
        return str(self.tokenizer.decode(new_tokens, skip_special_tokens=True))

    def close(self) -> None:
        self.model = None
        self.tokenizer = None


def load_story_model() -> _LoadedModel:
    """Load MODEL_ID in bfloat16 on the GPU (MPS or CUDA) when there is one."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if torch.backends.mps.is_available():
        device = "mps"
    elif torch.cuda.is_available():
        device = "cuda"
    else:
        device = "cpu"
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
    model = AutoModelForCausalLM.from_pretrained(MODEL_ID, dtype=torch.bfloat16)
    model = model.to(device).eval()
    return _LoadedModel(tokenizer, model, device)


class LocalStoryEngine:
    """StoryEngine that runs Qwen3 4B Instruct 2507 locally.

    Pass ``generate_text`` to replace the model, for example in tests.
    """

    def __init__(
        self,
        manager: ModelManager | None = None,
        generate_text: GenerateText | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._manager = manager if manager is not None else ModelManager()
        self._rng = rng if rng is not None else random.Random()
        self._generate: GenerateText = (
            generate_text if generate_text is not None else self.generate_text
        )

    def generate_text(
        self,
        prompt: str,
        max_new_tokens: int,
        on_token: Callable[[str], None] | None,
        system: str,
    ) -> str:
        """Run the local model on one system instruction and one user message."""
        with self._manager.use(MODEL_NAME, load_story_model) as loaded:
            return loaded.generate(system, prompt, max_new_tokens, on_token)

    def _ask[T](
        self,
        system: str,
        prompt: str,
        max_new_tokens: int,
        parse: Callable[[str], T],
        make_on_token: Callable[[], Callable[[str], None] | None],
        shortfall: Callable[[T], str | None] = lambda _: None,
        prefer: Callable[[T, T], bool] = lambda _new, _kept: True,
    ) -> T:
        """Generate and parse; ask once more when the output cannot be used.

        ``shortfall`` gives a reason to ask again about a usable output. When no
        attempt gives an output without one, a usable output is used: a later one
        replaces the one kept so far when ``prefer(later, kept)`` is true (by default,
        always). Without a usable output, StoryError is raised.
        """
        user = prompt
        reason = ""
        usable: T | None = None
        for _ in range(MAX_ATTEMPTS):
            output = self._generate(user, max_new_tokens, make_on_token(), system)
            try:
                result = parse(output)
            except _InvalidOutput as error:
                reason = str(error)
            else:
                short = shortfall(result)
                if short is None:
                    return result
                if usable is None or prefer(result, usable):
                    usable = result
                reason = short
            user = prompts.retry_user_prompt(prompt, output, reason)
        if usable is not None:
            return usable
        raise StoryError(f"文章生成の出力を使えませんでした: {reason}")

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        """Decide the title, the main character and a synopsis of ``page_count`` lines.

        The kinds and the color of the marks and the sound of the name are picked
        here for each book. A retry is asked with the same user message, so it keeps
        them.

        Progress is (characters generated, expected characters of the output), as
        in write_page. An exception raised by ``on_progress`` stops the plan.
        """
        mark_kinds = self._rng.sample(prompts.MARK_KINDS, prompts.PLAN_MARKS)
        mark_color = self._rng.choice(prompts.MARK_COLORS)
        name_style = self._rng.choice(prompts.NAME_STYLES)
        total = PLAN_OUTPUT_CHARS + PLAN_OUTPUT_CHARS_PER_PAGE * page_count
        done = 0

        def on_token(piece: str) -> None:
            nonlocal done
            done += len(piece)
            if on_progress is not None:
                on_progress(min(done, total), total)

        def make_on_token() -> Callable[[str], None] | None:
            return on_token if on_progress is not None else None

        plan = self._ask(
            prompts.plan_system_prompt(age_range, page_count),
            prompts.plan_user_prompt(request_text, age_range, mark_kinds, mark_color, name_style),
            PLAN_MAX_NEW_TOKENS,
            lambda output: _parse_plan(output, page_count),
            make_on_token,
        )
        if on_progress is not None:
            on_progress(total, total)
        return plan

    def plan_from_synopsis(
        self,
        synopsis: str,
        age_range: AgeRange,
        title: str,
        name: str,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        """Decide the title and the main character of a book from its ``synopsis``.

        The synopsis is kept as it is, and so are a ``title`` and ``name`` that
        are not empty, even when the model writes others. The marks and the sound
        of the name are picked as in plan_book. Progress is as in plan_book.
        """
        mark_kinds = self._rng.sample(prompts.MARK_KINDS, prompts.PLAN_MARKS)
        mark_color = self._rng.choice(prompts.MARK_COLORS)
        name_style = self._rng.choice(prompts.NAME_STYLES)
        total = PLAN_OUTPUT_CHARS
        done = 0

        def on_token(piece: str) -> None:
            nonlocal done
            done += len(piece)
            if on_progress is not None:
                on_progress(min(done, total), total)

        def make_on_token() -> Callable[[str], None] | None:
            return on_token if on_progress is not None else None

        plan = self._ask(
            prompts.synopsis_plan_system_prompt(age_range),
            prompts.synopsis_plan_user_prompt(
                synopsis, age_range, title, name, mark_kinds, mark_color, name_style
            ),
            PLAN_MAX_NEW_TOKENS,
            lambda output: _parse_synopsis_plan(output, synopsis, title, name),
            make_on_token,
        )
        if on_progress is not None:
            on_progress(total, total)
        return plan

    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        """Write the text and the image prompt of one page.

        Progress is (characters generated, expected characters of the output).
        The count goes on across a retry, so the progress never goes back.
        """
        total = AGE_RULES[book.age_range].max_chars + PAGE_EXTRA_OUTPUT_CHARS
        done = 0

        def on_token(piece: str) -> None:
            nonlocal done
            done += len(piece)
            if on_progress is not None:
                on_progress(min(done, total), total)

        def make_on_token() -> Callable[[str], None] | None:
            return on_token if on_progress is not None else None

        draft = self._ask(
            prompts.page_system_prompt(book.age_range),
            prompts.page_user_prompt(book, page_index),
            PAGE_MAX_NEW_TOKENS,
            lambda output: _parse_page(output, book.age_range),
            make_on_token,
            lambda draft: _page_shortfall(draft, book.age_range),
            lambda new, kept: _prefer_page(new, kept, book.age_range),
        )
        if on_progress is not None:
            on_progress(total, total)
        return draft

    def write_image_prompt(
        self, book: Book, page_index: int, on_progress: ProgressFn | None
    ) -> str:
        """Write only the image prompt of a page, from its synopsis line and its text.

        Progress is (characters generated, expected characters of the output), as
        in write_page.
        """
        total = PAGE_EXTRA_OUTPUT_CHARS
        done = 0

        def on_token(piece: str) -> None:
            nonlocal done
            done += len(piece)
            if on_progress is not None:
                on_progress(min(done, total), total)

        def make_on_token() -> Callable[[str], None] | None:
            return on_token if on_progress is not None else None

        image_prompt = self._ask(
            prompts.scene_system_prompt(),
            prompts.scene_user_prompt(book, page_index),
            PAGE_MAX_NEW_TOKENS,
            _parse_scene,
            make_on_token,
        )
        if on_progress is not None:
            on_progress(total, total)
        return image_prompt
