"""AmbiguityResolver that asks the story LLM which reading fits the sentence."""

from ehon.models import prompts
from ehon.models.story_local import GenerateText

RESOLVER_MAX_NEW_TOKENS = 16
_STRIP = " \t\r\n「」『』\"'。、.:："


class LLMResolver:
    """Lets the LLM pick one of the candidates; falls back to the first one."""

    def __init__(self, generate_text: GenerateText) -> None:
        self._generate = generate_text

    def resolve(self, word: str, sentence: str, candidates: list[str]) -> str:
        prompt = prompts.resolver_user_prompt(word, sentence, candidates)
        answer = self._generate(
            prompt, RESOLVER_MAX_NEW_TOKENS, None, prompts.RESOLVER_SYSTEM_PROMPT
        ).strip(_STRIP)
        if answer in candidates:
            return answer
        return candidates[0]
