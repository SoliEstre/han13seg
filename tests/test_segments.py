"""세그먼트의 위치 · 생김새와 조정 페이지 테스트.

외부 패키지가 필요 없습니다. 조정 페이지의 JavaScript를 직접 돌려 보는 테스트는
Node.js가 있을 때만 돕니다.
"""

import contextlib
import importlib.util
import itertools
import io
import json
import math
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from han13seg import cells, jamo, segments
from han13seg.segments import SEGMENT_LINES, SegmentStyle, signed_area

from . import GLYPH_FILE, ROOT

EDITOR = ROOT / "tools" / "glyph-editor" / "index.html"
PAGE = ROOT / "tools" / "segment-style" / "index.html"
PARITY_SCRIPT = ROOT / "tests" / "data" / "segment_style_parity.mjs"
NODE = shutil.which("node")
NBSP = chr(0xA0)
BLANKS = (0x20, 0xA0, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000, 0x3164, 0xFFA0)  # 빈 칸 하나로 그리는 글자 (font.BLANK_CODES)
FILLERS = (0x115F, 0x1160)  # 폭 없는 채움 문자 (font.FILLER_CODES)

# 세그먼트가 칸의 가운데에서 어느 쪽에 있는지 (가로, 세로). -1 = 왼쪽/아래, 0 = 가운데, 1 = 오른쪽/위.
# 세그먼트의 이름이 뜻하는 위치입니다: A 위 가로, B 오른쪽 위 세로, … M 오른쪽 아래 대각.
SEGMENT_SIDE = {
    "A": (0, 1), "B": (1, 1), "C": (1, -1), "D": (0, -1), "E": (-1, -1), "F": (-1, 1), "G": (0, 0),
    "H": (-1, 1), "I": (0, 1), "J": (1, 1), "K": (-1, -1), "L": (0, -1), "M": (1, -1),
}


# 깎기 계산의 갈림길을 하나씩 지나는 경우들. 같은 계산이 세 곳(Python · 조정 도구 · 작업대)에 있어서,
# 세 곳의 결과를 이 목록으로 맞춰 봅니다. 값은 JSON으로 넘길 수 있게 목록으로 적습니다.
def _bar(x0, y0, x1, y1, thickness, rank, flat=None, half=None):
    """막대. `flat`은 (첫 끝, 둘째 끝)이 평평한지입니다 — 적지 않으면 둘 다 뾰족합니다. `half`는 반씩 나누는 상대의 자리 번호들."""
    shape = {"kind": "bar", "line": [[x0, y0], [x1, y1]], "thickness": thickness, "rank": rank}
    if flat is not None:
        shape["flat"] = list(flat)
    if half is not None:
        shape["half"] = list(half)
    return shape


def _dot(x, y, thickness, rank):
    return {"kind": "dot", "at": [x, y], "thickness": thickness, "rank": rank}


