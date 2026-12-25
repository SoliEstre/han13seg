"""세그먼트 작업대(tools/segment-lab) 테스트.

외부 패키지가 필요 없습니다. 작업대의 계산 구간(JavaScript)을 직접 돌려 보는 테스트는
Node.js가 있을 때만 돕니다.

작업대에는 ASCII 글리프가 들어 있지 않습니다. 여기서 쓰는 글리프는 시험용으로 지어낸 조합이고
(`tests/data/segment_lab_check.mjs`), 한글 글리프의 값은 글리프 표에서 가져옵니다.
"""

import contextlib
import importlib.util
import io
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from han13seg import cells, jamo, segments, segsystem
from han13seg.segments import SEGMENT_LINES, SegmentStyle

from . import GLYPH_FILE, ROOT
from .test_segments import BLANKS, FILLERS, TRIM_CASES, assert_same_outlines

LAB = ROOT / "tools" / "segment-lab"
PAGE, TEMPLATE, CORE, UI = LAB / "index.html", LAB / "template.html", LAB / "core.js", LAB / "ui.js"
CHECK_SCRIPT = ROOT / "tests" / "data" / "segment_lab_check.mjs"
NODE = shutil.which("node")


def load_generator():
    path = ROOT / "tools" / "gen_segment_lab_page.py"
    spec = importlib.util.spec_from_file_location("gen_segment_lab_page", path)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    return generator


def page_data() -> dict:
    """작업대 페이지에 들어 있는 값."""
    for line in PAGE.read_text(encoding="utf-8").split("\n"):
        if line.startswith("const DATA = ") and line.endswith(";"):
            return json.loads(line[len("const DATA = ") : -1])
    raise AssertionError("페이지에서 DATA를 찾을 수 없습니다")


class GeneratorTest(unittest.TestCase):
    def test_page_is_what_the_generator_makes(self):
        # 틀 · core.js · ui.js · 기본값 · 글리프 표 가운데 하나라도 바뀌면 여기서 걸립니다.
        self.assertEqual(PAGE.read_bytes(), load_generator().render().encode("utf-8"))  # 줄 끝까지 같아야 합니다

    def test_page_carries_both_scripts_whole(self):
        page = PAGE.read_text(encoding="utf-8")
        core, ui = CORE.read_text(encoding="utf-8").rstrip("\n"), UI.read_text(encoding="utf-8").rstrip("\n")
        self.assertIn("// --- core:start\n" + core + "\n// --- core:end", page)
        self.assertIn(ui, page)
        self.assertEqual(page.count("<script>"), 1)
        self.assertEqual(page.lower().count("</script>"), 1)
        for marker in ("/*__DATA__*/", "/*__CORE__*/", "/*__UI__*/"):
            self.assertNotIn(marker, page)
            self.assertEqual(TEMPLATE.read_text(encoding="utf-8").count(marker), 1)

    def test_unknown_arguments_are_refused(self):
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
        original = generator.cells.GLYPH_SOURCE_SHA256
        generator.cells.GLYPH_SOURCE_SHA256 = "0" * 64
        try:
            with self.assertRaises(ValueError):
                generator.render()
        finally:
            generator.cells.GLYPH_SOURCE_SHA256 = original

    def test_a_script_that_would_break_out_of_the_script_element_is_refused(self):
        generator = load_generator()
        original = generator.CORE
        try:
            with tempfile.TemporaryDirectory() as directory:
                generator.CORE = Path(directory) / "core.js"
                generator.CORE.write_text("const fine = 1;", encoding="utf-8")
                self.assertIn("const fine = 1;", generator.render())  # 평범한 스크립트는 받아들입니다
                for text in ("</script>", "</SCRIPT >", "<script>", "<!--", "/*__UI__*/"):
                    generator.CORE.write_text(f"const text = '{text}';", encoding="utf-8")
                    with self.assertRaises(ValueError, msg=text):
                        generator.render()
        finally:
            generator.CORE = original


