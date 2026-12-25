"""전용 폰트 빌더.

글리프 표에서 13세그 폰트(TrueType · WOFF2)를 만듭니다. 변환기 없이 폰트만 지정하면
일반 한글 텍스트가 한 칸에 자모 하나씩 보입니다.

| 입력 | 폰트 안에서의 처리 |
|---|---|
| 완성형 음절 U+AC00–U+D7A3 | `ccmp`의 다중 치환으로 2–4칸으로 풉니다 |
| 결합형 자모 U+1100 · U+1161 · U+11A8대 | 칸 글리프에 직접 매핑. 겹받침 종성은 두 칸으로 풉니다 |
| 호환 자모 U+3131–U+3163 | 칸 글리프에 직접 매핑. 겹자음은 두 칸으로 풉니다 |
| 공백 (U+0020 · U+00A0 · 전각 공백과 그 밖의 공백 · 빈 글자로 쓰이는 U+3164 · U+FFA0) | 빈 칸 하나 (`BLANK_CODES`) |
| 결합형 채움 문자 U+115F · U+1160 | 폭도 윤곽도 없는 글리프 (`FILLER_CODES`) |
| 인쇄되는 ASCII U+0021–U+007E | 세그먼트 작업대에서 정한 글리프를 그 단계의 세그먼트로 그립니다. 기본은 패키지에 든 16세그먼트 표입니다 |

fontTools와 brotli가 있어야 합니다: `pip install "han13seg[font]"`.

    python -m han13seg font --out build/font

어느 세그먼트를 켜는지는 글리프 표가 정합니다. 켜진 세그먼트의 생김새는 `SegmentStyle`
(`han13seg.segments`에 있고 여기서도 쓸 수 있습니다), 폰트의 이름은 `FontNames`가 정합니다.

한글이 아닌 글자는 `AsciiGlyphs`가 정합니다. 주지 않으면 패키지에 든 표(`han13seg.asciitable`)의
기본 단계이고, `ascii=None`이면 한글과 공백만 든 폰트가 됩니다. 켜진 자리가 모두 추가(+) 묶음인 글자
(마침표 · 쉼표)는 앞 칸에 붙을 수 있을 때 폭 없이 칸과 칸 사이에 그려지고, 그렇지 않으면 제 칸을 가집니다.

`GhostLayer`를 주면 꺼진 세그먼트가 옅게 보이는 폰트가 됩니다(빈 칸에는 세그먼트 13개가 모두
옅게 보입니다). 칸 글리프마다 그 앞에 "옅은 13개"를 그리는 폭 없는 글리프를 하나 놓는 방식입니다.
옅은 층은 색 폰트 테이블(COLR 버전 0 · CPAL)로 넣고, 켜진 세그먼트는 보통의 글리프라서 어디서나
글자색으로 그려집니다. 색 폰트를 그리지 않는 환경에서는 보통 폰트와 똑같이 보입니다.

    python -m han13seg font --ghost --out build/font

꺼진 세그먼트를 보이는 방법이 하나 더 있습니다: `GhostOutline(width)` — 꺼진 세그먼트를 가는 테두리로 그립니다.
색 테이블이 없는 보통의 폰트이고(글리프의 순서와 치환 규칙이 보통 폰트와 같습니다), 테두리가 글자색을 따릅니다.

    python -m han13seg font --ghost-outline 2 --out build/font
"""

from __future__ import annotations

import calendar
import dataclasses
import hashlib
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

from . import asciitable, basesystem, cells, jamo, segsystem
from .segments import BOX_BOTTOM, BOX_LEFT, BOX_RIGHT, BOX_TOP, DEFAULT_VARIANT, SEGMENT_LINES, VARIANTS, Point, SegmentStyle, clockwise, signed_area
from .segments import _clip, _convex_overlap, _tidy, too_little_left, trim_outlines

__all__ = [
    "UNITS_PER_EM",
    "SEGMENT_LINES",
    "SegmentStyle",
    "FontNames",
    "GhostLayer",
    "GhostOutline",
    "variant_family",
    "variant_kinds",
    "check_variant",
    "write_variant",
    "AsciiGlyphs",
    "DEFAULT_ASCII",
    "ascii_glyph_name",
    "attached_glyph_name",
    "BLANK_CODES",
    "FILLER_CODES",
    "FILLER_GLYPH",
    "WIDE_SPACE_GLYPH",
    "GHOST_GLYPH",
    "UNDER_GLYPH",
    "ASCII_GHOST_GLYPH",
    "ASCII_UNDER_GLYPH",
    "SPACE_GONE_GLYPH",
    "glyph_order",
    "cell_glyph_name",
    "glyph_names_for",
    "build_font",
    "write_font",
]

UNITS_PER_EM = 1000

# 빈 칸 하나로 그리는 글자: 공백 · 줄바꿈 없는 공백 · 폭이 여러 가지인 공백(U+2000–U+200A) · 좁은 줄바꿈 없는 공백 · 수식 공백 ·
# 전각 공백 · 한글 채움 문자(호환 · 반각 — "빈 글자"로 쓰입니다). 칸의 줄이 어긋나지 않도록 모두 칸 하나의 폭입니다.
BLANK_CODES = (0x20, 0xA0, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000, 0x3164, 0xFFA0)
# 초성이나 중성의 빈자리를 채우는 결합형 문자(초성만 적을 때 뒤에 옵니다). 보이지 않고 폭도 없습니다.
FILLER_CODES = (0x115F, 0x1160)


_POSTSCRIPT_FORBIDDEN = set("[](){}<>/%")


@dataclass(frozen=True)
class FontNames:
    """폰트의 이름과 표기. 폰트 파일의 라이선스는 SIL OFL 1.1입니다(전문은 레포의 `OFL.txt`. 예약한 폰트 이름은 없습니다).

    `family`와 `style`은 ASCII로 적습니다(파일 이름과 PostScript 이름이 여기서 나옵니다).
    한글 이름은 `family_ko`에 적으면 한국어 이름 레코드로 함께 들어갑니다.
    """

    family: str = "Han13Seg"
    style: str = "Regular"
    family_ko: str | None = None
    copyright: str = "Copyright 2026 SoliEstre"
    license: str = (
        "This Font Software is licensed under the SIL Open Font License, Version 1.1. "
        "This license is available with a FAQ at: https://openfontlicense.org"
    )
    license_url: str = "https://openfontlicense.org"

    def __post_init__(self) -> None:
        for label, value in (("family", self.family), ("style", self.style)):
            if not value or not all(32 <= ord(char) <= 126 for char in value):
                raise ValueError(f"{label}은 ASCII 글자로 적어야 합니다 (한글 이름은 family_ko에): {value!r}")
        if len(self.family) > 31:
            raise ValueError(f"family가 31자를 넘습니다: {self.family!r}")
        name = self.postscript
        if len(name) > 63 or _POSTSCRIPT_FORBIDDEN & set(name):
            raise ValueError(f"PostScript 이름으로 쓸 수 없습니다 (63자 이하, []{{}}()<>/% 없이): {name!r}")

    @property
    def postscript(self) -> str:
        """PostScript 이름(name 6). 파일 이름으로도 씁니다."""
        return f"{self.family}-{self.style}".replace(" ", "")


FILLER_GLYPH = "filler"  # 결합형 채움 문자의 글리프. 폭도 윤곽도 없고, 마침표 · 쉼표가 붙는 규칙이 건너뜁니다
# 전각 공백(U+3000)의 빈 칸. 모양과 폭은 `space`와 같습니다. 보통 공백과 같은 글리프를 주면 Chrome · Edge가 폰트의 폭 대신
# 글자 크기만큼(1em)을 써서 칸의 줄이 어긋나고, 꺼진 세그먼트도 그려지지 않습니다(글리프가 다르면 폰트의 것을 그대로 씁니다).
WIDE_SPACE_GLYPH = "widespace"
GHOST_FAMILY = "Han13Seg Ghost"  # 꺼진 세그먼트가 보이는 폰트의 이름
GHOST_GLYPH = "ghost"  # 세그먼트 13개가 모두 든 글리프. 옅은 층의 도형입니다
UNDER_GLYPH = "under"  # 칸 글리프 앞에 놓이는, 폭도 윤곽도 없는 글리프. 옅은 층만 가집니다


