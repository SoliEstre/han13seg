"""자모 키 ↔ 셀.

셀은 디스플레이의 한 칸이고 16bit 정수 하나입니다. bit 0–12가 세그먼트 A–M이고
bit 13–15는 예약입니다. 글리프마다 13bit 마스크가 다르기 때문에, 셀 값만 보고도
어떤 자모인지 되찾을 수 있습니다.

- `encode`: 텍스트 → 셀 목록
- `decode`: 셀 목록 → 텍스트

아래 동작은 **잠정**입니다. 이진 포맷과 한글 이외 글자의 처리가 정해지면 바뀔 수 있습니다.

- 공백(U+0020)은 빈 셀 `0x0000`으로 나타냅니다. 다른 공백 문자(탭 · 줄바꿈 등)는 셀이 없습니다.
- 셀로 나타낼 수 없는 글자(숫자 · 영문 · 문장부호 등)와 뜻을 알 수 없는 셀은
  `errors` 인자에 따라 처리합니다.
- 예약 비트(bit 13–15)가 켜진 셀은 뜻이 정해지지 않았으므로 알 수 없는 셀로 다룹니다.
"""

from __future__ import annotations

import operator
from collections.abc import Iterable
from types import MappingProxyType

from . import _glyph_table
from .jamo import Role, recompose, tokenize

__all__ = [
    "BLANK",
    "GLYPH_MASKS",
    "GLYPH_SOURCE_SHA256",
    "GLYPH_SOURCE_EXPORTED_AT",
    "REPLACEMENT",
    "CellError",
    "EncodeError",
    "DecodeError",
    "encode",
    "decode",
]

BLANK = 0x0000  # 빈 셀 (잠정)
REPLACEMENT = "\ufffd"  # 뜻을 알 수 없는 셀을 "replace"로 풀 때 넣는 글자 (U+FFFD)

# 자모 키 → 13bit 마스크. 읽기 전용입니다.
# 순서는 글리프 정의 파일의 순서(기본 자음 14 → 된소리 5 → 기본 모음 10 → 복합 모음 11)입니다.
GLYPH_MASKS = MappingProxyType(dict(_glyph_table.GLYPH_MASKS))

# 이 표를 만든 글리프 정의 파일의 SHA-256과 내보낸 시각. 파생물에 출처를 남길 때 씁니다.
GLYPH_SOURCE_SHA256 = _glyph_table.SOURCE_SHA256
GLYPH_SOURCE_EXPORTED_AT = _glyph_table.SOURCE_EXPORTED_AT

_KEY_OF_MASK = {mask: key for key, mask in GLYPH_MASKS.items()}

_ERROR_MODES = ("strict", "replace", "ignore")


class CellError(ValueError):
    """셀 변환에서 난 오류."""


class EncodeError(CellError):
    """셀로 나타낼 수 없는 글자를 만났습니다.

    `char`는 그 글자, `index`는 원문에서의 위치입니다.
    """

    def __init__(self, char: str, index: int) -> None:
        super().__init__(char, index)
        self.char = char
        self.index = index

    def __str__(self) -> str:
        codes = " ".join(f"U+{ord(c):04X}" for c in self.char)
        return f"셀로 나타낼 수 없는 글자 {self.char!r} ({codes}), 위치 {self.index}"


class DecodeError(CellError):
    """뜻을 알 수 없는 셀을 만났습니다.

    `cell`은 그 값, `index`는 셀 목록에서의 위치, `reason`은 까닭을 가리키는 코드입니다.

    | `reason` | 뜻 |
    |---|---|
    | `"not-int"` | 셀이 정수가 아닙니다 |
    | `"out-of-range"` | 16bit 범위(0–0xFFFF)를 벗어납니다 |
    | `"reserved-bits"` | 예약 비트(bit 13–15)가 켜져 있습니다 |
    | `"unknown-cell"` | 글리프 표에 없는 13bit 패턴입니다 |
    """

    REASONS = MappingProxyType(
        {
            "not-int": "셀이 정수가 아닙니다",
            "out-of-range": "셀이 16bit 범위를 벗어납니다",
            "reserved-bits": "예약 비트가 켜진 셀입니다",
            "unknown-cell": "글리프 표에 없는 셀입니다",
        }
    )

    def __init__(self, cell: object, index: int, reason: str) -> None:
        super().__init__(cell, index, reason)
        self.cell = cell
        self.index = index
        self.reason = reason

    def __str__(self) -> str:
        cell = self.cell
        if isinstance(cell, int) and not isinstance(cell, bool):
            shown = f"0x{cell:04X}" if 0 <= cell <= 0xFFFF else hex(cell)
        else:
            shown = ascii(cell)
        return f"{self.REASONS.get(self.reason, self.reason)}: {shown}, 위치 {self.index}"