def shapes_of(system, visible, style) -> list[dict]:
    """판독 모듈이 읽은 세그먼트들을 깎기에 넘기는 꼴로 (폰트 빌더가 하는 것과 같습니다)."""
    halves = system.half_indices(visible)
    return [
        {
            "kind": item.kind, "line": item.line, "at": item.at, "thickness": style.stroke * item.weight,
            "rank": item.rank, "flat": item.flat, "half": halves[index], "aim": item.aim, "slice": item.slice,
        }  # fmt: skip
        for index, item in enumerate(visible)
    ]


def _drawable(system, stroke: float) -> bool:
    """그 굵기에서 체계의 모든 단계를 그릴 수 있는가 (깎고 나서 거의 남지 않는 막대가 없는가)."""
    style = SegmentStyle(stroke=stroke, advance=max(580, stroke * 30))
    for level in range(system.levels):
        visible = system.frontier(level, extra=True)
        for item, outline in zip(visible, segments.trim_outlines(shapes_of(system, visible, style), style.gap)):
            if item.kind == "bar" and segments.too_little_left(item.line, style.stroke * item.weight, outline, item.flat):
                return False
    return True


def _accepted(stroke: float) -> bool:
    """그 굵기로 세그먼트의 모양을 만들 수 있는가 (너무 굵으면 깎고도 겹쳐 거절됩니다)."""
    try:
        SegmentStyle(stroke=stroke, advance=max(580, stroke * 30))
    except ValueError:
        return False
    return True