@dataclass(frozen=True)
class GhostLayer:
    """꺼진 세그먼트를 옅게 보이는 층의 색. 0에서 1 사이의 값입니다. 잠정값입니다.

    색은 폰트에 고정됩니다. 글자색을 따라가지 못합니다(COLR 버전 0에는 "글자색을 옅게"가 없습니다).
    밝은 바탕과 어두운 바탕 모두에서 보이도록 반투명한 회색을 기본으로 둡니다. 웹에서는
    CSS의 `@font-palette-values`(`override-colors: 0 <색>`)로 바꿔 쓸 수 있습니다.
    """

    red: float = 0.5
    green: float = 0.5
    blue: float = 0.5
    alpha: float = 0.25

    def __post_init__(self) -> None:
        for label in ("red", "green", "blue", "alpha"):
            value = getattr(self, label)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError(f"{label}는 0에서 1 사이의 수여야 합니다: {value!r}")
        if round(self.alpha * 255) == 0:
            raise ValueError("alpha가 0이면 옅은 층이 보이지 않습니다")


OUTLINE_FAMILY = "Han13Seg Outline"  # 꺼진 세그먼트를 가는 테두리로 그리는 폰트의 이름. 뒤에 굵기가 붙습니다(Han13Seg Outline2)
MAX_OUTLINE = 20  # 테두리의 굵기의 상한 (폰트 단위)


@dataclass(frozen=True)
class GhostOutline:
    """꺼진 세그먼트를 **가는 테두리**로 그리는 구성. `width`는 테두리의 굵기입니다(폰트 단위 — 1000이 글자 크기).

    색 층이 없는 보통의 폰트입니다: 테두리가 글자색을 따르고, 색 폰트를 그리지 못하는 환경에서도 보입니다.
    글자가 작을수록 테두리가 옅어집니다. 기본은 2이고, 더 눈에 띄게 하려면 3입니다.
    """

    width: int = 2

    def __post_init__(self) -> None:
        if isinstance(self.width, bool) or not isinstance(self.width, int) or not 1 <= self.width <= MAX_OUTLINE:
            raise ValueError(f"테두리의 굵기는 1에서 {MAX_OUTLINE} 사이의 정수입니다 (폰트 단위): {self.width!r}")


def _default_family(ghost) -> str:
    """구성에 따른 이름."""
    if isinstance(ghost, GhostLayer):
        return GHOST_FAMILY
    if isinstance(ghost, GhostOutline):
        return f"{OUTLINE_FAMILY}{ghost.width}"
    return FontNames().family


@dataclass(frozen=True)
class AsciiGlyphs:
    """한글이 아닌 글자(인쇄되는 ASCII)의 글리프. 세그먼트 작업대가 내보낸 파일에서 옵니다(`segsystem.load`).

    `level`은 어느 단계의 세그먼트로 그릴지입니다(0이 가장 거친 단계). 주지 않으면 가장 세밀한 단계입니다.
    `source`는 출처 표시입니다. 적으면 폰트의 버전 문자열에 덧붙습니다. 파일에서 읽을 때는 `AsciiGlyphs.from_file`을
    쓰면 출처 표시가 저절로 붙습니다(적지 않으면, 글리프가 달라도 버전 문자열이 같은 폰트가 나옵니다).
    `extras`가 거짓이면 추가(+) 묶음 없이 그립니다. 그때의 모양을 따로 정한 글자(마침표 · 쉼표)는 그 모양으로
    그려지고, 따로 정하지 않았는데 추가 묶음만 켜던 글자는 빈 칸이 됩니다(`blank_codes`).

    패키지에 든 표는 `AsciiGlyphs.builtin(13)`처럼 세그먼트의 수로 고릅니다.

    켜진 자리가 모두 추가(+) 묶음인 글자(마침표 · 쉼표)는 앞 칸에 붙을 수 있으면 폭 없이 칸과 칸 사이에
    그려집니다. 붙을 수 없으면(앞에 칸이 없거나, 앞 칸에 이미 하나가 붙었거나, 앞 칸이 같은 세그먼트를 켜고
    있으면) 제 칸을 가집니다. 빈 칸 바로 뒤에서는 그 빈 칸의 자리에 놓입니다(빈 칸의 점이 켜진 모습 — `" .5"`는
    두 칸). 세그먼트 작업대의 미리보기와 같은 규칙이고, 잠정 동작입니다.
    """

    glyphs: segsystem.SegmentGlyphs
    level: int | None = None
    source: str = ""
    extras: bool = True

    def __post_init__(self) -> None:
        levels = self.glyphs.system.levels
        if self.level is not None and not (isinstance(self.level, int) and not isinstance(self.level, bool) and 0 <= self.level < levels):
            raise ValueError(f"단계는 0에서 {levels - 1} 사이입니다: {self.level!r}")
        if not isinstance(self.source, str) or not all(32 <= ord(char) <= 126 and char != ";" for char in self.source):
            raise ValueError(f"출처 표시는 ASCII 글자로 적습니다 (';' 없이): {self.source!r}")
        if not isinstance(self.extras, bool):
            raise ValueError(f"extras는 참 · 거짓으로 적습니다: {self.extras!r}")

    @classmethod
    def builtin(cls, segments: int = asciitable.DEFAULT_SEGMENTS, *, extras: bool = True) -> AsciiGlyphs:
        """패키지에 든 표. `segments`는 세그먼트의 수(13 · 14 · 16)이고, 주지 않으면 기본 단계(16)입니다.

        세그먼트의 도형은 처음 체계(`basesystem`)의 기본 변형 것입니다 — 한글의 기본 모양과 같은 변형입니다. 표를 만든 파일에
        적힌 체계의 도형으로 그리려면 `from_file`로 읽습니다.
        """
        return cls._packaged(DEFAULT_VARIANT, segments, extras)

    @classmethod
    def for_variant(cls, variant: str, segments: int = asciitable.DEFAULT_SEGMENTS, *, extras: bool = True) -> AsciiGlyphs:
        """패키지에 든 표의 글리프를, 대각선 처리의 변형(`segments.VARIANTS`)의 도형으로 그립니다.

        어느 세그먼트를 켜는지는 표 그대로이고, 세그먼트의 자리와 깎는 방식만 처음 체계(`basesystem`)의 그 변형 것입니다.
        """
        return cls._packaged(variant, segments, extras)

    @classmethod
    def _packaged(cls, variant: str, segments: int, extras: bool) -> AsciiGlyphs:
        table = asciitable.table(segments)
        system = segsystem.parse_system(basesystem.default_system(variant))
        if system.atoms() != table.glyphs.system.atoms():
            raise ValueError("패키지에 든 표의 조각이 처음 체계의 것과 다릅니다")  # 이름이 다르면 글리프를 옮길 수 없습니다
        level = [plain for plain, _ in system.counts()].index(segments)
        glyphs = dataclasses.replace(table.glyphs, system=system)
        return cls(glyphs, level, f"{_source_label(glyphs, level, extras, table.sha256)} {variant}", extras)

    @classmethod
    def from_file(cls, path: str | Path, level: int | None = None, *, extras: bool = True) -> AsciiGlyphs:
        """세그먼트 글리프 파일에서 읽습니다. 읽을 수 없거나 말이 되지 않으면 `ValueError`를 냅니다.

        출처 표시는 패키지에 든 표와 같은 꼴입니다: 그 단계의 세그먼트 수(추가 묶음의 수와 함께)와 파일 내용의
        해시 앞자리(`ascii16+2 1a2b3c4d`). 파일의 이름이나 경로는 적지 않습니다.
        """
        raw = segsystem.read_bytes(path)
        glyphs = segsystem.from_bytes(raw)
        resolved = cls(glyphs, level, extras=extras).resolved_level  # 단계가 맞는지도 여기서 확인됩니다
        return cls(glyphs, level, _source_label(glyphs, resolved, extras, hashlib.sha256(raw).hexdigest()), extras)

    @property
    def resolved_level(self) -> int:
        return self.glyphs.system.levels - 1 if self.level is None else self.level

    def blank_codes(self) -> list[int]:
        """이 구성에서 아무것도 켜지지 않는 글자의 코드. 추가 묶음 없이 그릴 때, 그때의 모양을 따로 정하지 않은 마침표 같은 글자입니다."""
        return [code for code, lit in _ascii_shown(self).items() if not lit]


