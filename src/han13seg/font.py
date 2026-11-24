"""전용 폰트 빌더.

글리프 표에서 13세그 폰트(TrueType · WOFF2)를 만듭니다. 변환기 없이 폰트만 지정하면
일반 한글 텍스트가 한 칸에 자모 하나씩 보입니다.

| 입력 | 폰트 안에서의 처리 |
|---|---|
| 완성형 음절 U+AC00–U+D7A3 | `ccmp`의 다중 치환으로 2–4칸으로 풉니다 |
| 결합형 자모 U+1100 · U+1161 · U+11A8대 | 칸 글리프에 직접 매핑. 겹받침 종성은 두 칸으로 풉니다 |
| 호환 자모 U+3131–U+3163 | 칸 글리프에 직접 매핑. 겹자음은 두 칸으로 풉니다 |
| 공백 U+0020 · U+00A0 | 빈 칸 |

fontTools와 brotli가 있어야 합니다: `pip install "han13seg[font]"`.

    python -m han13seg font --out build/font

어느 세그먼트를 켜는지는 글리프 표가 정합니다. 이 모듈이 정하는 것은 켜진 세그먼트의
생김새(`SegmentStyle`)와 폰트의 이름(`FontNames`)뿐입니다.
"""

from __future__ import annotations

import calendar
import math
import re
import time
from dataclasses import dataclass
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable

from . import cells, jamo

__all__ = [
    "UNITS_PER_EM",
    "SEGMENT_LINES",
    "SegmentStyle",
    "FontNames",
    "glyph_order",
    "cell_glyph_name",
    "glyph_names_for",
    "build_font",
    "write_font",
]

UNITS_PER_EM = 1000

# 세그먼트 13개의 중심선. 글리프 에디터와 같은 좌표계입니다:
# 칸은 가로 4–96, 세로 4–168이고 세로는 아래로 갈수록 커집니다. 순서는 bit 0(A) … bit 12(M).
SEGMENT_LINES: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {
    "A": ((22, 12), (78, 12)),
    "B": ((88, 22), (88, 76)),
    "C": ((88, 96), (88, 150)),
    "D": ((22, 160), (78, 160)),
    "E": ((12, 96), (12, 150)),
    "F": ((12, 22), (12, 76)),
    "G": ((22, 86), (78, 86)),
    "H": ((24, 26), (39, 70)),
    "I": ((50, 22), (50, 75)),
    "J": ((76, 26), (61, 70)),
    "K": ((24, 146), (39, 102)),
    "L": ((50, 97), (50, 150)),
    "M": ((76, 146), (61, 102)),
}
_BOX_LEFT, _BOX_RIGHT, _BOX_TOP, _BOX_BOTTOM = 4, 96, 4, 168
_NBSP = chr(0xA0)

Point = tuple[int, int]