class PageDataTest(unittest.TestCase):
    """페이지에 든 값이 코드 · 글리프 표에서 온 것인지."""

    def test_style_and_box_are_the_defaults(self):
        data, style = page_data(), SegmentStyle()
        self.assertEqual(
            data["style"],
            {"stroke": style.stroke, "advance": style.advance, "scale": style.scale, "ascent": style.ascent, "descent": style.descent, "gap": style.gap, "minKept": segments.MIN_KEPT},
        )
        self.assertEqual(
            data["box"],
            {"left": segments.BOX_LEFT, "right": segments.BOX_RIGHT, "top": segments.BOX_TOP, "bottom": segments.BOX_BOTTOM},
        )

    def test_hangul_table_is_the_glyph_table(self):
        hangul = page_data()["hangul"]
        self.assertEqual(hangul["glyphs"], dict(cells.GLYPH_MASKS))
        self.assertEqual(list(hangul["glyphs"]), list(cells.GLYPH_MASKS))
        self.assertEqual(hangul["bits"], "".join(SEGMENT_LINES))
        self.assertEqual(
            hangul["jamo"],
            {"choseong": jamo.CHOSEONG, "jungseong": jamo.JUNGSEONG, "jongseong": jamo.JONGSEONG, "compound": dict(jamo.COMPOUND_FINALS)},
        )
        self.assertEqual(page_data()["source"]["sha256"], cells.GLYPH_SOURCE_SHA256[:8])

    def test_the_first_system_starts_from_the_thirteen_segments(self):
        system = page_data()["system"]
        roots = {item["id"]: item for item in system["segments"] if "parent" not in item and not item.get("extra")}
        self.assertEqual(list(roots), list(SEGMENT_LINES))
        for name, (start, end) in SEGMENT_LINES.items():
            self.assertEqual(roots[name]["line"], [list(start), list(end)], name)
            self.assertEqual(roots[name]["kind"], "bar")
        self.assertEqual({name: item.get("split") for name, item in roots.items() if "split" in item}, {"G": 1, "A": 2, "D": 2})
        # 겹칠 때 깎이는 순서는 폰트와 같습니다. 가로를 나눈 조각은 그 사이에 옵니다: 가운데 세로(1) < 조각(2) < 대각선(3).
        # 조각은 가운데 세로의 뾰족한 끝에 자리를 내주고, 대각선은 조각에 자리를 내줍니다.
        self.assertEqual({name: item.get("rank", 0) for name, item in roots.items()}, segments.SEGMENT_RANK)
        pieces = {item["id"]: item.get("rank", 0) for item in system["segments"] if "parent" in item}
        self.assertEqual(pieces, dict.fromkeys(["A1", "A2", "D1", "D2", "G1", "G2"], 2))
        self.assertTrue(segments.SEGMENT_RANK["I"] < 2 < segments.SEGMENT_RANK["H"])
        self.assertEqual({item["id"]: item.get("rank", 0) for item in system["segments"] if item.get("extra")}, {"DP": 0, "CM": 1})
        self.assertEqual(system["levels"], 3)

    def test_cut_pieces_stay_on_the_line_and_meet_at_the_cut(self):
        # 가로 셋(A · D · G) 모두: 세로로 나눠 두 조각의 끝점이 같은 자리이고, 자른 끝이 평평합니다. 그릴 때 틈의 절반씩 물러나고,
        # 가운데 세로의 뾰족한 끝이 들어오는 모서리만 파입니다.
        system = page_data()["system"]
        for parent, back, flat in (("A", 0, ["end", "start"]), ("D", 0, ["end", "start"]), ("G", 0, ["end", "start"])):
            (x0, y0), (x1, y1) = SEGMENT_LINES[parent]
            first, second = [item for item in system["segments"] if item.get("parent") == parent]
            self.assertEqual([first["id"], second["id"]], [parent + "1", parent + "2"])
            middle = (x0 + x1) / 2
            self.assertEqual(first["line"], [[x0, y0], [middle - back, y0]])
            self.assertEqual(second["line"], [[middle + back, y1], [x1, y1]])
            self.assertEqual([first.get("flat"), second.get("flat")], flat)
        self.assertGreater(system["inset"], 0)
        # 평평한 끝은 그 여섯뿐입니다.
        self.assertEqual([item["id"] for item in system["segments"] if "flat" in item], ["A1", "A2", "D1", "D2", "G1", "G2"])

    def test_the_split_top_bar_is_the_whole_bar_cut_straight_down(self):
        # 체계에 적힌 두 조각의 윤곽을 합치면 통짜 막대와 같습니다: 바깥쪽 끝은 그대로 뾰족하고, 자른 자리는 수직선 하나입니다.
        # (그릴 때는 평평한 끝이 틈의 절반씩 물러나고, 가운데 세로의 뾰족한 끝이 들어오는 모서리가 파입니다.)
        system, stroke = page_data()["system"], SegmentStyle().stroke
        by_id = {item["id"]: item for item in system["segments"]}
        flats = {"start": (True, False), "end": (False, True)}
        for parent in ("A", "D", "G"):
            whole = segments.bar_corners(SEGMENT_LINES[parent], stroke)
            first, second = (
                segments.bar_corners(by_id[name]["line"], stroke, flats[by_id[name]["flat"]]) for name in (parent + "1", parent + "2")
            )
            middle = (SEGMENT_LINES[parent][0][0] + SEGMENT_LINES[parent][1][0]) / 2
            self.assertEqual(sorted(set(first) | set(second)), sorted(set(whole) | {(middle, y) for _, y in whole if y != SEGMENT_LINES[parent][0][1]}))
            self.assertEqual(len(first), 5)
            self.assertEqual(len(second), 5)
            self.assertEqual(max(x for x, _ in first), middle)
            self.assertEqual(min(x for x, _ in second), middle)

    def test_extra_segments_sit_between_cells(self):
        system, style = page_data()["system"], SegmentStyle()
        extra = [item for item in system["segments"] if item.get("extra")]
        self.assertEqual([(item["id"], item["kind"]) for item in extra], [("DP", "dot"), ("CM", "bar")])
        # 칸의 오른쪽 경계: 이 칸의 오른쪽 세로 세그먼트와 다음 칸의 왼쪽 세로 세그먼트의 한가운데입니다.
        cell = style.advance / style.scale
        this_right, next_left = SEGMENT_LINES["C"][0][0], SEGMENT_LINES["E"][0][0] + cell
        self.assertEqual(extra[0]["at"][0], (this_right + next_left) / 2)
        # 점은 양옆 세그먼트에 닿지 않습니다.
        radius = style.stroke * extra[0]["weight"] / 2
        self.assertLess(this_right + style.stroke / 2, extra[0]["at"][0] - radius)
        self.assertLess(extra[0]["at"][0] + radius, next_left - style.stroke / 2)
        # 쉼표의 꼬리까지 폰트의 세로 치수 안에 들어갑니다.
        lowest = max(point[1] for point in extra[1]["line"]) + style.stroke * extra[1]["weight"] / 2
        self.assertLessEqual((lowest - segments.BOX_BOTTOM) * style.scale, style.descent)

    def comma(self, stroke):
        """(점, 꼬리, 깎은 꼬리의 윤곽) — 그 굵기에서."""
        system = page_data()["system"]
        dot, tail = (next(item for item in system["segments"] if item["id"] == name) for name in ("DP", "CM"))
        shapes = [
            {"kind": "dot", "at": dot["at"], "thickness": stroke * dot["weight"], "rank": 0},
            {"kind": "bar", "line": tail["line"], "thickness": stroke * tail["weight"], "rank": tail["rank"], "slice": tail["slice"]},
        ]
        return dot, tail, segments.trim_outlines(shapes, SegmentStyle().gap)[1]

    def test_the_comma_is_a_dot_and_a_tapering_tail(self):
        # 쉼표 = 점 + 꼬리. 점이 꼬리를 깎아 틈 하나만 남기고, 왼쪽을 비스듬히 잘라 점 쪽은 넓고 끝은 가늡니다.
        style = SegmentStyle()
        dot, tail, outline = self.comma(style.stroke)
        self.assertGreater(tail["rank"], dot.get("rank", 0))
        # 정해 주신 꼬리(축 · 굵기 · 자르는 선)를 점이 커진 만큼 같은 비율로 키운 것입니다. 점은 세그먼트보다 가늘어 보이지 않습니다.
        cx, cy = dot["at"]
        self.assertGreaterEqual(dot["weight"], 1)
        grown = dot["weight"] / 0.6
        self.assertAlmostEqual(tail["weight"], 0.35 * grown, places=3)
        chosen = [[111.2, 161.2], [106.08, 173.15], [106.94, 165.04], [104.38, 181.28]]  # 점의 배율이 0.6일 때, 점의 가운데는 (108, 160)
        for (x, y), (was_x, was_y) in zip([*tail["line"], *tail["slice"]], chosen):
            self.assertAlmostEqual(x - cx, (was_x - 108) * grown, delta=0.006)
            self.assertAlmostEqual(y - cy, (was_y - 160) * grown, delta=0.006)

        def distance(start, end):  # 점의 가운데에서 변(선분)까지
            (x0, y0), (x1, y1) = start, end
            along = ((cx - x0) * (x1 - x0) + (cy - y0) * (y1 - y0)) / ((x1 - x0) ** 2 + (y1 - y0) ** 2)
            along = min(1.0, max(0.0, along))
            return math.hypot(x0 + along * (x1 - x0) - cx, y0 + along * (y1 - y0) - cy)

        edges = sorted(distance(start, end) for start, end in zip(outline, outline[1:] + outline[:1]))
        self.assertAlmostEqual(edges[0], style.stroke * dot["weight"] / 2 + style.gap)  # 점과의 틈
        self.assertGreater(edges[1], edges[0] + 0.1)

        def width(y):  # 그 높이에서의 폭
            crossings = [x0 + (x1 - x0) * (y - y0) / (y1 - y0) for (x0, y0), (x1, y1) in zip(outline, outline[1:] + outline[:1]) if min(y0, y1) <= y < max(y0, y1)]
            return max(crossings) - min(crossings)

        self.assertTrue(width(cy + 7.5 * grown) > width(cy + 10 * grown) > width(cy + 13 * grown) > 0)
        self.assertGreater(min(x for x, _ in outline), SEGMENT_LINES["C"][0][0] + style.stroke / 2)  # 옆 칸의 세로에 닿지 않습니다

    def test_the_dot_cuts_the_tail_up_to_stroke_24(self):
        # 점은 굵기를 따라 커집니다. 25부터는 꼬리의 가운데가 점 안에 들어가 깎이지 않고, 점과 한 덩어리로 이어집니다(알려진 한계).
        for stroke in range(8, 25):
            dot, tail, outline = self.comma(stroke)
            nearest = min(math.hypot(x - dot["at"][0], y - dot["at"][1]) for x, y in outline)
            self.assertGreaterEqual(nearest, stroke * dot["weight"] / 2 + SegmentStyle().gap - 1e-9, stroke)
            self.assertFalse(segments.too_little_left(tail["line"], stroke * tail["weight"], outline), stroke)
        dot, tail, outline = self.comma(25)
        self.assertTrue(segments._touches_circle(outline, *dot["at"], 25 * dot["weight"] / 2))

    def test_the_page_carries_a_system_for_every_variant(self):
        data = page_data()
        self.assertEqual(list(data["variants"]), list(segments.VARIANTS))
        self.assertEqual(data["variants"][segments.DEFAULT_VARIANT], data["system"])
        for variant, system in data["variants"].items():
            by_id = {item["id"]: item for item in system["segments"]}
            center = segments.meets_center(variant)
            self.assertEqual([by_id[name].get("aim") for name in ("G1", "G2")], [[48, 86], [52, 86]] if center else [None, None], variant)
            for name in "HJKM":
                expected = [*segments.variant_half(variant).get(name, ()), *([{"H": "G1", "J": "G2", "K": "G1", "M": "G2"}[name]] if center else [])]
                self.assertEqual(by_id[name].get("half", []), expected, (variant, name))
            # 13세그먼트 단계는 폰트의 한글과 같은 도형입니다.
            parsed = segsystem.parse_system(system)
            shapes = shapes_of(parsed, parsed.frontier(0, extra=False), SegmentStyle())
            drawn = segments.trim_outlines(shapes, 1.5)
            self.assertEqual([tuple(outline) for outline in drawn], list(segments._layout(18.0, 1.5, variant).values()), variant)
        ui = UI.read_text(encoding="utf-8")
        self.assertIn("DATA.variants[$('variant').value]", ui)

    def test_the_saved_state_always_carries_the_ranks(self):
        # 브라우저에 저장할 때도 깎임 순서를 언제나 적어야 합니다(`storedDoc`). 그러지 않으면, 순서를 모두 0으로 둔
        # 작업 내용이 다시 열 때 "옛 것"으로 읽혀 처음 체계의 순서로 돌아갑니다.
        ui = UI.read_text(encoding="utf-8")
        self.assertIn("localStorage.setItem(STORE_KEY, JSON.stringify({doc: storedDoc(doc), view}))", ui)
        self.assertEqual(ui.count("localStorage.setItem("), 1)
        self.assertIn("doc = normalizeDoc(saved.doc);", ui)

    def test_no_ascii_glyph_ships_with_the_page(self):
        # 어느 세그먼트를 켜는지는 작업대에서 정해 내보내는 것이고, 페이지에 미리 넣어 두지 않습니다.
        data = page_data()
        self.assertEqual(sorted(data), ["box", "hangul", "source", "style", "system", "variants"])
        self.assertNotIn("glyphs", data["system"])
        self.assertIn("normalizeDoc({system: DATA.system, glyphs: {}})", UI.read_text(encoding="utf-8"))


