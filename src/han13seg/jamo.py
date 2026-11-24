"""텍스트 ↔ 자모 키.

이 표기법은 풀어쓰기입니다. 음절을 모아 쓰지 않고 자모를 한 칸에 하나씩 놓습니다.
칸 하나에 들어가는 자모를 **자모 키**라고 부르고, 한글 호환 자모(U+3131–U+3163)
가운데 글리프가 있는 40자(자음 19 + 모음 21)로 나타냅니다.

- `decompose`: 텍스트 → 자모 키 문자열. 자모 키가 될 수 없는 글자는 그대로 둡니다.
- `recompose`: 자모 키 문자열 → 텍스트.
- `tokenize`: `decompose`와 같은 일을 하되, 각 자모 키의 역할과 원문 위치를 함께 돌려줍니다.

외부 의존성이 없고 유니코드 DB도 쓰지 않습니다. 표 조회와 덧셈·나눗셈만 씁니다.
"""

from __future__ import annotations

from enum import Enum
from types import MappingProxyType
from typing import NamedTuple

__all__ = [
    "CHOSEONG",
    "JUNGSEONG",
    "JONGSEONG",
    "COMPOUND_FINALS",
    "CONSONANTS",
    "VOWELS",
    "JAMO_KEYS",
    "Role",
    "Token",
    "tokenize",
    "decompose",
    "recompose",
]

# 유니코드 순서 그대로의 표입니다. 문자열의 색인이 곧 코드포인트 오프셋입니다.
CHOSEONG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"  # 초성 U+1100–U+1112 (19)
JUNGSEONG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"  # 중성 U+1161–U+1175 (21)
JONGSEONG = "ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"  # 종성 U+11A8–U+11C2 (27)

# 겹받침 11종은 두 칸으로 나눠 씁니다. 된소리 받침 ㄲ · ㅆ은 한 칸입니다. 읽기 전용입니다.
COMPOUND_FINALS = MappingProxyType({
    "ㄳ": "ㄱㅅ",
    "ㄵ": "ㄴㅈ",
    "ㄶ": "ㄴㅎ",
    "ㄺ": "ㄹㄱ",
    "ㄻ": "ㄹㅁ",
    "ㄼ": "ㄹㅂ",
    "ㄽ": "ㄹㅅ",
    "ㄾ": "ㄹㅌ",
    "ㄿ": "ㄹㅍ",
    "ㅀ": "ㄹㅎ",
    "ㅄ": "ㅂㅅ",
})

CONSONANTS = CHOSEONG  # 자음 키 19자. 초성과 종성이 같은 키를 씁니다.
VOWELS = JUNGSEONG  # 모음 키 21자.
JAMO_KEYS = CONSONANTS + VOWELS  # 자모 키 40자. 유니코드 순서(자음 19 → 모음 21)입니다.

# 완성형 음절 블록의 산술 (유니코드 표준 3.12절의 한글 음절 분해와 같습니다).
_S_BASE = 0xAC00
_L_BASE = 0x1100
_V_BASE = 0x1161
_T_BASE = 0x11A7  # 종성 색인 0은 "받침 없음"이라 실제 종성은 _T_BASE + 1부터입니다.
_L_COUNT = 19
_V_COUNT = 21
_T_COUNT = 28
_N_COUNT = _V_COUNT * _T_COUNT  # 588
_S_COUNT = _L_COUNT * _N_COUNT  # 11,172

_COMPAT_FIRST = 0x3131
_COMPAT_LAST = 0x3163

_L_INDEX = {key: index for index, key in enumerate(CHOSEONG)}
_V_INDEX = {key: index for index, key in enumerate(JUNGSEONG)}
_T_INDEX = {key: index + 1 for index, key in enumerate(JONGSEONG)}
_JOIN = {pair: compound for compound, pair in COMPOUND_FINALS.items()}


class Role(Enum):
    """자모 키가 원문에서 맡았던 역할."""

    INITIAL = "initial"  # 초성
    MEDIAL = "medial"  # 중성
    FINAL = "final"  # 종성
    LETTER = "letter"  # 낱자모 — 호환 자모로 직접 쓰인 글자
    OTHER = "other"  # 자모 키가 아닌 글자 — 그대로 지나갑니다


class Token(NamedTuple):
    """자모 키 하나(또는 그대로 지나가는 글자 하나).

    `source_index`는 이 토큰이 나온 원문 글자의 위치입니다. 한 음절에서 나온
    토큰들은 같은 `source_index`를 가집니다.
    """

    char: str
    role: Role
    source_index: int


def _split(consonant: str) -> str:
    """겹받침이면 두 자음으로 나누고, 아니면 그대로 돌려줍니다."""
    return COMPOUND_FINALS.get(consonant, consonant)