# TODO(Estre): 세그먼트의 생김새를 정해 주세요.
#   지금 값은 글리프 에디터의 선을 그대로 빌린 잠정값입니다.
#   - stroke: 세그먼트의 두께 (에디터 좌표. 칸의 높이가 164입니다)
#   - advance: 칸 하나의 폭 (폰트 단위. 1000이 글자 크기와 같습니다)
#   - outline(): 세그먼트의 끝 모양. 지금은 양 끝이 뾰족한 육각형입니다
#   바꾼 뒤 `python -m han13seg font --out build/font`로 다시 만들면 됩니다.
@dataclass(frozen=True)
class SegmentStyle:
    """켜진 세그먼트가 어떻게 생겼는가. 어느 세그먼트를 켜는지와는 관계없습니다.

    말이 되지 않는 값(두께 0, 칸보다 좁은 폭, 세로 치수를 벗어나는 도형)이면 `ValueError`를 냅니다.
    """

    stroke: float = 8.0
    advance: int = 600
    scale: float = 5.0
    ascent: int = 880
    descent: int = 120

    def __post_init__(self) -> None:
        if not self.stroke > 0:
            raise ValueError(f"stroke는 0보다 커야 합니다: {self.stroke}")
        if not self.scale > 0:
            raise ValueError(f"scale은 0보다 커야 합니다: {self.scale}")
        if self.ascent <= 0 or self.descent < 0:
            raise ValueError(f"ascent는 양수, descent는 0 이상이어야 합니다: {self.ascent}, {self.descent}")
        box = (_BOX_RIGHT - _BOX_LEFT) * self.scale
        if self.advance < box:
            raise ValueError(f"advance({self.advance})가 칸의 폭({box:g})보다 작습니다. 이웃한 칸이 겹칩니다")
        points = [point for segment in SEGMENT_LINES for point in self.outline(segment)]
        xs, ys = [x for x, _ in points], [y for _, y in points]
        if min(xs) < 0 or max(xs) > self.advance:
            raise ValueError(f"세그먼트가 칸의 폭 밖으로 나갑니다 (x {min(xs)}–{max(xs)}, 폭 {self.advance})")
        if min(ys) < -self.descent or max(ys) > self.ascent:
            raise ValueError(
                f"세그먼트가 세로 치수 밖으로 나갑니다 (y {min(ys)}–{max(ys)}, 허용 {-self.descent}–{self.ascent})"
            )

    def to_font(self, x: float, y: float) -> Point:
        """에디터 좌표를 폰트 좌표로 옮깁니다. 칸을 폭의 가운데에 놓고, 위아래를 뒤집습니다."""
        left = (self.advance - (_BOX_RIGHT - _BOX_LEFT) * self.scale) / 2
        return round(left + (x - _BOX_LEFT) * self.scale), round((_BOX_BOTTOM - y) * self.scale)

    def outline(self, segment: str) -> list[Point]:
        """세그먼트 하나의 윤곽. 중심선을 따라가는, 양 끝이 뾰족한 육각형입니다."""
        (x0, y0), (x1, y1) = SEGMENT_LINES[segment]
        length = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        nx, ny = -uy, ux
        half = self.stroke / 2
        corners = [
            (x0 - ux * half, y0 - uy * half),
            (x0 + nx * half, y0 + ny * half),
            (x1 + nx * half, y1 + ny * half),
            (x1 + ux * half, y1 + uy * half),
            (x1 - nx * half, y1 - ny * half),
            (x0 - nx * half, y0 - ny * half),
        ]
        return _clockwise([self.to_font(x, y) for x, y in corners])

    def center(self) -> Point:
        """칸의 가운데."""
        return self.to_font((_BOX_LEFT + _BOX_RIGHT) / 2, (_BOX_TOP + _BOX_BOTTOM) / 2)

    @property
    def line_thickness(self) -> int:
        """밑줄과 취소선의 두께. 세그먼트 두께의 절반이라 세그먼트와 구별됩니다."""
        return max(1, round(self.stroke * self.scale / 2))


_POSTSCRIPT_FORBIDDEN = set("[](){}<>/%")


@dataclass(frozen=True)
class FontNames:
    """폰트의 이름과 표기. 정식 명칭과 폰트의 라이선스가 정해질 때까지의 잠정값입니다.

    `family`와 `style`은 ASCII로 적습니다(파일 이름과 PostScript 이름이 여기서 나옵니다).
    한글 이름은 `family_ko`에 적으면 한국어 이름 레코드로 함께 들어갑니다.
    """

    family: str = "Han13Seg"
    style: str = "Regular"
    family_ko: str | None = None
    copyright: str = "Copyright 2026 SoliEstre"
    license: str = "Licensed under the Apache License, Version 2.0"
    license_url: str = "https://www.apache.org/licenses/LICENSE-2.0"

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


def _signed_area(contour: list[Point]) -> int:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(contour, contour[1:] + contour[:1]))


def _clockwise(contour: list[Point]) -> list[Point]:
    """TrueType에서 채워지는 윤곽은 시계 방향입니다."""
    return contour if _signed_area(contour) < 0 else contour[::-1]


def _glyph(contours: list[list[Point]]):
    pen = TTGlyphPen(None)
    for contour in contours:
        pen.moveTo(contour[0])
        for point in contour[1:]:
            pen.lineTo(point)
        pen.closePath()
    return pen.glyph()