_BASE = _bar(0, 0, 40, 0, 18, 0)
TRIM_CASES = [
    {"label": "한 줄로 놓인 두 막대", "gap": 1.5, "shapes": [_BASE, _bar(44, 0, 80, 0, 18, 1)]},
    {"label": "앞쪽 끝 너머의 막대", "gap": 1.5, "shapes": [_BASE, _bar(-40, 0, -6, 0, 18, 1)]},
    {"label": "끝 너머에 비스듬히 놓인 막대", "gap": 2, "shapes": [_BASE, _bar(48, -6, 70, 9, 10, 2)]},
    {"label": "가운데가 뾰족한 끝 안에 있는 막대", "gap": 1.5, "shapes": [_BASE, _bar(-10, -8, 2, 8, 6, 1)]},
    {"label": "뾰족한 끝의 옆에 있는 막대", "gap": 1.5, "shapes": [_BASE, _bar(-12, 8, 4, 8, 6, 1)]},
    {"label": "가로질러 놓인 막대", "gap": 1.5, "shapes": [_bar(20, -30, 20, 30, 6, 2), _BASE]},
    {"label": "깎고 나면 남지 않는 막대", "gap": 8, "shapes": [_BASE, _bar(10, 12, 30, 12, 8, 1)]},
    {"label": "남지 않은 뒤에 또 겹치는 상대", "gap": 8, "shapes": [_BASE, _bar(10, 12, 30, 12, 8, 1), _bar(0, 24, 40, 24, 18, 0)]},
    {"label": "순서가 같은 두 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 2), _bar(20, 5, 60, 25, 18, 2)]},
    {"label": "순서가 다른 두 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 2), _bar(20, 5, 60, 25, 18, 3)]},
    {"label": "세 순서가 이어진 막대", "gap": 1, "shapes": [_BASE, _bar(30, -20, 30, 40, 10, 1), _bar(34, 8, 60, 30, 8, 3)]},
    {"label": "막대 안의 작은 점", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1), _dot(20, 3, 2, 0)]},
    {"label": "막대의 가운데를 덮은 점", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1), _dot(20, 1, 6, 0)]},
    {"label": "막대 끝의 점", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1), _dot(44, 0, 18, 0)]},
    {"label": "순서가 높은 점은 깎지 않습니다", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1), _dot(44, 0, 18, 1)]},
    # 평평한 끝: 상대의 끝이 평평하면 그 끝점에서 틈만큼, 뾰족하면 뾰족한 끝에서 틈만큼 물러납니다.
    {"label": "평평한 끝 뒤에 한 줄로 놓인 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (False, True)), _bar(44, 0, 80, 0, 18, 1)]},
    {"label": "뾰족한 끝이 있었을 자리에 가운데가 놓인 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (True, False)), _bar(-10, -8, 2, 8, 6, 1)]},
    {"label": "끝이 평평한 막대가 깎이는 경우", "gap": 1.5, "shapes": [_BASE, _bar(20, 4, 20, 40, 10, 1, (True, False))]},
    # 경계에 꼭 맞게 놓인 경우: 세 곳의 계산이 같은 쪽으로 갈려야 합니다.
    {"label": "가운데가 띠의 가장자리 위에 놓인 막대", "gap": 1.5, "shapes": [_BASE, _bar(10, 9, 30, 9, 6, 1)]},
    {"label": "띠의 가장자리 위, 끝 너머에 놓인 막대", "gap": 1.5, "shapes": [_BASE, _bar(-10, 9, -2, 9, 8, 1)]},
    {"label": "가운데가 평평한 끝 위에 놓인 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (True, False)), _bar(-9.25, 3, 10.75, 3, 6, 1)]},
    {"label": "가운데가 뾰족한 끝의 변 위에 놓인 막대", "gap": 1.5, "shapes": [_BASE, _bar(-11, 4, 1, 4, 6, 1)]},
    {"label": "뾰족한 끝의 변을 막 벗어난 막대", "gap": 1.5, "shapes": [_BASE, _bar(-11.5, 4, 0.5, 4, 6, 1)]},
    # 두 방향으로 다 자를 수 있는 경우: 더 많이 남는 쪽으로 자릅니다.
    {"label": "긴 변에 나란히 자르는 편이 덜 깎이는 막대", "gap": 1.5, "shapes": [_BASE, _bar(38, 12, 60, 20, 8, 1)]},
    # (상대의 끝이 평평하면 비스듬한 변이 없습니다. 있다고 치고 자르면 더 많이 남는 자리에 놓았습니다 — 그렇게 자르지 않아야 합니다.)
    {"label": "끝에서 자르는 편이 덜 깎이는 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (False, True)), _bar(38, 11, 90, 11, 8, 1)]},
    # 띠 밖이면서 뾰족한 끝 너머: 그 끝의 비스듬한 변에 나란히 자를 수 있습니다. 모서리만 비스듬히 깎입니다.
    {"label": "뾰족한 끝의 옆 모서리에 걸친 막대", "gap": 1.5, "shapes": [_BASE, _bar(38, 9.5, 90, 9.5, 8, 1)]},
    {"label": "뾰족한 첫 끝의 옆 모서리에 걸친 막대", "gap": 1.5, "shapes": [_BASE, _bar(-50, -9.5, 2, -9.5, 8, 1)]},
    {"label": "평평한 첫 끝의 옆 모서리에 걸친 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (True, False)), _bar(-50, 11, 2, 11, 8, 1)]},
    # 둘로 나뉜 가로의 조각과 가운데 세로: 조각이 가운데 세로의 뾰족한 끝에 파이고, 조각 사이에는 틈이 생깁니다.
    {"label": "세로 막대의 뾰족한 끝에 파이는 두 조각", "gap": 1.5,
     "shapes": [_bar(50, 22, 50, 75, 18, 1), _bar(22, 12, 50, 12, 18, 2, (False, True)), _bar(50, 12, 78, 12, 18, 2, (True, False))]},
    {"label": "위아래의 뾰족한 끝에 파여 뾰족해지는 조각", "gap": 1.5,
     "shapes": [_bar(50, 22, 50, 75, 18, 1), _bar(50, 97, 50, 150, 18, 1), _bar(22, 86, 50, 86, 18, 2, (False, True))]},
    # 평평한 끝이 물러나면 남는 길이가 없는 막대: 빈 윤곽이고, 다른 막대를 깎지도 않습니다.
    {"label": "물러나면 남지 않는 막대", "gap": 1.5, "shapes": [_bar(0, 0, 1.5, 0, 6, 0, (True, True)), _bar(-10, 0, 10, 0, 4, 1)]},
    {"label": "물러나면 남지 않는, 깎이는 쪽의 막대", "gap": 1.5, "shapes": [_BASE, _bar(10, 12, 11, 12, 8, 1, (True, True))]},
    # 깎이는 막대의 평평한 끝도 물러난 뒤의 도형으로 따집니다: 물러나기 전의 가운데(y 8.875)는 상대의 띠 안이지만,
    # 물러난 뒤의 가운데(y 9.25)는 띠 밖입니다 — 가로질러 놓인 것으로 보지 않고 깎습니다.
    {"label": "평평한 끝이 물러나 가운데가 띠 밖으로 나가는 막대", "gap": 1.5, "shapes": [_BASE, _bar(20, 0, 20, 17.75, 6, 1, (True, False))]},
    # 평평한 둘째 끝: 뾰족한 끝이 있었을 자리에 가운데가 놓이면 깎고, 끝점 위에 꼭 놓이면 깎지 않습니다.
    {"label": "평평한 둘째 끝 너머, 뾰족한 끝이 있었을 자리의 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (False, True)), _bar(42, -6, 42, 10, 6, 1)]},
    {"label": "가운데가 평평한 둘째 끝 위에 놓인 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, (False, True)), _bar(29.25, 3, 49.25, 3, 6, 1)]},
    # 띠 밖이고 가운데가 끝점과 꼭 같은 높이: 끝 "너머"가 아니므로 긴 변에 나란히만 자릅니다.
    {"label": "띠 밖, 가운데가 첫 끝점과 같은 자리인 막대", "gap": 3, "shapes": [_BASE, _bar(-30, 10, 30, 10, 8, 1)]},
    {"label": "띠 밖, 가운데가 둘째 끝점과 같은 자리인 막대", "gap": 3, "shapes": [_BASE, _bar(10, 10, 70, 10, 8, 1)]},
    # 점의 가장자리에 가운데가 꼭 놓인 막대: "안"으로 보고 깎지 않습니다.
    {"label": "가운데가 점의 가장자리 위에 놓인 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1), _dot(20, 3, 6, 0)]},
    # 깎고 남는 것이 넓이라고 할 수 없을 만큼 얇으면 남지 않은 것으로 봅니다.
    {"label": "실오라기만 남는 막대", "gap": 1.5, "shapes": [_BASE, _bar(10, 9.5 + 2**-26, 30, 9.5 + 2**-26, 2, 1, (True, True))]},
    # 두 방향으로 자른 결과가 꼭 같은 넓이로 남는 자리: 긴 변에 나란한 쪽입니다(계산의 마지막 자리에 따라 갈리지 않습니다).
    # 비스듬한 막대의 평평한 끝과 긴 변이 만나는 모서리를 지나는 세로선에, 가로 막대가 좌우로 똑같이 걸쳐 있습니다.
    {"label": "두 방향이 똑같이 남는 막대", "gap": 4,
     "shapes": [_bar(22, 38, 39, 55, 14, 0, (False, True)), _bar(19 - 4.5 * 2**0.5, 60, 59 - 4.5 * 2**0.5, 60, 8, 1)]},
    # 반씩 나누는 쌍: 깎임 순서와 무관하게, 마주 보는 두 긴 변 사이를 가르는 직선에서 양쪽이 틈의 절반씩 물러납니다.
    {"label": "반씩 나누는 세로와 대각선", "gap": 1.5, "shapes": [_bar(50, 22, 50, 75, 18, 1), _bar(24, 26, 39, 70, 18, 3, half=[0])]},
    {"label": "반씩 나누는 세로와 두 대각선", "gap": 1.5,
     "shapes": [_bar(24, 26, 39, 70, 18, 3), _bar(50, 22, 50, 75, 18, 1, half=[0, 2]), _bar(76, 26, 61, 70, 18, 3)]},
    {"label": "순서가 같아도 반씩 나누는 두 막대", "gap": 1.5, "shapes": [_bar(50, 22, 50, 75, 18, 2, half=[1]), _bar(24, 26, 39, 70, 18, 2)]},
    {"label": "순서가 0이어도 반씩 나누는 두 막대", "gap": 2, "shapes": [_bar(50, 22, 50, 75, 18, 0), _bar(24, 26, 39, 70, 18, 0, half=[0])]},
    {"label": "양쪽에 다 적은 반씩 쌍", "gap": 1.5, "shapes": [_bar(50, 22, 50, 75, 18, 2, half=[1]), _bar(24, 26, 39, 70, 18, 2, half=[0])]},
    # 반씩 나눌 수 없는 배치: 겹치지 않으면 그대로, 가로질러 놓였거나 나란하면 깎임 순서대로입니다.
    # (한쪽의 가운데가 상대의 띠 안에 있으면 그쪽에는 마주 보는 변이 없습니다. 가로 막대의 가운데 (20, 0)이 비스듬한 막대의 띠 안입니다.)
    {"label": "한쪽의 가운데가 상대의 띠 안에 있는 반씩 쌍", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 2, half=[1]), _bar(20, 5, 60, 25, 18, 3)]},
    # 띠의 가장자리 위에 꼭 놓인 가운데 (30, 9)도 "안"입니다: 마주 보는 변이 없어 반씩 나누지 않고, 순서대로는 가로질러 놓인 것이라 그대로입니다.
    {"label": "한쪽의 가운데가 상대의 띠의 가장자리 위에 놓인 반씩 쌍", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1, half=[1]), _bar(20, -11, 40, 29, 6, 2)]},
    {"label": "겹치지 않는 반씩 쌍", "gap": 1.5, "shapes": [_BASE, _bar(0, 40, 40, 40, 18, 1, half=[0])]},
    {"label": "가로질러 놓인 반씩 쌍", "gap": 1.5, "shapes": [_bar(20, -30, 20, 30, 6, 2, half=[1]), _BASE]},
    {"label": "나란히 겹친 반씩 쌍", "gap": 1.5, "shapes": [_BASE, _bar(10, 12, 60, 12, 10, 1, half=[0])]},
    # 반씩 나누는 상대가 점이거나, 자기 자신이거나, 물러나서 남지 않은 막대이면 없는 것과 같습니다.
    {"label": "반씩 나누는 상대가 점인 막대", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 1, half=[1, 0]), _dot(44, 0, 18, 0)]},
    {"label": "반씩 나누는 상대가 남지 않은 막대", "gap": 1.5, "shapes": [_bar(0, 0, 1.5, 0, 6, 0, (True, True)), _bar(-10, 2, 10, 4, 4, 1, half=[0])]},
    # 자리 번호가 없는 자리이거나 수가 아니면 적지 않은 것과 같습니다(깎임 순서대로).
    {"label": "반씩 나누는 상대의 자리 번호가 없는 자리인 막대", "gap": 1.5,
     "shapes": [_bar(50, 22, 50, 75, 18, 1), _bar(24, 26, 39, 70, 18, 3, half=[2, -1, 7, 0.5, True, False])]},
    # 반씩 나누는 쌍과 순서대로 깎는 상대가 함께 있을 때: 둘 다 적용됩니다.
    {"label": "반씩 나누고 또 깎이는 대각선", "gap": 1.5,
     "shapes": [_bar(22, 12, 78, 12, 18, 0), _bar(50, 22, 50, 75, 18, 1), _bar(24, 26, 39, 70, 18, 3, half=[1]), _bar(22, 86, 78, 86, 18, 0)]},
    # 경계에 꼭 놓였는데 계산의 마지막 자리가 흔들리는 자리(독립 검토에서 찾은 것): 비스듬한 막대의 평평한 두 끝이 물러난
    # 가운데가 상대의 변 위 · 깎이는 막대의 가운데가 상대의 뾰족한 끝 위(상대의 평평한 끝이 물러남). 틈과 무관하게 깎지 않습니다.
    {"label": "물러난 가운데가 상대의 변 위에 놓인 비스듬한 막대", "gap": 1,
     "shapes": [_bar(60, 19, 27, 19, 9, 0), _bar(43, -25, 15, 72, 12, 2, (True, True))]},
    {"label": "가운데가 물러난 상대의 뾰족한 끝 위에 놓인 막대", "gap": 1,
     "shapes": [_bar(5, -4.5, 3.5, -2.5, 10, 2, (True, False)), _bar(1, 2.5, 0, 0.5, 2.5, 3)]},
    {"label": "물러난 가운데가 상대의 변 위에 놓인 반씩 쌍", "gap": 1,
     "shapes": [_bar(60, 19, 27, 19, 9, 0), _bar(43, -25, 15, 72, 12, 2, (True, True), half=[0])]},
    # 꼭 같은 넓이가 남는 두 후보: 앞의 것(긴 변에 나란히 · 끝에서 수직)을 고릅니다.
    {"label": "긴 변에 나란한 쪽과 끝에서 수직인 쪽이 꼭 같이 남는 막대", "gap": 8,
     "shapes": [_bar(18.5, 22, 1, 22, 2, 1, (True, True)), _bar(17, 9.5, 17, 38.5, 16.5, 3, (True, True))]},
    {"label": "끝에서 수직인 쪽과 비스듬한 쪽이 꼭 같이 남는 막대", "gap": 1.5,
     "shapes": [_BASE, _bar(48.65224093497742, -0.14404652117053374, 107.78053101569978, 24.347693150195212, 4, 1)]},
    # 반씩 나누는 쌍의 한쪽 끝이 평평한 것: 물러난 중심선으로 마주 보는 변을 찾습니다(적힌 가운데는 상대의 띠의 가장자리 위,
    # 물러난 가운데는 그 밖 — 반씩 나눕니다).
    {"label": "평평한 끝이 물러나 반씩 나누게 되는 쌍", "gap": 1.5, "shapes": [_BASE, _bar(30, 0, 45, 18, 4, 1, (True, False), half=[0])]},
    # 거의 나란한 반씩 쌍: 두 변의 기울기 차이가 1e-9보다 작으면 나란한 것(순서대로), 크면 반씩.
    {"label": "나란하다고 보는 반씩 쌍", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, half=[1]), _bar(10, 13, 60, 13.000000005, 10, 1)]},
    {"label": "거의 나란하지만 반씩 나누는 쌍", "gap": 1.5, "shapes": [_bar(0, 0, 40, 0, 18, 0, half=[1]), _bar(10, 13, 60, 13.005, 10, 1)]},
    # 겨누는 점(aim): 두 변이 만나는 점에서 그 점으로 가르는 직선. 나뉜 가운데 가로의 조각과 대각선(가운데가 띠 안이라 반씩은 나눌 수 없음).
    {"label": "겨누는 점이 있는 조각과 대각선", "gap": 1.5,
     "shapes": [_bar(22, 86, 50, 86, 18, 2, (False, True)) | {"aim": [48, 86]}, _bar(24, 26, 41.9, 78.52, 18, 3, half=[0])]},
    {"label": "겨누는 점이 있는 조각과 대각선 (거꾸로)", "gap": 1.5,
     "shapes": [_bar(24, 146, 41.9, 93.48, 18, 3, half=[1]), _bar(22, 86, 50, 86, 18, 2, (False, True)) | {"aim": [48, 86]}]},
    {"label": "둘 다 겨누는 점이 있으면 보통의 반씩", "gap": 1.5,
     "shapes": [_bar(50, 22, 50, 75, 18, 1) | {"aim": [50, 86]}, _bar(24, 26, 39, 70, 18, 3, half=[0]) | {"aim": [48, 86]}]},
    {"label": "겨누는 점이 두 막대를 가르지 못하면 보통의 반씩", "gap": 1.5,
     "shapes": [_bar(50, 22, 50, 75, 18, 1) | {"aim": [90, 50]}, _bar(24, 26, 39, 70, 18, 3, half=[0])]},
    {"label": "겨누는 점이 있는, 상대보다 가는 막대", "gap": 2, "shapes": [_bar(8, 36, 4, 16, 10, 0) | {"aim": [13, 6]}, _bar(7, 31, 28, 30, 18, 1, half=[0])]},
    {"label": "겨누는 점이 있는, 상대보다 가는 막대 (거꾸로)", "gap": 2, "shapes": [_bar(14, 22, 14, 14, 18, 1, half=[1]), _bar(14, 28, 31, 35, 10, 0) | {"aim": [18, 1]}]},
    {"label": "가운데가 겨누는 직선의 상대 쪽에 놓인 막대", "gap": 2, "shapes": [_bar(33, 23, 28, 23, 18, 1, half=[1]), _bar(20, 9, 20, 40, 10, 0) | {"aim": [27, 35]}]},
    {"label": "겨누는 점이 두 변의 만나는 점과 같은 막대", "gap": 2, "shapes": [_bar(40, 12, 25, 12, 18, 1, half=[1]), _bar(30, 2, 34, 5, 10, 0) | {"aim": [23, 3]}]},
    {"label": "겨누는 막대의 가운데가 상대의 축 위에 놓인 쌍", "gap": 2, "shapes": [_bar(24, 17, 40, 17, 6, 1, half=[1]), _bar(27, 21, 14, 13, 10, 0) | {"aim": [36, 22]}]},
    # 자르는 선(slice): 첫 점 → 둘째 점의 왼쪽(위에서 아래로 그으면 화면의 오른쪽)이 남습니다. 깎임 순서가 0이어도 잘립니다.
    {"label": "자르는 선이 있는 막대", "gap": 1.5, "shapes": [_bar(10, 10, 4, 24, 6, 0) | {"slice": [[7, 5], [5, 25]]}]},
    {"label": "점에 깎이고 자르는 선에도 잘리는 꼬리", "gap": 1.5,
     "shapes": [_dot(108, 160, 10.8, 0), _bar(111.2, 161.2, 106.08, 173.15, 6.3, 1) | {"slice": [[106.94, 165.04], [104.38, 181.28]]}]},
    {"label": "처음 체계의 점과 꼬리", "gap": 1.5,
     "shapes": [_dot(108, 160, 19.8, 0), _bar(113.87, 162.2, 104.48, 184.11, 11.556, 1) | {"slice": [[106.06, 169.24], [101.36, 199.01]]}]},
    # 적은 순서를 뒤집은 것: 결과는 같아야 합니다.
    {"label": "세 순서가 이어진 막대 (거꾸로 적은 것)", "gap": 1, "shapes": [_bar(34, 8, 60, 30, 8, 3), _bar(30, -20, 30, 40, 10, 1), _BASE]},
]
# 반올림한 윤곽의 정리(`_tidy`)를 Python과 조정 도구에서 맞춰 보는 경우들: 같은 점 · 가시(A, B, A) · 한 직선 위에서 되돌아감 ·
# 나아가는 점 · 처음과 끝이 같은 점 · 넓이 없는 것.
TIDY_CASES = [
    [[0, 0], [0, 0], [10, 0], [10, 10], [0, 0]],
    [[332, 708], [332, 677], [290, 423], [290, 422], [290, 423], [248, 677], [248, 708]],
    [[290, 397], [332, 143], [332, 112], [248, 112], [248, 143], [290, 397], [290, 398]],
    [[0, 0], [10, 0], [4, 0], [4, 8]],
    [[0, 0], [5, 0], [10, 0], [10, 10]],
    [[1, 1], [2, 2], [1, 1]],
    [],
]
UNCUT_CASES = {
    "가운데가 뾰족한 끝 안에 있는 막대", "가로질러 놓인 막대", "순서가 같은 두 막대", "막대의 가운데를 덮은 점", "순서가 높은 점은 깎지 않습니다",
    "물러나면 남지 않는 막대", "물러나면 남지 않는, 깎이는 쪽의 막대",  # 물러나서 없어진 것이지, 깎인 것이 아닙니다
    "겹치지 않는 반씩 쌍", "가로질러 놓인 반씩 쌍", "반씩 나누는 상대가 남지 않은 막대", "한쪽의 가운데가 상대의 띠의 가장자리 위에 놓인 반씩 쌍",
    "가운데가 띠의 가장자리 위에 놓인 막대", "가운데가 평평한 끝 위에 놓인 막대", "가운데가 뾰족한 끝의 변 위에 놓인 막대",
    "가운데가 평평한 둘째 끝 위에 놓인 막대", "가운데가 점의 가장자리 위에 놓인 막대",
    "물러난 가운데가 상대의 변 위에 놓인 비스듬한 막대", "가운데가 물러난 상대의 뾰족한 끝 위에 놓인 막대", "물러난 가운데가 상대의 변 위에 놓인 반씩 쌍",
}  # fmt: skip


def whole_outlines(shapes, gap):
    """깎지 않은 윤곽들 (점은 None). 평평한 끝은 틈의 절반만큼 물러난 도형이고, 물러나서 남지 않으면 빈 목록입니다."""
    outlines = []
    for shape in shapes:
        if shape["kind"] != "bar":
            outlines.append(None)
            continue
        flat = tuple(shape.get("flat", segments.POINTED))
        line = segments._set_back(shape["line"], flat, gap)
        outlines.append([] if line is None else segments.bar_corners(line, shape["thickness"], flat))
    return outlines


def half_area(outline) -> float:
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(outline, outline[1:] + outline[:1]))) / 2 if outline else 0.0


def assert_same_outlines(test, theirs, ours, label) -> None:
    """깎은 윤곽의 목록 둘이 같은지(점은 None, 남지 않은 막대는 빈 목록, 좌표는 소수 아홉 자리까지)."""
    test.assertEqual(len(theirs), len(ours), label)
    for index, (a, b) in enumerate(zip(theirs, ours)):
        if b is None:
            test.assertIsNone(a, (label, index))
            continue
        test.assertIsNotNone(a, (label, index))
        test.assertEqual(len(a), len(b), (label, index))
        for (x, y), (px, py) in zip(a, b):
            test.assertAlmostEqual(x, px, places=9, msg=str((label, index)))
            test.assertAlmostEqual(y, py, places=9, msg=str((label, index)))


def untrimmed(style, segment: str):
    """깎지 않은 윤곽: 중심선을 따라가는 육각형을 폰트 좌표로 옮긴 것."""
    corners = segments.bar_corners(SEGMENT_LINES[segment], style.stroke)
    return segments.clockwise([style.to_font(x, y) for x, y in corners])


def sign(value: float, tolerance: float) -> int:
    return 0 if abs(value) <= tolerance else (1 if value > 0 else -1)


def load_generator():
    path = ROOT / "tools" / "gen_segment_style_page.py"
    spec = importlib.util.spec_from_file_location("gen_segment_style_page", path)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    return generator


def page_data() -> dict:
    """조정 페이지에 들어 있는 값."""
    match = re.search(r"^const DATA = (.*);$", PAGE.read_text(encoding="utf-8"), re.MULTILINE)
    return json.loads(match[1])


def accepted(**values) -> bool:
    try:
        SegmentStyle(**values)
    except ValueError:
        return False
    return True