def variant_family(variant: str, segments: int, ghost: GhostLayer | GhostOutline | None = None, *, extras: bool = False) -> str:
    """변형 폰트의 이름: `Han13Seg 16 Jail`. 추가(+) 묶음 둘이 있으면 세그먼트의 수 뒤에 `.2`가 붙고(`Han13Seg 16.2 Jail`), 꺼진 세그먼트를 보이면 ` Ghost`나 ` Outline2`가 붙습니다."""
    base = f"{FontNames().family} {segments}{'.2' if extras else ''} {variant.capitalize()}"
    if ghost is None:
        return base
    return base + (" Ghost" if isinstance(ghost, GhostLayer) else f" Outline{ghost.width}")


def variant_kinds() -> list[tuple[int, str, bool]]:
    """내는 변형 폰트들: (세그먼트의 수, 변형, 추가(+) 묶음이 있는가).

    13세그먼트는 한글만 담고 넷입니다(casket은 jail과 거의 같아 뺍니다). 14 · 16세그먼트는 다섯 변형을 추가 묶음이 있는
    것과 없는 것으로 나눠 열씩입니다.
    """
    kinds = [(13, name, False) for name in VARIANTS if name != "casket"]
    return kinds + [(count, name, extras) for count in (14, 16) for extras in (False, True) for name in VARIANTS]


def check_variant(
    variant: str, segments: int = 16, *, style: SegmentStyle | None = None, ghost: GhostLayer | GhostOutline | None = None, extras: bool = True
) -> None:
    """이 값으로 변형 폰트를 만들 수 있는지 도형만 그려 봅니다. 만들 수 없으면 `ValueError`를 냅니다. 파일은 쓰지 않습니다."""
    style = dataclasses.replace(style or SegmentStyle(), variant=variant)
    unlit = ghost if isinstance(ghost, GhostOutline) else None
    _cell_shapes(0, style, unlit)
    if segments != 13:
        _ascii_parts(AsciiGlyphs.for_variant(variant, segments, extras=extras), style, unlit)


def write_variant(
    out_dir: str | Path, variant: str, segments: int = 16, *, style: SegmentStyle | None = None, ghost: GhostLayer | GhostOutline | None = None, extras: bool = True
) -> dict[str, Path]:
    """대각선 처리의 변형 폰트 하나를 씁니다. 한글은 언제나 13세그먼트이고, `segments`는 ASCII를 그리는 세그먼트의 수입니다.

    13이면 한글과 공백만 담습니다 — ASCII는 글꼴 목록의 다음 폰트(14 · 16세그먼트 폰트)로 넘어갑니다. `style`의 변형은
    `variant`로 바뀝니다. `extras`가 거짓이면 추가(+) 묶음 없이 그립니다: 마침표 · 쉼표는 그때의 모양으로 제 칸을 가집니다
    (13세그먼트에는 ASCII가 없어 뜻이 없습니다).
    """
    extras = extras and segments != 13
    if (segments, variant, extras) not in variant_kinds():
        raise ValueError(f"그런 변형 폰트는 없습니다: {segments}세그먼트 {variant!r}")
    style = dataclasses.replace(style or SegmentStyle(), variant=variant)
    ascii_set = None if segments == 13 else AsciiGlyphs.for_variant(variant, segments, extras=extras)
    return write_font(out_dir, style=style, names=FontNames(family=variant_family(variant, segments, ghost, extras=extras)), ghost=ghost, ascii=ascii_set)


def _source_label(glyphs: segsystem.SegmentGlyphs, level: int, extras: bool, digest: str) -> str:
    """출처 표시: 그 단계의 세그먼트 수와 내용의 해시 앞자리 — `ascii16+2 1a2b3c4d`.

    추가 묶음을 넣고 그리면 그 수를 `+N`으로, 빼고 그리면 `-noextra`를 붙입니다. 세그먼트의 수가 같고 추가 묶음의
    수만 다른 단계들이 서로 다른 표시를 갖게 됩니다.
    """
    plain, extra = glyphs.system.counts()[level]
    tail = (f"+{extra}" if extra else "") if extras else "-noextra"
    return f"ascii{plain}{tail} {digest[:8]}"


# 폰트의 기본 구성에 드는 ASCII 글리프: 패키지에 든 표의 기본 단계(16세그먼트).
DEFAULT_ASCII = AsciiGlyphs.builtin()


class _Dot(NamedTuple):
    """점 세그먼트의 윤곽(폰트 좌표): 중심과 반지름."""

    cx: int
    cy: int
    r: int
    hole: bool = False  # 구멍으로 그립니다(방향을 뒤집어 — 테두리의 안쪽)


def _dot_polygon(dot: _Dot) -> list[Point]:
    """겹침을 따질 때 쓰는, 원에 가까운 16각형."""
    return [(round(dot.cx + dot.r * math.cos(-i * math.pi / 8)), round(dot.cy + dot.r * math.sin(-i * math.pi / 8))) for i in range(16)]


def _glyph(contours: list, *, overlapping: bool = False):
    """윤곽들로 글리프를 만듭니다. `overlapping`이면 "윤곽이 겹친다"는 표시를 답니다.

    겹친 윤곽은 같은 방향이라 그대로 채워집니다. 표시는 겹친 자리의 가장자리를 더 곱게
    그리라고 래스터라이저에 알려 주는 것입니다(OVERLAP_SIMPLE). 윤곽은 점의 목록(다각형)이거나 `_Dot`(원)입니다.
    """
    pen = TTGlyphPen(None)
    for contour in contours:
        if isinstance(contour, _Dot):
            # 원을 2차 곡선 여덟 조각으로 그립니다(시계 방향).
            reach = contour.r / math.cos(math.pi / 8)

            def at(step: float, radius: float, dot: _Dot = contour) -> Point:
                angle = (step if dot.hole else -step) * math.pi / 4  # 구멍은 시계 반대 방향
                return round(dot.cx + radius * math.cos(angle)), round(dot.cy + radius * math.sin(angle))

            pen.moveTo(at(0, contour.r))
            for step in range(8):
                pen.qCurveTo(at(step + 0.5, reach), at(step + 1, contour.r))
            pen.closePath()
            continue
        pen.moveTo(contour[0])
        for point in contour[1:]:
            pen.lineTo(point)
        pen.closePath()
    glyph = pen.glyph()
    if overlapping and glyph.numberOfContours > 0:
        glyph.flags[0] |= flagOverlapSimple
    return glyph


def _cell_contours(mask: int, style: SegmentStyle) -> list[list[Point]]:
    """마스크에서 켜진 세그먼트의 윤곽을 bit 순서(A → M)로 만듭니다."""
    return [style.outline(segment) for bit, segment in enumerate(SEGMENT_LINES) if mask >> bit & 1]


