"""세그먼트의 위치와 생김새.

세그먼트 13개가 칸 안의 어디에 있는지(`SEGMENT_LINES`)와, 켜진 세그먼트를 어떤 도형으로
그리는지(`SegmentStyle`)를 정합니다. 어느 세그먼트를 켜는지는 여기서 정하지 않습니다 —
그것은 글리프 표의 몫입니다.

폰트 빌더와 조정 도구(`tools/segment-style/index.html`)가 같은 도형을 씁니다.
외부 패키지가 필요 없습니다.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass

__all__ = [
    "SEGMENT_LINES",
    "SEGMENT_RANK",
    "BOX_LEFT",
    "BOX_RIGHT",
    "BOX_TOP",
    "BOX_BOTTOM",
    "MAX_STROKE",
    "MAX_ADVANCE",
    "MAX_SCALE",
    "MAX_GAP",
    "MIN_KEPT",
    "Point",
    "SegmentStyle",
    "signed_area",
    "clockwise",
    "bar_corners",
    "trim_outlines",
    "too_little_left",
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

# 세그먼트가 굵어서 서로 겹칠 때, 어느 쪽이 깎이는가. 숫자가 큰 쪽이 작은 쪽에게 자리를 내줍니다.
# 8자 테두리(A–G)는 깎이지 않습니다. 가운데 세로(I · L)는 테두리에, 대각선(H · J · K · M)은 테두리와
# 가운데 세로에 겹치는 쪽을 깎습니다. 숫자가 같은 세그먼트끼리는 겹쳐도 그대로 둡니다.
SEGMENT_RANK: dict[str, int] = {
    "A": 0, "B": 0, "C": 0, "D": 0, "E": 0, "F": 0, "G": 0,
    "H": 2, "I": 1, "J": 2, "K": 2, "L": 1, "M": 2,
}  # fmt: skip

# 값의 상한. 이보다 크면 폰트 파일에 적을 수 없거나(좌표가 16bit를 넘습니다) 뜻이 없습니다.
MAX_STROKE = BOX_BOTTOM - BOX_TOP  # 칸의 높이
MAX_ADVANCE = 32767
MAX_SCALE = 100
MAX_GAP = 20  # 깎은 자리의 틈 (에디터 좌표)
# 겹치는 쪽을 깎고 난 세그먼트는 원래 넓이의 이만큼은 남아야 합니다. 그보다 적게 남으면(가는 조각만 남거나
# 아예 사라지면) 켜진 것과 꺼진 것을 가려 볼 수 없으므로, 그런 값으로는 폰트를 만들지 않습니다.
MIN_KEPT = 0.1

Point = tuple[int, int]


def signed_area(contour: list[Point]) -> int:
    """윤곽의 부호 있는 넓이의 두 배. 음수면 시계 방향입니다(위가 +인 좌표에서)."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(contour, contour[1:] + contour[:1]))


def clockwise(contour: list[Point]) -> list[Point]:
    """윤곽을 시계 방향으로 맞춥니다. TrueType에서 채워지는 윤곽의 방향입니다."""
    return contour if signed_area(contour) < 0 else contour[::-1]


def _convex_overlap(first, second, slack: float = 0) -> bool:
    """볼록한 두 윤곽이 넓이를 가지고 겹치는가 (분리축 검사). 맞닿기만 한 것은 겹침이 아닙니다."""
    for contour in (first, second):
        for (x0, y0), (x1, y1) in zip(contour, contour[1:] + contour[:1]):
            ax, ay = y0 - y1, x1 - x0  # 이 변에 수직인 축
            if ax == 0 and ay == 0:
                continue
            a = [x * ax + y * ay for x, y in first]
            b = [x * ax + y * ay for x, y in second]
            if max(a) <= min(b) + slack or max(b) <= min(a) + slack:
                return False
    return True


# ---------- 겹치는 세그먼트 깎기 ----------
# 아래의 계산은 조정 도구(tools/segment-style/template.html)와 세그먼트 작업대(tools/segment-lab/core.js)의
# JavaScript에 같은 것이 있습니다. 한쪽을 고치면 다른 쪽도 고칩니다. 좌표는 에디터 좌표입니다.

