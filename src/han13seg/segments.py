"""세그먼트의 위치와 생김새.

세그먼트 13개가 칸 안의 어디에 있는지(`SEGMENT_LINES`)와, 켜진 세그먼트를 어떤 도형으로
그리는지(`SegmentStyle`)를 정합니다. 어느 세그먼트를 켜는지는 여기서 정하지 않습니다 —
그것은 글리프 표의 몫입니다.

폰트 빌더와 조정 도구(`tools/segment-style/index.html`)가 같은 도형을 씁니다.
외부 패키지가 필요 없습니다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "SEGMENT_LINES",
    "BOX_LEFT",
    "BOX_RIGHT",
    "BOX_TOP",
    "BOX_BOTTOM",
    "MAX_STROKE",
    "MAX_ADVANCE",
    "MAX_SCALE",
    "Point",
    "SegmentStyle",
    "signed_area",
    "clockwise",
]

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
BOX_LEFT, BOX_RIGHT, BOX_TOP, BOX_BOTTOM = 4, 96, 4, 168

# 값의 상한. 이보다 크면 폰트 파일에 적을 수 없거나(좌표가 16bit를 넘습니다) 뜻이 없습니다.
MAX_STROKE = BOX_BOTTOM - BOX_TOP  # 칸의 높이
MAX_ADVANCE = 32767
MAX_SCALE = 100

Point = tuple[int, int]


def signed_area(contour: list[Point]) -> int:
    """윤곽의 부호 있는 넓이의 두 배. 음수면 시계 방향입니다(위가 +인 좌표에서)."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(contour, contour[1:] + contour[:1]))


def clockwise(contour: list[Point]) -> list[Point]:
    """윤곽을 시계 방향으로 맞춥니다. TrueType에서 채워지는 윤곽의 방향입니다."""
    return contour if signed_area(contour) < 0 else contour[::-1]


def _convex_overlap(first: list[Point], second: list[Point]) -> bool:
    """볼록한 두 윤곽이 넓이를 가지고 겹치는가 (분리축 검사). 맞닿기만 한 것은 겹침이 아닙니다."""
    for contour in (first, second):
        for (x0, y0), (x1, y1) in zip(contour, contour[1:] + contour[:1]):
            ax, ay = y0 - y1, x1 - x0  # 이 변에 수직인 축
            if ax == 0 and ay == 0:
                continue
            a = [x * ax + y * ay for x, y in first]
            b = [x * ax + y * ay for x, y in second]
            if max(a) <= min(b) or max(b) <= min(a):
                return False
    return True


# 세그먼트의 생김새.
#   - stroke: 세그먼트의 두께 (에디터 좌표. 칸의 높이가 164입니다)
#   - advance: 칸 하나의 폭 (폰트 단위. 1000이 글자 크기와 같습니다)
#   - outline(): 세그먼트의 끝 모양. 양 끝이 뾰족한 육각형입니다
# 두께와 칸 폭의 기본값은 조정 도구(tools/segment-style/index.html)에서 고른 값입니다(2026-11-25).
# 이 두께에서는 이웃한 세그먼트의 도형이 서로 겹칩니다 — `overlapping_pairs()`.
# 끝 모양은 글리프 에디터의 선을 빌린 것이고, 아직 따로 정하지 않았습니다.
@dataclass(frozen=True)
class SegmentStyle:
    """켜진 세그먼트가 어떻게 생겼는가. 어느 세그먼트를 켜는지와는 관계없습니다.

    말이 되지 않는 값(두께 0, 칸보다 좁은 폭, 세로 치수를 벗어나는 도형)이면 `ValueError`를 냅니다.
    """

    stroke: float = 18.0
    advance: int = 580
    scale: float = 5.0
    ascent: int = 880
    descent: int = 120

    def __post_init__(self) -> None:
        if not (math.isfinite(self.stroke) and 0 < self.stroke <= MAX_STROKE):
            raise ValueError(f"stroke는 0보다 크고 {MAX_STROKE} 이하인 수여야 합니다: {self.stroke:g}")
        if not (math.isfinite(self.scale) and 0 < self.scale <= MAX_SCALE):
            raise ValueError(f"scale은 0보다 크고 {MAX_SCALE} 이하인 수여야 합니다: {self.scale:g}")
        for label, value in (("advance", self.advance), ("ascent", self.ascent), ("descent", self.descent)):
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"{label}는 정수여야 합니다 (폰트 단위): {value!r}")
            if abs(value) > MAX_ADVANCE:
                raise ValueError(f"{label}가 너무 큽니다 (최대 {MAX_ADVANCE}): {value.bit_length()}bit 크기의 수")
        if self.ascent <= 0 or self.descent < 0:
            raise ValueError(f"ascent는 양수, descent는 0 이상이어야 합니다: {self.ascent}, {self.descent}")
        box = (BOX_RIGHT - BOX_LEFT) * self.scale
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
        if any(signed_area(self.outline(segment)) == 0 for segment in SEGMENT_LINES):
            raise ValueError(f"stroke({self.stroke:g})가 너무 가늘어 세그먼트의 도형이 사라집니다")

    def to_font(self, x: float, y: float) -> Point:
        """에디터 좌표를 폰트 좌표로 옮깁니다. 칸을 폭의 가운데에 놓고, 위아래를 뒤집습니다."""
        left = (self.advance - (BOX_RIGHT - BOX_LEFT) * self.scale) / 2
        return round(left + (x - BOX_LEFT) * self.scale), round((BOX_BOTTOM - y) * self.scale)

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
        return clockwise([self.to_font(x, y) for x, y in corners])

    def overlapping_pairs(self) -> list[tuple[str, str]]:
        """도형이 서로 겹치는 세그먼트의 쌍. 두께가 굵으면 이웃한 세그먼트가 겹칩니다.

        겹치는 두 세그먼트를 함께 켜면 한 글리프 안에서 윤곽이 겹칩니다. 폰트 빌더는 그런
        글리프에 "윤곽이 겹친다"는 표시를 답니다.
        """
        outlines = {name: self.outline(name) for name in SEGMENT_LINES}
        names = list(outlines)
        return [
            (a, b) for index, a in enumerate(names) for b in names[index + 1 :] if _convex_overlap(outlines[a], outlines[b])
        ]

    def center(self) -> Point:
        """칸의 가운데."""
        return self.to_font((BOX_LEFT + BOX_RIGHT) / 2, (BOX_TOP + BOX_BOTTOM) / 2)

    @property
    def line_thickness(self) -> int:
        """밑줄과 취소선의 두께. 세그먼트 두께의 절반이라 세그먼트와 구별됩니다."""
        return max(1, round(self.stroke * self.scale / 2))