@unittest.skipUnless(NODE, "Node.js가 없습니다")
class CoreScriptTest(unittest.TestCase):
    """작업대의 계산 구간을 Node.js로 직접 돌립니다."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            cases = Path(directory) / "cases.json"
            cases.write_text(json.dumps({"trims": TRIM_CASES}), encoding="utf-8")
            run = subprocess.run(
                [NODE, str(CHECK_SCRIPT), str(PAGE), str(CORE), str(cases)], capture_output=True, encoding="utf-8", timeout=120
            )
        if run.returncode != 0:
            raise AssertionError(f"Node.js 실행 실패: {run.stderr[-800:]}")
        cls.result = json.loads(run.stdout)

    def test_trimming_cases_agree_with_the_python_side(self):
        # 깎기 계산의 갈림길마다: 작업대의 계산과 Python의 계산이 같은 윤곽을 냅니다.
        theirs = self.result["facts"]["trimCases"]
        self.assertEqual(len(theirs), len(TRIM_CASES))
        for case, outlines in zip(TRIM_CASES, theirs):
            assert_same_outlines(self, outlines, segments.trim_outlines(case["shapes"], case["gap"]), case["label"])

    def test_every_level_is_drawn_like_the_reader_and_the_font_draw_it(self):
        # 작업대의 처음 체계를 Python의 판독 모듈로 읽어 단계마다 깎아 봅니다. 끝 모양(flat) · 깎임 순서 · 굵기 배율이
        # 양쪽에서 같은 뜻으로 읽혀야 같은 윤곽이 나옵니다. 폰트 빌더는 이 판독 결과로 글리프를 그립니다.
        system, style = segsystem.parse_system(page_data()["system"]), SegmentStyle()
        self.assertEqual(self.result["facts"]["blanks"], sorted([[code, 1] for code in BLANKS] + [[code, 0] for code in FILLERS]))  # 폰트와 같은 글자들
        for variant, by_level in self.result["facts"]["variants"].items():
            own = segsystem.parse_system(page_data()["variants"][variant])
            for level, theirs in enumerate(by_level):
                visible = own.frontier(level, extra=True)
                assert_same_outlines(self, [outline for _, outline in theirs], segments.trim_outlines(shapes_of(own, visible, style), style.gap), (variant, level))
        self.assertEqual(list(self.result["facts"]["variants"]), list(segments.VARIANTS))
        levels = self.result["facts"]["levels"]
        self.assertEqual(len(levels), system.levels)
        flat_seen = []
        for level, theirs in enumerate(levels):
            visible = system.frontier(level, extra=True)
            self.assertEqual([name for name, _ in theirs], [item.id for item in visible], level)
            assert_same_outlines(self, [outline for _, outline in theirs], segments.trim_outlines(shapes_of(system, visible, style), style.gap), level)
            flat_seen += [(level, name, len(outline)) for (name, outline), item in zip(theirs, visible) if any(item.flat)]
        # 평평한 끝을 가진 조각: 위 · 아래 가로의 조각은 모서리 하나가 파여 점 여섯, 가운데 가로의 조각은 위아래로 파여 점 일곱.
        self.assertEqual(
            flat_seen,
            [(1, "G1", 7), (1, "G2", 7), (2, "A1", 6), (2, "A2", 6), (2, "D1", 6), (2, "D2", 6), (2, "G1", 7), (2, "G2", 7)],
        )
        # 가운데 세로: 가로가 통짜인 쪽만 깎입니다. 16세그먼트 단계에서는 뾰족한 끝이 둘 다 그대로입니다
        # (옆은 대각선과 반씩 나눕니다 — 그래서 점이 여섯이 아니라 여덟입니다).
        fine = dict(levels[2])
        for name in ("I", "L"):
            whole = segments.bar_corners(system.segment(name).line, style.stroke)
            self.assertEqual(len(fine[name]), 8, name)
            for edge in (min, max):
                self.assertAlmostEqual(edge(y for _, y in fine[name]), edge(y for _, y in whole), msg=name)

    def test_half_pairs_are_found_like_the_reader_finds_them(self):
        # 반씩 나누는 상대는 세그먼트의 조각에도 걸리고, 적힌 이름은 그 세그먼트의 조각도 가리킵니다. 작업대와 판독 모듈이
        # 같은 쌍을 찾고, 같은 윤곽을 내야 합니다. (대각선 하나와 가운데 세로를 자르고, 바깥 세로에도 상대를 적은 체계)
        facts, style = self.result["facts"]["halves"], SegmentStyle()
        system = segsystem.parse_system(facts["system"])
        self.assertEqual(system.segment("B").half, ("J", "A"))
        self.assertEqual(system.segment("H").half, ("I",))
        self.assertEqual((system.segment("H1").half, system.segment("I1").half), ((), ()))  # 조각에는 따로 적지 않습니다
        seen = set()
        for level, (pairs, outlines) in enumerate(zip(facts["levels"], facts["outlines"])):
            visible = system.frontier(level, extra=True)
            ours = system.half_indices(visible)
            self.assertEqual(pairs, [[item.id, [visible[other].id for other in ours[index]]] for index, item in enumerate(visible)], level)
            assert_same_outlines(self, [outline for _, outline in outlines], segments.trim_outlines(shapes_of(system, visible, style), style.gap), level)
            seen.update((name, other) for name, others in pairs for other in others)
        # 어미까지 따라가 찾은 쌍들: 자른 대각선의 조각과 가운데 세로의 조각, 바깥 세로와 대각선.
        for pair in (("H1", "I1"), ("I2", "H2"), ("J", "I1"), ("I", "H"), ("B", "J"), ("J", "B"), ("B", "A1"), ("A", "B")):
            self.assertIn(pair, seen)
        self.assertNotIn(("H1", "H2"), seen)
        self.assertNotIn(("DP", "CM"), seen)

    def test_worn_out_segments_agree_with_the_python_side(self):
        # "깎고 나면 거의 남지 않는다"의 판정이 양쪽에서 같습니다.
        style = SegmentStyle()
        worn = self.result["facts"]["worn"]
        self.assertEqual(sorted(map(float, worn)), [0, 1.5, 6, 8, 11, 11.5, 12, 20])
        for gap, names in worn.items():
            outlines = segments.trim_outlines(segments.segment_shapes(style.stroke), float(gap))
            expected = [name for name, outline in zip(SEGMENT_LINES, outlines) if segments.too_little_left(SEGMENT_LINES[name], style.stroke, outline)]
            self.assertEqual(names, expected, gap)
            self.assertEqual(bool(names), float(gap) >= 11.5, gap)  # 기본 두께에서는 틈 11.5부터 만들 수 없습니다

    def test_every_check_passes(self):
        checks = self.result["checks"]
        self.assertGreaterEqual(len(checks), 53)
        self.assertEqual([f"{check['name']}: {check['detail']}" for check in checks if not check["ok"]], [])

    def test_the_script_read_the_same_page_data(self):
        self.assertEqual(self.result["facts"]["data"], page_data())
        self.assertEqual(self.result["facts"]["codes"], 0x7E - 0x21 + 1)
        self.assertEqual(self.result["facts"]["formats"], ["han13seg-segment-system", "han13seg-segment-glyphs"])

    def test_bars_are_drawn_like_the_font_draws_them(self):
        # 작업대가 그리는 13개 세그먼트의 도형(겹치는 쪽을 깎은 것)을 폰트 좌표로 옮기면 폰트 빌더의 윤곽과 같은 점들입니다.
        style = SegmentStyle()
        for name in SEGMENT_LINES:
            drawn = {style.to_font(x, y) for x, y in self.result["facts"]["polygons"][name]}
            self.assertEqual(drawn, set(style.outline(name)), name)

    def test_trimming_agrees_with_the_python_side(self):
        # 같은 도형들을 양쪽에서 깎아 봅니다(막대 · 점 · 굵기 배율 · 순서가 섞인 것).
        sample = self.result["facts"]["trim"]
        expected = segments.trim_outlines(sample["shapes"], sample["gap"])
        self.assertEqual(len(sample["outlines"]), len(expected))
        for shape, theirs, ours in zip(sample["shapes"], sample["outlines"], expected):
            if ours is None:
                self.assertIsNone(theirs, shape)
                continue
            self.assertEqual(len(theirs), len(ours), shape)
            for (x, y), (px, py) in zip(theirs, ours):
                self.assertAlmostEqual(x, px, places=9, msg=str(shape))
                self.assertAlmostEqual(y, py, places=9, msg=str(shape))
        self.assertTrue(any(len(outline) != 6 for outline in expected if outline))  # 실제로 깎인 것이 들어 있습니다

    def test_hangul_is_decomposed_like_the_conversion_core(self):
        facts = self.result["facts"]
        syllables = facts["syllables"].split("|")
        self.assertEqual(len(syllables), 0xD7A4 - 0xAC00)
        for offset, keys in enumerate(syllables):
            char = chr(0xAC00 + offset)
            self.assertEqual([cells.GLYPH_MASKS[key] for key in keys], cells.encode(char), char)
        for offset, keys in enumerate(facts["loose"].split("|")):
            char = chr(0x3131 + offset)
            self.assertEqual([cells.GLYPH_MASKS[key] for key in keys], cells.encode(char), char)