def _check_mode(errors: str) -> None:
    if errors not in _ERROR_MODES:
        raise ValueError(f"errors는 {_ERROR_MODES} 가운데 하나여야 합니다: {errors!r}")


def encode(text: str, *, errors: str = "strict") -> list[int]:
    """텍스트를 셀 목록으로 바꿉니다.

    `errors`는 셀로 나타낼 수 없는 글자를 만났을 때의 동작입니다.

    - `"strict"` (기본): `EncodeError`를 냅니다.
    - `"replace"`: 빈 셀을 넣습니다.
    - `"ignore"`: 건너뜁니다.

    >>> encode("가") == [GLYPH_MASKS["ㄱ"], GLYPH_MASKS["ㅏ"]]
    True
    """
    _check_mode(errors)
    cells: list[int] = []
    for token in tokenize(text):
        if token.role is not Role.OTHER:
            cells.append(GLYPH_MASKS[token.char])
        elif token.char == " ":
            cells.append(BLANK)
        elif errors == "strict":
            raise EncodeError(token.char, token.source_index)
        elif errors == "replace":
            cells.append(BLANK)
    return cells


def _classify(cell: object) -> tuple[str | None, str | None]:
    """셀 하나를 `(자모 키 또는 공백, 오류 코드)`로 풉니다. 둘 중 하나만 채워집니다."""
    if isinstance(cell, bool):  # True/False는 정수의 하위형이지만 셀로 보지 않습니다
        return None, "not-int"
    try:
        value = operator.index(cell)  # int뿐 아니라 numpy 정수 같은 정수형도 받습니다
    except TypeError:
        return None, "not-int"
    if value == BLANK:
        return " ", None
    key = _KEY_OF_MASK.get(value)
    if key is not None:
        return key, None
    if not 0 <= value <= 0xFFFF:
        return None, "out-of-range"
    if value >> 13:
        return None, "reserved-bits"
    return None, "unknown-cell"


def decode(cells: Iterable[int], *, errors: str = "strict") -> str:
    """셀 목록을 텍스트로 되돌립니다.

    셀은 정수 값의 열이면 됩니다(`list` · `tuple` · `array.array("H")` · numpy 정수 배열 등).
    바이트열을 그대로 넘기면 바이트 하나하나가 셀로 읽히므로, 16bit 값으로 풀어서 넘깁니다.

    `errors`는 글리프 표에 없는 셀(예약 비트가 켜진 셀 · 16bit를 벗어난 값 포함)을
    만났을 때의 동작입니다.

    - `"strict"` (기본): `DecodeError`를 냅니다.
    - `"replace"`: U+FFFD를 넣습니다.
    - `"ignore"`: 건너뜁니다.

    정수가 아닌 값은 데이터가 아니라 호출의 잘못이므로 `errors`와 관계없이
    `DecodeError`(`reason="not-int"`)를 냅니다.

    >>> decode(encode("값이 싸다"))
    '값이 싸다'
    """
    _check_mode(errors)
    keys: list[str] = []
    for index, cell in enumerate(cells):
        key, reason = _classify(cell)
        if key is not None:
            keys.append(key)
        elif errors == "strict" or reason == "not-int":
            raise DecodeError(cell, index, reason)
        elif errors == "replace":
            keys.append(REPLACEMENT)
    return recompose("".join(keys))