def _cell_contours(mask: int, style: SegmentStyle) -> list[list[Point]]:
    """마스크에서 켜진 세그먼트의 윤곽을 bit 순서(A → M)로 만듭니다."""
    return [style.outline(segment) for bit, segment in enumerate(SEGMENT_LINES) if mask >> bit & 1]


def _unshaped_contours(style: SegmentStyle) -> list[list[Point]]:
    """치환이 적용되지 않았을 때 보이는 표시. 칸 가운데의 작은 마름모입니다.

    세그먼트로는 만들 수 없는 모양이라 어떤 글리프와도 헷갈리지 않습니다.
    """
    cx, cy = style.center()
    r = round(style.advance * 0.16)
    return [_clockwise([(cx, cy + r), (cx + r, cy), (cx, cy - r), (cx - r, cy)])]


def _notdef_contours(style: SegmentStyle) -> list[list[Point]]:
    """폰트에 없는 글자의 표시. 얇은 테두리 상자 안에 대각선 하나입니다."""
    left, bottom = style.to_font(_BOX_LEFT + 6, _BOX_BOTTOM - 6)
    right, top = style.to_font(_BOX_RIGHT - 6, _BOX_TOP + 6)
    t = 24
    outer = _clockwise([(left, bottom), (left, top), (right, top), (right, bottom)])
    inner = _clockwise([(left + t, bottom + t), (left + t, top - t), (right - t, top - t), (right - t, bottom + t)])[::-1]
    slash = _clockwise([(left + t, bottom + t), (left + t + t, bottom + t), (right - t, top - t), (right - t - t, top - t)])
    return [outer, inner, slash]


# ---------- 글리프 이름과 순서 ----------

def cell_glyph_name(key: str) -> str:
    """자모 키의 칸 글리프 이름."""
    return f"cell{ord(key):04X}"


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


def glyph_order() -> list[str]:
    """폰트의 글리프 순서. 글리프 번호는 이 목록의 색인입니다.

    `.notdef` · `space` · `unshaped`(풀리지 않음 표시) · 칸 글리프 40개(글리프 표의 순서) ·
    겹받침 종성 11개 · 겹자음 호환 자모 11개 · 완성형 음절 11,172개.
    """
    return [
        ".notdef",
        "space",
        "unshaped",
        *(cell_glyph_name(key) for key in cells.GLYPH_MASKS),
        *(_final_name(code) for code in _COMPOUND_FINAL_CODES),
        *(_compat_name(code) for code in _COMPOUND_COMPAT_CODES),
        *(_syllable_name(code) for code in _SYLLABLE_CODES),
    ]


def glyph_names_for(text: str) -> list[str]:
    """텍스트가 이 폰트에서 풀려야 하는 글리프 이름의 열. 칸 하나에 이름 하나입니다.

    한글과 U+0020에 대해서는 `cells.encode`와 같은 칸 열입니다. 공백(U+0020 · U+00A0)은
    `space`, 폰트에 없는 글자는 `.notdef`로 적습니다. 실제 화면에서는 폰트에 없는 글자를
    텍스트 엔진이 다른 폰트로 넘기는 것이 보통입니다.
    """
    names = []
    for char in jamo.decompose(text):
        if char in cells.GLYPH_MASKS:
            names.append(cell_glyph_name(char))
        elif char in (" ", _NBSP):
            names.append("space")
        else:
            names.append(".notdef")
    return names


def _character_map() -> dict[int, str]:
    cmap = {0x20: "space", 0xA0: "space"}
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


def _features() -> str:
    """`ccmp`의 다중 치환 규칙. 음절은 초성별 룩업 19개로 나눕니다."""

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

    parts = ["languagesystem DFLT dflt;\nlanguagesystem hang dflt;\nlanguagesystem hang KOR;\n"]
    for name, rules in lookups.items():
        parts.append(f"lookup {name} {{\n  " + "\n  ".join(rules) + f"\n}} {name};\n")
    parts.append("feature ccmp {\n" + "".join(f"  lookup {name};\n" for name in lookups) + "} ccmp;\n")
    return "".join(parts)