FloatPoint = tuple[float, float]


def bar_corners(line, thickness: float) -> list[FloatPoint]:
    """막대의 윤곽: 중심선을 따라가는, 양 끝이 뾰족한 육각형. 뾰족한 끝은 끝점보다 두께의 절반만큼 더 나갑니다."""
    (x0, y0), (x1, y1) = line
    length = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    nx, ny = -uy, ux
    half = thickness / 2
    return [
        (x0 - ux * half, y0 - uy * half),
        (x0 + nx * half, y0 + ny * half),
        (x1 + nx * half, y1 + ny * half),
        (x1 + ux * half, y1 + uy * half),
        (x1 - nx * half, y1 - ny * half),
        (x0 - nx * half, y0 - ny * half),
    ]


def _clip(polygon: list[FloatPoint], ox: float, oy: float, nx: float, ny: float, limit: float) -> list[FloatPoint]:
    """볼록한 윤곽에서 (p − o)·n ≥ limit 인 쪽만 남깁니다."""
    out: list[FloatPoint] = []
    for index, (ax, ay) in enumerate(polygon):
        bx, by = polygon[(index + 1) % len(polygon)]
        fa = (ax - ox) * nx + (ay - oy) * ny - limit
        fb = (bx - ox) * nx + (by - oy) * ny - limit
        if fa >= 0:
            out.append((ax, ay))
        if (fa >= 0) != (fb >= 0):
            t = fa / (fa - fb)
            out.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    return out


def _touches_circle(polygon: list[FloatPoint], cx: float, cy: float, radius: float) -> bool:
    """볼록한 윤곽이 원과 넓이를 가지고 겹치는가."""
    turns = []
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        dx, dy = bx - ax, by - ay
        turns.append(dx * (cy - ay) - dy * (cx - ax))
        size = dx * dx + dy * dy
        t = 0.0 if size == 0 else max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / size))
        if math.hypot(cx - (ax + dx * t), cy - (ay + dy * t)) < radius - 1e-9:
            return True
    return all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns)