def _hull(points: list[Point]) -> list[Point]:
    """점들의 볼록 껍질(시계 방향, 한 직선 위의 점은 뺍니다)."""
    ordered = sorted(set(points))
    if len(ordered) < 3:
        return ordered

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point] = []
    upper: list[Point] = []
    for point in ordered:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    for point in reversed(ordered):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return (lower[:-1] + upper[:-1])[::-1]  # 위의 계산은 반시계 방향(위가 +)입니다


def _inset(outline: list[Point], width: float) -> list[Point]:
    """시계 방향의 윤곽(폰트 좌표)을 안쪽으로 `width`만큼 들인 윤곽. 들일 자리가 없으면 `ValueError`.

    윤곽의 볼록 껍질에서, 변마다 안쪽으로 `width`만큼 옮긴 직선으로 차례로 잘라 냅니다. 깎은 세그먼트의 윤곽은
    볼록하지만, 좌표를 정수로 반올림하면 짧은 변이 1단위쯤 거꾸로 꺾이거나 같은 점을 오가는 가시가 생깁니다.
    그런 변으로 자르면 안쪽 윤곽이 크게 잘려 테두리가 속까지 칠해지므로, 껍질을 씁니다(껍질과 윤곽의 차이는
    반올림의 1단위 안입니다).
    """
    hull = _hull(outline)
    polygon = [(float(x), float(y)) for x, y in hull]
    for (x0, y0), (x1, y1) in zip(hull, hull[1:] + hull[:1]):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length == 0:
            continue
        polygon = _clip(polygon, x0, y0, dy / length, -dx / length, width)  # 시계 방향(위가 +)에서는 오른쪽이 안쪽입니다
        if len(polygon) < 3:
            break
    inner = clockwise(_tidy([(round(x), round(y)) for x, y in polygon])) if len(polygon) >= 3 else []
    if len(inner) < 3 or signed_area(inner) == 0:
        raise ValueError(f"테두리(굵기 {width:g})가 세그먼트보다 굵어서 꺼진 세그먼트를 테두리로 그릴 수 없습니다")
    return inner


def _unlit(contour, ghost) -> list:
    """꺼진 세그먼트 하나를 그리는 윤곽들: 바깥 윤곽과, 방향을 뒤집은 안쪽 윤곽(구멍)."""
    if isinstance(contour, _Dot):
        if contour.r <= ghost.width:
            raise ValueError(f"테두리(굵기 {ghost.width})가 점보다 굵어서 꺼진 점을 테두리로 그릴 수 없습니다")
        return [contour, contour._replace(r=contour.r - ghost.width, hole=True)]
    return [contour, _inset(contour, ghost.width)[::-1]]


def _cell_shapes(mask: int, style: SegmentStyle, ghost=None) -> list:
    """칸 하나를 그리는 윤곽들: 켜진 세그먼트, 그리고 구성에 따라 꺼진 세그먼트(테두리 또는 전부)."""
    lit = _cell_contours(mask, style)
    if not isinstance(ghost, GhostOutline):
        return lit
    rest = [style.outline(segment) for bit, segment in enumerate(SEGMENT_LINES) if not mask >> bit & 1]
    return lit + [part for contour in rest for part in _unlit(contour, ghost)]


def _cell_overlaps(mask: int, pairs: set[frozenset[str]]) -> bool:
    """이 마스크에서 켜진 세그먼트 가운데 도형이 겹치는 쌍이 있는가."""
    lit = [segment for bit, segment in enumerate(SEGMENT_LINES) if mask >> bit & 1]
    return any(frozenset((a, b)) in pairs for index, a in enumerate(lit) for b in lit[index + 1 :])


def _unshaped_contours(style: SegmentStyle) -> list[list[Point]]:
    """치환이 적용되지 않았을 때 보이는 표시. 칸 가운데의 작은 마름모입니다.

    세그먼트로는 만들 수 없는 모양이라 어떤 글리프와도 헷갈리지 않습니다.
    """
    cx, cy = style.center()
    r = round(style.advance * 0.16)
    return [clockwise([(cx, cy + r), (cx + r, cy), (cx, cy - r), (cx - r, cy)])]


def _notdef_contours(style: SegmentStyle) -> list[list[Point]]:
    """폰트에 없는 글자의 표시. 얇은 테두리 상자 안에 대각선 하나입니다."""
    left, bottom = style.to_font(BOX_LEFT + 6, BOX_BOTTOM - 6)
    right, top = style.to_font(BOX_RIGHT - 6, BOX_TOP + 6)
    t = 24
    outer = clockwise([(left, bottom), (left, top), (right, top), (right, bottom)])
    inner = clockwise([(left + t, bottom + t), (left + t, top - t), (right - t, top - t), (right - t, bottom + t)])[::-1]
    slash = clockwise([(left + t, bottom + t), (left + t + t, bottom + t), (right - t, top - t), (right - t - t, top - t)])
    return [outer, inner, slash]


# ---------- 글리프 이름과 순서 ----------

def cell_glyph_name(key: str) -> str:
    """자모 키의 칸 글리프 이름."""
    return f"cell{ord(key):04X}"


def ascii_glyph_name(code: int) -> str:
    """ASCII 글자의 글리프 이름. 제 칸을 가진 모양입니다."""
    return f"ascii{code:04X}"


def attached_glyph_name(code: int) -> str:
    """앞 칸에 붙은 모양의 글리프 이름(마침표 · 쉼표처럼 추가 묶음만 켠 글자). 폭이 없습니다."""
    return f"attached{code:04X}"


ASCII_GHOST_GLYPH = "ghostascii"  # ASCII 칸의 세그먼트 전부 — 옅은 층의 도형
ASCII_UNDER_GLYPH = "underascii"  # ASCII 칸 앞에 놓이는, 폭도 윤곽도 없는 글리프
SPACE_GONE_GLYPH = "spacegone"  # 마침표 · 쉼표 바로 앞의 빈 칸이 바뀌는, 폭도 윤곽도 없는 글리프 (그 글자가 빈 칸의 자리에 놓입니다)


def _ascii_outlines(ascii_set: AsciiGlyphs, style: SegmentStyle) -> dict[str, list[Point] | _Dot]:
    """그 단계에서 보이는 세그먼트의 윤곽(폰트 좌표). 겹치는 쪽을 깎은 것입니다. 이름의 순서는 체계에 적힌 순서."""
    system = ascii_set.glyphs.system
    visible = system.frontier(ascii_set.resolved_level, extra=ascii_set.extras)
    halves = system.half_indices(visible)
    shapes = [
        {
            "kind": item.kind, "line": item.line, "at": item.at, "thickness": style.stroke * item.weight,
            "rank": item.rank, "flat": item.flat, "half": halves[index], "aim": item.aim, "slice": item.slice,
        }  # fmt: skip
        for index, item in enumerate(visible)
    ]
    result: dict[str, list[Point] | _Dot] = {}
    for item, shape, outline in zip(visible, shapes, trim_outlines(shapes, style.gap)):
        if item.kind == "dot":
            cx, cy = style.to_font(*item.at)
            contour: list[Point] | _Dot = _Dot(cx, cy, max(1, round(shape["thickness"] * style.scale / 2)))
            points = [(cx, cy - contour.r), (cx, cy + contour.r)]
        else:
            if too_little_left(item.line, shape["thickness"], outline, item.flat):
                raise ValueError(f"{item.id}: 겹치는 쪽을 깎고 나면 거의 남지 않습니다. 세그먼트의 자리나 깎임 순서, 두께 · 틈을 고쳐야 합니다")
            contour = points = clockwise(_tidy([style.to_font(x, y) for x, y in outline]))
            if len(points) < 3 or signed_area(points) == 0:
                raise ValueError(f"{item.id}: 세그먼트의 도형이 사라집니다 (두께가 너무 가늘거나 깎여서 남는 것이 없습니다)")
        if min(y for _, y in points) < -style.descent or max(y for _, y in points) > style.ascent:
            raise ValueError(f"{item.id}: 세그먼트가 세로 치수 밖으로 나갑니다 (허용 {-style.descent}–{style.ascent})")
        result[item.id] = contour
    return result


