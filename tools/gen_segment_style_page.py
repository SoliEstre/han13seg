"""세그먼트 생김새 조정 페이지(`tools/segment-style/index.html`)를 만듭니다.

조정 페이지는 브라우저로 바로 여는 단일 HTML입니다. 틀(`template.html`)에 글리프 표,
세그먼트의 위치, `SegmentStyle`의 기본값, 그리고 기본값으로 계산한 도형의 좌표를 넣어 만듭니다.
값을 손으로 옮겨 적지 않습니다.

    python tools/gen_segment_style_page.py           # 페이지를 다시 씁니다
    python tools/gen_segment_style_page.py --check   # 페이지가 지금의 코드 · 글리프 표와 같은지만 봅니다

`SegmentStyle`의 기본값이나 틀을 바꾸면 다시 만듭니다. 글리프 정의를 바꿨다면 **먼저**
`python tools/gen_glyph_table.py`로 마스크 표를 다시 만든 뒤에 이 스크립트를 돌립니다
(이 페이지는 그 표에서 글리프를 가져옵니다). 만들지 않으면 테스트가 실패합니다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "tools" / "segment-style" / "template.html"
TARGET = ROOT / "tools" / "segment-style" / "index.html"
GLYPH_FILE = ROOT / "spec" / "glyphs" / "hangul-13seg-glyphs.json"
DATA_MARKER = "/*__DATA__*/"

# 페이지가 열릴 때 자기 계산을 맞춰 볼 생김새들. 반올림이 갈리는 값(두께의 절반이 .5로 끝나는 값,
# 홀수 폭)을 일부러 넣었습니다.
CHECK_STYLES = [
    {}, {"stroke": 9.0}, {"stroke": 9.3, "advance": 645}, {"stroke": 8.1, "advance": 601}, {"stroke": 12.5, "advance": 715},
    {"stroke": 18.0, "gap": 0.0}, {"stroke": 15.5, "advance": 601, "gap": 3.25}, {"stroke": 22.0, "advance": 700},
]  # fmt: skip

sys.path.insert(0, str(ROOT / "src"))

from han13seg import cells, jamo, segments  # noqa: E402  (경로를 넣은 뒤에 가져옵니다)


def page_data() -> dict:
    """페이지에 넣는 값. 전부 코드와 글리프 표에서 가져옵니다."""
    style = segments.SegmentStyle()
    return {
        "glyphs": dict(cells.GLYPH_MASKS),
        "lines": {name: [list(start), list(end)] for name, (start, end) in segments.SEGMENT_LINES.items()},
        "box": {
            "left": segments.BOX_LEFT,
            "right": segments.BOX_RIGHT,
            "top": segments.BOX_TOP,
            "bottom": segments.BOX_BOTTOM,
        },
        "defaults": {
            "stroke": style.stroke,
            "advance": style.advance,
            "scale": style.scale,
            "ascent": style.ascent,
            "descent": style.descent,
            "gap": style.gap,
        },
        # 겹칠 때 어느 세그먼트가 깎이는지 (숫자가 큰 쪽이 깎입니다)
        "rank": dict(segments.SEGMENT_RANK),
        "half": {name: list(others) for name, others in segments.SEGMENT_HALF.items()},
        "limits": {
            "maxStroke": segments.MAX_STROKE,
            "maxAdvance": segments.MAX_ADVANCE,
            "maxScale": segments.MAX_SCALE,
            "maxGap": segments.MAX_GAP,
            "minKept": segments.MIN_KEPT,
        },
        # 페이지가 열릴 때 자기 계산을 이 좌표들과 맞춰 봅니다.
        "check": [_reference(values) for values in CHECK_STYLES],
        "jamo": {
            "choseong": jamo.CHOSEONG,
            "jungseong": jamo.JUNGSEONG,
            "jongseong": jamo.JONGSEONG,
            "compound": dict(jamo.COMPOUND_FINALS),
        },
        "source": {"sha256": cells.GLYPH_SOURCE_SHA256[:8], "exportedAt": cells.GLYPH_SOURCE_EXPORTED_AT},
    }


def _reference(values: dict) -> dict:
    style = segments.SegmentStyle(**values)
    return {
        "style": {"stroke": style.stroke, "advance": style.advance, "gap": style.gap},
        "outlines": {name: [list(point) for point in style.outline(name)] for name in segments.SEGMENT_LINES},
    }


def table_is_current() -> bool:
    """마스크 표가 글리프 정의 파일에서 만든 것과 같은 판인지. 정의 파일이 없으면 확인하지 않습니다."""
    if not GLYPH_FILE.exists():
        return True
    return hashlib.sha256(GLYPH_FILE.read_bytes()).hexdigest() == cells.GLYPH_SOURCE_SHA256


def render() -> str:
    """틀에 값을 채운 페이지의 내용."""
    if not table_is_current():
        raise ValueError("마스크 표가 글리프 정의와 다릅니다. 먼저 python tools/gen_glyph_table.py 를 돌리세요")
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(DATA_MARKER) != 1 or not template.startswith("<!doctype html>"):
        raise ValueError("틀의 모양이 예상과 다릅니다 (자리표시가 하나, 첫 줄이 doctype이어야 합니다)")
    # <script> 안에 들어가는 JSON이므로 '<'를 이스케이프합니다.
    payload = json.dumps(page_data(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    notice = (
        "<!doctype html>\n"
        "<!-- 생성물입니다. 손으로 고치지 않습니다. tools/segment-style/template.html 을 고친 뒤\n"
        "     python tools/gen_segment_style_page.py 로 다시 만듭니다. -->"
    )
    page = template.replace("<!doctype html>", notice, 1)
    return page.replace(DATA_MARKER, "const DATA = " + payload + ";")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="세그먼트 생김새 조정 페이지를 만듭니다")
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
            print("조정 페이지가 지금의 코드와 다릅니다. python tools/gen_segment_style_page.py 로 다시 만드세요.")
            return 1
        print("조정 페이지가 지금의 코드와 같습니다.")
        return 0
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    print(f"{TARGET.relative_to(ROOT).as_posix()} 를 썼습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