class GeometryTest(unittest.TestCase):
    def test_segments_are_a_to_m_in_bit_order(self):
        self.assertEqual("".join(SEGMENT_LINES), "ABCDEFGHIJKLM")

    @unittest.skipUnless(EDITOR.exists(), "글리프 에디터가 없습니다")
    def test_segment_lines_match_the_glyph_editor(self):
        # 에디터에서 본 모양과 폰트의 모양이 같은 선에서 나와야 합니다.
        html = EDITOR.read_text(encoding="utf-8")
        pattern = re.compile(r"\{id:'(\w)',\s*name:'[^']*',\s*p:\[\[(\d+),(\d+)\],\[(\d+),(\d+)\]\]\}")
        editor = {m[1]: ((int(m[2]), int(m[3])), (int(m[4]), int(m[5]))) for m in pattern.finditer(html)}
        self.assertEqual(editor, SEGMENT_LINES)

    def test_cell_box_corners_land_where_expected(self):
        # 에디터의 칸(가로 4–96, 세로 4–168, 아래로 커짐)이 폰트에서는 폭의 가운데에, 위아래가 뒤집혀 놓입니다.
        style = SegmentStyle(advance=600)
        self.assertEqual(style.to_font(4, 168), (70, 0))  # 왼쪽 아래 = 기준선
        self.assertEqual(style.to_font(96, 168), (530, 0))
        self.assertEqual(style.to_font(4, 4), (70, 820))  # 왼쪽 위
        self.assertEqual(style.to_font(96, 4), (530, 820))
        self.assertEqual(style.center(), (300, 410))
        # 기본 폭(580)에서는 칸의 양옆 여백이 60씩입니다.
        self.assertEqual(SegmentStyle().to_font(4, 168), (60, 0))
        self.assertEqual(SegmentStyle().center(), (290, 410))

    def test_defaults_are_the_values_chosen_in_the_tool(self):
        # 조정 도구에서 고른 값입니다(2026-11-25). 바꿀 때는 조정 페이지와 폰트도 다시 만듭니다.
        style = SegmentStyle()
        self.assertEqual((style.stroke, style.advance), (18.0, 580))

    def test_every_segment_is_on_the_side_its_name_says(self):
        # 폰트 좌표(위가 +)에서 본 위치입니다. 좌표 변환이 뒤집히면 여기서 걸립니다.
        style = SegmentStyle()
        cx, cy = style.center()
        for segment, (side_x, side_y) in SEGMENT_SIDE.items():
            outline = style.outline(segment)
            mean_x = sum(x for x, _ in outline) / len(outline)
            mean_y = sum(y for _, y in outline) / len(outline)
            self.assertEqual((sign(mean_x - cx, 20), sign(mean_y - cy, 20)), (side_x, side_y), segment)

    def test_every_outline_is_a_clockwise_shape_inside_the_cell(self):
        style = SegmentStyle()
        for segment in SEGMENT_LINES:
            outline = style.outline(segment)
            self.assertGreaterEqual(len(outline), 3, segment)
            self.assertEqual(len(set(outline)), len(outline), segment)  # 같은 점이 되풀이되지 않습니다
            self.assertLess(signed_area(outline), 0, segment)
            for x, y in outline:
                self.assertTrue(0 <= x <= style.advance, (segment, x))
                self.assertTrue(-style.descent <= y <= style.ascent, (segment, y))

    def test_thin_segments_are_plain_hexagons(self):
        # 겹치는 것이 없으면 아무것도 깎이지 않습니다: 중심선을 따라가는, 양 끝이 뾰족한 육각형 그대로.
        style = SegmentStyle(stroke=8, advance=600)
        self.assertEqual(style.overlapping_pairs(), [])
        for segment in SEGMENT_LINES:
            self.assertEqual(style.outline(segment), untrimmed(style, segment), segment)
            self.assertEqual(len(style.outline(segment)), 6, segment)

    def test_inner_segments_are_trimmed_where_they_overlap_the_frame(self):
        # 기본 굵기에서는 안쪽 세그먼트(가운데 세로 · 대각선)가 8자 테두리와 겹칩니다. 안쪽을 깎아 겹치지 않게 합니다.
        style = SegmentStyle()
        self.assertEqual(style.overlapping_pairs(), [])
        for segment, rank in segments.SEGMENT_RANK.items():
            if rank == 0:  # 8자 테두리는 깎이지 않습니다
                self.assertEqual(style.outline(segment), untrimmed(style, segment), segment)
            else:
                self.assertNotEqual(style.outline(segment), untrimmed(style, segment), segment)
        self.assertEqual(SegmentStyle(gap=0).overlapping_pairs(), [])  # 틈 없이 깎으면 맞닿을 뿐 겹치지 않습니다
        self.assertEqual({name: segments.SEGMENT_RANK[name] for name in "ABCDEFG"}, dict.fromkeys("ABCDEFG", 0))
        self.assertEqual({segments.SEGMENT_RANK[name] for name in "IL"}, {1})
        self.assertEqual({segments.SEGMENT_RANK[name] for name in "HJKM"}, {3})  # 2는 나뉜 가로의 조각이 씁니다(작업대의 처음 체계)

    def test_trimmed_segments_fill_the_room_between_their_neighbours(self):
        # 깎인 세그먼트는 이웃한 세그먼트의 가장자리에서 틈만큼 물러난 자리까지 찹니다.
        # (바깥쪽 세로 이웃의 중심선 x와 그것이 왼쪽인지, 세로 이웃 둘의 중심선 y). None은 그 방향으로는 깎이지 않는다는 뜻입니다.
        # 대각선의 가운데 쪽(가운데 세로 쪽)은 깎이는 것이 아니라 가운데 세로와 반씩 나눕니다 — 아래의 다른 테스트가 봅니다.
        rooms = {
            "H": ("F", True, "A", "G"), "J": ("B", False, "A", "G"), "K": ("E", True, "G", "D"), "M": ("C", False, "G", "D"),
            "I": (None, None, "A", "G"), "L": (None, None, "G", "D"),
        }  # fmt: skip
        # (굵기가 가늘어 이웃에 닿지 않는 방향은 깎이지 않으므로, 네 방향 모두 닿는 굵기로 봅니다.)
        for stroke, gap in ((18.0, 1.5), (18.0, 0.0), (20.0, 2.5)):
            style = SegmentStyle(stroke=stroke, advance=700, gap=gap)
            margin = stroke / 2 + gap
            for segment, (outer, on_left, top, bottom) in rooms.items():
                xs, ys = [x for x, _ in style.outline(segment)], [y for _, y in style.outline(segment)]
                if outer and on_left:
                    self.assertEqual(min(xs), style.to_font(SEGMENT_LINES[outer][0][0] + margin, 0)[0], (segment, stroke, gap))
                elif outer:
                    self.assertEqual(max(xs), style.to_font(SEGMENT_LINES[outer][0][0] - margin, 0)[0], (segment, stroke, gap))
                self.assertEqual(max(ys), style.to_font(0, SEGMENT_LINES[top][0][1] + margin)[1], (segment, stroke, gap))
                self.assertEqual(min(ys), style.to_font(0, SEGMENT_LINES[bottom][0][1] - margin)[1], (segment, stroke, gap))

    def test_diagonals_and_the_middle_uprights_meet_halfway(self):
        # 대각선과 가운데 세로가 겹치는 자리는 한쪽만 깎지 않고 둘 사이에서 가릅니다(`SEGMENT_HALF`).
        # 가운데 세로가 대각선을 다 깎으면 대각선이 가운데에서 가늘어지고, 대각선에 다 내주면 가운데 세로가 뾰족해집니다.
        self.assertEqual(segments.SEGMENT_HALF, {"H": ("I",), "J": ("I",), "K": ("L",), "M": ("L",)})
        names = list(SEGMENT_LINES)
        shapes = segments.segment_shapes(18.0)
        self.assertEqual([shape["half"] for shape in shapes], [[names.index(other) for other in segments.SEGMENT_HALF.get(name, ())] for name in names])
        self.assertEqual([(shape["rank"], shape["thickness"]) for shape in shapes], [(segments.SEGMENT_RANK[name], 18.0) for name in names])
        halved = dict(zip(names, segments.trim_outlines(shapes, 1.5)))
        ranked = dict(zip(names, segments.trim_outlines([dict(shape, half=[]) for shape in shapes], 1.5)))  # 깎임 순서대로만
        area = lambda outline: half_area(list(outline))  # noqa: E731
        for diagonal, upright in (("H", "I"), ("J", "I"), ("K", "L"), ("M", "L")):
            self.assertGreater(area(halved[diagonal]), area(ranked[diagonal]) * 1.1, diagonal)  # 대각선은 덜 깎이고
            self.assertLess(area(halved[upright]), area(ranked[upright]), upright)  # 가운데 세로가 그만큼 내줍니다
            # 가르는 직선: 가운데 세로의 옆 변과 대각선의 긴 변이 만나는 점을 지납니다. 양쪽이 틈의 절반씩 물러납니다.
            low, high = sorted((names.index(diagonal), names.index(upright)))
            x, y, nx, ny = segments._half_line(SEGMENT_LINES[names[low]], 9, SEGMENT_LINES[names[high]], 9)
            for name, side in ((names[low], 1), (names[high], -1)):
                reach = [side * ((px - x) * nx + (py - y) * ny) for px, py in halved[name]]
                self.assertAlmostEqual(min(reach), 0.75, msg=name)
        self.assertGreater(area(halved["I"]), 0.8 * area(ranked["I"]))  # 가운데 세로는 조금만 내줍니다(가운데 쪽으로 갈수록 좁아집니다)
        self.assertEqual({name for name in names if halved[name] != ranked[name]}, set("HIJKLM"))
        # 좌우 · 위아래가 같은 모양입니다.
        flip = lambda outline, across, down: sorted((round(100 - x if across else x, 9), round(172 - y if down else y, 9)) for x, y in outline)  # noqa: E731
        self.assertEqual(flip(halved["J"], True, False), flip(halved["H"], False, False))
        self.assertEqual(flip(halved["K"], False, True), flip(halved["H"], False, False))
        self.assertEqual(flip(halved["M"], True, True), flip(halved["H"], False, False))
        self.assertEqual(flip(halved["I"], True, False), flip(halved["I"], False, False))
        self.assertEqual(flip(halved["L"], False, True), flip(halved["I"], False, False))
        # 가늘어서 겹치지 않으면 아무것도 나누지 않습니다.
        thin = segments.segment_shapes(8.0)
        self.assertEqual(segments.trim_outlines(thin, 1.5), [segments.bar_corners(shape["line"], 8.0) for shape in thin])
        # 폰트의 윤곽도 같은 계산에서 나옵니다.
        style = SegmentStyle()
        self.assertEqual(style.outline("H"), segments.clockwise(segments._tidy([style.to_font(px, py) for px, py in halved["H"]])))

    def test_very_thick_frame_segments_still_overlap(self):
        # 순서가 같은 세그먼트끼리는 깎지 않습니다. 아주 굵으면 8자 테두리의 모서리가 겹칩니다.
        pairs = SegmentStyle(stroke=24, advance=700).overlapping_pairs()
        self.assertIn(("A", "F"), pairs)
        self.assertNotIn(("A", "D"), pairs)
        self.assertTrue(all(segments.SEGMENT_RANK[a] == segments.SEGMENT_RANK[b] for a, b in pairs))
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_trimming_handles_dots_and_crossing_bars(self):
        bar = {"kind": "bar", "line": ((0, 0), (40, 0)), "thickness": 18, "rank": 1}
        dot = {"kind": "dot", "at": (44, 0), "thickness": 18, "rank": 0}
        trimmed, none = segments.trim_outlines([bar, dot], 1.5)
        self.assertIsNone(none)  # 점은 깎지 않습니다
        self.assertAlmostEqual(max(x for x, _ in trimmed), 44 - 9 - 1.5)  # 점의 가장자리에서 틈만큼 물러납니다
        # 가로질러 놓인 막대(가운데가 상대의 몸통 안)는 깎지 않습니다.
        crossing = {"kind": "bar", "line": ((20, -30), (20, 30)), "thickness": 6, "rank": 2}
        flat = {"kind": "bar", "line": ((0, 0), (40, 0)), "thickness": 18, "rank": 0}
        self.assertEqual(segments.trim_outlines([crossing, flat], 1.5)[0], segments.bar_corners(crossing["line"], 6))
        # 순서가 같거나 앞서면 깎이지 않습니다.
        same = dict(crossing, line=((38, -20), (38, 20)), rank=0)
        self.assertEqual(segments.trim_outlines([same, flat], 1.5)[0], segments.bar_corners(same["line"], 6))

    def test_the_shared_trim_cases_cover_every_branch(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        whole = {case["label"]: whole_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        self.assertEqual(len(results), len(TRIM_CASES))  # 이름이 겹치지 않습니다
        self.assertEqual({label for label in results if results[label] == whole[label]}, UNCUT_CASES)
        self.assertEqual(len(TRIM_CASES) - len(UNCUT_CASES), 56)  # 나머지는 깎입니다
        self.assertEqual(
            [label for label in results if [] in results[label]],
            [
                "깎고 나면 남지 않는 막대", "남지 않은 뒤에 또 겹치는 상대", "물러나면 남지 않는 막대", "물러나면 남지 않는, 깎이는 쪽의 막대",
                "실오라기만 남는 막대", "반씩 나누는 상대가 남지 않은 막대",
            ],  # fmt: skip
        )
        self.assertTrue(any(None in outlines for outlines in results.values()))
        # 세 순서가 이어진 경우: 가운데 순서도, 마지막 순서도 깎입니다.
        chain, plain = results["세 순서가 이어진 막대"], whole["세 순서가 이어진 막대"]
        self.assertEqual(chain[0], plain[0])
        self.assertNotEqual(chain[1], plain[1])
        self.assertNotEqual(chain[2], plain[2])

    def test_a_flat_end_has_no_tip(self):
        line = ((0, 0), (40, 0))
        self.assertEqual(segments.bar_corners(line, 18), [(-9, 0), (0, 9), (40, 9), (49, 0), (40, -9), (0, -9)])
        self.assertEqual(segments.bar_corners(line, 18, (True, False)), [(0, 9), (40, 9), (49, 0), (40, -9), (0, -9)])
        self.assertEqual(segments.bar_corners(line, 18, (False, True)), [(-9, 0), (0, 9), (40, 9), (40, -9), (0, -9)])
        self.assertEqual(segments.bar_corners(line, 18, (True, True)), [(0, 9), (40, 9), (40, -9), (0, -9)])
        self.assertEqual(segments.bar_corners(line, 18, segments.POINTED), segments.bar_corners(line, 18))
        # 통짜를 가운데에서 세로로 나눈 두 조각을 합치면 통짜와 같습니다.
        left, right = segments.bar_corners(((0, 0), (20, 0)), 18, (False, True)), segments.bar_corners(((20, 0), (40, 0)), 18, (True, False))
        self.assertEqual(half_area(left) + half_area(right), half_area(segments.bar_corners(line, 18)))
        self.assertEqual(max(x for x, _ in left), min(x for x, _ in right))

    def test_a_flat_end_is_met_at_the_end_point(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        # 뾰족한 끝 뒤에서는 그 끝(끝점 + 두께의 절반)에서, 평평한 끝 뒤에서는 그 끝에서 틈만큼 물러납니다.
        # 평평한 끝은 끝점에서 틈의 절반만큼 물러난 자리에 그려지므로, 뒤의 막대는 끝점 − 0.75 + 1.5에서 시작합니다.
        self.assertAlmostEqual(min(x for x, _ in results["한 줄로 놓인 두 막대"][1]), 40 + 9 + 1.5)
        self.assertAlmostEqual(max(x for x, _ in results["평평한 끝 뒤에 한 줄로 놓인 막대"][0]), 40 - 0.75)
        self.assertAlmostEqual(min(x for x, _ in results["평평한 끝 뒤에 한 줄로 놓인 막대"][1]), 40 - 0.75 + 1.5)
        # 뾰족한 끝이 있었을 자리는, 끝이 평평하면 상대의 도형 밖입니다: 가로질러 놓인 것으로 보지 않고 깎습니다.
        self.assertAlmostEqual(max(x for x, _ in results["뾰족한 끝이 있었을 자리에 가운데가 놓인 막대"][1]), 0.75 - 1.5)
        # 깎이는 쪽의 끝이 평평해도 같은 직선으로 잘립니다. 평평한 끝은 잘려 나가고, 뾰족한 끝은 그대로입니다.
        cut = results["끝이 평평한 막대가 깎이는 경우"][1]
        self.assertEqual(sorted(cut), [(15, 10.5), (15, 40), (20, 45), (25, 10.5), (25, 40)])

    def test_a_flat_second_end_is_treated_like_a_flat_first_end(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        cases = {case["label"]: case for case in TRIM_CASES}
        # 평평한 끝 너머: 그려진 끝(39.25)에서 틈만큼 떨어진 수직선(x = 40.75)의 오른쪽이 남습니다.
        beyond = results["평평한 둘째 끝 너머, 뾰족한 끝이 있었을 자리의 막대"][1]
        self.assertEqual(sorted(beyond), [(40.75, -7.75), (40.75, 11.75), (42, -9), (42, 13), (45, -6), (45, 10)])
        label = "가운데가 평평한 둘째 끝 위에 놓인 막대"  # 그려진 끝(39.25) 위에 꼭 놓였습니다
        self.assertEqual(results[label], whole_outlines(cases[label]["shapes"], cases[label]["gap"]))

    def test_level_with_an_end_is_not_beyond_it(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        # 가운데가 끝점과 꼭 같은 자리이면 끝에서 자르는 직선은 쓰지 않습니다: 긴 변에 나란히, y = 9 + 3 위쪽만 남습니다.
        self.assertEqual(sorted(results["띠 밖, 가운데가 첫 끝점과 같은 자리인 막대"][1]), [(-32, 12), (-30, 14), (30, 14), (32, 12)])
        self.assertEqual(sorted(results["띠 밖, 가운데가 둘째 끝점과 같은 자리인 막대"][1]), [(8, 12), (10, 14), (70, 14), (72, 12)])

    def test_a_tie_goes_to_the_cut_along_the_long_edge(self):
        # 두 직선으로 자른 결과가 똑같은 넓이로 남는 자리. 더하는 순서에 따라 마지막 자리만 달라지는 값으로 고르면
        # Python과 JavaScript가 서로 다른 쪽을 고릅니다. 뚜렷이 더 남을 때만 끝에서 자릅니다.
        case = next(case for case in TRIM_CASES if case["label"] == "두 방향이 똑같이 남는 막대")
        other, bar = case["shapes"]
        whole = segments.bar_corners(bar["line"], bar["thickness"])
        (ox, oy), (px, py) = segments._set_back(other["line"], tuple(other["flat"]), case["gap"])  # 평평한 둘째 끝은 물러난 자리
        length = math.hypot(px - ox, py - oy)
        ux, uy = (px - ox) / length, (py - oy) / length
        half = other["thickness"] / 2
        along_edge = (ox, oy, -uy, ux, half + case["gap"])  # 가운데가 있는 쪽의 긴 변에 나란한 직선
        at_end = (px, py, ux, uy, case["gap"])  # 평평한 끝에서 틈만큼 떨어진 수직선
        kept = [segments._kept(whole, cut) for cut in (along_edge, at_end)]
        self.assertAlmostEqual(kept[0], kept[1], places=6)  # 똑같이 남습니다
        self.assertGreater(min(kept), 100)
        self.assertLess(abs(kept[0] - kept[1]), kept[0] * (segments.CLEARLY_MORE - 1))
        cut = segments.trim_outlines(case["shapes"], case["gap"])[1]
        self.assertEqual([(round(x, 6), round(y, 6)) for x, y in cut], [(round(x, 6), round(y, 6)) for x, y in segments._clip(whole, *along_edge)])
        self.assertNotEqual([(round(x, 6), round(y, 6)) for x, y in cut], [(round(x, 6), round(y, 6)) for x, y in segments._clip(whole, *at_end)])
        self.assertEqual(segments.CLEARLY_MORE, 1 + 1e-9)

    def test_the_aimed_line_runs_to_its_point(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        cases = {case["label"]: case for case in TRIM_CASES}
        # 가르는 직선은 가로의 윗변(y 77)과 대각선의 바깥 변이 만나는 점에서 (48, 86)으로 갑니다. 양쪽이 틈의 절반씩 물러납니다.
        piece, diagonal = cases["겨누는 점이 있는 조각과 대각선"]["shapes"]
        x, y, nx, ny = segments._aimed_line(piece["line"], 9, diagonal["line"], 9, piece["aim"])
        self.assertAlmostEqual(y, 77)
        self.assertAlmostEqual((48 - x) * nx + (86 - y) * ny, 0)
        mine, theirs = results["겨누는 점이 있는 조각과 대각선"]
        self.assertAlmostEqual(min((px - x) * nx + (py - y) * ny for px, py in mine), 0.75)
        self.assertAlmostEqual(max((px - x) * nx + (py - y) * ny for px, py in theirs), -0.75)
        # 겨누는 점을 쓸 수 없는 두 경우는 겨누는 점이 없는 것과 같습니다.
        plain = results["반씩 나누는 세로와 대각선"]
        self.assertEqual(results["둘 다 겨누는 점이 있으면 보통의 반씩"], plain)
        self.assertEqual(results["겨누는 점이 두 막대를 가르지 못하면 보통의 반씩"], plain)

    def test_a_slice_keeps_the_side_to_its_left(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        tail = results["점에 깎이고 자르는 선에도 잘리는 꼬리"][1]
        # 손으로 맞춘 꼬리의 꼭짓점(소수 둘째 자리)
        self.assertEqual([[round(value, 1) for value in point] for point in tail], [[105.2, 175.9], [109.0, 174.4], [112.3, 166.5], [106.6, 167.1]])
        shape = {"kind": "bar", "line": [[0, 0], [0, 40]], "thickness": 10, "rank": 0}
        self.assertEqual(min(x for x, _ in segments.trim_outlines([shape | {"slice": [[1, 0], [1, 9]]}], 2)[0]), 1)  # 아래로: 오른쪽이 남음
        self.assertEqual(max(x for x, _ in segments.trim_outlines([shape | {"slice": [[1, 9], [1, 0]]}], 2)[0]), 1)  # 위로: 왼쪽이 남음

    def test_variants_differ_in_what_the_diagonals_share(self):
        self.assertEqual(segments.variant_half("jack"), {})
        self.assertEqual(segments.variant_half("casket"), segments.SEGMENT_HALF)
        self.assertEqual(segments.variant_half("jail"), segments.SEGMENT_HALF)
        self.assertEqual(segments.variant_half("cage"), {"H": ("I", "F"), "J": ("I", "B"), "K": ("L", "E"), "M": ("L", "C")})
        self.assertEqual(segments.variant_half("crack"), {"H": ("I", "F", "A"), "J": ("I", "B", "A"), "K": ("L", "E", "D"), "M": ("L", "C", "D")})
        self.assertEqual(SegmentStyle().variant, "casket")
        changed = {}
        for variant in segments.VARIANTS:
            style = SegmentStyle(variant=variant)
            changed[variant] = "".join(name for name in SEGMENT_LINES if style.outline(name) != untrimmed(style, name))
            # 통짜 가운데 가로는 어느 변형에서도 파이지 않습니다.
            self.assertEqual(style.outline("G"), untrimmed(style, "G"), variant)
            # 좌우 · 위아래가 대칭입니다.
            left, right = ({(x, y) for x, y in style.outline(name)} for name in "HJ")
            self.assertEqual({(style.advance - x, y) for x, y in left}, right, variant)
        self.assertEqual(changed, {"jack": "HIJKLM", "jail": "HIJKLM", "cage": "BCEFHIJKLM", "crack": "ABCDEFHIJKLM", "casket": "HIJKLM"})
        # 가운데로 모이는 셋은 대각선의 안쪽 끝만 늘어납니다.
        for variant in segments.VARIANTS:
            moved = {name for name, line in segments.variant_lines(variant).items() if line != SEGMENT_LINES[name]}
            self.assertEqual(moved, set("HJKM") if segments.meets_center(variant) else set())
        for wrong in ("Jail", "", None, 3, ["jail"]):
            with self.assertRaises(ValueError, msg=repr(wrong)):
                SegmentStyle(variant=wrong)

    def test_aimed_pairs_use_each_bars_own_thickness_and_fall_back(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        rounded = {label: [[(round(x, 2), round(y, 2)) for x, y in outline or ()] for outline in outlines] for label, outlines in results.items()}
        self.assertIn((9.72, 19.11), rounded["겨누는 점이 있는, 상대보다 가는 막대"][0])
        self.assertNotIn((14, 31), rounded["겨누는 점이 있는, 상대보다 가는 막대 (거꾸로)"][0])
        # 겨누는 직선으로 나눌 수 없으면 겨누는 점이 없는 것과 같습니다.
        for label in ("가운데가 겨누는 직선의 상대 쪽에 놓인 막대", "겨누는 점이 두 변의 만나는 점과 같은 막대", "겨누는 막대의 가운데가 상대의 축 위에 놓인 쌍"):
            case = next(case for case in TRIM_CASES if case["label"] == label)
            plain = [{key: value for key, value in shape.items() if key != "aim"} for shape in case["shapes"]]
            self.assertEqual(results[label], segments.trim_outlines(plain, case["gap"]), label)

    def test_each_variant_has_its_own_limits(self):
        # 두께 · 틈을 받을지는 고른 변형의 선과 도형으로 따집니다.
        for variant, gap, accepted, refused in (("jail", 1.5, 34, 34.5), ("jack", 1.5, 30, 30.5), ("jail", 4, 32, 33)):
            SegmentStyle(stroke=accepted, gap=gap, variant=variant, advance=900)
            with self.assertRaises(ValueError, msg=(variant, gap, refused)):
                SegmentStyle(stroke=refused, gap=gap, variant=variant, advance=900)
        SegmentStyle(stroke=34, gap=4, variant="cage", advance=900)

    def test_exact_ties_go_to_the_earlier_candidate(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        # 가로 막대(y 22, 틈 8)에 나란히 자르면 y ≥ 31이 남고, 끝(x 18.5)에서 수직으로 자르면 x ≥ 22.5가 남습니다. 넓이가 꼭 같습니다.
        kept = results["긴 변에 나란한 쪽과 끝에서 수직인 쪽이 꼭 같이 남는 막대"][1]
        self.assertAlmostEqual(min(y for _, y in kept), 31, places=9)
        self.assertLess(min(x for x, _ in kept), 22.5)
        # 끝(x 40, 뾰족한 끝 49)에서 수직으로 자르면 x ≥ 50.5가 남습니다. 비스듬한 쪽도 같은 넓이지만 x 49쯤까지 남깁니다.
        kept = results["끝에서 수직인 쪽과 비스듬한 쪽이 꼭 같이 남는 막대"][1]
        self.assertAlmostEqual(min(x for x, _ in kept), 50.5, places=9)

    def test_exact_boundaries_hold_whatever_the_gap(self):
        # 경계 위의 판정이 틈에 따라 뒤집히지 않습니다(물러난 좌표의 마지막 자리가 틈마다 다르게 흔들려도).
        cases = {case["label"]: case for case in TRIM_CASES}
        labels = ("물러난 가운데가 상대의 변 위에 놓인 비스듬한 막대", "가운데가 물러난 상대의 뾰족한 끝 위에 놓인 막대", "물러난 가운데가 상대의 변 위에 놓인 반씩 쌍")
        for label in labels:
            for gap in (0, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3):
                shapes = cases[label]["shapes"]
                self.assertEqual(segments.trim_outlines(shapes, gap), whole_outlines(shapes, gap), (label, gap))

    def test_which_rule_cut_a_half_pair(self):
        # 반씩 나눴으면 깎임 순서가 0인 막대도 깎이고, 나눌 수 없어 순서대로였으면 순서 0인 막대는 그대로입니다.
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        cases = {case["label"]: case for case in TRIM_CASES}

        def frame_cut(label):
            return results[label][0] != whole_outlines(cases[label]["shapes"], cases[label]["gap"])[0]

        self.assertTrue(frame_cut("평평한 끝이 물러나 반씩 나누게 되는 쌍"))  # 물러난 가운데로 마주 보는 변을 찾습니다
        self.assertTrue(frame_cut("거의 나란하지만 반씩 나누는 쌍"))  # 기울기의 차이 1e-4
        self.assertFalse(frame_cut("나란하다고 보는 반씩 쌍"))  # 기울기의 차이 1e-10: 나란한 것
        self.assertFalse(frame_cut("나란히 겹친 반씩 쌍"))

    def test_areas_are_added_in_order(self):
        # 넓이는 앞에서부터 차례로 더합니다(JavaScript와 같은 순서). 보정해서 더하는 sum()과는 마지막 자리가 다를 수 있습니다.
        contour = [(0.1, 0.2), (1e9 + 0.3, 0.7), (1e-9, 1e9 + 0.1), (3.3, 7.7)]
        total = 0.0
        for a, b in zip(contour, contour[1:] + contour[:1]):
            total += a[0] * b[1] - b[0] * a[1]
        self.assertEqual(segments._shoelace(contour), total)
        self.assertEqual(segments._shoelace([]), 0.0)
        self.assertEqual(segments._shoelace([(0, 0), (4, 0), (4, 3)]), 12.0)

    def test_exact_boundaries_fall_on_the_uncut_side(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        cases = {case["label"]: case for case in TRIM_CASES}
        # 가운데가 상대의 도형의 가장자리에 꼭 놓이면 "안"으로 봅니다(깎지 않습니다).
        for label in ("가운데가 띠의 가장자리 위에 놓인 막대", "가운데가 평평한 끝 위에 놓인 막대", "가운데가 뾰족한 끝의 변 위에 놓인 막대", "가운데가 점의 가장자리 위에 놓인 막대"):
            self.assertEqual(results[label], whole_outlines(cases[label]["shapes"], cases[label]["gap"]), label)
        # 가장자리를 조금이라도 벗어나면 깎습니다.
        self.assertAlmostEqual(max(x for x, _ in results["뾰족한 끝의 변을 막 벗어난 막대"][1]), -(9 + 1.5))
        # 띠의 가장자리 위이면서 끝 너머: 긴 변에 나란한 직선은 쓰지 않고(띠 밖이 아닙니다), 끝에서 자릅니다.
        beyond = results["띠의 가장자리 위, 끝 너머에 놓인 막대"][1]
        self.assertEqual(sorted(beyond), [(-14, 9), (-10.5, 5.5), (-10.5, 12.5)])

    def test_the_cut_that_keeps_more_is_chosen(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        # 긴 변에 나란히: 상대의 가장자리에서 틈만큼 떨어진 직선(y = 10.5) 위쪽이 남습니다.
        along = results["긴 변에 나란히 자르는 편이 덜 깎이는 막대"][1]
        self.assertAlmostEqual(min(y for _, y in along), 9 + 1.5)
        self.assertLess(min(x for x, _ in along), 40)  # 끝에서 잘랐다면 49 + 1.5의 오른쪽만 남았을 것입니다
        # 끝에서: 상대의 평평한 끝(그려진 자리 39.25)에서 틈만큼 떨어진 직선(x = 40.75) 오른쪽이 남습니다.
        across = results["끝에서 자르는 편이 덜 깎이는 막대"][1]
        self.assertEqual(sorted(across), [(40.75, 7), (40.75, 15), (90, 7), (90, 15), (94, 11)])
        # 어느 쪽이든, 고르지 않은 쪽보다 많이 남았습니다.
        self.assertGreater(half_area(along), 200)
        self.assertGreater(half_area(across), 380)

    def test_a_bar_beside_a_pointed_end_loses_only_the_corner(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        root2 = 2**0.5
        # 상대의 뾰족한 끝(49, 0)과 어깨(40, 9)를 잇는 비스듬한 변에 나란히, 그 변에서 틈만큼: x + y ≥ 49 + 1.5√2.
        corner = results["뾰족한 끝의 옆 모서리에 걸친 막대"][1]
        limit = 49 + 1.5 * root2
        self.assertAlmostEqual(min(x + y for x, y in corner), limit)
        self.assertEqual(sum(1 for x, y in corner if abs(x + y - limit) < 1e-9), 2)  # 잘린 변 하나
        self.assertEqual((max(x for x, _ in corner), min(y for _, y in corner), max(y for _, y in corner)), (94, 5.5, 13.5))  # 나머지는 그대로
        # 끝에서 수직으로 잘랐다면(x ≥ 50.5) 이만큼은 남지 않습니다. 긴 변에 나란히 잘랐다면(y ≥ 10.5) 더 적게 남습니다.
        self.assertGreater(half_area(corner), 380)
        whole = whole_outlines(next(case for case in TRIM_CASES if case["label"] == "뾰족한 끝의 옆 모서리에 걸친 막대")["shapes"], 1.5)[1]
        self.assertGreater(half_area(corner), max(half_area(segments._clip(whole, 40, 0, 1, 0, 9 + 1.5)), half_area(segments._clip(whole, 0, 0, 0, 1, 9 + 1.5))))
        # 첫 끝 쪽, 반대편 옆에서도 같습니다(가운데를 중심으로 반 바퀴 돌린 배치).
        mirrored = results["뾰족한 첫 끝의 옆 모서리에 걸친 막대"][1]
        self.assertEqual(sorted((round(40 - x, 9), round(-y, 9)) for x, y in mirrored), sorted((round(x, 9), round(y, 9)) for x, y in corner))
        # 상대의 끝이 평평하면 비스듬한 변이 없습니다: 끝에서 수직으로(그려진 끝 0.75에서 틈만큼) 잘립니다.
        blunt = results["평평한 첫 끝의 옆 모서리에 걸친 막대"][1]
        self.assertEqual(sorted(blunt), [(-54, 11), (-50, 7), (-50, 15), (-0.75, 7), (-0.75, 15)])
        # 비스듬한 변이 있다고 치고(끝점에서 두께의 절반만큼 나간 꼭짓점을 지나) 잘랐다면 이보다 많이 남았을 자리입니다:
        # 그 직선은 평평한 끝의 모서리에 틈보다 가깝게 붙습니다. 고르지 않아야 합니다.
        case = next(case for case in TRIM_CASES if case["label"] == "평평한 첫 끝의 옆 모서리에 걸친 막대")
        phantom = segments._clip(whole_outlines(case["shapes"], 1.5)[1], 0.75 - 9, 0, -segments.ROOT_HALF, segments.ROOT_HALF, 1.5)
        self.assertGreater(half_area(phantom), half_area(blunt) * 1.01)

    def test_split_pieces_give_way_to_the_pointed_end_between_them(self):
        # 가로를 둘로 나눈 조각(순서 2)과 그 사이로 올라오는 세로 막대(순서 1). 세로 막대는 깎이지 않고, 조각의 모서리만 파입니다.
        case = next(case for case in TRIM_CASES if case["label"] == "세로 막대의 뾰족한 끝에 파이는 두 조각")
        gap = case["gap"]
        upright, left, right = segments.trim_outlines(case["shapes"], gap)
        self.assertEqual(upright, segments.bar_corners(case["shapes"][0]["line"], 18))
        # 조각 사이의 틈: 평평한 끝이 틈의 절반씩 물러납니다.
        self.assertEqual((max(x for x, _ in left), min(x for x, _ in right)), (50 - gap / 2, 50 + gap / 2))
        # 왼쪽 조각: 세로 막대의 뾰족한 끝(50, 13)과 어깨(41, 22)를 잇는 변에서 틈만큼 떨어진 직선으로 아래쪽 모서리만 잘립니다.
        limit = 63 - gap * 2**0.5  # x + y ≤ 63 − 틈·√2
        self.assertEqual(len(left), 6)
        cut = sorted(point for point in left if abs(point[0] + point[1] - limit) < 1e-9)
        self.assertEqual(len(cut), 2)
        self.assertAlmostEqual(cut[0][1], 21)  # 아래 변 위의 점
        self.assertAlmostEqual(cut[1][0], 50 - gap / 2)  # 평평한 끝 위의 점
        self.assertTrue(3 < cut[1][1] < 12)  # 그 위쪽(위 변까지)은 세로로 나뉜 채 남습니다
        self.assertIn((50 - gap / 2, 3), [(x, y) for x, y in left])
        self.assertLessEqual(max(x + y for x, y in left), limit + 1e-9)
        # 오른쪽 조각은 거울에 비친 모양입니다.
        self.assertEqual(sorted((round(100 - x, 9), round(y, 9)) for x, y in right), sorted((round(x, 9), round(y, 9)) for x, y in left))
        # 깎기 전의 넓이에서 모서리의 세모 하나만 빠집니다.
        before = half_area(whole_outlines(case["shapes"], gap)[1])
        side = (50 - gap / 2 + 21) - limit  # 세모의 두 변
        self.assertAlmostEqual(half_area(left), before - side * side / 2)
        # 위아래에서 뾰족한 끝이 들어오면 안쪽 끝이 뾰족해집니다: 두 번 잘리고, 끝에 평평한 자리가 조금 남습니다.
        both = segments.trim_outlines(*[next((case["shapes"], case["gap"]) for case in TRIM_CASES if case["label"] == "위아래의 뾰족한 끝에 파여 뾰족해지는 조각")][0])
        piece = both[2]
        self.assertEqual((both[0], both[1]), tuple(segments.bar_corners(shape["line"], 18) for shape in case["shapes"][:1] + [{"line": [[50, 97], [50, 150]]}]))
        self.assertEqual(len(piece), 7)
        nose = sorted(y for x, y in piece if x == 50 - 0.75)
        self.assertEqual(len(nose), 2)
        self.assertAlmostEqual((nose[0] + nose[1]) / 2, 86)
        self.assertLess(nose[1] - nose[0], 1.5)

    def test_half_pairs_split_the_overlap_between_them(self):
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        cases = {case["label"]: case for case in TRIM_CASES}
        gap = 1.5

        def unit(x, y):
            size = math.hypot(x, y)
            return (x / size, y / size)

        # 세로 막대(중심선 x = 50, 두께 18)의 왼쪽 변은 x = 41. 대각선 (24,26)–(39,70)의 오른쪽 변과 만나는 점을 지나고,
        # 두 변의 안쪽 법선의 차에 수직인 직선이 둘을 가릅니다. 대각선은 그 왼쪽, 세로 막대는 오른쪽이 남습니다.
        dx, dy = unit(39 - 24, 70 - 26)
        edge = (24 + dy * 9, 26 - dx * 9)  # 대각선의 오른쪽 변 위의 한 점
        meet = (41, edge[1] + (41 - edge[0]) / dx * dy)
        normal = unit(-dy - 1, dx - 0)  # (대각선의 안쪽 법선) − (세로 막대의 안쪽 법선 (1, 0)): 대각선 쪽을 가리킵니다
        along = lambda point: (point[0] - meet[0]) * normal[0] + (point[1] - meet[1]) * normal[1]  # noqa: E731
        upright, diagonal = results["반씩 나누는 세로와 대각선"]
        whole = whole_outlines(cases["반씩 나누는 세로와 대각선"]["shapes"], gap)
        for outline, before, side in ((diagonal, whole[1], 1), (upright, whole[0], -1)):
            self.assertLess(half_area(outline), half_area(before))  # 둘 다 내줍니다
            reach = [side * along(point) for point in outline]
            self.assertAlmostEqual(min(reach), gap / 2)  # 가르는 직선에서 틈의 절반만큼
            self.assertEqual(sum(1 for value in reach if abs(value - gap / 2) < 1e-9), 2)  # 잘린 변 하나
        self.assertEqual(len(upright), 7)  # 육각형에서 한쪽 옆이 비스듬히 빠집니다
        # 두 잘린 변 사이가 꼭 틈입니다. 깎임 순서대로였다면 세로 막대는 그대로이고 대각선만 x ≤ 41 − 1.5로 잘렸을 것입니다.
        self.assertGreater(max(x for x, _ in diagonal), 41 - gap)
        self.assertGreater(min(x for x, y in upright if y > 60), 41)
        ranked = segments.trim_outlines([dict(shape, half=[]) for shape in cases["반씩 나누는 세로와 대각선"]["shapes"]], gap)
        self.assertEqual(ranked[0], whole[0])
        self.assertAlmostEqual(max(x for x, _ in ranked[1]), 41 - gap)
        self.assertEqual(results["반씩 나누는 상대의 자리 번호가 없는 자리인 막대"], ranked)  # 없는 자리 번호는 없는 것으로 봅니다
        whole_index = dict(cases["반씩 나누는 세로와 대각선"]["shapes"][1], half=[0.0])  # 2.0처럼 적힌 정수는 정수입니다
        self.assertEqual(segments.trim_outlines([cases["반씩 나누는 세로와 대각선"]["shapes"][0], whole_index], gap), [upright, diagonal])
        self.assertEqual([segments._is_index(value, 3) for value in (0, 2, 3, -1, 1.0, 1.5, True, "1", None)], [True, True, False, False, True, False, False, False, False])
        self.assertGreater(half_area(diagonal), half_area(ranked[1]))  # 대각선은 덜 깎입니다
        # 대각선이 양쪽에서 오면 세로 막대는 양쪽을 내줍니다. 좌우가 같은 모양입니다.
        left, middle, right = results["반씩 나누는 세로와 두 대각선"]
        self.assertEqual(len(middle), 8)
        mirror = lambda outline: sorted((round(100 - x, 9), round(y, 9)) for x, y in outline)  # noqa: E731
        plain = lambda outline: sorted((round(x, 9), round(y, 9)) for x, y in outline)  # noqa: E731
        self.assertEqual(mirror(middle), plain(middle))
        self.assertEqual(mirror(right), plain(left))
        self.assertEqual(plain(left), plain(diagonal))
        # 깎임 순서와 무관합니다: 순서가 같아도, 0이어도, 어느 쪽에 적어도, 양쪽에 다 적어도 같은 직선으로 나뉩니다.
        once, twice, zero = results["순서가 같아도 반씩 나누는 두 막대"], results["양쪽에 다 적은 반씩 쌍"], results["순서가 0이어도 반씩 나누는 두 막대"]
        self.assertEqual(once, [upright, diagonal])
        self.assertEqual(twice, [upright, diagonal])
        self.assertEqual(zero, segments.trim_outlines(cases["반씩 나누는 세로와 대각선"]["shapes"], 2))  # 틈만 다릅니다
        self.assertNotEqual(zero, once)
        # 나눌 수 없는 배치는 깎임 순서대로: 겹치지 않거나 가로질러 놓였으면 그대로, 나란히 겹쳤으면 긴 변에 나란히.
        for label in ("겹치지 않는 반씩 쌍", "가로질러 놓인 반씩 쌍", "한쪽의 가운데가 상대의 띠의 가장자리 위에 놓인 반씩 쌍"):
            self.assertEqual(results[label], whole_outlines(cases[label]["shapes"], gap), label)
        # (가장자리를 조금이라도 벗어나면 반씩 나눕니다.)
        edge = cases["한쪽의 가운데가 상대의 띠의 가장자리 위에 놓인 반씩 쌍"]["shapes"]
        nudged = segments.trim_outlines([edge[0], _bar(20, -10.5, 40, 29.5, 6, 2)], gap)
        self.assertNotEqual(nudged, whole_outlines([edge[0], _bar(20, -10.5, 40, 29.5, 6, 2)], gap))
        level, leaning = results["한쪽의 가운데가 상대의 띠 안에 있는 반씩 쌍"]
        self.assertEqual(level, segments.bar_corners(((0, 0), (40, 0)), 18))
        self.assertEqual([level, leaning], results["순서가 다른 두 막대"])  # 반씩이라고 적지 않은 것과 같습니다
        base, beside = results["나란히 겹친 반씩 쌍"]
        self.assertEqual(base, segments.bar_corners(((0, 0), (40, 0)), 18))
        self.assertAlmostEqual(min(y for _, y in beside), 9 + gap)
        # 상대가 점이면 점은 점대로(순서대로) 깎고, 자기 자신은 상대가 아닙니다. 남지 않은 막대와는 나누지 않습니다.
        self.assertEqual(results["반씩 나누는 상대가 점인 막대"], segments.trim_outlines([_bar(0, 0, 40, 0, 18, 1), _dot(44, 0, 18, 0)], gap))
        self.assertEqual(results["반씩 나누는 상대가 남지 않은 막대"], [[], segments.bar_corners(((-10, 2), (10, 4)), 4)])
        # 반씩 나누는 것과 순서대로 깎이는 것은 따로따로 적용됩니다: 대각선은 위아래 가로에는 깎이고, 세로 막대와는 나눕니다.
        top, bar, slanted, bottom = results["반씩 나누고 또 깎이는 대각선"]
        self.assertEqual((top, bottom), (segments.bar_corners(((22, 12), (78, 12)), 18), segments.bar_corners(((22, 86), (78, 86)), 18)))
        self.assertAlmostEqual(min(y for _, y in slanted), 12 + 9 + gap)
        self.assertAlmostEqual(max(y for _, y in slanted), 86 - 9 - gap)
        self.assertAlmostEqual(min(side for side in (along(point) for point in slanted)), gap / 2)
        self.assertAlmostEqual(min(y for _, y in bar), 12 + 9 + gap)  # 세로 막대도 위아래 가로에 깎이고
        self.assertAlmostEqual(max(-along(point) for point in bar if point[0] < 50 and 30 < point[1] < 75), max(-along(point) for point in bar if point[0] < 50 and 30 < point[1] < 75))
        self.assertAlmostEqual(min(-along(point) for point in bar), gap / 2)  # 대각선과는 나눕니다

    def test_the_line_between_a_half_pair(self):
        # 마주 보는 두 긴 변이 만나는 점과, 첫 막대 쪽을 가리키는 법선. 두 막대를 바꿔 넣으면 같은 점에 반대 법선입니다.
        upright, diagonal = ((50, 22), (50, 75)), ((24, 26), (39, 70))
        x, y, nx, ny = segments._half_line(upright, 9, diagonal, 9)
        bx, by, mx, my = segments._half_line(diagonal, 9, upright, 9)
        self.assertAlmostEqual(x, 41)
        self.assertTrue(40 < y < 60)
        for ours, theirs in ((x, bx), (y, by), (nx, -mx), (ny, -my)):
            self.assertAlmostEqual(ours, theirs)
        self.assertAlmostEqual(math.hypot(nx, ny), 1)
        self.assertGreater(nx, 0)  # 세로 막대(오른쪽)를 가리킵니다
        # 두께가 다르면 변의 자리가 달라집니다.
        self.assertAlmostEqual(segments._half_line(upright, 5, diagonal, 9)[0], 45)
        # 가운데가 상대의 띠 안이면(가로질러 놓인 배치) 나눌 수 없습니다. 띠의 가장자리 위도 "안"입니다.
        self.assertIsNone(segments._half_line(((0, 0), (40, 0)), 9, ((20, -30), (20, 30)), 3))
        self.assertIsNone(segments._half_line(((0, 0), (40, 0)), 9, ((0, 9), (40, 9)), 3))
        self.assertIsNone(segments._half_line(((0, 0), (40, 0)), 9, ((30, -4), (60, 6)), 3))  # 둘째 막대의 가운데 (45, 1)이 첫 막대의 띠 안
        self.assertIsNone(segments._half_line(((30, -4), (60, 6)), 3, ((0, 0), (40, 0)), 9))
        # 나란한 두 막대는 나눌 직선이 없습니다.
        self.assertIsNone(segments._half_line(((0, 0), (40, 0)), 9, ((10, 12), (60, 12)), 5))
        self.assertIsNotNone(segments._half_line(((0, 0), (40, 0)), 9, ((10, 12), (60, 12.5)), 5))
        # 마주 보는 변: 그 점이 있는 쪽의 긴 변과, 막대 안쪽을 가리키는 법선.
        self.assertEqual(segments._facing_edge(((0, 0), (40, 0)), 9, (20, 30)), (0, 9, 1, 0, 0, -1))
        self.assertEqual(segments._facing_edge(((0, 0), (40, 0)), 9, (20, -30)), (0, -9, 1, 0, 0, 1))
        self.assertIsNone(segments._facing_edge(((0, 0), (40, 0)), 9, (20, 9)))

    def test_flat_ends_step_back_half_the_gap(self):
        line = ((0, 0), (40, 0))
        self.assertIs(segments._set_back(line, segments.POINTED, 1.5), line)  # 뾰족한 끝은 그대로입니다
        self.assertEqual(segments._set_back(line, (False, True), 1.5), ((0, 0), (39.25, 0)))
        self.assertEqual(segments._set_back(line, (True, False), 1.5), ((0.75, 0), (40, 0)))
        self.assertEqual(segments._set_back(line, (True, True), 3), ((1.5, 0), (38.5, 0)))
        self.assertEqual(segments._set_back(((0, 0), (0, 10)), (True, True), 2), ((0, 1), (0, 9)))
        self.assertEqual(segments._set_back(line, (True, True), 0), ((0, 0), (40, 0)))
        # 남는 길이가 없으면 없습니다(꼭 0이 남는 것도).
        self.assertIsNone(segments._set_back(((0, 0), (1.5, 0)), (True, True), 1.5))
        self.assertIsNone(segments._set_back(((0, 0), (0.75, 0)), (True, False), 1.5))
        self.assertIsNotNone(segments._set_back(((0, 0), (1.5, 0)), (True, False), 1.5))
        # 맞닿은 두 조각(순서가 같아 서로 깎지 않습니다)은 틈만큼 떨어져 그려집니다. 깎이지 않는 막대도 물러납니다.
        first = {"kind": "bar", "line": [[0, 0], [20, 0]], "thickness": 18, "rank": 0, "flat": [False, True]}
        second = {"kind": "bar", "line": [[20, 0], [40, 0]], "thickness": 18, "rank": 0, "flat": [True, False]}
        for gap in (0, 1.5, 4):
            left, right = segments.trim_outlines([first, second], gap)
            self.assertEqual(min(x for x, _ in right) - max(x for x, _ in left), gap, gap)
            self.assertEqual((min(x for x, _ in left), max(x for x, _ in right)), (-9, 49), gap)  # 뾰족한 바깥쪽 끝은 그대로
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        # 물러나서 남지 않은 막대는 빈 윤곽이고, 다른 막대를 깎지 않습니다. 깎이는 쪽이 그런 막대여도 빈 윤곽입니다.
        gone, other = results["물러나면 남지 않는 막대"]
        self.assertEqual((gone, other), ([], segments.bar_corners(((-10, 0), (10, 0)), 4)))
        self.assertEqual(results["물러나면 남지 않는, 깎이는 쪽의 막대"][1], [])
        # 깎이는 막대 자신의 평평한 끝도 물러난 자리로 따집니다(가운데가 띠 밖으로 나가 깎입니다: y ≥ 9 + 1.5).
        moved = results["평평한 끝이 물러나 가운데가 띠 밖으로 나가는 막대"][1]
        self.assertEqual(sorted(moved), [(17, 10.5), (17, 17.75), (20, 20.75), (23, 10.5), (23, 17.75)])
        self.assertTrue(segments.too_little_left(((0, 0), (1.5, 0)), 6, gone, (True, True)))

    def test_trimming_does_not_depend_on_the_order_of_the_shapes(self):
        # 자를지와 어느 직선으로 자를지는 깎기 전의 도형으로만 정합니다. 적은 순서를 바꿔도 같은 도형이 나옵니다.
        def key(outline):
            return None if outline is None else sorted((round(x, 9), round(y, 9)) for x, y in outline)

        checked = 0
        for case in TRIM_CASES:
            shapes = case["shapes"]
            straight = segments.trim_outlines(shapes, case["gap"])
            for order in itertools.permutations(range(len(shapes))):
                # 반씩 나누는 상대는 자리 번호로 적으므로, 뒤섞을 때 새 자리 번호로 옮겨 적습니다(없는 자리 번호는 그대로 둡니다).
                place = lambda other: order.index(int(other)) if segments._is_index(other, len(shapes)) else other  # noqa: E731
                moved = [dict(shapes[index], half=[place(other) for other in shapes[index]["half"]]) if "half" in shapes[index] else shapes[index] for index in order]
                mixed = segments.trim_outlines(moved, case["gap"])
                self.assertEqual([key(item) for item in mixed], [key(straight[index]) for index in order], (case["label"], order))
                checked += 1
        self.assertGreater(checked, 50)
        results = {case["label"]: segments.trim_outlines(case["shapes"], case["gap"]) for case in TRIM_CASES}
        self.assertEqual([key(item) for item in results["세 순서가 이어진 막대 (거꾸로 적은 것)"]], [key(item) for item in reversed(results["세 순서가 이어진 막대"])])

    def test_what_is_left_is_measured_against_the_bar_as_drawn(self):
        # 남은 넓이는 그 막대의 깎기 전 넓이에 견줍니다: 끝이 평평한 막대는 뾰족한 막대보다 넓이가 작습니다.
        line, left = ((0, 0), (40, 0)), [(0, 0), (8, 0), (8, 10), (0, 10)]  # 남은 넓이 80
        self.assertEqual(half_area(segments.bar_corners(line, 18, (True, True))), 720)
        self.assertEqual(half_area(segments.bar_corners(line, 18)), 882)
        self.assertFalse(segments.too_little_left(line, 18, left, (True, True)))  # 80 / 720 ≥ 0.1
        self.assertTrue(segments.too_little_left(line, 18, left))  # 80 / 882 < 0.1
        self.assertTrue(segments.too_little_left(line, 18, left, segments.POINTED))
        # 꼭 10분의 1이 남으면 남은 것으로 봅니다(그보다 적어야 "거의 남지 않음").
        tenth = [(0, 0), (8, 0), (8, 9), (0, 9)]  # 넓이 72 = 720의 10분의 1
        self.assertFalse(segments.too_little_left(line, 18, tenth, (True, True)))
        self.assertTrue(segments.too_little_left(line, 18, [(0, 0), (8, 0), (8, 8.99), (0, 8.99)], (True, True)))

    def test_bars_that_meet_end_to_end_are_cut_across(self):
        flat = {"kind": "bar", "line": ((0, 0), (40, 0)), "thickness": 18, "rank": 0}
        # 한 줄로 놓인 두 막대: 뒤의 것이 앞의 것의 뾰족한 끝에서 틈만큼 물러납니다.
        follower = {"kind": "bar", "line": ((44, 0), (80, 0)), "thickness": 18, "rank": 1}
        kept, cut = segments.trim_outlines([flat, follower], 1.5)
        self.assertEqual(kept, segments.bar_corners(flat["line"], 18))
        self.assertAlmostEqual(min(x for x, _ in cut), 40 + 9 + 1.5)
        self.assertAlmostEqual(max(x for x, _ in cut), 80 + 9)  # 반대쪽 끝은 그대로입니다
        # 앞쪽 끝 너머에 있을 때도 같습니다.
        before = dict(follower, line=((-40, 0), (-6, 0)))
        self.assertAlmostEqual(max(x for x, _ in segments.trim_outlines([flat, before], 1.5)[1]), -(9 + 1.5))
        # 가운데가 상대의 뾰족한 끝 안에 있으면 가로질러 놓인 것으로 보고 깎지 않습니다.
        inside_tip = {"kind": "bar", "line": ((-10, -8), (2, 8)), "thickness": 6, "rank": 1}
        self.assertEqual(segments.trim_outlines([flat, inside_tip], 1.5)[1], segments.bar_corners(inside_tip["line"], 6))
        # 상대의 띠 안이어도 뾰족한 끝의 옆(도형 밖)에 있으면 깎습니다.
        beside_tip = {"kind": "bar", "line": ((-12, 8), (4, 8)), "thickness": 6, "rank": 1}
        self.assertAlmostEqual(max(x for x, _ in segments.trim_outlines([flat, beside_tip], 1.5)[1]), -(9 + 1.5))

    def test_a_cut_that_leaves_nothing_gives_an_empty_outline(self):
        flat = {"kind": "bar", "line": ((0, 0), (40, 0)), "thickness": 18, "rank": 0}
        small = {"kind": "bar", "line": ((10, 12), (30, 12)), "thickness": 8, "rank": 1}
        self.assertEqual(segments.trim_outlines([flat, small], 8)[1], [])
        # 남은 것이 없으면 그 뒤의 상대는 보지 않습니다.
        other = dict(flat, line=((0, 24), (40, 24)))
        self.assertEqual(segments.trim_outlines([flat, small, other], 8)[1], [])
        self.assertEqual(segments.trim_outlines([other, small, flat], 8)[1], [])
        # 틈이 작으면 남습니다.
        self.assertGreater(len(segments.trim_outlines([flat, small], 1)[1]), 2)
        self.assertTrue(segments.too_little_left(small["line"], 8, []))
        self.assertFalse(segments.too_little_left(small["line"], 8, segments.bar_corners(small["line"], 8)))

    def test_equal_ranks_are_left_alone_whatever_the_rank(self):
        first = {"kind": "bar", "line": ((0, 0), (40, 0)), "thickness": 18, "rank": 2}
        second = {"kind": "bar", "line": ((20, 5), (60, 25)), "thickness": 18, "rank": 2}
        whole = (segments.bar_corners(first["line"], 18), segments.bar_corners(second["line"], 18))
        self.assertEqual(tuple(segments.trim_outlines([first, second], 1.5)), whole)
        # 순서가 다르면 큰 쪽만 깎입니다.
        a, b = segments.trim_outlines([first, dict(second, rank=3)], 1.5)
        self.assertEqual(a, whole[0])
        self.assertNotEqual(b, whole[1])
        self.assertAlmostEqual(min(y for _, y in b), 9 + 1.5)

    def test_dots_trim_the_bars_they_sit_in(self):
        bar = {"kind": "bar", "line": ((0, 0), (40, 0)), "thickness": 18, "rank": 1}
        # 막대 안에 든 작은 점: 막대는 점에서 자기 가운데 쪽으로 물러납니다.
        cut, none = segments.trim_outlines([bar, {"kind": "dot", "at": (20, 3), "thickness": 2, "rank": 0}], 1.5)
        self.assertIsNone(none)
        self.assertAlmostEqual(max(y for _, y in cut), 3 - 1 - 1.5)
        # 막대의 가운데가 점 안에 있으면 깎지 않습니다.
        over = {"kind": "dot", "at": (20, 1), "thickness": 6, "rank": 0}
        self.assertEqual(segments.trim_outlines([bar, over], 1.5)[0], segments.bar_corners(bar["line"], 18))
        # 점의 순서가 막대보다 작아야 막대를 깎습니다.
        tied = {"kind": "dot", "at": (44, 0), "thickness": 18, "rank": 1}
        self.assertEqual(segments.trim_outlines([bar, tied], 1.5)[0], segments.bar_corners(bar["line"], 18))

    def test_styles_that_trim_a_segment_away_are_refused(self):
        # 틈이나 두께가 커서, 겹치는 쪽을 깎고 나면 대각선이 거의 남지 않는 값입니다.
        worn = ({"gap": 11.5}, {"gap": 12}, {"gap": 15}, {"gap": 20}, {"stroke": 34.75, "advance": 1000}, {"stroke": 35, "advance": 1000}, {"stroke": 36.5, "advance": 1000})
        for values in worn:
            with self.assertRaises(ValueError, msg=str(values)) as caught:
                SegmentStyle(**values)
            self.assertIn("남지 않습니다", str(caught.exception), values)
        for values in ({"gap": 8}, {"gap": 11}, {"gap": 11.25}, {"stroke": 30, "advance": 1000}, {"stroke": 34.5, "advance": 1000}, {"stroke": 24, "advance": 700}):
            self.assertTrue(accepted(**values), values)
        for values in ({"gap": 11.5}, {"stroke": 34.75, "advance": 1000}):  # 거절이 시작되는 값
            self.assertFalse(accepted(**values), values)
        # 굵기 34.75부터는 가운데 세로의 가운데가 대각선의 띠 안에 들어가 반씩 나눌 수 없습니다. 깎임 순서대로 깎이면
        # 대각선이 거의 남지 않습니다.
        self.assertIsNotNone(segments._half_line(SEGMENT_LINES["H"], 34.5 / 2, SEGMENT_LINES["I"], 34.5 / 2))
        self.assertIsNone(segments._half_line(SEGMENT_LINES["H"], 34.75 / 2, SEGMENT_LINES["I"], 34.75 / 2))
        self.assertEqual(segments.MIN_KEPT, 0.1)

    def test_styles_that_still_overlap_after_trimming_are_refused(self):
        # 더 굵으면 대각선의 가운데가 가운데 세로의 도형 안에 들어갑니다. 그런 쌍은 깎지 않으므로 겹친 채 남고,
        # 대각선이 가운데 세로에 가려 보이지 않게 됩니다(서로 다른 낱자가 같은 모양이 됩니다). 받지 않습니다.
        for stroke in (37, 37.5, 38, 38.75, 39, 40):
            with self.assertRaises(ValueError, msg=str(stroke)) as caught:
                SegmentStyle(stroke=stroke, advance=1000)
            self.assertIn("깎고도 겹칩니다", str(caught.exception), stroke)
            self.assertIn(f"stroke {stroke:g}", str(caught.exception), stroke)

    def test_once_a_stroke_is_refused_every_thicker_one_is(self):
        # 굵기를 키워 가다 한 번 거절되면, 그보다 굵은 값은 모두 거절됩니다(다시 받아들이는 구간이 없습니다).
        verdicts = [accepted(stroke=step / 4, advance=1000) for step in range(8, 4 * 64 + 1)]
        first = verdicts.index(False)
        self.assertEqual(8 / 4 + first / 4, 34.75)
        self.assertTrue(all(verdicts[:first]))
        self.assertFalse(any(verdicts[first:]))
        gaps = [accepted(gap=step / 4) for step in range(0, 4 * 20 + 1)]
        self.assertEqual(gaps.index(False) / 4, 11.5)
        self.assertFalse(any(gaps[gaps.index(False) :]))

    def test_accepted_styles_keep_every_segment_visible_and_apart(self):
        # 받아들인 값에서는 세그먼트마다 넓이의 10분의 1쯤은 남고, 순서가 다른 세그먼트끼리는 겹치지 않습니다.
        # (더 굵은 값은 받지 않습니다 — 거의 남지 않거나, 깎고도 겹칩니다.)
        checked = 0
        for stroke in range(2, 41):
            for gap in (0, 1.5, 4, 8):
                if not accepted(stroke=stroke, advance=1000, gap=gap):
                    continue
                style = SegmentStyle(stroke=stroke, advance=1000, gap=gap)
                for name in SEGMENT_LINES:
                    full = abs(signed_area(untrimmed(style, name)))
                    self.assertGreaterEqual(abs(signed_area(style.outline(name))), 0.08 * full, (stroke, gap, name))
                pairs = style.overlapping_pairs()
                # 반씩 나누는 쌍은 비스듬한 직선 하나를 사이에 두고 맞닿습니다. 틈이 없으면(0), 폰트 좌표로 옮기며 반올림한 두 변이
                # 한 단위쯤 겹칠 수 있습니다 — 그런 글리프에는 "윤곽이 겹친다"는 표시가 붙습니다. 틈이 있으면 겹치지 않습니다.
                halves = {frozenset((name, other)) for name, others in segments.SEGMENT_HALF.items() for other in others}
                meeting = [pair for pair in pairs if frozenset(pair) in halves]
                self.assertTrue(all(segments.SEGMENT_RANK[a] == segments.SEGMENT_RANK[b] for a, b in pairs if frozenset((a, b)) not in halves), (stroke, gap, pairs))
                if gap:
                    self.assertEqual(meeting, [], (stroke, gap))
                checked += 1
        self.assertGreater(checked, 60)

    def test_style_changes_the_outline_only(self):
        thin, thick = SegmentStyle(stroke=4), SegmentStyle(stroke=12)
        self.assertLess(abs(signed_area(thin.outline("A"))), abs(signed_area(thick.outline("A"))))
        self.assertEqual(SegmentStyle(advance=700).to_font(4, 168), (120, 0))  # 넓어진 폭의 가운데에 놓입니다
        with self.assertRaises(AttributeError):
            thin.stroke = 5  # 값을 바꾸려면 새로 만듭니다

    def test_rounded_outlines_lose_spikes_and_repeated_points(self):
        # 반올림하면 같은 점을 오가는 가시(A, B, A)나 한 직선 위에서 되돌아가는 꼭짓점이 남을 수 있습니다. 없앱니다.
        tidy = segments._tidy
        self.assertEqual(tidy([(0, 0), (0, 0), (10, 0), (10, 10), (0, 0)]), [(0, 0), (10, 0), (10, 10)])
        self.assertEqual(tidy([(0, 10), (5, 0), (5, -1), (5, 0), (10, 10)]), [(0, 10), (5, 0), (10, 10)])  # 가시
        self.assertEqual(tidy([(0, 0), (10, 0), (4, 0), (4, 8)]), [(0, 0), (4, 0), (4, 8)])  # 한 직선 위에서 되돌아감
        self.assertEqual(tidy([(0, 0), (5, 0), (10, 0), (10, 10)]), [(0, 0), (5, 0), (10, 0), (10, 10)])  # 나아가는 점은 둡니다
        self.assertEqual(tidy([(1, 1), (2, 2), (1, 1)]), [(1, 1), (2, 2)])  # 넓이가 없는 것: 더 줄지 않습니다(호출하는 쪽이 거릅니다)
        # 한글의 윤곽에는 그런 것이 없습니다(받는 굵기 · 틈을 성기게 훑어서). 있으면 정리 전후가 다릅니다.
        for stroke in (8, 13.75, 18, 21.5, 24.75):
            for gap in (0, 0.75, 1.5, 5, 6):
                try:
                    style = segments.SegmentStyle(stroke=stroke, gap=gap)
                except ValueError:
                    continue
                for name in SEGMENT_LINES:
                    points = style.outline(name)
                    self.assertEqual(len(points), len(set(points)), (stroke, gap, name))

    def test_line_thickness_is_half_a_segment(self):
        self.assertEqual(SegmentStyle(stroke=8).line_thickness, 20)
        self.assertEqual(SegmentStyle(stroke=12).line_thickness, 30)
        self.assertEqual(SegmentStyle().line_thickness, 45)

    def test_gap_out_of_range_is_refused(self):
        for gap in (-0.1, 20.5, float("nan"), float("inf")):
            with self.assertRaises(ValueError, msg=str(gap)):
                SegmentStyle(gap=gap)
        self.assertEqual(SegmentStyle().gap, 1.5)

    def test_overlapping_pairs_agree_with_a_second_method(self):
        # 다른 방법으로 다시 셉니다: 변끼리 가로지르거나, 한 도형의 꼭짓점이 다른 도형 안에 있으면 겹친 것입니다.
        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

        def edges(contour):
            return list(zip(contour, contour[1:] + contour[:1]))

        def crosses(p, q):
            return any(
                cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0
                for a, b in edges(p)
                for c, d in edges(q)
            )

        def inside(point, contour):  # 시계 방향 윤곽의 안쪽(변 위는 제외)
            return all(cross(a, b, point) < 0 for a, b in edges(contour) if a != b)

        def overlap(p, q):
            return crosses(p, q) or any(inside(v, q) for v in p) or any(inside(v, p) for v in q)

        names = list(SEGMENT_LINES)
        for stroke in [value / 2 for value in range(4, 61)]:
            style = SegmentStyle(stroke=stroke, advance=900)
            outlines = {name: style.outline(name) for name in names}
            expected = [(a, b) for i, a in enumerate(names) for b in names[i + 1 :] if overlap(outlines[a], outlines[b])]
            self.assertEqual(style.overlapping_pairs(), expected, stroke)

    def test_nonsense_styles_are_refused_with_a_value_error(self):
        # 어떤 값이든 ValueError로 알립니다. 다른 오류(넘침 등)가 새어 나오면 안 됩니다.
        for label, values in {
            "두께 0": {"stroke": 0},
            "음수 두께": {"stroke": -1},
            "도형이 사라지는 두께": {"stroke": 0.125},
            "칸의 높이를 넘는 두께": {"stroke": 165},
            "터무니없이 큰 두께": {"stroke": 1e300},
            "무한대 두께": {"stroke": float("inf")},
            "숫자가 아닌 두께": {"stroke": float("nan")},
            "음수 배율": {"scale": -5},
            "너무 큰 배율": {"scale": 1e6},
            "칸보다 좁은 폭": {"advance": 300},
            "정수가 아닌 폭": {"advance": 600.5},
            "참 · 거짓으로 준 폭": {"advance": True},
            "폰트에 적을 수 없는 폭": {"advance": 32768},
            "터무니없이 큰 폭": {"advance": 10**400},
            "어센더를 넘는 도형": {"scale": 6, "advance": 700},
            "세로 치수를 넘는 두께": {"stroke": 60, "advance": 2000},
            "음수 디센더": {"descent": -10},
            "깎고 나면 대각선이 남지 않는 틈": {"gap": 12},
            "깎고 나면 대각선이 남지 않는 두께": {"stroke": 35, "advance": 1000},
        }.items():
            with self.subTest(label):
                with self.assertRaises(ValueError):
                    SegmentStyle(**values)

    def test_limits_are_inclusive(self):
        self.assertTrue(accepted(advance=segments.MAX_ADVANCE))
        self.assertEqual(segments.MAX_STROKE, 164)


class GeneratorTest(unittest.TestCase):
    def test_unknown_arguments_are_refused(self):
        # 잘못 친 --check 가 페이지를 덮어쓰는 일이 없어야 합니다.
        generator = load_generator()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            generator.main(["--chek"])

    def test_check_reports_without_writing(self):
        generator = load_generator()
        before = PAGE.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(generator.main(["--check"]), 0)
        self.assertEqual(PAGE.read_bytes(), before)

    @unittest.skipUnless(GLYPH_FILE.exists(), "글리프 정의 파일이 없습니다")
    def test_generator_notices_a_stale_glyph_table(self):
        generator = load_generator()
        self.assertTrue(generator.table_is_current())
        original = generator.cells.GLYPH_SOURCE_SHA256
        generator.cells.GLYPH_SOURCE_SHA256 = "0" * 64
        try:
            self.assertFalse(generator.table_is_current())
            with self.assertRaises(ValueError):
                generator.render()
        finally:
            generator.cells.GLYPH_SOURCE_SHA256 = original


@unittest.skipUnless(PAGE.exists(), "조정 페이지가 없습니다")
class StylePageTest(unittest.TestCase):
    """조정 페이지(tools/segment-style/index.html)가 코드 · 글리프 표와 같은지."""

    def test_page_is_up_to_date(self):
        # 다르면 `python tools/gen_segment_style_page.py`로 다시 만듭니다.
        self.assertEqual(PAGE.read_text(encoding="utf-8"), load_generator().render())

    def test_page_carries_the_glyph_table_and_the_defaults(self):
        data = page_data()
        style = SegmentStyle()
        self.assertEqual(data["glyphs"], dict(cells.GLYPH_MASKS))
        self.assertEqual(list(data["glyphs"]), list(cells.GLYPH_MASKS))
        self.assertEqual({k: (tuple(a), tuple(b)) for k, (a, b) in data["lines"].items()}, SEGMENT_LINES)
        self.assertEqual(data["box"], {"left": segments.BOX_LEFT, "right": segments.BOX_RIGHT, "top": segments.BOX_TOP, "bottom": segments.BOX_BOTTOM})
        self.assertEqual(data["limits"], {"maxStroke": segments.MAX_STROKE, "maxAdvance": segments.MAX_ADVANCE, "maxScale": segments.MAX_SCALE, "maxGap": segments.MAX_GAP, "minKept": segments.MIN_KEPT})
        self.assertEqual(data["rank"], segments.SEGMENT_RANK)
        self.assertEqual(data["half"], {name: list(others) for name, others in segments.SEGMENT_HALF.items()})  # 반씩 나누는 쌍
        self.assertEqual(data["defaults"], {"stroke": style.stroke, "advance": style.advance, "scale": style.scale, "ascent": style.ascent, "descent": style.descent, "gap": style.gap})
        self.assertEqual(data["jamo"]["compound"], dict(jamo.COMPOUND_FINALS))
        self.assertEqual((data["jamo"]["choseong"], data["jamo"]["jungseong"], data["jamo"]["jongseong"]), (jamo.CHOSEONG, jamo.JUNGSEONG, jamo.JONGSEONG))
        self.assertEqual(data["source"]["sha256"], cells.GLYPH_SOURCE_SHA256[:8])

    def test_page_carries_reference_outlines_for_several_styles(self):
        references = page_data()["check"]
        self.assertGreaterEqual(len(references), 4)
        self.assertEqual(references[0]["style"], {"stroke": SegmentStyle().stroke, "advance": SegmentStyle().advance, "gap": SegmentStyle().gap})
        self.assertTrue(any(r["style"]["gap"] != SegmentStyle().gap for r in references))  # 틈을 바꾼 것도 맞춰 봅니다
        for reference in references:
            style = SegmentStyle(**reference["style"])
            expected = {name: [list(point) for point in style.outline(name)] for name in SEGMENT_LINES}
            self.assertEqual(reference["outlines"], expected, reference["style"])
        # 반올림이 갈리는 값이 들어 있어야 페이지의 자기 확인이 뜻이 있습니다.
        self.assertTrue(any(r["style"]["advance"] % 2 == 1 for r in references))
        self.assertTrue(any((r["style"]["stroke"] * 5) % 1 == 0.5 for r in references))

    def test_page_is_self_contained(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertNotRegex(html, r"""(src|href)=["']https?://""")  # 외부에서 불러오는 것이 없습니다
        self.assertNotIn("/*__DATA__*/", html)
        self.assertEqual(html.count("// --- core:start"), 1)
        self.assertEqual(html.count("// --- core:end"), 1)


@unittest.skipUnless(PAGE.exists() and NODE, "조정 페이지 또는 Node.js가 없습니다")
class StylePageScriptTest(unittest.TestCase):
    """조정 페이지의 JavaScript를 Node.js로 직접 돌려 Python 쪽과 비교합니다."""

    STYLES = (
        [{}]
        + [{"stroke": stroke / 2, "advance": advance} for stroke in range(1, 49) for advance in (460, 475, 600, 645, 900)]
        + [{"stroke": stroke, "advance": advance} for stroke in (0.01, 0.05, 0.13, 0.3, 30, 31, 32, 34.5, 35, 36, 37, 39, 40, 41, 50, 64, 65, 80, 164, 165) for advance in (900, 2000)]
        + [{"advance": advance} for advance in (300, 459, 460, 461, 600.5, 32767, 32768, 70000)]
        + [{"stroke": 0}, {"stroke": 60}, {"stroke": -3}]
        + [{"stroke": stroke, "advance": 640, "gap": gap} for stroke in (10, 14.5, 18, 21, 26) for gap in (0, 0.75, 1.5, 4, 8, 9, 9.5, 10, 20)]
        + [{"gap": -1}, {"gap": 20.5}]
    )
    TEXTS = [
        "".join(chr(code) for code in range(0xAC00, 0xD7A4)),
        "".join(chr(c) for c in (*range(0x1100, 0x1113), *range(0x1161, 0x1176), *range(0x11A8, 0x11C3))),
        "".join(chr(code) for code in range(0x3131, 0x3164)),
        "값이 있다" + NBSP + "ㅋㅋ A1! " + chr(0x3000) + chr(0x1160) + "닭",
        "".join(chr(code) + "가" for code in range(0x10000) if not 0xD800 <= code < 0xE000 and (code in BLANKS or code in FILLERS or chr(code).isspace() or 0x2000 <= code < 0x2070)),
        "",
    ]
    PATH_STROKES = [18, 35, 36, 36.5]  # 뒤의 셋: 기본 틈에서 대각선이 깎여 남지 않는 두께
    VALUES = [[9.5, 640], [8, 600], [16.398, 461], [16.4, 461], [0.125, 600], [0.004, 600], [9.004, 600.4], [12.345, 645.5], [8.1, 601]]
    FALLBACK = {"stroke": 8, "advance": 600, "size": 96, "text": "기본", "display": True, "ghost": False}
    SAVED = [
        None,
        "문자열",
        {"stroke": "abc", "advance": None, "size": "큼", "text": None, "display": "yes", "ghost": 1},
        {"stroke": 9.456, "advance": 640.4, "size": 5000, "text": "가" * 1000, "display": False, "ghost": True},
        {"stroke": 1e308, "advance": 1e308},
        {"advance": -700},
        {"text": 12345},
    ]

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            payload = {"styles": cls.STYLES, "texts": cls.TEXTS, "values": cls.VALUES, "saved": cls.SAVED, "fallback": cls.FALLBACK, "trims": TRIM_CASES,
                       "tidies": TIDY_CASES, "pathStrokes": cls.PATH_STROKES}
            path.write_text(json.dumps(payload), encoding="utf-8")
            done = subprocess.run([NODE, str(PARITY_SCRIPT), str(PAGE), str(path)], capture_output=True, text=True, encoding="utf-8", check=True)
        cls.result = json.loads(done.stdout)

    def test_rounded_outlines_are_tidied_like_the_python_side(self):
        self.assertEqual(self.result["tidies"], [[list(point) for point in segments._tidy([tuple(point) for point in case])] for case in TIDY_CASES])

    def test_outlines_and_validity_match_the_font_builder(self):
        results = self.result["styles"]
        self.assertEqual(len(results), len(self.STYLES))
        valid = invalid = 0
        for values, result in zip(self.STYLES, results):
            if not accepted(**values):
                invalid += 1
                self.assertFalse(result["valid"], values)
                continue
            valid += 1
            self.assertTrue(result["valid"], values)
            style = SegmentStyle(**values)
            expected = {segment: [list(point) for point in style.outline(segment)] for segment in SEGMENT_LINES}
            self.assertEqual(result["outlines"], expected, values)
        self.assertGreater(valid, 100)
        self.assertGreater(invalid, 20)

    def test_drawn_paths_stay_valid_when_a_segment_is_trimmed_away(self):
        # 받지 않는 값이어도 미리보기는 그립니다. 깎여서 남지 않은 세그먼트(빈 윤곽)를 경로에 넣으면 'M' 다음에 바로 'Z'가 와서
        # 그 뒤의 세그먼트까지 그려지지 않습니다. 그런 세그먼트는 건너뛰어야 합니다.
        subpath = re.compile(r"M-?[\d.]+ -?[\d.]+(?:L-?[\d.]+ -?[\d.]+){2,}Z")
        results = self.result["paths"]
        self.assertEqual([item["stroke"] for item in results], self.PATH_STROKES)
        emptied = 0
        for item in results:
            style_layout = segments._layout(float(item["stroke"]), SegmentStyle().gap)
            expected_empty = [name for name in SEGMENT_LINES if len(style_layout[name]) < 3]
            self.assertEqual(item["empty"], expected_empty, item["stroke"])
            emptied += bool(expected_empty)
            for kind in ("lit", "unlit"):
                path = item["paths"][kind]
                self.assertNotIn("MZ", path, (item["stroke"], kind))
                self.assertEqual(subpath.sub("", path), "", (item["stroke"], kind))
                self.assertTrue(path, (item["stroke"], kind))
            drawn = len(subpath.findall(item["paths"]["lit"])) + len(subpath.findall(item["paths"]["unlit"]))
            self.assertEqual(drawn, len(cells.GLYPH_MASKS) * (len(SEGMENT_LINES) - len(expected_empty)), item["stroke"])
        self.assertGreaterEqual(emptied, 2)  # 빈 윤곽이 생기는 두께가 실제로 들어 있습니다

    def test_trimming_cases_match_the_python_side(self):
        # 깎기 계산의 갈림길마다: 페이지의 계산과 Python의 계산이 같은 윤곽을 냅니다.
        self.assertEqual(len(self.result["trims"]), len(TRIM_CASES))
        for case, theirs in zip(TRIM_CASES, self.result["trims"]):
            assert_same_outlines(self, theirs, segments.trim_outlines(case["shapes"], case["gap"]), case["label"])

    def test_lit_segments_match_the_glyph_table(self):
        for key, mask in cells.GLYPH_MASKS.items():
            expected = [segment for bit, segment in enumerate(SEGMENT_LINES) if mask >> bit & 1]
            self.assertEqual(self.result["lit"][key], expected, key)

    def test_text_is_decomposed_like_the_font_does(self):
        for text, result in zip(self.TEXTS, self.result["texts"]):
            expected, skipped = [], 0
            for char in jamo.decompose(text):
                if char in jamo.JAMO_KEYS:
                    expected.append(char)
                elif ord(char) in BLANKS:
                    expected.append(" ")
                elif ord(char) in FILLERS:
                    continue
                else:
                    skipped += 1
            self.assertEqual(result["keys"], expected, text[:12])
            self.assertEqual(result["skipped"], skipped, text[:12])

    def test_copied_values_are_the_validated_values(self):
        """복사되는 글자가 가리키는 값이, 페이지가 검사한 바로 그 값이어야 합니다."""
        for (stroke, advance), result in zip(self.VALUES, self.result["values"]):
            with self.subTest(stroke=stroke, advance=advance):
                self.assertEqual(result["stroke"], math.floor(stroke * 100 + 0.5) / 100)
                self.assertEqual(result["advance"], math.floor(advance + 0.5))
                value = re.fullmatch(r"SegmentStyle\(stroke=([0-9.]+), advance=(\d+)\)", result["value"])
                command = re.fullmatch(r"python -m han13seg font --stroke ([0-9.]+) --advance (\d+) --out build/font", result["command"])
                self.assertIsNotNone(value, result["value"])
                self.assertIsNotNone(command, result["command"])
                for match in (value, command):
                    self.assertEqual((float(match[1]), int(match[2])), (result["stroke"], result["advance"]))
                self.assertEqual(result["valid"], accepted(stroke=float(value[1]), advance=int(value[2])))
        by_input = {tuple(values): result for values, result in zip(self.VALUES, self.result["values"])}
        self.assertFalse(by_input[(16.398, 461)]["valid"])  # 다듬으면 16.4가 되고, 그 값은 폰트 빌더가 받지 않습니다
        self.assertTrue(by_input[(9.5, 640)]["valid"])

    def test_stored_state_is_restored_field_by_field(self):
        restored = self.result["restored"]
        for index in (0, 1, 2, 4, 5, 6):  # 쓸 수 없거나 범위를 벗어난 저장 값은 기본 상태로
            self.assertEqual(restored[index]["state"], self.FALLBACK, self.SAVED[index])
        self.assertEqual(restored[3]["state"], {"stroke": 9.46, "advance": 640, "size": 220, "text": "가" * 400, "display": False, "ghost": True})

    def test_values_that_cannot_be_drawn_are_not_drawn(self):
        """폰트로 만들 수 없어도 그릴 수는 있는 값은 그립니다(왜 안 되는지 보이게). 터무니없는 값은 그리지 않습니다."""
        drawable = {json.dumps(values, sort_keys=True): result["drawable"] for values, result in zip(self.STYLES, self.result["styles"])}
        for values, expected in (({}, True), ({"advance": 300}, True), ({"stroke": 60}, True), ({"advance": 600.5}, False),
                                 ({"advance": 70000}, False), ({"stroke": 0}, False), ({"stroke": -3}, False), ({"stroke": 165, "advance": 900}, False)):
            self.assertEqual(drawable[json.dumps(values, sort_keys=True)], expected, values)


if __name__ == "__main__":
    unittest.main()