def _ascii_shown(ascii_set: AsciiGlyphs) -> dict[int, list[str]]:
    """글자의 코드 → 고른 단계에서 켜지는 세그먼트의 이름. 코드의 순서입니다."""
    level, system = ascii_set.resolved_level, ascii_set.glyphs.system
    shown = {code: ascii_set.glyphs.shown(code, level, extra=ascii_set.extras) for code in sorted(ascii_set.glyphs.glyphs)}
    # 마침표 · 쉼표는 추가(+) 묶음으로 그리거나 묶음 없이 그리거나 둘 중 하나입니다. 파일에 두 모양이 함께 켜져 있으면,
    # 추가 묶음이 있을 때는 그 조각만 켭니다(없을 때는 나머지만 남습니다).
    for code in (0x2C, 0x2E):
        extra = [name for name in shown.get(code, ()) if system.root(name).extra]
        if extra:
            shown[code] = extra
    return shown


def _ascii_marks(ascii_set: AsciiGlyphs, shown: dict[int, list[str]] | None = None) -> list[int]:
    """앞 칸에 붙을 수 있는 글자의 코드: 켜진 자리가 모두 추가(+) 묶음인 글자(마침표 · 쉼표)."""
    system = ascii_set.glyphs.system
    shown = _ascii_shown(ascii_set) if shown is None else shown
    return [code for code, names in shown.items() if names and all(system.root(name).extra for name in names)]


class _AsciiParts(NamedTuple):
    """폰트에 넣을 ASCII 쪽의 재료."""

    glyphs: dict[str, object]  # 글리프 이름 → 글리프 (제 칸을 가진 모양 + 앞 칸에 붙은 모양)
    cells: list[str]  # 제 칸을 가진 글리프의 이름들 (코드의 순서)
    attach: dict[str, tuple[str, list[str]]]  # 붙을 수 있는 글자 → (붙은 모양의 이름, 앞에 올 수 있는 ASCII 칸들)
    everything: list  # 그 단계에서 보이는 세그먼트 전부의 윤곽 (옅은 층의 도형)
    overlaps: bool  # 그 가운데 서로 겹치는 것이 있는가


def _ascii_parts(ascii_set: AsciiGlyphs, style: SegmentStyle, ghost=None) -> _AsciiParts:
    """ASCII 글리프들. 붙을 수 있는 글자(마침표 · 쉼표)는 모양이 둘입니다: 제 칸을 가진 것과, 앞 칸에 붙은 것.

    `ghost`가 테두리 구성이나 세그먼트 전부를 그리는 구성이면, 제 칸을 가진 모양에 꺼진 세그먼트(그 단계에서 보이는 것
    전부, 추가 묶음 포함)도 그립니다. 앞 칸에 붙은 모양은 켜진 것만 그립니다 — 그 칸의 꺼진 세그먼트는 앞 칸이 이미 그렸습니다.
    """
    outlines = _ascii_outlines(ascii_set, style)
    polygons = {name: _dot_polygon(contour) if isinstance(contour, _Dot) else contour for name, contour in outlines.items()}
    names = list(outlines)
    overlapping = {
        frozenset((a, b)) for index, a in enumerate(names) for b in names[index + 1 :] if _convex_overlap(polygons[a], polygons[b])
    }
    shown = _ascii_shown(ascii_set)
    glyphs: dict[str, object] = {}
    unlit = ghost if isinstance(ghost, GhostOutline) else None
    for code, lit in shown.items():
        overlap = any(frozenset((a, b)) in overlapping for index, a in enumerate(lit) for b in lit[index + 1 :])
        contours = [outlines[name] for name in lit]
        if unlit:  # 꺼진 세그먼트도 그립니다. 겹치는 쌍이 하나라도 있으면 표시를 답니다(꺼진 것의 윤곽도 들어가므로)
            contours += [part for name in names if name not in lit for part in _unlit(outlines[name], unlit)]
            overlap = bool(overlapping)
        glyphs[ascii_glyph_name(code)] = _glyph(contours, overlapping=overlap)
    attach: dict[str, tuple[str, list[str]]] = {}
    for code in _ascii_marks(ascii_set, shown):
        lit = shown[code]
        # 붙은 모양: 폭 없이, 한 칸 앞으로 당겨 그립니다. 앞 칸과 다음 칸 사이에 놓입니다.
        moved = [
            contour._replace(cx=contour.cx - style.advance) if isinstance(contour, _Dot) else [(x - style.advance, y) for x, y in contour]
            for contour in (outlines[name] for name in lit)
        ]
        overlap = any(frozenset((a, b)) in overlapping for index, a in enumerate(lit) for b in lit[index + 1 :])
        glyphs[attached_glyph_name(code)] = _glyph(moved, overlapping=overlap)
        # 같은 세그먼트를 이미 켠 칸에는 붙지 않습니다(붙으면 겹쳐 보이지 않습니다).
        hosts = [ascii_glyph_name(other) for other, theirs in shown.items() if not set(theirs) & set(lit)]
        attach[ascii_glyph_name(code)] = (attached_glyph_name(code), hosts)
    return _AsciiParts(glyphs, [ascii_glyph_name(code) for code in shown], attach, list(outlines.values()), bool(overlapping))


def _final_name(code: int) -> str:
    return f"final{code:04X}"


def _compat_name(code: int) -> str:
    return f"compat{code:04X}"


def _syllable_name(code: int) -> str:
    return f"syllable{code:04X}"


_COMPOUND_FINAL_CODES = [
    0x11A8 + offset for offset, key in enumerate(jamo.JONGSEONG) if key in jamo.COMPOUND_FINALS
]
_COMPOUND_COMPAT_CODES = sorted(ord(key) for key in jamo.COMPOUND_FINALS)
_SYLLABLE_CODES = range(0xAC00, 0xD7A4)


def glyph_order(*, ghost: bool = False, ascii: AsciiGlyphs | None = DEFAULT_ASCII) -> list[str]:
    """폰트의 글리프 순서. 글리프 번호는 이 목록의 색인입니다.

    `.notdef` · `space` · `unshaped`(풀리지 않음 표시) · 칸 글리프 40개(글리프 표의 순서) ·
    겹받침 종성 11개 · 겹자음 호환 자모 11개 · 완성형 음절 11,172개 · `filler`(채움 문자) ·
    `widespace`(전각 공백).

    ASCII 글리프(`ascii`)는 그 뒤에 붙습니다: 제 칸을 가진 모양이 글자 코드의 순서로, 이어서 앞 칸에 붙은
    모양(마침표 · 쉼표)이 코드의 순서로, 그런 글자가 있으면 끝에 `spacegone`(그 글자 앞에서 폭이 없어진 빈 칸).

    꺼진 세그먼트가 보이는 폰트(`ghost=True`)는 맨 뒤에 글리프가 더 붙습니다: `ghost`(세그먼트 13개
    전부 — 옅은 층의 도형) · `under`(칸 글리프 앞에 놓이는 폭 없는 글리프), ASCII가 있으면 ASCII 칸의 것 둘도.
    앞쪽의 번호는 보통 폰트와 같습니다.
    """
    order = [
        ".notdef",
        "space",
        "unshaped",
        *(cell_glyph_name(key) for key in cells.GLYPH_MASKS),
        *(_final_name(code) for code in _COMPOUND_FINAL_CODES),
        *(_compat_name(code) for code in _COMPOUND_COMPAT_CODES),
        *(_syllable_name(code) for code in _SYLLABLE_CODES),
        FILLER_GLYPH,
        WIDE_SPACE_GLYPH,
    ]
    if ascii:
        marks = _ascii_marks(ascii)
        order += [ascii_glyph_name(code) for code in sorted(ascii.glyphs.glyphs)]
        order += [attached_glyph_name(code) for code in marks]
        if marks:
            order.append(SPACE_GONE_GLYPH)
    if ghost:
        order += [GHOST_GLYPH, UNDER_GLYPH]
        if ascii:
            order += [ASCII_GHOST_GLYPH, ASCII_UNDER_GLYPH]
    return order


