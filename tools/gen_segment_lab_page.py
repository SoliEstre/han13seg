"""세그먼트 작업대(`tools/segment-lab/index.html`)를 만듭니다.

작업대는 브라우저로 바로 여는 단일 HTML입니다: ASCII용 글리프 에디터와 세그먼트 디자이너.
틀(`template.html`)에 계산 구간(`core.js`), 화면 구간(`ui.js`), 그리고 코드에서 가져온 값
(세그먼트 13개의 위치, `SegmentStyle`의 기본값, 처음 세그먼트 체계, 한글 글리프 표)을 넣어 만듭니다.
값을 손으로 옮겨 적지 않습니다.

    python tools/gen_segment_lab_page.py           # 페이지를 다시 씁니다
    python tools/gen_segment_lab_page.py --check   # 페이지가 지금의 코드와 같은지만 봅니다

틀 · `core.js` · `ui.js` · `SegmentStyle`의 기본값을 바꾸면 다시 만듭니다. 글리프 정의를 바꿨다면
**먼저** `python tools/gen_glyph_table.py`로 마스크 표를 다시 만듭니다. 만들지 않으면 테스트가 실패합니다.

작업대에 ASCII 글리프는 들어 있지 않습니다. 어느 세그먼트를 켜는지는 작업대에서 정해 내보냅니다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "tools" / "segment-lab"
TEMPLATE, CORE, UI, TARGET = LAB / "template.html", LAB / "core.js", LAB / "ui.js", LAB / "index.html"
GLYPH_FILE = ROOT / "spec" / "glyphs" / "hangul-13seg-glyphs.json"
DATA_MARKER, CORE_MARKER, UI_MARKER = "/*__DATA__*/", "/*__CORE__*/", "/*__UI__*/"

# 처음 세그먼트 체계에서 쓰는 잠정값입니다. 작업대의 디자이너에서 바꿀 수 있습니다.
INSET = 10  # 자른 자리에서 조각의 끝까지. 기존 세그먼트가 모서리에서 물러난 만큼과 같습니다
SPLITS = {"G": 1, "A": 2, "D": 2}  # 2단계(14세그)에서 가운데 가로를, 3단계(16세그)에서 위 · 아래 가로를 나눕니다
FLAT_SPLITS = {"A", "D", "G"}  # 세로로 나눠 맞닿게 하는 막대. 그릴 때 틈이 생기고, 가운데 세로의 뾰족한 끝이 들어오는 모서리만 파입니다
PIECE_RANK = 2  # 나뉜 가로의 조각이 깎이는 순서: 가운데 세로(1)에 자리를 내주고, 대각선(3)은 조각에 자리를 내줍니다
DOT_WEIGHT, TAIL_WEIGHT = 0.6, 0.5  # 마침표의 점과 쉼표의 꼬리: 세그먼트 두께에 대한 배율
TAIL_REACH = (-4, 12)  # 꼬리의 끝: 점의 가운데에서 왼쪽 아래로 이만큼. 꼬리의 중심선은 그 절반 자리에서 시작합니다

sys.path.insert(0, str(ROOT / "src"))

from han13seg import cells, jamo, segments  # noqa: E402  (경로를 넣은 뒤에 가져옵니다)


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


def default_system() -> dict:
    """작업대를 처음 열었을 때의 세그먼트 체계: 13 → 14 → 16세그먼트, 그리고 추가(+) 묶음 둘."""
    items: list[dict] = []
    for name, (start, end) in segments.SEGMENT_LINES.items():
        item = {"id": name, "kind": "bar", "line": [list(start), list(end)]}
        if segments.SEGMENT_RANK[name]:
            item["rank"] = segments.SEGMENT_RANK[name]  # 겹칠 때 깎이는 순서
        if name in segments.SEGMENT_HALF:
            item["half"] = list(segments.SEGMENT_HALF[name])  # 겹치는 자리를 반씩 나누는 상대 (대각선과 가운데 세로)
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
                items.append(piece)
    # 추가(+) 묶음: 마침표의 점과 쉼표의 꼬리. 칸과 칸 사이(칸의 오른쪽 경계)에 놓습니다.
    style = segments.SegmentStyle()
    box = segments.BOX_RIGHT - segments.BOX_LEFT
    edge = _number(segments.BOX_RIGHT + (style.advance / style.scale - box) / 2)
    baseline = segments.SEGMENT_LINES["D"][0][1]
    items.append({"id": "DP", "kind": "dot", "at": [edge, baseline], "weight": DOT_WEIGHT, "extra": True})
    # 쉼표는 "온전한 쉼표의 모양에서 점 부분만 갈라 낸" 꼴입니다: 꼬리의 축이 점의 가운데를 지나고, 꼬리의 점 쪽 끝이
    # 점 안으로 들어가 있으며, 점이 그것을 깎습니다(꼬리의 깎임 순서가 점보다 큽니다). 점과 꼬리 사이에는 가는 틈 하나만
    # 남아 이어져 보입니다. 점과 꼬리가 따로 떨어져 있으면 세미콜론처럼 읽힙니다.
    # 중심선을 점의 가운데가 아니라 그 절반 자리에서 시작하는 까닭: 막대의 가운데가 상대의 도형 안에 있으면 "가로질러
    # 놓인 것"으로 보고 깎지 않습니다. 점은 굵기를 따라 커지므로, 중심선이 점의 가운데에서 시작하면 굵은 굵기에서
    # 꼬리의 가운데가 점 안에 들어가 깎이지 않습니다. 절반 자리에서 시작하면 세 단계를 모두 그릴 수 있는 굵기(28까지)에서는
    # 언제나 깎입니다. (13세그먼트 단계만은 더 굵게도 그릴 수 있는데, 굵기 32쯤부터는 꼬리가 깎이지 않고 점과 겹칩니다.)
    reach_x, reach_y = TAIL_REACH
    items.append(
        {
            "id": "CM", "kind": "bar", "weight": TAIL_WEIGHT, "rank": 1, "extra": True,
            "line": [[_number(edge + reach_x / 2), _number(baseline + reach_y / 2)], [_number(edge + reach_x), _number(baseline + reach_y)]],
        }  # fmt: skip
    )
    return {"name": "13 · 14 · 16세그먼트 + 2", "levels": 3, "inset": INSET, "segments": items}


def page_data() -> dict:
    """페이지에 넣는 값. 전부 코드와 글리프 표에서 가져옵니다."""
    style = segments.SegmentStyle()
    return {
        "style": {
            "stroke": style.stroke,
            "advance": style.advance,
            "scale": style.scale,
            "ascent": style.ascent,
            "descent": style.descent,
            "gap": style.gap,
            "minKept": segments.MIN_KEPT,
        },
        "box": {
            "left": segments.BOX_LEFT,
            "right": segments.BOX_RIGHT,
            "top": segments.BOX_TOP,
            "bottom": segments.BOX_BOTTOM,
        },
        "system": default_system(),
        # 한글 글리프는 비교와 미리보기에만 씁니다. 작업대에서 고치지 않습니다.
        "hangul": {
            "bits": "".join(segments.SEGMENT_LINES),
            "glyphs": dict(cells.GLYPH_MASKS),
            "jamo": {
                "choseong": jamo.CHOSEONG,
                "jungseong": jamo.JUNGSEONG,
                "jongseong": jamo.JONGSEONG,
                "compound": dict(jamo.COMPOUND_FINALS),
            },
        },
        "source": {"sha256": cells.GLYPH_SOURCE_SHA256[:8], "exportedAt": cells.GLYPH_SOURCE_EXPORTED_AT},
    }


def table_is_current() -> bool:
    """마스크 표가 글리프 정의 파일에서 만든 것과 같은 판인지. 정의 파일이 없으면 확인하지 않습니다."""
    if not GLYPH_FILE.exists():
        return True
    return hashlib.sha256(GLYPH_FILE.read_bytes()).hexdigest() == cells.GLYPH_SOURCE_SHA256


def render() -> str:
    """틀에 값과 스크립트를 채운 페이지의 내용."""
    if not table_is_current():
        raise ValueError("마스크 표가 글리프 정의와 다릅니다. 먼저 python tools/gen_glyph_table.py 를 돌리세요")
    template = TEMPLATE.read_text(encoding="utf-8")
    scripts = {CORE_MARKER: CORE.read_text(encoding="utf-8"), UI_MARKER: UI.read_text(encoding="utf-8")}
    for marker in (DATA_MARKER, CORE_MARKER, UI_MARKER):
        if template.count(marker) != 1:
            raise ValueError(f"틀에 자리표시 {marker} 가 하나 있어야 합니다")
    if not template.startswith("<!doctype html>"):
        raise ValueError("틀의 첫 줄이 doctype이어야 합니다")
    for marker, script in scripts.items():
        # 스크립트 요소를 닫거나 그 해석을 바꾸는 글, 그리고 자리표시 자체는 스크립트 안에 둘 수 없습니다.
        forbidden = ("</script", "<script", "<!--", DATA_MARKER, CORE_MARKER, UI_MARKER)
        if any(text.lower() in script.lower() for text in forbidden):
            raise ValueError(f"{marker} 에 넣을 스크립트에 넣을 수 없는 글이 들어 있습니다")
    # <script> 안에 들어가는 JSON이므로 '<'를 이스케이프합니다.
    payload = json.dumps(page_data(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    notice = (
        "<!doctype html>\n"
        "<!-- 생성물입니다. 손으로 고치지 않습니다. tools/segment-lab/ 의 template.html · core.js · ui.js 를 고친 뒤\n"
        "     python tools/gen_segment_lab_page.py 로 다시 만듭니다. -->"
    )
    page = template.replace("<!doctype html>", notice, 1)
    page = page.replace(DATA_MARKER, "const DATA = " + payload + ";")
    page = page.replace(CORE_MARKER, "// --- core:start\n" + scripts[CORE_MARKER].rstrip("\n") + "\n// --- core:end")
    return page.replace(UI_MARKER, scripts[UI_MARKER].rstrip("\n"))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="세그먼트 작업대 페이지를 만듭니다")
    parser.add_argument("--check", action="store_true", help="쓰지 않고, 페이지가 지금의 코드와 같은지만 봅니다")
    args = parser.parse_args(argv)
    try:
        content = render()
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    if args.check:
        # 바이트로 비교합니다. 줄 끝이 바뀐(CRLF) 페이지도 "다르다"고 알립니다.
        current = TARGET.read_bytes() if TARGET.exists() else b""
        if current != content.encode("utf-8"):
            print("작업대 페이지가 지금의 코드와 다릅니다. python tools/gen_segment_lab_page.py 로 다시 만드세요.")
            return 1
        print("작업대 페이지가 지금의 코드와 같습니다.")
        return 0
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    print(f"{TARGET.relative_to(ROOT).as_posix()} 를 썼습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