def tokenize(text: str) -> list[Token]:
    """텍스트를 자모 키 토큰으로 풉니다.

    | 입력 | 처리 |
    |---|---|
    | 완성형 음절 U+AC00–U+D7A3 | 초성 · 중성 · (종성)으로 분해 |
    | 결합형 초성 U+1100–U+1112 · 중성 U+1161–U+1175 · 종성 U+11A8–U+11C2 | 해당 자모 키 |
    | 호환 자모 U+3131–U+3163 | 해당 자모 키 (낱자모) |
    | 그 밖의 글자 | 그대로 (`Role.OTHER`) |

    겹받침과 홀로 쓰인 겹자음은 두 토큰으로 나뉩니다. 옛한글 자모, 채움 문자,
    반각 자모는 다루지 않고 그대로 지나갑니다.
    """
    tokens: list[Token] = []
    for index, char in enumerate(text):
        code = ord(char)
        if _S_BASE <= code < _S_BASE + _S_COUNT:
            syllable = code - _S_BASE
            tokens.append(Token(CHOSEONG[syllable // _N_COUNT], Role.INITIAL, index))
            tokens.append(
                Token(JUNGSEONG[syllable % _N_COUNT // _T_COUNT], Role.MEDIAL, index)
            )
            final = syllable % _T_COUNT
            if final:
                for key in _split(JONGSEONG[final - 1]):
                    tokens.append(Token(key, Role.FINAL, index))
        elif _L_BASE <= code < _L_BASE + _L_COUNT:
            tokens.append(Token(CHOSEONG[code - _L_BASE], Role.INITIAL, index))
        elif _V_BASE <= code < _V_BASE + _V_COUNT:
            tokens.append(Token(JUNGSEONG[code - _V_BASE], Role.MEDIAL, index))
        elif _T_BASE < code < _T_BASE + _T_COUNT:
            for key in _split(JONGSEONG[code - _T_BASE - 1]):
                tokens.append(Token(key, Role.FINAL, index))
        elif _COMPAT_FIRST <= code <= _COMPAT_LAST:
            for key in _split(char):
                tokens.append(Token(key, Role.LETTER, index))
        else:
            tokens.append(Token(char, Role.OTHER, index))
    return tokens


def decompose(text: str) -> str:
    """텍스트를 자모 키 문자열로 풉니다.

    >>> decompose("값이 싸다")
    'ㄱㅏㅂㅅㅇㅣ ㅆㅏㄷㅏ'
    """
    return "".join(token.char for token in tokenize(text))


def _recompose_run(keys: list[str]) -> str:
    """자모 키만으로 이루어진 구간 하나를 음절로 묶습니다.

    1. "자음 + 모음"을 만나면 음절을 시작합니다.
    2. 뒤따르는 자음들 가운데 다음 모음 바로 앞의 하나는 다음 음절의 초성입니다.
    3. 나머지는 지금 음절의 종성입니다. 두 개가 겹받침을 이루면 합칩니다.

    현대 한글은 초성 자리를 ㅇ이 반드시 채우기 때문에 경계 표시가 없어도
    음절 경계가 정해집니다. 음절에 들지 못한 자모는 그대로 남깁니다.
    """
    out: list[str] = []
    position = 0
    count = len(keys)
    while position < count:
        key = keys[position]
        starts_syllable = (
            key in _L_INDEX
            and position + 1 < count
            and keys[position + 1] in _V_INDEX
        )
        if not starts_syllable:
            out.append(key)
            position += 1
            continue

        initial = _L_INDEX[key]
        medial = _V_INDEX[keys[position + 1]]
        position += 2

        # 뒤따르는 자음의 끝을 찾습니다. 구간에는 자음과 모음만 있으므로,
        # 끝이 구간 안이면 그 자리는 모음이고 바로 앞 자음은 다음 초성입니다.
        end = position
        while end < count and keys[end] in _L_INDEX:
            end += 1
        available = end - position - (1 if end < count else 0)

        final = 0
        if available >= 2 and keys[position] + keys[position + 1] in _JOIN:
            final = _T_INDEX[_JOIN[keys[position] + keys[position + 1]]]
            position += 2
        elif available >= 1 and keys[position] in _T_INDEX:
            final = _T_INDEX[keys[position]]
            position += 1

        out.append(chr(_S_BASE + (initial * _V_COUNT + medial) * _T_COUNT + final))
    return "".join(out)


def recompose(jamo: str) -> str:
    """자모 키 문자열을 텍스트로 되돌립니다.

    자모 키가 아닌 글자(공백 포함)에서 구간을 끊고, 구간마다 음절로 묶습니다.
    입력에 완성형 음절이나 결합형 자모가 섞여 있으면 먼저 자모 키로 풉니다.
    따라서 `recompose(text)`는 `recompose(decompose(text))`와 같습니다. 자모 키가
    아닌 글자는 그대로 지나갑니다.

    >>> recompose("ㄱㅏㅂㅅㅇㅣ ㅆㅏㄷㅏ")
    '값이 싸다'

    낱자모가 음절 뒤에 공백 없이 붙으면 그 음절에 묶입니다. 자음은 받침이 되고,
    모음은 앞 음절의 받침을 끌어와 새 음절을 만듭니다.

    >>> recompose("가ㅋ")
    '갘'
    >>> recompose("각ㅏ")
    '가가'
    """
    out: list[str] = []
    run: list[str] = []
    for token in tokenize(jamo):
        if token.role is Role.OTHER:
            if run:
                out.append(_recompose_run(run))
                run = []
            out.append(token.char)
        else:
            run.append(token.char)
    if run:
        out.append(_recompose_run(run))
    return "".join(out)