def glyph_names_for(text: str, *, ascii: AsciiGlyphs | None = DEFAULT_ASCII) -> list[str]:
    """텍스트가 이 폰트에서 풀려야 하는 글리프 이름의 열.

    칸 하나에 이름 하나입니다. 앞 칸에 붙은 글자(`attached…`)와, 마침표 · 쉼표에 자리를 내준 빈 칸
    (`spacegone`), 채움 문자(`filler`)만 제 칸이 없습니다.

    한글과 U+0020에 대해서는 `cells.encode`와 같은 칸 열입니다. 공백(`BLANK_CODES`)은
    `space`(전각 공백은 모양이 같은 `widespace`), 폰트에 없는 글자는 `.notdef`로 적습니다. 실제 화면에서는 폰트에 없는 글자를
    텍스트 엔진이 다른 폰트로 넘기는 것이 보통입니다.

    마침표 · 쉼표처럼 추가(+) 묶음만 켠 글자는, 앞에 글자의 칸이 있고 그 칸에 아직 붙은 것이 없고 그 칸이
    같은 세그먼트를 켜고 있지 않으면 앞 칸에 붙습니다. 그렇지 않으면 제 칸을 가집니다. 빈 칸(공백) 바로
    뒤에서는 그 빈 칸의 자리에 놓입니다: 빈 칸은 `spacegone`(폭 없음)이 되고 그 글자가 제 칸을 가집니다.
    채움 문자(`FILLER_CODES`)는 이 규칙에서 없는 것과 같습니다.
    """
    shown = _ascii_shown(ascii) if ascii else {}
    marks = set(_ascii_marks(ascii, shown)) if ascii else set()
    names: list[str] = []
    host: set[str] | None = None  # 바로 앞의 칸이 켠 세그먼트. 붙을 수 없는 자리이면 None
    chars = jamo.decompose(text)
    for index, char in enumerate(chars):
        code = ord(char)
        if char in cells.GLYPH_MASKS:
            names.append(cell_glyph_name(char))
            host = set()
        elif code in FILLER_CODES:
            names.append(FILLER_GLYPH)
        elif code in BLANK_CODES:
            # 바로 뒤가 마침표 · 쉼표이면 빈 칸이 자리를 내줍니다. 그 글자는 붙지 않고 제 칸을 가집니다.
            after = next((ord(item) for item in chars[index + 1 :] if ord(item) not in FILLER_CODES), None)
            gives_way = after in marks
            names.append(SPACE_GONE_GLYPH if gives_way else WIDE_SPACE_GLYPH if code == 0x3000 else "space")
            host = None
        elif code in shown:
            lit = set(shown[code])
            if code in marks and host is not None and not host & lit:
                names.append(attached_glyph_name(code))
                host = None  # 한 칸에는 하나만 붙습니다
            else:
                names.append(ascii_glyph_name(code))
                host = lit
        else:
            names.append(".notdef")
            host = None
    return names


def _character_map() -> dict[int, str]:
    cmap = {**dict.fromkeys(BLANK_CODES, "space"), 0x3000: WIDE_SPACE_GLYPH, **dict.fromkeys(FILLER_CODES, FILLER_GLYPH)}
    for offset, key in enumerate(jamo.CHOSEONG):
        cmap[0x1100 + offset] = cell_glyph_name(key)
    for offset, key in enumerate(jamo.JUNGSEONG):
        cmap[0x1161 + offset] = cell_glyph_name(key)
    for offset, key in enumerate(jamo.JONGSEONG):
        code = 0x11A8 + offset
        cmap[code] = _final_name(code) if key in jamo.COMPOUND_FINALS else cell_glyph_name(key)
    for code in range(0x3131, 0x3164):
        key = chr(code)
        cmap[code] = _compat_name(code) if key in jamo.COMPOUND_FINALS else cell_glyph_name(key)
    for code in _SYLLABLE_CODES:
        cmap[code] = _syllable_name(code)
    return cmap


def _features(*, ghost: bool = False, ascii_cells: list[str] | None = None, attach: dict[str, tuple[str, list[str]]] | None = None) -> str:
    """`ccmp`의 치환 규칙. 음절은 초성별 룩업 19개로 나눕니다(다중 치환).

    ASCII가 있으면 그 뒤에 룩업이 둘 붙습니다(문맥 치환). 음절이 칸으로 풀린 뒤에 적용됩니다.

    - `mark_attach`: 마침표 · 쉼표처럼 추가(+) 묶음만 켠 글자를, 붙을 수 있는 칸 바로 뒤에서 "앞 칸에 붙은
      모양"으로 바꿉니다. 붙을 수 있는 칸은 한글의 칸과 같은 세그먼트를 켜지 않은 ASCII 칸입니다. 붙은 모양은
      그 목록에 없으므로 한 칸에는 하나만 붙습니다.
    - 두 룩업 모두 첫 규칙이 "폰트에 없는 글자(`.notdef`)가 사이에 있으면 하지 않는다"입니다. 텍스트 엔진은
      보이지 않는 서식 문자(소프트 하이픈 U+00AD · 폭 없는 공백 U+200B 등)를 문맥에서 건너뛰는데, 그런 글자는
      줄이 바뀔 수 있는 자리이기도 해서, 건너뛰어 붙이면 Firefox에서 줄의 처음에 폭 없는 글자가 남습니다.
      규칙에 그 글자를 적어 두면 건너뛰지 않고 걸립니다.
    - 채움 문자의 글리프(`filler`)는 건너뜁니다: GDEF에서 "표시(mark)"로 분류하고 두 룩업에 `IgnoreMarks`를 줍니다.
      초성만 적은 글자(초성 + U+1160) 뒤의 마침표도 그 초성의 칸에 붙습니다.
    - `blank_mark`: 그런 글자 바로 앞의 빈 칸(공백)을 폭 없는 `spacegone`으로 바꿉니다. 글자는 제 칸을 가진
      모양 그대로이므로, 보이는 것은 "빈 칸의 점이 켜진 것"입니다. 빈 칸을 붙을 수 있는 칸으로 두지 않는 까닭:
      브라우저(Firefox)는 글을 다 풀어 놓은 뒤에 줄의 처음과 끝의 공백을 없애고 다시 풀지 않아서, 공백에 붙은
      폭 없는 글자가 줄 밖에 그려집니다. 이 방식에서는 공백이 없어져도 글자의 칸이 그대로 남습니다.

    꺼진 세그먼트가 보이는 폰트(`ghost`)에는 맨 끝에 룩업이 더 붙습니다: 칸 글리프마다 그 앞에
    `under`를 놓습니다. 풀린 칸에도 낱자모의 칸에도 똑같이 놓이고, 앞 칸에 붙은 글자에는 놓이지 않습니다.
    """

    def rule(source: str, keys: str) -> str:
        return f"sub {source} by {' '.join(cell_glyph_name(key) for key in keys)};"

    lookups: dict[str, list[str]] = {"final_split": [], "compat_split": []}
    for code in _COMPOUND_FINAL_CODES:
        lookups["final_split"].append(rule(_final_name(code), jamo.decompose(chr(code))))
    for code in _COMPOUND_COMPAT_CODES:
        lookups["compat_split"].append(rule(_compat_name(code), jamo.decompose(chr(code))))
    for code in _SYLLABLE_CODES:
        name = f"syllable_{(code - 0xAC00) // 588:02d}"
        lookups.setdefault(name, []).append(rule(_syllable_name(code), jamo.decompose(chr(code))))
    if attach:
        plain = " ".join(map(cell_glyph_name, cells.GLYPH_MASKS))
        marks = " ".join(attach)
        lookups["blank_mark"] = ["lookupflag IgnoreMarks;", f"ignore sub [space {WIDE_SPACE_GLYPH}]' .notdef;", f"sub [space {WIDE_SPACE_GLYPH}]' [{marks}] by {SPACE_GONE_GLYPH};"]
        lookups["mark_attach"] = ["lookupflag IgnoreMarks;", f"ignore sub .notdef [{marks}]';"] + [
            f"sub [{plain} {' '.join(hosts)}] {name}' by {attached};" if hosts else f"sub [{plain}] {name}' by {attached};"
            for name, (attached, hosts) in attach.items()
        ]
    if ghost:
        lookups["ghost_under"] = [f"sub {name} by {UNDER_GLYPH} {name};" for name in map(cell_glyph_name, cells.GLYPH_MASKS)]
        if ascii_cells:  # ASCII 칸(폭이 있는 것)에도 그 칸의 옅은 층을 앞에 놓습니다
            lookups["ascii_under"] = [f"sub {name} by {ASCII_UNDER_GLYPH} {name};" for name in ascii_cells]

    # ASCII가 있으면 라틴 글자의 글에도 치환이 걸리도록 그 문자 체계를 함께 적습니다.
    latin = "languagesystem latn dflt;\n" if ascii_cells else ""
    parts = [f"languagesystem DFLT dflt;\n{latin}languagesystem hang dflt;\nlanguagesystem hang KOR;\n"]
    for name, rules in lookups.items():
        parts.append(f"lookup {name} {{\n  " + "\n  ".join(rules) + f"\n}} {name};\n")
    if attach:
        parts.append(f"table GDEF {{\n  GlyphClassDef , , [{FILLER_GLYPH}], ;\n}} GDEF;\n")
    parts.append("feature ccmp {\n" + "".join(f"  lookup {name};\n" for name in lookups) + "} ccmp;\n")
    return "".join(parts)


