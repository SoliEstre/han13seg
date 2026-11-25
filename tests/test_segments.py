"""세그먼트의 위치 · 생김새와 조정 페이지 테스트.

외부 패키지가 필요 없습니다. 조정 페이지의 JavaScript를 직접 돌려 보는 테스트는
Node.js가 있을 때만 돕니다.
"""

import contextlib
import importlib.util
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

# 세그먼트가 칸의 가운데에서 어느 쪽에 있는지 (가로, 세로). -1 = 왼쪽/아래, 0 = 가운데, 1 = 오른쪽/위.
# 세그먼트의 이름이 뜻하는 위치입니다: A 위 가로, B 오른쪽 위 세로, … M 오른쪽 아래 대각.
SEGMENT_SIDE = {
    "A": (0, 1), "B": (1, 1), "C": (1, -1), "D": (0, -1), "E": (-1, -1), "F": (-1, 1), "G": (0, 0),
    "H": (-1, 1), "I": (0, 1), "J": (1, 1), "K": (-1, -1), "L": (0, -1), "M": (1, -1),
}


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
        self.assertEqual({segments.SEGMENT_RANK[name] for name in "HJKM"}, {2})

    def test_trimmed_segments_fill_the_room_between_their_neighbours(self):
        # 깎인 세그먼트는 이웃한 세그먼트의 가장자리에서 틈만큼 물러난 자리까지 찹니다.
        # (가로 이웃 둘의 중심선 x, 세로 이웃 둘의 중심선 y). None은 그 방향으로는 깎이지 않는다는 뜻입니다.
        rooms = {
            "H": ("F", "I", "A", "G"), "J": ("I", "B", "A", "G"), "K": ("E", "L", "G", "D"), "M": ("L", "C", "G", "D"),
            "I": (None, None, "A", "G"), "L": (None, None, "G", "D"),
        }  # fmt: skip
        # (굵기가 가늘어 이웃에 닿지 않는 방향은 깎이지 않으므로, 네 방향 모두 닿는 굵기로 봅니다.)
        for stroke, gap in ((18.0, 1.5), (18.0, 0.0), (20.0, 2.5)):
            style = SegmentStyle(stroke=stroke, advance=700, gap=gap)
            margin = stroke / 2 + gap
            for segment, (left, right, top, bottom) in rooms.items():
                xs, ys = [x for x, _ in style.outline(segment)], [y for _, y in style.outline(segment)]
                if left:
                    self.assertEqual(min(xs), style.to_font(SEGMENT_LINES[left][0][0] + margin, 0)[0], (segment, stroke, gap))
                    self.assertEqual(max(xs), style.to_font(SEGMENT_LINES[right][0][0] - margin, 0)[0], (segment, stroke, gap))
                self.assertEqual(max(ys), style.to_font(0, SEGMENT_LINES[top][0][1] + margin)[1], (segment, stroke, gap))
                self.assertEqual(min(ys), style.to_font(0, SEGMENT_LINES[bottom][0][1] - margin)[1], (segment, stroke, gap))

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

    def test_style_changes_the_outline_only(self):
        thin, thick = SegmentStyle(stroke=4), SegmentStyle(stroke=12)
        self.assertLess(abs(signed_area(thin.outline("A"))), abs(signed_area(thick.outline("A"))))
        self.assertEqual(SegmentStyle(advance=700).to_font(4, 168), (120, 0))  # 넓어진 폭의 가운데에 놓입니다
        with self.assertRaises(AttributeError):
            thin.stroke = 5  # 값을 바꾸려면 새로 만듭니다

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
        self.assertEqual(data["limits"], {"maxStroke": segments.MAX_STROKE, "maxAdvance": segments.MAX_ADVANCE, "maxScale": segments.MAX_SCALE, "maxGap": segments.MAX_GAP})
        self.assertEqual(data["rank"], segments.SEGMENT_RANK)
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
        + [{"stroke": stroke, "advance": advance} for stroke in (0.01, 0.05, 0.13, 0.3, 30, 39, 40, 41, 50, 64, 65, 80, 164, 165) for advance in (900, 2000)]
        + [{"advance": advance} for advance in (300, 459, 460, 461, 600.5, 32767, 32768, 70000)]
        + [{"stroke": 0}, {"stroke": 60}, {"stroke": -3}]
        + [{"stroke": stroke, "advance": 640, "gap": gap} for stroke in (10, 14.5, 18, 21, 26) for gap in (0, 0.75, 1.5, 4, 20)]
        + [{"gap": -1}, {"gap": 20.5}]
    )
    TEXTS = [
        "".join(chr(code) for code in range(0xAC00, 0xD7A4)),
        "".join(chr(c) for c in (*range(0x1100, 0x1113), *range(0x1161, 0x1176), *range(0x11A8, 0x11C3))),
        "".join(chr(code) for code in range(0x3131, 0x3164)),
        "값이 있다" + NBSP + "ㅋㅋ A1! " + chr(0x3000) + chr(0x1160) + "닭",
        "",
    ]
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
            payload = {"styles": cls.STYLES, "texts": cls.TEXTS, "values": cls.VALUES, "saved": cls.SAVED, "fallback": cls.FALLBACK}
            path.write_text(json.dumps(payload), encoding="utf-8")
            done = subprocess.run([NODE, str(PARITY_SCRIPT), str(PAGE), str(path)], capture_output=True, text=True, encoding="utf-8", check=True)
        cls.result = json.loads(done.stdout)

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
                elif char in (" ", NBSP):
                    expected.append(" ")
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
