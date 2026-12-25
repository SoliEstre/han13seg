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
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "tools" / "segment-lab"
TEMPLATE, CORE, UI, TARGET = LAB / "template.html", LAB / "core.js", LAB / "ui.js", LAB / "index.html"
GLYPH_FILE = ROOT / "spec" / "glyphs" / "hangul-13seg-glyphs.json"
DATA_MARKER, CORE_MARKER, UI_MARKER = "/*__DATA__*/", "/*__CORE__*/", "/*__UI__*/"

sys.path.insert(0, str(ROOT / "src"))

from han13seg import cells, jamo, segments  # noqa: E402  (경로를 넣은 뒤에 가져옵니다)
from han13seg.basesystem import default_system  # noqa: E402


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
        # 대각선 처리의 변형마다의 처음 체계. "세그먼트 체계를 처음 상태로"에서 고릅니다.
        "variants": {variant: default_system(variant) for variant in segments.VARIANTS},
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