def trim_outlines(shapes, gap: float) -> list[list[FloatPoint] | None]:
    """겹치는 세그먼트를 깎은 윤곽들. 막대마다 윤곽을, 점은 `None`을 돌려줍니다(점은 깎지 않습니다).

    `shapes`의 항목: `{"kind": "bar", "line": ((x0, y0), (x1, y1)), "thickness": 두께, "rank": 순서}` 또는
    `{"kind": "dot", "at": (x, y), "thickness": 지름, "rank": 순서}`.

    순서(rank)가 큰 막대는, 순서가 작은 세그먼트 가운데 **실제로 겹치는 것**마다 직선 하나로 잘립니다.
    막대의 가운데가 있는 쪽이 남습니다.

    - 보통은 상대의 긴 변에 나란한 직선입니다. 상대의 가장자리에서 `gap`만큼 떨어진 자리입니다.
    - 막대의 가운데가 상대의 중심선을 길게 늘인 띠 안에 있으면서 상대의 끝 너머에 있으면(끝과 끝이 마주 보는
      배치), 상대의 축에 수직인 직선으로 자릅니다. 상대의 뾰족한 끝에서 `gap`만큼 떨어진 자리입니다.
    - 막대의 가운데가 상대의 도형 안에 있으면(가로질러 놓인 배치) 깎지 않습니다. 이때는 겹침이 남습니다.

    자르고 나서 남는 것이 없으면 그 막대의 윤곽은 빈 목록입니다.
    """
    whole = [bar_corners(shape["line"], shape["thickness"]) if shape["kind"] == "bar" else None for shape in shapes]
    result: list[list[FloatPoint] | None] = []
    for index, shape in enumerate(shapes):
        polygon = whole[index]
        if polygon is None or shape["rank"] <= 0:
            result.append(polygon)
            continue
        (x0, y0), (x1, y1) = shape["line"]
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        for other_index, other in enumerate(shapes):
            if other_index == index or other["rank"] >= shape["rank"]:
                continue
            if not polygon:  # 이미 남은 것이 없습니다
                break
            half = other["thickness"] / 2
            if other["kind"] == "bar":
                if not _convex_overlap(polygon, whole[other_index], 1e-9):
                    continue
                (ox, oy), (px, py) = other["line"]
                length = math.hypot(px - ox, py - oy)
                nx, ny = -(py - oy) / length, (px - ox) / length
                side = (mx - ox) * nx + (my - oy) * ny
                if abs(side) > half:
                    sign = 1 if side > 0 else -1
                    cut = _clip(polygon, ox, oy, sign * nx, sign * ny, half + gap)
                else:
                    # 가운데가 상대의 띠 안에 있습니다. 상대의 축을 따라 어디인지 봅니다.
                    ux, uy = (px - ox) / length, (py - oy) / length
                    along = (mx - ox) * ux + (my - oy) * uy
                    reach = half - abs(side)  # 이 옆자리에서 뾰족한 끝이 끝점 너머로 나가는 길이
                    if -reach <= along <= length + reach:
                        continue  # 상대의 도형 안: 가로질러 놓인 배치
                    if along < 0:
                        cut = _clip(polygon, ox, oy, -ux, -uy, half + gap)
                    else:
                        cut = _clip(polygon, px, py, ux, uy, half + gap)
            else:
                ox, oy = other["at"]
                if not _touches_circle(polygon, ox, oy, half):
                    continue
                distance = math.hypot(mx - ox, my - oy)
                if distance <= half:
                    continue
                cut = _clip(polygon, ox, oy, (mx - ox) / distance, (my - oy) / distance, half + gap)
            polygon = cut if len(cut) >= 3 and abs(_shoelace(cut)) > 1e-6 else []
        result.append(polygon)
    return result


def too_little_left(line, thickness: float, outline) -> bool:
    """깎고 난 윤곽이 막대의 원래 넓이의 `MIN_KEPT`보다 적게 남았는가. 빈 윤곽도 그렇습니다."""
    return abs(_shoelace(list(outline))) < MIN_KEPT * abs(_shoelace(bar_corners(line, thickness)))


def _shoelace(contour) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(contour, contour[1:] + contour[:1]))


def _tidy(points: list[Point]) -> list[Point]:
    """이웃한 같은 점을 하나로 합칩니다."""
    out: list[Point] = []
    for point in points:
        if not out or point != out[-1]:
            out.append(point)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


@functools.lru_cache(maxsize=256)
def _layout(stroke: float, gap: float) -> dict[str, tuple[FloatPoint, ...]]:
    """세그먼트 13개의 윤곽(에디터 좌표). 굵기와 틈이 같으면 같은 결과라서 기억해 둡니다."""
    shapes = [{"kind": "bar", "line": line, "thickness": stroke, "rank": SEGMENT_RANK[name]} for name, line in SEGMENT_LINES.items()]
    return {name: tuple(outline) for name, outline in zip(SEGMENT_LINES, trim_outlines(shapes, gap))}


