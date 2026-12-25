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
    "SEGMENT_HALF",
    "BOX_LEFT",
    "BOX_RIGHT",
    "BOX_TOP",
    "BOX_BOTTOM",
    "MAX_STROKE",
    "MAX_ADVANCE",
    "MAX_SCALE",
    "MAX_GAP",
    "MIN_KEPT",
    "POINTED",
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
# 대각선이 2가 아니라 3인 까닭: 세그먼트 작업대의 처음 체계에서 가로를 둘로 나눈 조각이 그 사이(2)에 옵니다 —
# 조각은 가운데 세로에 자리를 내주고, 대각선은 조각에 자리를 내줍니다. 이 13개만 놓고 보면 2와 3은 같은 결과입니다.
SEGMENT_RANK: dict[str, int] = {
    "A": 0, "B": 0, "C": 0, "D": 0, "E": 0, "F": 0, "G": 0,
    "H": 3, "I": 1, "J": 3, "K": 3, "L": 1, "M": 3,
}  # fmt: skip

# 겹치는 자리를 한쪽만 깎지 않고 **반씩 나누는 쌍**. 깎임 순서와 무관합니다: 두 막대의 마주 보는 긴 변 사이를 가르는
# 직선에서 양쪽이 틈의 절반씩 물러납니다. 대각선과 가운데 세로가 그렇습니다 — 가운데 세로가 대각선을 다 깎으면 대각선이
# 가운데에서 가늘어져 이어짐이 약해지고, 대각선에 다 내주면 가운데 세로가 뾰족해집니다.
SEGMENT_HALF: dict[str, tuple[str, ...]] = {"H": ("I",), "J": ("I",), "K": ("L",), "M": ("L",)}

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


POINTED = (False, False)  # 막대의 두 끝(중심선의 첫 점 쪽, 둘째 점 쪽)이 평평한가. 기본은 둘 다 뾰족합니다
# 두 방향으로 다 자를 수 있을 때, 끝에서 자르는 쪽은 이만큼은 더 남아야 고릅니다. 거의 같게 남으면(계산의 마지막
# 자리만 다르면) 긴 변에 나란한 쪽입니다 — 그런 자리에서 결과가 계산의 잡음에 따라 갈리지 않게 합니다.
CLEARLY_MORE = 1 + 1e-9
ROOT_HALF = math.sqrt(0.5)  # 뾰족한 끝의 비스듬한 변은 중심선과 45°를 이룹니다
# 경계에 꼭 놓인 자리("가운데가 상대의 변 위" 등)를 가를 때의 여유. 평평한 끝이 물러난 중심선이나 비스듬한 막대의
# 좌표는 계산의 마지막 자리가 흔들려, 적힌 대로는 변 위인데 1e-15쯤 밖으로 나가 결과가 뒤집힐 수 있습니다.
BOUNDARY = 1e-9


def _length(dx: float, dy: float) -> float:
    """길이. `math.hypot`을 쓰지 않습니다 — JavaScript의 것과 마지막 자리가 다를 수 있어서, 경계에서 두 쪽의 결과가 갈립니다."""
    return math.sqrt(dx * dx + dy * dy)


