"""Step 3 of reading generation: read numbers together with the counter after them."""

import re
from dataclasses import dataclass, field

from ehon.reading.dictionary import Segment

MAX_NUMBER = 99_999_999

_DIGITS = ["", "いち", "に", "さん", "よん", "ご", "ろく", "なな", "はち", "きゅう"]
_TENS = ["", "じゅう", "にじゅう", "さんじゅう", "よんじゅう", "ごじゅう"]
_TENS += ["ろくじゅう", "ななじゅう", "はちじゅう", "きゅうじゅう"]
_HUNDREDS = ["", "ひゃく", "にひゃく", "さんびゃく", "よんひゃく", "ごひゃく"]
_HUNDREDS += ["ろっぴゃく", "ななひゃく", "はっぴゃく", "きゅうひゃく"]
_THOUSANDS = ["", "せん", "にせん", "さんぜん", "よんせん", "ごせん"]
_THOUSANDS += ["ろくせん", "ななせん", "はっせん", "きゅうせん"]


def _read_below_10000(n: int, *, man_group: bool = False) -> str:
    thousands = _THOUSANDS[n // 1000]
    # 10,000,000 is "いっせんまん", not "せんまん".
    if man_group and n // 1000 == 1:
        thousands = "いっせん"
    return thousands + _HUNDREDS[n // 100 % 10] + _TENS[n // 10 % 10] + _DIGITS[n % 10]


def read_number(n: int) -> str:
    """Read 0 to 99,999,999 in hiragana."""
    if not 0 <= n <= MAX_NUMBER:
        raise ValueError(f"out of range: {n}")
    if n == 0:
        return "ぜろ"
    man, rest = divmod(n, 10_000)
    head = _read_below_10000(man, man_group=True) + "まん" if man else ""
    return head + _read_below_10000(rest)


@dataclass(frozen=True)
class _Counter:
    """How a counter sounds after a number.

    exact: readings of the whole number and counter, for these numbers only.
    digits: readings of the last digit and counter, kept after the rest of the number.
    ten: reading of "じゅう" and counter, for numbers ending in a multiple of 10.
    hundred: replaces the last "く" of "ひゃく", for numbers ending in a multiple of 100.
    after_n: counter reading after "せん" and "まん" (multiples of 1,000).
    """

    kana: str
    exact: dict[int, str] = field(default_factory=dict)
    digits: dict[int, str] = field(default_factory=dict)
    ten: str | None = None
    hundred: str | None = None
    after_n: str | None = None


def _h_row(p: str, b: str, h: str, *, four: str | None = None) -> _Counter:
    """Counters starting with h, like 杯 and 本: p after small tsu, b after ん."""
    digits = {1: "いっ" + p, 3: "さん" + b, 6: "ろっ" + p, 8: "はっ" + p}
    if four is not None:
        digits[4] = four
    return _Counter(
        kana=h,
        digits=digits,
        ten="じゅっ" + p,
        hundred="っ" + p,
        after_n=b,
    )


def _small_tsu(kana: str, *, hundred: bool = True, six: bool = True) -> _Counter:
    """Counters whose 1, 8 and 10 (and often 6 and 100) take a small tsu, like 個."""
    digits = {1: "いっ" + kana, 8: "はっ" + kana}
    if six:
        digits[6] = "ろっ" + kana
    return _Counter(
        kana=kana,
        digits=digits,
        ten="じゅっ" + kana,
        hundred="っ" + kana if hundred else None,
    )


COUNTERS: dict[str, _Counter] = {
    "杯": _h_row("ぱい", "ばい", "はい"),
    "本": _h_row("ぽん", "ぼん", "ほん"),
    "匹": _h_row("ぴき", "びき", "ひき"),
    "分": _h_row("ぷん", "ぷん", "ふん", four="よんぷん"),
    "個": _small_tsu("こ"),
    "冊": _small_tsu("さつ", hundred=False, six=False),
    "回": _small_tsu("かい"),
    "枚": _Counter("まい"),
    "台": _Counter("だい"),
    "人": _Counter("にん", exact={1: "ひとり", 2: "ふたり"}, digits={4: "よにん"}),
    "日": _Counter(
        "にち",
        exact={
            2: "ふつか",
            3: "みっか",
            4: "よっか",
            5: "いつか",
            6: "むいか",
            7: "なのか",
            8: "ようか",
            9: "ここのか",
            10: "とおか",
            20: "はつか",
        },
        digits={4: "よっか", 7: "しちにち", 9: "くにち"},
    ),
    "時": _Counter("じ", exact={0: "れいじ"}, digits={4: "よじ", 7: "しちじ", 9: "くじ"}),
    "月": _Counter("がつ", digits={4: "しがつ", 7: "しちがつ", 9: "くがつ"}),
    "年": _Counter("ねん", digits={4: "よねん"}),
    "年生": _Counter("ねんせい", digits={4: "よねんせい"}),
    "年間": _Counter("ねんかん", digits={4: "よねんかん"}),
    "時間": _Counter("じかん", digits={4: "よじかん", 9: "くじかん"}),
    "人組": _Counter(
        "にんぐみ", exact={1: "ひとりぐみ", 2: "ふたりぐみ"}, digits={4: "よにんぐみ"}
    ),
    "歳": _Counter(
        "さい",
        exact={20: "はたち"},
        digits={1: "いっさい", 8: "はっさい"},
        ten="じゅっさい",
    ),
    "円": _Counter("えん", digits={4: "よえん"}),
    "番": _Counter("ばん"),
    "階": _Counter(
        "かい",
        digits={1: "いっかい", 3: "さんがい", 6: "ろっかい", 8: "はっかい"},
        ten="じゅっかい",
        hundred="っかい",
    ),
    "羽": _Counter("わ", digits={3: "さんば"}, after_n="ば"),
    "頭": _small_tsu("とう", hundred=False, six=False),
    "つ": _Counter(
        "つ",
        exact={
            1: "ひとつ",
            2: "ふたつ",
            3: "みっつ",
            4: "よっつ",
            5: "いつつ",
            6: "むっつ",
            7: "ななつ",
            8: "やっつ",
            9: "ここのつ",
        },
    ),
}

# "つ" only follows 1 to 9; "10つ" is not a word.
_TSU_MAX = 9


def read_with_counter(n: int, counter: str, *, after_month: bool = False) -> str:
    """Read a number and the counter after it, applying sound changes."""
    rule = COUNTERS[counter]
    if counter == "日" and n == 1:
        return "ついたち" if after_month else "いちにち"
    if n in rule.exact:
        return rule.exact[n]
    if n == 0:
        return read_number(0) + rule.kana

    last = n % 10
    if last:
        if last in rule.digits:
            head = read_number(n - last) if n >= 10 else ""
            return head + rule.digits[last]
        return read_number(n) + rule.kana

    reading = read_number(n)
    if n % 100:
        if rule.ten is not None:
            return reading.removesuffix("じゅう") + rule.ten
    elif n % 1000:
        if rule.hundred is not None:
            return reading.removesuffix("く") + rule.hundred
    elif rule.after_n is not None:
        return reading + rule.after_n
    return reading + rule.kana


_KANJI_DIGITS = {"〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
_KANJI_DIGITS |= {"六": 6, "七": 7, "八": 8, "九": 9}
_KANJI_UNITS = {"十": 10, "百": 100, "千": 1000}


def parse_kanji_number(text: str) -> int | None:
    """Parse traditional kanji numerals such as 百二十 and 三千万. None if malformed."""
    total = 0
    group = 0
    digit: int | None = None
    # Units must get smaller within a group of four digits: 千, 百, 十.
    last_unit = 10_000
    for char in text:
        if char in _KANJI_DIGITS:
            if digit is not None:
                return None
            digit = _KANJI_DIGITS[char]
        elif char in _KANJI_UNITS:
            unit = _KANJI_UNITS[char]
            if unit >= last_unit:
                return None
            group += (1 if digit is None else digit) * unit
            last_unit = unit
            digit = None
        elif char == "万":
            group += digit or 0
            if group == 0 or total:
                return None
            total = group * 10_000
            group = 0
            last_unit = 10_000
            digit = None
        else:
            return None
    return total + group + (digit or 0)


# A long counter is not used when a verb starts at its last character; the
# number then takes the one character counter, as in 2000年 生まれ.
_VERB_AFTER: dict[str, str] = {
    # 生まれる, 生きる, 生える. Not 生まで, 生か, 生けど, 生みたい.
    "年生": "まれ|き[るたてなまろよず]|きられ|え[るたてなまろよず]",
    # 組む. Not 組も, 組まで, or 組みたい (like a trio).
    "人組": "ん[だで]|む|ま[なせれず]|み[まな]|め[るばなたて]|もう",
    # 間違える. Not 違う, which can also be 3年間 違う.
    "年間": "違え",
    "時間": "違え",
}


def _counter_pattern(counter: str) -> str:
    pattern = re.escape(counter)
    if counter in _VERB_AFTER:
        pattern += f"(?!{_VERB_AFTER[counter]})"
    return pattern


# Longer counters first, so 1年生 is not cut into 1年 and 生.
_COUNTER_PATTERN = "|".join(_counter_pattern(c) for c in sorted(COUNTERS, key=len, reverse=True))
# A plain run of digits, or digits with thousands separators such as 1,000.
_ARABIC = re.compile(
    rf"([0-9]{{1,3}}(?:,[0-9]{{3}})+(?![0-9])|[0-9]+)([万千百]?)((?:{_COUNTER_PATTERN})?)"
)
_KANJI = re.compile(rf"([〇一二三四五六七八九十百千万]+)({_COUNTER_PATTERN})")
_MULTIPLIERS = {"": 1, "百": 100, "千": 1000, "万": 10_000}
# Kanji numerals here are words, not counts; later steps read them.
_KANJI_WORDS = (
    "十分",
    "三日月",
    "四つ葉",
    "三つ葉",
    "四つ角",
    "三つ編み",
    "三つ子",
    "八つ当たり",
    "四つんばい",
    "一回り",
    "二回り",
    "一人前",
    "二人三脚",
    "千羽鶴",
    "五分五分",
)
_TOO_LARGE = MAX_NUMBER + 1


def _arabic_value(digits: str, multiplier: str) -> int:
    """Value of digits times a kanji multiplier. Anything over MAX_NUMBER is _TOO_LARGE."""
    digits = digits.replace(",", "").lstrip("0")
    # Check the length first: int() refuses very long digit strings.
    if len(digits) > len(str(MAX_NUMBER)):
        return _TOO_LARGE
    return min(int(digits or "0") * _MULTIPLIERS[multiplier], _TOO_LARGE)


def _number_segment(
    surface: str, value: int, counter: str, before: str, *, kanji: bool
) -> Segment | None:
    """Make a number segment, or None if the text should stay as it is."""
    if value > MAX_NUMBER:
        return None
    if counter == "つ" and not 1 <= value <= _TSU_MAX:
        counter = ""
    if not counter:
        # Kanji numerals without a counter are often parts of words, like 一緒.
        if kanji:
            return None
        return Segment(surface, read_number(value), "number")
    kana = read_with_counter(value, counter, after_month=before.endswith("月"))
    return Segment(surface + counter, kana, "number")


def _find(text: str, start: int) -> tuple[int, Segment] | None:
    """Find the next number in text at or after start. Returns its start and segment."""
    pos = start
    while pos < len(text):
        arabic = _ARABIC.search(text, pos)
        kanji = _KANJI.search(text, pos)
        candidates = [m for m in (arabic, kanji) if m is not None]
        if not candidates:
            return None
        match = min(candidates, key=lambda m: m.start())
        before = text[: match.start()]
        if match is arabic:
            digits, multiplier, counter = match.groups()
            value = _arabic_value(digits, multiplier)
            segment = _number_segment(digits + multiplier, value, counter, before, kanji=False)
        else:
            numeral, counter = match.groups()
            word = next((w for w in _KANJI_WORDS if text.startswith(w, match.start())), None)
            if word is not None:
                # Skip the whole word, so 五分五分 is not read from its second half.
                pos = match.start() + len(word)
                continue
            parsed = None
            # "〇" alone is a blank such as 〇月〇日, not zero.
            if set(numeral) != {"〇"}:
                parsed = parse_kanji_number(numeral)
            value = _TOO_LARGE if parsed is None else parsed
            segment = _number_segment(numeral, value, counter, before, kanji=True)
        if segment is not None:
            return match.start(), segment
        pos = match.end()
    return None


def convert_numbers(segments: list[Segment]) -> list[Segment]:
    """Turn numbers and the counter right after them into number segments.

    Segments that already have a reading are kept as they are.
    """
    result: list[Segment] = []
    for segment in segments:
        if segment.source is not None:
            result.append(segment)
            continue
        text = segment.surface
        pos = 0
        while (found := _find(text, pos)) is not None:
            start, number = found
            if start > pos:
                result.append(Segment(text[pos:start]))
            # "1日" right after a "1月" segment is "ついたち".
            if start == 0 and result and number.surface.endswith("日"):
                before = result[-1].surface
                if before.endswith("月") and number.kana == "いちにち":
                    number = Segment(number.surface, "ついたち", "number")
            result.append(number)
            pos = start + len(number.surface)
        if pos < len(text):
            result.append(Segment(text[pos:]))
    return result
