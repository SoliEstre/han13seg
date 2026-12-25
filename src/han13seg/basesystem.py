"""처음 세그먼트 체계 — 세그먼트 작업대가 처음 열릴 때의 체계이고, 변형 폰트의 ASCII를 그리는 도형입니다.

13 → 14 → 16세그먼트로 나뉘고, 마침표의 점과 쉼표의 꼬리가 추가(+) 묶음입니다. 어느 세그먼트를 켜는지는 여기에 없습니다.
돌려주는 것은 세그먼트 작업대의 파일 형식(`segsystem.parse_system`이 읽는 것)입니다.
"""

from __future__ import annotations

import math

from . import segments

__all__ = ["default_system"]

# 처음 세그먼트 체계에서 쓰는 잠정값입니다. 작업대의 디자이너에서 바꿀 수 있습니다.
INSET = 10  # 자른 자리에서 조각의 끝까지. 기존 세그먼트가 모서리에서 물러난 만큼과 같습니다
SPLITS = {"G": 1, "A": 2, "D": 2}  # 2단계(14세그)에서 가운데 가로를, 3단계(16세그)에서 위 · 아래 가로를 나눕니다
FLAT_SPLITS = {"A", "D", "G"}  # 세로로 나눠 맞닿게 하는 막대. 그릴 때 틈이 생기고, 가운데 세로의 뾰족한 끝이 들어오는 모서리만 파입니다
PIECE_RANK = 2  # 나뉜 가로의 조각이 깎이는 순서: 가운데 세로(1)에 자리를 내주고, 대각선(3)은 조각에 자리를 내줍니다
DOT_WEIGHT = 1.1  # 마침표의 점의 지름: 세그먼트 두께에 대한 배율. 둥근 점은 같은 폭의 막대보다 작아 보여서 조금 더 크게 잡습니다
# 쉼표의 꼬리(점의 가운데에서 잰 자리): 굵기 배율과 축의 두 끝, 왼쪽을 비스듬히 잘라 내는 선. 점의 배율이 `TAIL_DOT`일 때
# 손으로 맞춰 정한 값이고(2026-12-25), 그릴 때는 점이 커진 만큼 같은 비율로 키웁니다(쉼표의 모양이 그대로입니다).
TAIL_DOT, TAIL_WEIGHT = 0.6, 0.35
TAIL_LINE = ((3.2, 1.2), (-1.92, 13.15))
TAIL_SLICE = ((-1.06, 5.04), (-3.62, 21.28))
CENTER_AIM = 2  # 가운데 가로의 조각과 대각선을 가르는 선이 향하는 자리: 칸의 가운데에서 그 조각 쪽으로 이만큼


def _number(value: float) -> float | int:
    value = round(value, 2)
    return int(value) if float(value).is_integer() else value


def _halves(start: tuple[int, int], end: tuple[int, int], back: float) -> list[list[list[float | int]]]:
    """막대를 가운데에서 자른 두 조각의 중심선. 조각은 자른 자리에서 `back`만큼씩 물러납니다(0이면 맞닿습니다)."""
    (x0, y0), (x1, y1) = start, end
    length = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length

    def at(distance: float) -> list[float | int]:
        return [_number(x0 + ux * distance), _number(y0 + uy * distance)]

    return [[list(start), at(length / 2 - back)], [at(length / 2 + back), list(end)]]


def default_system(variant: str = segments.DEFAULT_VARIANT) -> dict:
    """세그먼트 체계: 13 → 14 → 16세그먼트, 그리고 추가(+) 묶음 둘. 기본 변형의 것이 작업대를 처음 열었을 때의 체계입니다.

    `variant`는 대각선 처리의 변형입니다(`segments.VARIANTS`). 부를 때마다 새로 만듭니다.
    """
    half, center = segments.variant_half(variant), segments.meets_center(variant)
    items: list[dict] = []
    for name, (start, end) in segments.variant_lines(variant).items():
        item = {"id": name, "kind": "bar", "line": [list(start), list(end)]}
        if segments.SEGMENT_RANK[name]:
            item["rank"] = segments.SEGMENT_RANK[name]  # 겹칠 때 깎이는 순서
        if name in half:
            # 겹치는 자리를 반씩 나누는 상대. 가운데 가로는 조각만 적습니다 — 통짜일 때(13세그먼트)는 파지 않습니다
            item["half"] = [*half[name], *(["G1" if start[0] < end[0] else "G2"] if center else [])]
        items.append(item)
        if name in SPLITS:
            item["split"] = SPLITS[name]
            # 가로를 둘로 나눈 조각: 통짜를 가운데에서 세로로 자른 모양입니다(자른 끝이 평평하고, 끝점이 같은 자리 — 그릴 때
            # 틈의 절반씩 물러납니다). 가운데 세로는 깎이지 않고, 조각이 그 뾰족한 끝에 자리를 내줍니다: 순서가 가운데 세로보다
            # 뒤입니다. 그래서 가운데 세로선이 위에서 아래까지 이어져 보입니다.
            blunt = name in FLAT_SPLITS
            for index, line in enumerate(_halves(start, end, 0 if blunt else INSET), start=1):
                piece = {"id": f"{name}{index}", "kind": "bar", "line": line, "rank": PIECE_RANK, "parent": name}
                if blunt:
                    piece["flat"] = "end" if index == 1 else "start"
                if name == "G" and center:
                    middle = (start[0] + end[0]) / 2
                    piece["aim"] = [_number(middle - CENTER_AIM if index == 1 else middle + CENTER_AIM), start[1]]
                items.append(piece)
    # 추가(+) 묶음: 마침표의 점과 쉼표의 꼬리. 칸과 칸 사이(칸의 오른쪽 경계)에 놓습니다.
    style = segments.SegmentStyle()
    box = segments.BOX_RIGHT - segments.BOX_LEFT
    edge = _number(segments.BOX_RIGHT + (style.advance / style.scale - box) / 2)
    baseline = segments.SEGMENT_LINES["D"][0][1]
    items.append({"id": "DP", "kind": "dot", "at": [edge, baseline], "weight": DOT_WEIGHT, "extra": True})
    # 쉼표의 꼬리: 점 안에서 시작해 왼쪽 아래로 내려가는 막대를 점이 깎고(틈 하나만 남습니다), 왼쪽을 비스듬한 선으로 잘라
    # 냅니다. 점 쪽은 넓고 끝으로 갈수록 가늘어집니다. 점은 굵기를 따라 커지므로, 굵기 25부터는 꼬리의 가운데가 점 안에
    # 들어가 깎이지 않고 점과 한 덩어리로 이어집니다("가로질러 놓인 것"으로 봅니다).
    grown = DOT_WEIGHT / TAIL_DOT

    def around(pair):
        return [[_number(edge + x * grown), _number(baseline + y * grown)] for x, y in pair]

    items.append({"id": "CM", "kind": "bar", "weight": round(TAIL_WEIGHT * grown, 3), "rank": 1, "extra": True, "line": around(TAIL_LINE), "slice": around(TAIL_SLICE)})
    return {"name": "13 · 14 · 16세그먼트 + 2", "levels": 3, "inset": INSET, "segments": items}