def _timestamp() -> int:
    """폰트에 적는 만든 시각. 글리프 표를 내보낸 시각으로 고정해서, 같은 입력이면 같은 파일이 나오게 합니다."""
    parsed = time.strptime(cells.GLYPH_SOURCE_EXPORTED_AT[:19], "%Y-%m-%dT%H:%M:%S")
    epoch_1904 = calendar.timegm((1904, 1, 1, 0, 0, 0))
    return calendar.timegm(parsed) - epoch_1904


def _version(package_version: str | None = None, ascii: AsciiGlyphs | None = None) -> tuple[float, str]:
    """`head.fontRevision`과 버전 문자열(name 5).

    패키지 버전 `X.Y.Z`를 폰트의 관례대로 `X.NNN`(NNN = Y × 10 + Z)으로 옮깁니다.
    예: 0.1.0 → 0.010, 0.1.2 → 0.012, 1.12.3 → 1.123. 버전 문자열에는 패키지 버전 전체와
    글리프 표의 출처(해시 앞자리)를 덧붙입니다. ASCII 글리프에 출처 표시가 있으면 그것도 덧붙입니다.
    """
    if package_version is None:
        from . import __version__ as package_version
    match = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", package_version)
    if not match:
        raise ValueError(f"버전을 읽을 수 없습니다: {package_version!r}")
    major, minor, patch = int(match[1]), int(match[2]), int(match[3] or 0)
    if minor > 99 or patch > 9:
        raise ValueError(f"폰트 버전으로 옮길 수 없습니다 (부 버전 99 이하, 수정 버전 9 이하): {package_version!r}")
    number = minor * 10 + patch
    source = cells.GLYPH_SOURCE_SHA256[:8]
    extra = f"; {ascii.source}" if ascii and ascii.source else ""
    return round(major + number / 1000, 3), f"Version {major}.{number:03d}; {package_version}; glyphs {source}{extra}"


