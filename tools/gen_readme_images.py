"""README에 넣는 그림(`docs/images/*.svg`)을 폰트에서 만듭니다: 배너 · 변형 24종 · 꺼진 세그먼트를 보이는 방법 넷.

    python tools/gen_readme_images.py           # 다시 만들기
    python tools/gen_readme_images.py --check   # 지금의 폰트와 같은지 확인만

글자의 도형과 폭은 폰트 빌더가 만든 폰트에서 그대로 가져오고, 글리프의 차례는 `font.glyph_names_for`를 따릅니다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fontTools.pens.svgPathPen import SVGPathPen  # noqa: E402

from han13seg import font  # noqa: E402

OUT = ROOT / "docs" / "images"
LCD = ("#dfe6e1", "#141a17")  # 바탕 · 켜진 세그먼트
AMBER = ("#0b0d0c", "#ffb224")
HANGUL_SAMPLE, SAMPLE = "쉬운 훼손 외투", "쉬운 K&X*8 3.14,"  # 대각선과 마침표 · 쉼표가 드러나는 글
SHOWN = {"plain": None, "ghost": font.GhostLayer(), "outline2": font.GhostOutline(2), "outline3": font.GhostOutline(3)}


class Drawer:
    """폰트 하나로 글을 그립니다. 글리프마다 도형을 한 번만 적고 되풀이해 씁니다."""

    def __init__(self, style: font.SegmentStyle, ghost, ascii_set) -> None:
        self.ascii, self.style, self.ghost = ascii_set, style, isinstance(ghost, font.GhostLayer)
        self.font = font.build_font(style, ghost=ghost, ascii=ascii_set)
        self.glyphs, self.widths = self.font.getGlyphSet(), self.font["hmtx"].metrics
        self.shapes: dict[str, str] = {}

    def use(self, name: str, x: float, y: float) -> str:
        if name not in self.shapes:
            pen = SVGPathPen(self.glyphs, ntos=lambda value: f"{value:g}")
            self.glyphs[name].draw(pen)
            self.shapes[name] = pen.getCommands()
        return f'<use href="#{name}" x="{x:g}" y="{y:g}"/>' if self.shapes[name] else ""

    def line(self, text: str, y: float = 0) -> tuple[list[str], list[str], int]:
        """(꺼진 층, 켜진 것, 폭). `y`는 글줄의 자리(폰트 단위, 아래로 갈수록 작습니다)."""
        faint, lit, x = [], [], 0
        ascii_cells = {font.ascii_glyph_name(code) for code in self.ascii.glyphs.glyphs} if self.ascii else set()
        for name in font.glyph_names_for(text, ascii=self.ascii):
            if self.ghost and self.widths[name][0]:
                faint.append(self.use(font.ASCII_GHOST_GLYPH if name in ascii_cells else font.GHOST_GLYPH, x, y))
            lit.append(self.use(name, x, y))
            x += self.widths[name][0]
        return faint, [item for item in lit if item], x

    def defs(self) -> str:
        return "<defs>" + "".join(f'<path id="{name}" d="{path}"/>' for name, path in self.shapes.items() if path) + "</defs>"


def panel(drawer: Drawer, lines: list[str], colors: tuple[str, str], *, faint: tuple[str, float], height: int, title: str, glow: bool = False) -> str:
    """글줄들을 판 하나에 그린 SVG. `height`는 화면에서의 높이(px)입니다."""
    margin, leading = 150 if glow else 90, 1010
    drawn = [drawer.line(text, -index * leading) for index, text in enumerate(lines)]
    width = max(line[2] for line in drawn) + 2 * margin
    top, bottom = 810 + margin, (len(lines) - 1) * leading + 120 + margin * (0.75 if glow else 0.6)
    tall = top + bottom
    light = "".join(item for line in drawn for item in line[1])
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-margin} {-top:g} {width} {tall:g}" width="{width * height / tall:.0f}" height="{height}" role="img">',
        f"<title>{title}</title>",
        drawer.defs(),
    ]
    if glow:
        parts.append('<filter id="glow" x="-5%" y="-20%" width="110%" height="140%"><feGaussianBlur stdDeviation="26"/></filter>')
    edge = 6 if glow else 0
    parts.append(
        f'<rect x="{-margin + edge / 2:g}" y="{-top + edge / 2:g}" width="{width - edge}" height="{tall - edge:g}" rx="70" fill="{colors[0]}"'
        + (f' stroke="#3a3f3c" stroke-width="{edge}"' if glow else "") + "/>"
    )
    faint_uses = "".join(item for line in drawn for item in line[0])
    # 폰트의 좌표는 위가 양수라서 뒤집어 그립니다.
    if faint_uses:
        parts.append(f'<g transform="scale(1 -1)" fill="{faint[0]}" fill-opacity="{faint[1]:g}">{faint_uses}</g>')
    if glow:
        parts.append(f'<g filter="url(#glow)" opacity="0.55"><g transform="scale(1 -1)" fill="{colors[1]}">{light}</g></g>')
    parts.append(f'<g transform="scale(1 -1)" fill="{colors[1]}">{light}</g></svg>')
    return "\n".join(parts).replace("&", "&amp;") + "\n"


def images() -> dict[str, str]:
    """파일 이름 → SVG."""
    layer = font.GhostLayer()
    grey = (f"rgb({round(layer.red * 255)} {round(layer.green * 255)} {round(layer.blue * 255)})", layer.alpha)
    made = {}
    for count, variant, extras in font.variant_kinds():
        style = font.SegmentStyle(variant=variant)
        ascii_set = None if count == 13 else font.AsciiGlyphs.for_variant(variant, count, extras=extras)
        name = font.variant_family(variant, count, extras=extras)
        made[f"{name[len('Han13Seg ') :].replace(' ', '-').lower()}.svg"] = panel(
            Drawer(style, None, ascii_set), [HANGUL_SAMPLE if count == 13 else SAMPLE], LCD, faint=grey, height=72, title=name
        )
    for name, ghost in SHOWN.items():
        drawer = Drawer(font.SegmentStyle(), ghost, font.DEFAULT_ASCII)
        made[f"show-{name}.svg"] = panel(drawer, [SAMPLE], AMBER, faint=grey, height=72, title=font._default_family(ghost))
    drawer = Drawer(font.SegmentStyle(variant="jail"), layer, font.AsciiGlyphs.for_variant("jail", 16))
    made["banner.svg"] = panel(drawer, ["한글 13세그먼트", "     HAN13SEG     "], AMBER, faint=("#ffb224", 0.13), height=260, title="han13seg — 한글 13세그먼트", glow=True)
    return made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="README에 넣는 그림을 폰트에서 만듭니다")
    parser.add_argument("--check", action="store_true", help="만들지 않고, 지금의 폰트와 같은지 확인합니다")
    check = parser.parse_args(argv).check
    made = images()
    there = {path.name: path.read_text(encoding="utf-8") for path in OUT.glob("*.svg")} if OUT.is_dir() else {}
    if check:
        wrong = sorted(name for name in made.keys() | there.keys() if made.get(name) != there.get(name))
        print("그림이 지금의 폰트와 같습니다." if not wrong else f"다시 만들어야 합니다: {', '.join(wrong)}")
        return 1 if wrong else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in made.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUT} — 그림 {len(made)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