def bar_corners(line, thickness: float, flat=POINTED) -> list[FloatPoint]:
    """막대의 윤곽: 중심선을 따라가는, 끝이 뾰족한 육각형. 뾰족한 끝은 끝점보다 두께의 절반만큼 더 나갑니다.

    `flat`은 (첫 끝, 둘째 끝)이 평평한지입니다. 평평한 끝은 끝점에서 중심선에 수직으로 잘린 모양입니다 —
    그쪽에 이어질 세그먼트가 없는 끝(통짜 막대를 세로로 나눈 자리)에 씁니다.
    """
    (x0, y0), (x1, y1) = line
    length = _length(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    nx, ny = -uy, ux
    half = thickness / 2
    corners = []
    if not flat[0]:
        corners.append((x0 - ux * half, y0 - uy * half))
    corners += [(x0 + nx * half, y0 + ny * half), (x1 + nx * half, y1 + ny * half)]
    if not flat[1]:
        corners.append((x1 + ux * half, y1 + uy * half))
    corners += [(x1 - nx * half, y1 - ny * half), (x0 - nx * half, y0 - ny * half)]
    return corners


def _set_back(line, flat, gap: float):
    """그릴 때의 중심선: 평평한 끝은 틈의 절반만큼 물러납니다. 남는 길이가 없으면 `None`입니다.

    평평한 끝은 통짜 막대를 나눈 자리입니다. 체계에는 두 조각의 끝점이 같은 자리로 적혀 있고(맞닿음), 그릴 때
    저마다 절반씩 물러나 그 사이에 다른 세그먼트 사이와 같은 틈이 생깁니다.
    """
    if not (flat[0] or flat[1]):
        return line
    (x0, y0), (x1, y1) = line
    length = _length(x1 - x0, y1 - y0)
    back = gap / 2
    if length - back * (flat[0] + flat[1]) <= 0:
        return None
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    first = (x0 + ux * back, y0 + uy * back) if flat[0] else (x0, y0)
    second = (x1 - ux * back, y1 - uy * back) if flat[1] else (x1, y1)
    return (first, second)


def _facing_edge(line, half: float, toward):
    """막대의 두 긴 변 가운데 점 `toward`를 마주 보는 쪽: (변 위의 한 점 x · y, 변의 방향 x · y, 막대 안쪽을 가리키는 법선 x · y).

    그 점이 막대의 띠(중심선을 길게 늘인 것) 안에 있으면 마주 보는 변이 없습니다(`None`).
    """
    (x0, y0), (x1, y1) = line
    length = _length(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    nx, ny = -uy, ux
    side = (toward[0] - x0) * nx + (toward[1] - y0) * ny
    if abs(side) <= half + BOUNDARY:
        return None
    sign = 1 if side > 0 else -1
    return (x0 + sign * nx * half, y0 + sign * ny * half, ux, uy, -sign * nx, -sign * ny)


def _half_line(first, first_half: float, second, second_half: float):
    """두 막대가 겹치는 자리를 반씩 나누는 직선: (지나는 점 x · y, 첫 막대 쪽을 가리키는 단위 법선 x · y).

    두 막대의 마주 보는 긴 변이 만나는 점을 지나고, 두 변 사이(겹치는 쐐기)를 가릅니다. 한쪽의 가운데가 상대의 띠
    안에 있거나(가로질러 놓인 배치) 두 변이 나란하면 나눌 수 없습니다(`None`).
    """
    (ax0, ay0), (ax1, ay1) = first
    (bx0, by0), (bx1, by1) = second
    one = _facing_edge(first, first_half, ((bx0 + bx1) / 2, (by0 + by1) / 2))
    two = _facing_edge(second, second_half, ((ax0 + ax1) / 2, (ay0 + ay1) / 2))
    if one is None or two is None:
        return None
    px, py, ux, uy, ix, iy = one
    qx, qy, vx, vy, jx, jy = two
    cross = ux * vy - uy * vx
    if abs(cross) < 1e-9:
        return None
    t = ((qx - px) * vy - (qy - py) * vx) / cross
    mx, my = ix - jx, iy - jy  # 두 안쪽 법선의 차: 가르는 직선에 수직이고, 첫 막대 쪽을 가리킵니다
    size = _length(mx, my)
    if size < 1e-9:
        return None
    return (px + ux * t, py + uy * t, mx / size, my / size)


def _aimed_line(piece, half: float, other, other_half: float, aim):
    """겨누는 점(`aim`)이 있는 막대와 상대를 가르는 직선: (지나는 점 x · y, `piece` 쪽을 가리키는 단위 법선 x · y).

    `piece`의 긴 변(상대를 마주 보는 쪽)과 상대의 긴 변(`piece`의 가운데가 있는 쪽)이 만나는 점에서 `aim`으로 갑니다.
    두 변 사이를 똑같이 가르는 대신 한 점으로 모으는 것이라, 여러 조각이 칸의 가운데로 고르게 모입니다(나뉜 가운데
    가로와 대각선). 상대를 길게 늘인 띠 안에 `piece`의 가운데가 있어도 됩니다 — `_half_line`으로는 나눌 수 없는 배치입니다.
    """
    (ax0, ay0), (ax1, ay1) = piece
    (bx0, by0), (bx1, by1) = other
    mx, my, ox, oy = (ax0 + ax1) / 2, (ay0 + ay1) / 2, (bx0 + bx1) / 2, (by0 + by1) / 2
    one = _facing_edge(piece, half, (ox, oy))
    length = _length(bx1 - bx0, by1 - by0)
    vx, vy = (bx1 - bx0) / length, (by1 - by0) / length
    side = (my - by0) * vx - (mx - bx0) * vy
    if one is None or abs(side) <= BOUNDARY:
        return None
    sign = 1 if side > 0 else -1
    px, py, ux, uy = one[:4]
    qx, qy = bx0 - sign * vy * other_half, by0 + sign * vx * other_half
    cross = ux * vy - uy * vx
    if abs(cross) < 1e-9:
        return None
    t = ((qx - px) * vy - (qy - py) * vx) / cross
    x, y = px + ux * t, py + uy * t
    dx, dy = aim[0] - x, aim[1] - y
    size = _length(dx, dy)
    if size < 1e-9:
        return None
    nx, ny = -dy / size, dx / size
    if (mx - x) * nx + (my - y) * ny < 0:
        nx, ny = -nx, -ny
    if (mx - x) * nx + (my - y) * ny <= BOUNDARY or (ox - x) * nx + (oy - y) * ny >= -BOUNDARY:
        return None  # 두 막대의 가운데가 직선의 양쪽에 있어야 나눕니다
    return (x, y, nx, ny)


def _is_index(value, count: int) -> bool:
    """0 이상 `count` 미만의 정수인가. 참 · 거짓은 수로 치지 않고, 2.0처럼 적힌 정수는 받습니다(JavaScript의 `Number.isInteger`와 같게)."""
    return not isinstance(value, bool) and isinstance(value, (int, float)) and value == value // 1 and 0 <= value < count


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


def _kept(polygon: list[FloatPoint], cut) -> float:
    """윤곽을 직선 하나로 잘랐을 때 남는 넓이(의 두 배)."""
    clipped = _clip(polygon, *cut)
    return abs(_shoelace(clipped)) if len(clipped) >= 3 else 0.0


def trim_outlines(shapes, gap: float) -> list[list[FloatPoint] | None]:
    """겹치는 세그먼트를 깎은 윤곽들. 막대마다 윤곽을, 점은 `None`을 돌려줍니다(점은 깎지 않습니다).

    `shapes`의 항목: `{"kind": "bar", "line": ((x0, y0), (x1, y1)), "thickness": 두께, "rank": 순서}`
    (끝이 평평한 막대는 `"flat": (첫 끝, 둘째 끝)`을, 반씩 나누는 상대가 있는 막대는 `"half": [상대의 자리 번호, …]`를
    더합니다) 또는 `{"kind": "dot", "at": (x, y), "thickness": 지름, "rank": 순서}`.

    순서(rank)가 큰 막대는, 순서가 작은 세그먼트 가운데 **깎기 전의 도형이 겹치는 것**마다 직선 하나로 잘립니다.
    막대의 가운데가 있는 쪽이 남습니다. 자를지와 어느 직선으로 자를지는 깎기 전의 도형으로만 정하므로,
    세그먼트를 적은 순서와 무관합니다.

    - 상대의 긴 변에 나란한 직선: 상대의 가장자리에서 `gap`만큼 떨어진 자리. 막대의 가운데가 상대의 띠
      (중심선을 길게 늘인 것) 밖에 있을 때 쓸 수 있습니다.
    - 상대의 축에 수직인 직선: 상대의 끝(뾰족한 끝이면 그 끝)에서 `gap`만큼 떨어진 자리. 막대의 가운데가
      축 방향으로 상대의 끝 너머에 있을 때 쓸 수 있습니다(끝과 끝이 마주 보는 배치).
    - 상대의 뾰족한 끝의 비스듬한 변에 나란한 직선: 그 변에서 `gap`만큼 떨어진 자리. 막대의 가운데가 상대의
      띠 밖에 있으면서 축 방향으로 그 뾰족한 끝 너머에 있을 때 쓸 수 있습니다(끝의 옆 모서리에 걸친 배치 —
      둘로 나뉜 가로의 조각이 가운데 세로의 뾰족한 끝에 파이는 자리). 모서리만 비스듬히 깎입니다.
    - 여럿을 쓸 수 있으면 막대가 가장 많이 남는 쪽을 고릅니다. 거의 같게 남으면 위에 적은 차례에서 앞의 것입니다
      (`CLEARLY_MORE`).
    - 막대의 가운데가 상대의 도형 안에 있으면(가로질러 놓인 배치) 깎지 않습니다. 이때는 겹침이 남습니다.

    **반씩 나누는 쌍**(`half` — 한쪽에만 적어도 됩니다)은 깎임 순서와 무관합니다. 깎기 전의 도형이 겹치면, 두 막대의
    마주 보는 긴 변 사이를 가르는 직선(`_half_line`)에서 양쪽이 `gap`의 절반씩 물러납니다. 나눌 수 없는 배치
    (가로질러 놓였거나 나란한 것)이면 위의 순서대로 깎습니다.

    쌍의 한쪽에만 겨누는 점(`"aim": (x, y)`)이 있으면, 가르는 직선은 두 변이 만나는 점에서 그 점으로 갑니다(`_aimed_line`).

    막대에 자르는 선(`"slice": ((x0, y0), (x1, y1))`)이 있으면, 위의 것들과 함께 그 직선으로도 자릅니다. 첫 점에서 둘째
    점으로 갈 때 왼쪽(화면에서 위에서 아래로 그은 선이면 오른쪽)이 남습니다. 틈은 두지 않습니다. 상대를 깎는 것과
    겹침의 판정에는 자르기 전의 도형을 씁니다.

    평평한 끝은 깎기 전에 `gap`의 절반만큼 물러납니다(`_set_back`). 깎이지 않는 막대도 그렇습니다. 위의 "깎기 전의
    도형"은 그렇게 물러난 도형입니다.

    자르고 나서(또는 물러나고 나서) 남는 것이 없으면 그 막대의 윤곽은 빈 목록입니다.
    """
    flats = [tuple(shape.get("flat", POINTED)) if shape["kind"] == "bar" else None for shape in shapes]
    lines = [_set_back(shape["line"], flats[index], gap) if shape["kind"] == "bar" else None for index, shape in enumerate(shapes)]
    whole = [
        None if shape["kind"] != "bar" else ([] if lines[index] is None else bar_corners(lines[index], shape["thickness"], flats[index]))
        for index, shape in enumerate(shapes)
    ]
    # 반씩 나누는 쌍마다 가르는 직선을 한 번만 구합니다(자리 번호가 작은 쪽을 첫 막대로). 두 막대가 같은 직선을 씁니다.
    halves: dict[tuple[int, int], tuple[float, float, float, float] | None] = {}
    for index, shape in enumerate(shapes):
        for other_index in shape.get("half", ()) if shape["kind"] == "bar" else ():
            if not _is_index(other_index, len(shapes)):
                continue  # 없는 자리 번호는 없는 것으로 봅니다
            other_index = int(other_index)
            low, high = min(index, other_index), max(index, other_index)
            if low == high or (low, high) in halves or not whole[low] or not whole[high]:
                continue
            line = None
            if _convex_overlap(whole[low], whole[high], 1e-9):
                low_half, high_half = shapes[low]["thickness"] / 2, shapes[high]["thickness"] / 2
                low_aim, high_aim = shapes[low].get("aim"), shapes[high].get("aim")
                if low_aim and not high_aim:
                    line = _aimed_line(lines[low], low_half, lines[high], high_half, low_aim)
                elif high_aim and not low_aim:
                    line = _aimed_line(lines[high], high_half, lines[low], low_half, high_aim)
                    line = line and (line[0], line[1], -line[2], -line[3])
                line = line or _half_line(lines[low], low_half, lines[high], high_half)
            halves[(low, high)] = line
    shared = {index for pair, line in halves.items() if line is not None for index in pair}
    result: list[list[FloatPoint] | None] = []
    for index, shape in enumerate(shapes):
        polygon = whole[index]
        if not polygon or (shape["rank"] <= 0 and index not in shared and not shape.get("slice")):  # 점(None) · 남지 않은 막대(빈 목록) · 깎이지 않는 막대
            result.append(polygon)
            continue
        (x0, y0), (x1, y1) = lines[index]
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        cuts = []
        for other_index, other in enumerate(shapes):
            if other_index == index:
                continue
            line = halves.get((min(index, other_index), max(index, other_index)))
            if line is not None:  # 반씩 나누는 상대: 가르는 직선에서 틈의 절반만큼
                side = 1 if index < other_index else -1
                cuts.append((line[0], line[1], side * line[2], side * line[3], gap / 2))
                continue
            if other["rank"] >= shape["rank"]:
                continue
            half = other["thickness"] / 2
            if other["kind"] == "bar":
                if not whole[other_index] or not _convex_overlap(polygon, whole[other_index], 1e-9):
                    continue
                (ox, oy), (px, py) = lines[other_index]
                length = _length(px - ox, py - oy)
                ux, uy = (px - ox) / length, (py - oy) / length
                nx, ny = -uy, ux
                side = (mx - ox) * nx + (my - oy) * ny
                along = (mx - ox) * ux + (my - oy) * uy
                start_flat, end_flat = flats[other_index]
                inside = abs(side) <= half + BOUNDARY  # 가운데가 상대의 띠 안(변 위 포함)
                beyond_start, beyond_end = along < -BOUNDARY, along > length + BOUNDARY
                if inside:
                    # 가운데가 상대의 띠 안에 있습니다. 뾰족한 끝은 이 옆자리에서 끝점 너머로 (half − |side|)만큼 나갑니다.
                    before = 0 if start_flat else max(0.0, half - abs(side))
                    after = 0 if end_flat else max(0.0, half - abs(side))
                    if -before - BOUNDARY <= along <= length + after + BOUNDARY:
                        continue  # 상대의 도형 안: 가로질러 놓인 배치
                candidates = []
                sign = 1 if side > 0 else -1
                if not inside:
                    candidates.append((ox, oy, sign * nx, sign * ny, half + gap))
                if beyond_start:
                    candidates.append((ox, oy, -ux, -uy, (0 if start_flat else half) + gap))
                if beyond_end:
                    candidates.append((px, py, ux, uy, (0 if end_flat else half) + gap))
                if not inside:
                    # 띠 밖이면서 뾰족한 끝 너머: 그 끝의 비스듬한 변(막대가 있는 쪽의 것)에 나란히. 뾰족한 끝의 꼭짓점을 지납니다.
                    if beyond_start and not start_flat:
                        candidates.append((ox - ux * half, oy - uy * half, (sign * nx - ux) * ROOT_HALF, (sign * ny - uy) * ROOT_HALF, gap))
                    if beyond_end and not end_flat:
                        candidates.append((px + ux * half, py + uy * half, (sign * nx + ux) * ROOT_HALF, (sign * ny + uy) * ROOT_HALF, gap))
                best = candidates[0]
                for candidate in candidates[1:]:
                    if _kept(polygon, candidate) > _kept(polygon, best) * CLEARLY_MORE:
                        best = candidate
                cuts.append(best)
            else:
                ox, oy = other["at"]
                if not _touches_circle(polygon, ox, oy, half):
                    continue
                distance = _length(mx - ox, my - oy)
                if distance <= half + BOUNDARY:
                    continue
                cuts.append((ox, oy, (mx - ox) / distance, (my - oy) / distance, half + gap))
        if shape.get("slice"):
            (sx, sy), (ex, ey) = shape["slice"]
            size = _length(ex - sx, ey - sy)
            cuts.append((sx, sy, (ey - sy) / size, (sx - ex) / size, 0.0))
        for cut in cuts:
            if not polygon:  # 이미 남은 것이 없습니다
                break
            clipped = _clip(polygon, *cut)
            polygon = clipped if len(clipped) >= 3 and abs(_shoelace(clipped)) > 1e-6 else []
        result.append(polygon)
    return result


def too_little_left(line, thickness: float, outline, flat=POINTED) -> bool:
    """깎고 난 윤곽이 막대의 원래 넓이의 `MIN_KEPT`보다 적게 남았는가. 빈 윤곽도 그렇습니다.

    원래 넓이는 체계에 적힌 그대로의 도형의 것입니다(평평한 끝이 물러나기 전). 물러나서 잃는 몫도 "남지 않음"에 듭니다.
    """
    return abs(_shoelace(list(outline))) < MIN_KEPT * abs(_shoelace(bar_corners(line, thickness, flat)))


def _shoelace(contour) -> float:
    """윤곽의 부호 있는 넓이의 두 배. 앞에서부터 차례로 더합니다.

    `sum()`을 쓰지 않습니다 — Python 3.12부터 소수를 보정해 더하므로, 차례로 더하는 JavaScript의 계산과
    마지막 자리가 달라져 "어느 쪽이 더 많이 남는가"가 두 쪽에서 갈릴 수 있습니다.
    """
    total = 0.0
    count = len(contour)
    for index in range(count):
        a, b = contour[index], contour[(index + 1) % count]
        total += a[0] * b[1] - b[0] * a[1]
    return total


def _tidy(points: list[Point]) -> list[Point]:
    """반올림한 윤곽을 정리합니다: 이웃한 같은 점을 하나로 합치고, 한 직선 위에서 되돌아가는 꼭짓점을 없앱니다.

    볼록한 윤곽도 좌표를 정수로 반올림하면, 두 자르는 선이 거의 한 점에서 만나는 자리(반씩 나눈 두 대각선이 가운데
    세로의 뾰족한 끝에서 만나는 자리 같은 것)에 같은 점을 오가는 1단위의 가시가 남을 수 있습니다(A, B, A).
    넓이가 없는 가시라 그려지지는 않지만, 윤곽이 볼록하지 않게 되어 그 위의 계산(가는 테두리 등)을 흐트러뜨립니다.
    조정 도구(tools/segment-style/template.html)의 `tidy`가 같은 일을 합니다.
    """

    def merged(items: list[Point]) -> list[Point]:
        out: list[Point] = []
        for point in items:
            if not out or point != out[-1]:
                out.append(point)
        while len(out) > 1 and out[0] == out[-1]:
            out.pop()
        return out

    out = merged(points)
    changed = True
    while changed and len(out) >= 3:
        changed = False
        for index in range(len(out)):
            (ax, ay), (bx, by), (cx, cy) = out[index - 1], out[index], out[(index + 1) % len(out)]
            ux, uy, vx, vy = bx - ax, by - ay, cx - bx, cy - by
            if ux * vy - uy * vx == 0 and ux * vx + uy * vy < 0:  # 한 직선 위에서 되돌아갑니다
                out = merged(out[:index] + out[index + 1 :])
                changed = True
                break
    return out


# ---------- 대각선 처리의 변형 ----------
# 대각선이 무엇과 겹치는 자리를 반씩 나누는가. 뒤로 갈수록(Casket은 따로) 상대가 늘어납니다.
#   jack    없음: 대각선만 깎입니다
#   jail    가운데 세로, 그리고 나뉜 가운데 가로의 조각(14 · 16세그먼트)
#   cage    jail + 바깥 세로
#   crack   cage + 위아래 가로
#   casket  가운데 세로만. 나뉜 가운데 가로의 조각은 그대로 둡니다 (13세그먼트에서는 jail과 거의 같습니다)
VARIANTS = ("jack", "jail", "cage", "crack", "casket")
DEFAULT_VARIANT = "casket"
# 가운데 가로의 조각과도 나누는 변형에서 대각선의 안쪽 끝을 늘리는 길이. 조각들이 칸의 가운데까지 모이게 합니다.
CENTER_REACH = 9
_OUTER = {"H": "F", "J": "B", "K": "E", "M": "C"}
_LEVEL = {"H": "A", "J": "A", "K": "D", "M": "D"}


def _check_variant(variant: str) -> str:
    if not isinstance(variant, str) or variant not in VARIANTS:
        raise ValueError(f"대각선 처리의 변형은 {' · '.join(VARIANTS)} 가운데 하나입니다: {variant!r}")
    return variant


def meets_center(variant: str) -> bool:
    """대각선이 나뉜 가운데 가로의 조각과도 반씩 나누는 변형인가."""
    return _check_variant(variant) in ("jail", "cage", "crack")


def variant_half(variant: str) -> dict[str, tuple[str, ...]]:
    """그 변형에서 반씩 나누는 상대(13세그먼트의 이름). 가운데 가로의 조각은 들어 있지 않습니다."""
    if _check_variant(variant) == "jack":
        return {}
    added = {"cage": (_OUTER,), "crack": (_OUTER, _LEVEL)}.get(variant, ())
    return {name: (*others, *(table[name] for table in added)) for name, others in SEGMENT_HALF.items()}


def variant_lines(variant: str) -> dict[str, tuple[tuple[float, float], tuple[float, float]]]:
    """그 변형의 중심선 13개. 가운데로 모이는 변형에서는 대각선의 안쪽 끝(둘째 점)이 `CENTER_REACH`만큼 더 나갑니다."""
    lines = dict(SEGMENT_LINES)
    if meets_center(variant):
        for name in _OUTER:
            (x0, y0), (x1, y1) = lines[name]
            length = _length(x1 - x0, y1 - y0)
            lines[name] = ((x0, y0), (round(x1 + (x1 - x0) / length * CENTER_REACH, 2), round(y1 + (y1 - y0) / length * CENTER_REACH, 2)))
    return lines


@functools.lru_cache(maxsize=256)
def _layout(stroke: float, gap: float, variant: str = DEFAULT_VARIANT) -> dict[str, tuple[FloatPoint, ...]]:
    """세그먼트 13개의 윤곽(에디터 좌표). 굵기 · 틈 · 변형이 같으면 같은 결과라서 기억해 둡니다."""
    return {name: tuple(outline) for name, outline in zip(SEGMENT_LINES, trim_outlines(segment_shapes(stroke, variant), gap))}


def segment_shapes(stroke: float, variant: str = DEFAULT_VARIANT) -> list[dict]:
    """세그먼트 13개를 깎기에 넘기는 꼴로: 중심선 · 두께 · 깎임 순서 · 반씩 나누는 상대(자리 번호)."""
    names, half = list(SEGMENT_LINES), variant_half(variant)
    return [
        {"kind": "bar", "line": line, "thickness": stroke, "rank": SEGMENT_RANK[name], "half": [names.index(other) for other in half.get(name, ())]}
        for name, line in variant_lines(variant).items()
    ]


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
    거의 남지 않는 세그먼트, 깎고도 순서가 다른 세그먼트와 겹치는 굵기)이면 `ValueError`를 냅니다.
    """

    stroke: float = 18.0
    advance: int = 580
    scale: float = 5.0
    ascent: int = 880
    descent: int = 120
    gap: float = 1.5
    variant: str = DEFAULT_VARIANT  # 대각선 처리의 변형 (`VARIANTS`)

    def __post_init__(self) -> None:
        _check_variant(self.variant)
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
        lines = variant_lines(self.variant)
        for segment, corners in _layout(self.stroke, self.gap, self.variant).items():
            if too_little_left(lines[segment], self.stroke, corners):
                raise ValueError(
                    f"세그먼트 {segment}: 겹치는 쪽을 깎고 나면 거의 남지 않습니다 "
                    f"(stroke {self.stroke:g}, gap {self.gap:g}). 두께나 틈을 줄여야 합니다"
                )
        # 아주 굵으면 세그먼트의 가운데가 다른 세그먼트의 도형 안에 들어가고, 그런 쌍은 깎지 않으므로 겹친 채 남습니다.
        # 켜도 다른 세그먼트에 가려 보이지 않는 세그먼트가 생기므로 받지 않습니다.
        trimmed = _layout(self.stroke, self.gap, self.variant)
        names = list(SEGMENT_LINES)
        for position, first in enumerate(names):
            for second in names[position + 1 :]:
                if SEGMENT_RANK[first] != SEGMENT_RANK[second] and _convex_overlap(list(trimmed[first]), list(trimmed[second]), 1e-9):
                    raise ValueError(
                        f"세그먼트 {first}와 {second}: 겹치는 쪽을 깎고도 겹칩니다 (stroke {self.stroke:g}). 두께를 줄여야 합니다"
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
        corners = _layout(self.stroke, self.gap, self.variant)[segment]
        return clockwise(_tidy([self.to_font(x, y) for x, y in corners]))

    def overlapping_pairs(self) -> list[tuple[str, str]]:
        """깎고 난 뒤에도 도형이 서로 겹치는 세그먼트의 쌍.

        순서가 다른 세그먼트끼리는 깎아서 겹치지 않게 하므로(깎고도 겹치는 굵기는 받지 않습니다), 남는 것은
        순서가 같은 세그먼트끼리의 겹침입니다(아주 굵은 두께에서 8자 테두리의 모서리가 겹칩니다). 겹치는 두
        세그먼트를 함께 켜면 한 글리프 안에서 윤곽이 겹치고, 폰트 빌더는 그런 글리프에 "윤곽이 겹친다"는 표시를 답니다.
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