def build_font(
    style: SegmentStyle | None = None,
    names: FontNames | None = None,
    *,
    ghost: GhostLayer | GhostOutline | None = None,
    ascii: AsciiGlyphs | None = DEFAULT_ASCII,
) -> TTFont:
    """폰트를 만들어 `TTFont`로 돌려줍니다. 파일로 쓰려면 `write_font`를 씁니다.

    `ascii`를 주지 않으면 패키지에 든 ASCII 글리프의 기본 단계가 들어갑니다. `None`이면 한글과 공백만 듭니다.
    `ghost`는 꺼진 세그먼트를 보이는 방법입니다: `GhostLayer`(옅은 색 층) · `GhostOutline`(가는 테두리).
    주지 않으면 켜진 세그먼트만 그립니다.
    """
    if ghost is not None and not isinstance(ghost, (GhostLayer, GhostOutline)):
        raise ValueError(f"ghost는 GhostLayer · GhostOutline 가운데 하나입니다: {ghost!r}")
    style = style or SegmentStyle()
    names = names or FontNames(family=_default_family(ghost))
    # 색 층은 글리프를 더 가집니다. 테두리는 글리프의 순서가 보통 폰트와 같고, 칸의 윤곽만 다릅니다.
    unlit = ghost if isinstance(ghost, GhostOutline) else None
    ghost = ghost if isinstance(ghost, GhostLayer) else None
    order = glyph_order(ghost=ghost is not None, ascii=ascii)
    zero_width = {UNDER_GLYPH, ASCII_UNDER_GLYPH, FILLER_GLYPH}  # 폭이 없는 글리프

    overlapping = {frozenset(pair) for pair in style.overlapping_pairs()}
    glyphs = {
        ".notdef": _glyph(_notdef_contours(style)),
        "space": _glyph(_cell_shapes(0, style, unlit), overlapping=bool(unlit) and bool(overlapping)),  # 빈 칸: 꺼진 13개
        "unshaped": _glyph(_unshaped_contours(style)),
        FILLER_GLYPH: _glyph([]),
    }
    glyphs[WIDE_SPACE_GLYPH] = _glyph(_cell_shapes(0, style, unlit), overlapping=bool(unlit) and bool(overlapping))
    for key, mask in cells.GLYPH_MASKS.items():
        # 꺼진 세그먼트도 그리는 구성에서는 13개가 모두 들어가므로, 겹치는 쌍이 하나라도 있으면 표시를 답니다.
        overlap = bool(overlapping) if unlit else _cell_overlaps(mask, overlapping)
        glyphs[cell_glyph_name(key)] = _glyph(_cell_shapes(mask, style, unlit), overlapping=overlap)
    # 치환되기 전의 글리프(겹받침 · 겹자음 · 음절)는 모두 `unshaped`를 가리키는 합성 글리프입니다.
    # 도형을 11,000번 넘게 되풀이해 적지 않기 위해서입니다.
    pen = TTGlyphPen(glyphs)
    pen.addComponent("unshaped", (1, 0, 0, 1, 0, 0))
    placeholder = pen.glyph()
    if ghost:
        # 옅은 층의 도형. 세그먼트 13개를 한 글리프에 담습니다 — 세그먼트끼리 겹치는 자리가 두 번
        # 칠해져 진해지지 않도록, 층 하나로 한 번에 칠합니다.
        everything = (1 << len(SEGMENT_LINES)) - 1
        glyphs[GHOST_GLYPH] = _glyph(_cell_contours(everything, style), overlapping=bool(overlapping))
        glyphs[UNDER_GLYPH] = _glyph([])
    ascii_cells: list[str] = []
    attach: dict[str, tuple[str, list[str]]] = {}
    if ascii:
        parts = _ascii_parts(ascii, style, unlit)
        glyphs.update(parts.glyphs)
        ascii_cells, attach = parts.cells, parts.attach
        zero_width |= {attached for attached, _ in attach.values()}
        if attach:  # 마침표 · 쉼표 바로 앞의 빈 칸이 바뀌는 글리프: 폭도 윤곽도 없습니다
            glyphs[SPACE_GONE_GLYPH] = _glyph([])
            zero_width.add(SPACE_GONE_GLYPH)
        if ghost:
            glyphs[ASCII_GHOST_GLYPH] = _glyph(parts.everything, overlapping=parts.overlaps)
            glyphs[ASCII_UNDER_GLYPH] = _glyph([])
    for name in order:
        glyphs.setdefault(name, placeholder)

    builder = FontBuilder(UNITS_PER_EM, isTTF=True)
    builder.setupGlyphOrder(order)
    cmap = _character_map()
    if ascii:
        cmap.update({code: ascii_glyph_name(code) for code in ascii.glyphs.glyphs})
    builder.setupCharacterMap(cmap)
    builder.setupGlyf(glyphs)
    glyf = builder.font["glyf"]
    # 모든 글리프의 폭이 같습니다(.notdef 포함). 고정폭 폰트로 표시하기 때문입니다.
    # 예외: 꺼진 세그먼트가 보이는 폰트의 `under`(뒤따르는 칸 글리프와 같은 자리에 그려집니다),
    # 앞 칸에 붙은 모양의 ASCII 글자(마침표 · 쉼표), 그런 글자에 자리를 내준 빈 칸(`spacegone`), 채움 문자(`filler`)는 폭이 없습니다.
    builder.setupHorizontalMetrics(
        {
            name: (0 if name in zero_width else style.advance, glyf[name].xMin if glyf[name].numberOfContours else 0)
            for name in order
        }
    )
    builder.setupHorizontalHeader(ascent=style.ascent, descent=-style.descent, lineGap=0)

    revision, version = _version(ascii=ascii)
    full_name = f"{names.family} {names.style}"
    strings: dict[str, object] = {
        "copyright": names.copyright,
        "familyName": names.family,
        "styleName": names.style,
        "uniqueFontIdentifier": f"{names.postscript};{version}",
        "fullName": full_name,
        "version": version,
        "psName": names.postscript,
        "licenseDescription": names.license,
        "licenseInfoURL": names.license_url,
    }
    if names.family_ko:
        strings["familyName"] = {"en": names.family, "ko": names.family_ko}
        strings["fullName"] = {"en": full_name, "ko": f"{names.family_ko} {names.style}"}
    builder.setupNameTable(strings, mac=False)

    thickness = style.line_thickness
    builder.setupOS2(
        version=4,
        sTypoAscender=style.ascent,
        sTypoDescender=-style.descent,
        sTypoLineGap=0,
        usWinAscent=style.ascent,
        usWinDescent=style.descent,
        xAvgCharWidth=style.advance,
        fsSelection=0x40 | 0x80,  # REGULAR · USE_TYPO_METRICS
        fsType=0,  # 설치 · 문서 내장에 제한이 없습니다
        achVendID="NONE",
        ulCodePageRange1=(1 << 19) | (1 << 21),  # 한국어 완성형(949) · 조합형(1361)
        ulCodePageRange2=0,
        yStrikeoutSize=thickness,
        yStrikeoutPosition=style.center()[1] + thickness // 2,
        ySubscriptXSize=round(UNITS_PER_EM * 0.65),
        ySubscriptYSize=round(UNITS_PER_EM * 0.6),
        ySubscriptXOffset=0,
        ySubscriptYOffset=round(UNITS_PER_EM * 0.075),
        ySuperscriptXSize=round(UNITS_PER_EM * 0.65),
        ySuperscriptYSize=round(UNITS_PER_EM * 0.6),
        ySuperscriptXOffset=0,
        ySuperscriptYOffset=round(UNITS_PER_EM * 0.35),
    )
    os2 = builder.font["OS/2"]
    os2.recalcUnicodeRanges(builder.font)
    # 공백 때문에 켜지는 표시를 끕니다: 기본 라틴(0. ASCII 글리프가 있으면 둡니다) · 라틴-1(1) · 문장 부호(31) ·
    # 한중일 기호와 문장 부호(48) · 반각과 전각(68).
    os2.setUnicodeRanges(os2.getUnicodeRanges() - ({1, 31, 48, 68} if ascii else {0, 1, 31, 48, 68}))
    os2.panose.bFamilyType = 2
    os2.panose.bProportion = 9  # 고정폭
    builder.setupPost(
        keepGlyphNames=False,
        isFixedPitch=1,
        underlineThickness=thickness,
        underlinePosition=-(style.descent // 2) + thickness // 2,
    )

    addOpenTypeFeaturesFromString(builder.font, _features(ghost=ghost is not None, ascii_cells=ascii_cells, attach=attach))

    if ghost:
        # 색 층을 가진 글리프는 칸 앞에 놓이는 `under`와 빈 칸(전각 공백의 것까지 둘)뿐입니다. 모두 옅은 13개만 그립니다.
        # 켜진 세그먼트는 색 층에 넣지 않습니다 — 칸 글리프를 보통의 글리프로 두어야 어느 엔진에서나
        # 글자색으로 그려집니다(색 층의 "글자색" 칠을 검정으로 그리는 엔진이 있습니다).
        layers = {UNDER_GLYPH: [(GHOST_GLYPH, 0)], "space": [(GHOST_GLYPH, 0)], WIDE_SPACE_GLYPH: [(GHOST_GLYPH, 0)]}
        if ascii:
            layers[ASCII_UNDER_GLYPH] = [(ASCII_GHOST_GLYPH, 0)]
        builder.setupCOLR(layers, version=0)
        builder.setupCPAL([[(ghost.red, ghost.green, ghost.blue, ghost.alpha)]])

    font = builder.font
    # 힌팅이 없는 폰트의 관례: 모든 크기에서 격자 맞춤과 부드러운 표시를 켭니다.
    gasp = newTable("gasp")
    gasp.version = 1
    gasp.gaspRange = {0xFFFF: 0x000F}
    font["gasp"] = gasp

    font["head"].fontRevision = revision
    font["head"].created = font["head"].modified = _timestamp()
    font.recalcTimestamp = False
    # 테이블을 싸는 방식이 설치된 도구에 따라 달라지지 않게 합니다.
    font.cfg["fontTools.ttLib.tables.otBase:USE_HARFBUZZ_REPACKER"] = False
    return font


def write_font(
    out_dir: str | Path,
    *,
    style: SegmentStyle | None = None,
    names: FontNames | None = None,
    ghost: GhostLayer | GhostOutline | None = None,
    ascii: AsciiGlyphs | None = DEFAULT_ASCII,
) -> dict[str, Path]:
    """폰트를 TrueType(.ttf)과 WOFF2(.woff2)로 씁니다. `{"ttf": 경로, "woff2": 경로}`를 돌려줍니다.

    `ghost`를 주면 꺼진 세그먼트가 보이는 폰트를 씁니다. 이름을 주지 않으면 구성에 따라 `Han13Seg Ghost`(옅은 색 층) ·
    `Han13Seg Outline2`(가는 테두리, 뒤의 수는 굵기)입니다.
    `ascii`는 한글이 아닌 글자(인쇄되는 ASCII)의 글리프입니다. 주지 않으면 패키지에 든 표의 기본 단계(16세그먼트),
    `None`이면 넣지 않습니다.
    WOFF2에는 `brotli` 패키지가 필요합니다. 없으면 아무것도 쓰지 않고 `ImportError`를 냅니다.
    """
    import brotli  # noqa: F401  (없으면 파일을 쓰기 전에 알립니다)

    names = names or FontNames(family=_default_family(ghost))
    font = build_font(style, names, ghost=ghost, ascii=ascii)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {"ttf": out / f"{names.postscript}.ttf", "woff2": out / f"{names.postscript}.woff2"}
    font.save(paths["ttf"])

    web = TTFont(paths["ttf"], recalcTimestamp=False)
    web.flavor = "woff2"
    web.save(paths["woff2"])
    return paths
