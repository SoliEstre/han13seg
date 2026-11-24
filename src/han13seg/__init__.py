"""한글 13세그먼트 표기 체계 — 글리프 검증기와 변환 코어.

    >>> import han13seg
    >>> han13seg.decompose("값이")
    'ㄱㅏㅂㅅㅇㅣ'
    >>> han13seg.recompose("ㄱㅏㅂㅅㅇㅣ")
    '값이'
    >>> han13seg.decode(han13seg.encode("값이 싸다"))
    '값이 싸다'

글리프 검증기는 `han13seg.glyphfile` 모듈에 있습니다.
"""

from .cells import (
    BLANK,
    GLYPH_MASKS,
    GLYPH_SOURCE_EXPORTED_AT,
    GLYPH_SOURCE_SHA256,
    REPLACEMENT,
    CellError,
    DecodeError,
    EncodeError,
    decode,
    encode,
)
from .jamo import JAMO_KEYS, Role, Token, decompose, recompose, tokenize

__version__ = "0.1.0.dev0"

__all__ = [
    "BLANK",
    "GLYPH_MASKS",
    "GLYPH_SOURCE_EXPORTED_AT",
    "GLYPH_SOURCE_SHA256",
    "JAMO_KEYS",
    "REPLACEMENT",
    "CellError",
    "DecodeError",
    "EncodeError",
    "Role",
    "Token",
    "decode",
    "decompose",
    "encode",
    "recompose",
    "tokenize",
]