# 세그먼트의 생김새.
#   - stroke: 세그먼트의 두께 (에디터 좌표. 칸의 높이가 164입니다)
#   - advance: 칸 하나의 폭 (폰트 단위. 1000이 글자 크기와 같습니다)
#   - gap: 겹치는 세그먼트를 깎아 낼 때 두는 틈 (에디터 좌표)
#   - outline(): 세그먼트의 끝 모양. 양 끝이 뾰족한 육각형에서, 겹치는 쪽을 깎아 낸 것입니다
# 두께와 칸 폭의 기본값은 조정 도구(tools/segment-style/index.html)에서 고른 값입니다(2026-11-25).
# 이 두께에서는 안쪽 세그먼트(가운데 세로 · 대각선)가 8자 테두리와 겹치므로, 안쪽을 깎습니다(`SEGMENT_RANK`).
# 끝 모양은 글리프 에디터의 선을 빌린 것이고, 틈의 크기와 함께 아직 따로 정하지 않았습니다.
@dataclass(frozen=True)
class SegmentStyle:
    """켜진 세그먼트가 어떻게 생겼는가. 어느 세그먼트를 켜는지와는 관계없습니다.

    말이 되지 않는 값(두께 0, 칸보다 좁은 폭, 세로 치수를 벗어나는 도형, 겹치는 쪽을 깎고 나면
    거의 남지 않는 세그먼트)이면 `ValueError`를 냅니다.
    """

    stroke: float = 18.0
    advance: int = 580
    scale: float = 5.0
    ascent: int = 880
    descent: int = 120
    gap: float = 1.5

    def __post_init__(self) -> None:
        if not (math.isfinite(self.stroke) and 0 < self.stroke <= MAX_STROKE):
            raise ValueError(f"stroke는 0보다 크고 {MAX_STROKE} 이하인 수여야 합니다: {self.stroke:g}")
        if not (math.isfinite(self.scale) and 0 < self.scale <= MAX_SCALE):
            raise ValueError(f"scale은 0보다 크고 {MAX_SCALE} 이하인 수여야 합니다: {self.scale:g}")
        if not (math.isfinite(self.gap) and 0 <= self.gap <= MAX_GAP):
            raise ValueError(f"gap은 0 이상 {MAX_GAP} 이하인 수여야 합니다: {self.gap:g}")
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
        for segment, corners in _layout(self.stroke, self.gap).items():
            if too_little_left(SEGMENT_LINES[segment], self.stroke, corners):
                raise ValueError(
                    f"세그먼트 {segment}: 겹치는 쪽을 깎고 나면 거의 남지 않습니다 "
                    f"(stroke {self.stroke:g}, gap {self.gap:g}). 두께나 틈을 줄여야 합니다"
                )
        outlines = [self.outline(segment) for segment in SEGMENT_LINES]
        if any(len(outline) < 3 or signed_area(outline) == 0 for outline in outlines):
            raise ValueError(f"stroke({self.stroke:g})가 너무 가늘어 세그먼트의 도형이 사라집니다")

    def to_font(self, x: float, y: float) -> Point:
        """에디터 좌표를 폰트 좌표로 옮깁니다. 칸을 폭의 가운데에 놓고, 위아래를 뒤집습니다."""
        left = (self.advance - (BOX_RIGHT - BOX_LEFT) * self.scale) / 2
        return round(left + (x - BOX_LEFT) * self.scale), round((BOX_BOTTOM - y) * self.scale)

    def outline(self, segment: str) -> list[Point]:
        """세그먼트 하나의 윤곽(폰트 좌표, 시계 방향).

        중심선을 따라가는 양 끝이 뾰족한 육각형에서, 순서가 앞선 세그먼트(`SEGMENT_RANK`)와 겹치는 쪽을
        깎아 낸 볼록한 도형입니다. 겹치는 것이 없는 세그먼트는 육각형 그대로입니다.
        """
        corners = _layout(self.stroke, self.gap)[segment]
        return clockwise(_tidy([self.to_font(x, y) for x, y in corners]))

    def overlapping_pairs(self) -> list[tuple[str, str]]:
        """깎고 난 뒤에도 도형이 서로 겹치는 세그먼트의 쌍.

        순서가 다른 세그먼트끼리는 깎아서 겹치지 않게 하므로, 남는 것은 보통 순서가 같은 세그먼트끼리의
        겹침입니다(아주 굵은 두께에서 8자 테두리의 모서리가 겹칩니다). 그보다도 굵어서 세그먼트의 가운데가
        다른 세그먼트의 도형 안에 들어가면(가로질러 놓인 것으로 보고 깎지 않습니다) 순서가 다른 쌍도 남습니다.
        겹치는 두 세그먼트를 함께 켜면 한 글리프 안에서 윤곽이 겹치고, 폰트 빌더는 그런 글리프에
        "윤곽이 겹친다"는 표시를 답니다.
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
