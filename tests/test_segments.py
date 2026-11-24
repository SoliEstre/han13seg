"""세그먼트의 위치 · 생김새와 조정 페이지 테스트.

외부 패키지가 필요 없습니다. 조정 페이지의 JavaScript를 직접 돌려 보는 테스트는
Node.js가 있을 때만 돕니다.
"""

import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from han13seg import cells, jamo, segments
from han13seg.segments import SEGMENT_LINES, SegmentStyle, signed_area

from . import ROOT

EDITOR = ROOT / "tools" / "glyph-editor" / "index.html"
PAGE = ROOT / "tools" / "segment-style" / "index.html"
PARITY_SCRIPT = ROOT / "tests" / "data" / "segment_style_parity.mjs"
NODE = shutil.which("node")

# 세그먼트가 칸의 가운데에서 어느 쪽에 있는지 (가로, 세로). -1 = 왼쪽/아래, 0 = 가운데, 1 = 오른쪽/위.
# 세그먼트의 이름이 뜻하는 위치입니다: A 위 가로, B 오른쪽 위 세로, … M 오른쪽 아래 대각.
SEGMENT_SIDE = {
    "A": (0, 1), "B": (1, 1), "C": (1, -1), "D": (0, -1), "E": (-1, -1), "F": (-1, 1), "G": (0, 0),
    "H": (-1, 1), "I": (0, 1), "J": (1, 1), "K": (-1, -1), "L": (0, -1), "M": (1, -1),
}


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
        style = SegmentStyle()
        self.assertEqual(style.to_font(4, 168), (70, 0))  # 왼쪽 아래 = 기준선
        self.assertEqual(style.to_font(96, 168), (530, 0))
        self.assertEqual(style.to_font(4, 4), (70, 820))  # 왼쪽 위
        self.assertEqual(style.to_font(96, 4), (530, 820))
        self.assertEqual(style.center(), (300, 410))

    def test_every_segment_is_on_the_side_its_name_says(self):
        # 폰트 좌표(위가 +)에서 본 위치입니다. 좌표 변환이 뒤집히면 여기서 걸립니다.
        style = SegmentStyle()
        cx, cy = style.center()
        for segment, (side_x, side_y) in SEGMENT_SIDE.items():
            outline = style.outline(segment)
            mean_x = sum(x for x, _ in outline) / len(outline)
            mean_y = sum(y for _, y in outline) / len(outline)
            self.assertEqual((sign(mean_x - cx, 20), sign(mean_y - cy, 20)), (side_x, side_y), segment)

    def test_every_outline_is_a_clockwise_hexagon_inside_the_cell(self):
        style = SegmentStyle()
        for segment in SEGMENT_LINES:
            outline = style.outline(segment)
            self.assertEqual(len(outline), 6, segment)
            self.assertLess(signed_area(outline), 0, segment)
            for x, y in outline:
                self.assertTrue(0 <= x <= style.advance, (segment, x))
                self.assertTrue(-style.descent <= y <= style.ascent, (segment, y))

    def test_style_changes_the_outline_only(self):
        thin, thick = SegmentStyle(stroke=4), SegmentStyle(stroke=12)
        self.assertLess(abs(signed_area(thin.outline("A"))), abs(signed_area(thick.outline("A"))))
        self.assertEqual(SegmentStyle(advance=700).to_font(4, 168), (120, 0))  # 넓어진 폭의 가운데에 놓입니다
        with self.assertRaises(AttributeError):
            thin.stroke = 5  # 값을 바꾸려면 새로 만듭니다

    def test_line_thickness_is_half_a_segment(self):
        self.assertEqual(SegmentStyle().line_thickness, 20)
        self.assertEqual(SegmentStyle(stroke=12).line_thickness, 30)

    def test_nonsense_styles_are_refused(self):
        for label, values in {
            "두께 0": {"stroke": 0},
            "음수 두께": {"stroke": -1},
            "음수 배율": {"scale": -5},
            "칸보다 좁은 폭": {"advance": 300},
            "어센더를 넘는 도형": {"scale": 6, "advance": 700},
            "음수 디센더": {"descent": -10},
            "무한대 두께": {"stroke": float("inf")},
            "숫자가 아닌 두께": {"stroke": float("nan")},
            "정수가 아닌 폭": {"advance": 600.5},
            "참 · 거짓으로 준 폭": {"advance": True},
        }.items():
            with self.subTest(label):
                with self.assertRaises(ValueError):
                    SegmentStyle(**values)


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
        self.assertEqual(data["defaults"], {"stroke": style.stroke, "advance": style.advance, "scale": style.scale, "ascent": style.ascent, "descent": style.descent})
        self.assertEqual({k: [tuple(p) for p in v] for k, v in data["check"].items()}, {k: style.outline(k) for k in SEGMENT_LINES})
        self.assertEqual(data["jamo"]["compound"], dict(jamo.COMPOUND_FINALS))
        self.assertEqual((data["jamo"]["choseong"], data["jamo"]["jungseong"], data["jamo"]["jongseong"]), (jamo.CHOSEONG, jamo.JUNGSEONG, jamo.JONGSEONG))
        self.assertEqual(data["source"]["sha256"], cells.GLYPH_SOURCE_SHA256[:8])

    def test_page_is_self_contained(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertNotRegex(html, r"""(src|href)=["']https?://""")  # 외부에서 불러오는 것이 없습니다
        self.assertNotIn("/*__DATA__*/", html)

    @unittest.skipUnless(NODE, "Node.js가 없습니다")
    def test_page_draws_the_same_outlines_as_the_font_builder(self):
        """페이지의 JavaScript가 계산한 도형이 Python의 SegmentStyle과 같은지 직접 돌려 봅니다."""
        styles = [{}]
        styles += [{"stroke": stroke / 2, "advance": advance} for stroke in range(1, 49) for advance in (460, 475, 600, 645, 900)]
        styles += [{"advance": 300}, {"stroke": 0}, {"stroke": 60}, {"advance": 459}, {"advance": 600.5}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "styles.json"
            path.write_text(json.dumps(styles), encoding="utf-8")
            done = subprocess.run([NODE, str(PARITY_SCRIPT), str(PAGE), str(path)], capture_output=True, text=True, encoding="utf-8", check=True)
        results = json.loads(done.stdout)
        self.assertEqual(len(results), len(styles))
        valid = 0
        for values, result in zip(styles, results):
            try:
                style = SegmentStyle(**values)
            except ValueError:
                self.assertFalse(result["valid"], values)
                continue
            valid += 1
            self.assertTrue(result["valid"], values)
            expected = {segment: [list(point) for point in style.outline(segment)] for segment in SEGMENT_LINES}
            self.assertEqual(result["outlines"], expected, values)
        self.assertGreater(valid, 100)


if __name__ == "__main__":
    unittest.main()