def _timestamp() -> int:
    """폰트에 적는 만든 시각. 글리프 표를 내보낸 시각으로 고정해서, 같은 입력이면 같은 파일이 나오게 합니다."""
    parsed = time.strptime(cells.GLYPH_SOURCE_EXPORTED_AT[:19], "%Y-%m-%dT%H:%M:%S")
    epoch_1904 = calendar.timegm((1904, 1, 1, 0, 0, 0))
    return calendar.timegm(parsed) - epoch_1904


def _version(package_version: str | None = None) -> tuple[float, str]:
    """`head.fontRevision`과 버전 문자열(name 5).

    패키지 버전 `X.Y.Z`를 폰트의 관례대로 `X.NNN`(NNN = Y × 10 + Z)으로 옮깁니다.
    예: 0.1.0 → 0.010, 0.1.2 → 0.012, 1.12.3 → 1.123. 버전 문자열에는 패키지 버전 전체와
    글리프 표의 출처(해시 앞자리)를 덧붙입니다.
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
    return round(major + number / 1000, 3), f"Version {major}.{number:03d}; {package_version}; glyphs {source}"


def build_font(style: SegmentStyle | None = None, names: FontNames | None = None) -> TTFont:
    """폰트를 만들어 `TTFont`로 돌려줍니다. 파일로 쓰려면 `write_font`를 씁니다."""
    style = style or SegmentStyle()
    names = names or FontNames()
    order = glyph_order()

    glyphs = {
        ".notdef": _glyph(_notdef_contours(style)),
        "space": _glyph([]),
        "unshaped": _glyph(_unshaped_contours(style)),
    }
    for key, mask in cells.GLYPH_MASKS.items():
        glyphs[cell_glyph_name(key)] = _glyph(_cell_contours(mask, style))
    # 치환되기 전의 글리프(겹받침 · 겹자음 · 음절)는 모두 `unshaped`를 가리키는 합성 글리프입니다.
    # 도형을 11,000번 넘게 되풀이해 적지 않기 위해서입니다.
    pen = TTGlyphPen(glyphs)
    pen.addComponent("unshaped", (1, 0, 0, 1, 0, 0))
    placeholder = pen.glyph()
    for name in order[len(glyphs) :]:
        glyphs[name] = placeholder

    builder = FontBuilder(UNITS_PER_EM, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(_character_map())
    builder.setupGlyf(glyphs)
    glyf = builder.font["glyf"]
    # 모든 글리프의 폭이 같습니다(.notdef 포함). 고정폭 폰트로 표시하기 때문입니다.
    builder.setupHorizontalMetrics(
        {name: (style.advance, glyf[name].xMin if glyf[name].numberOfContours else 0) for name in order}
    )
    builder.setupHorizontalHeader(ascent=style.ascent, descent=-style.descent, lineGap=0)

    revision, version = _version()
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
    # 공백 두 글자 때문에 켜지는 "기본 라틴 · 라틴-1" 표시를 끕니다. 이 폰트에는 라틴 글자가 없습니다.
    os2.ulUnicodeRange1 &= ~0b11
    os2.panose.bFamilyType = 2
    os2.panose.bProportion = 9  # 고정폭
    builder.setupPost(
        keepGlyphNames=False,
        isFixedPitch=1,
        underlineThickness=thickness,
        underlinePosition=-(style.descent // 2) + thickness // 2,
    )

    addOpenTypeFeaturesFromString(builder.font, _features())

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
    out_dir: str | Path, *, style: SegmentStyle | None = None, names: FontNames | None = None
) -> dict[str, Path]:
    """폰트를 TrueType(.ttf)과 WOFF2(.woff2)로 씁니다. `{"ttf": 경로, "woff2": 경로}`를 돌려줍니다.

    WOFF2에는 `brotli` 패키지가 필요합니다. 없으면 아무것도 쓰지 않고 `ImportError`를 냅니다.
    """
    import brotli  # noqa: F401  (없으면 파일을 쓰기 전에 알립니다)

    names = names or FontNames()
    font = build_font(style, names)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {"ttf": out / f"{names.postscript}.ttf", "woff2": out / f"{names.postscript}.woff2"}
    font.save(paths["ttf"])

    web = TTFont(paths["ttf"], recalcTimestamp=False)
    web.flavor = "woff2"
    web.save(paths["woff2"])
    return paths
