"""폰트 빌더 테스트.

fontTools나 brotli가 없으면 통째로 건너뜁니다. 셰이핑 검증에는 uharfbuzz도 필요합니다.
모두 `pip install "han13seg[dev]"`로 설치됩니다.

글리프의 실제 마스크 값을 여기에 옮겨 적지 않습니다. 기대값은 글리프 표와 변환 코어에서 가져옵니다.
"""

import calendar
import contextlib
import functools
import io
import json
import random
import re
import tempfile
import time
import unicodedata
import unittest
from pathlib import Path

from han13seg import cells, jamo, segments
from han13seg.__main__ import main

from . import ROOT

try:
    import brotli  # noqa: F401  (WOFF2를 쓰는 데 필요합니다)
    from fontTools.ttLib import TTFont

    from han13seg import font
except ImportError:  # 폰트 도구가 없는 환경
    font = None

try:
    import uharfbuzz as hb
except ImportError:
    hb = None

SYLLABLES = [chr(code) for code in range(0xAC00, 0xD7A4)]
CONJOINING = [chr(c) for c in (*range(0x1100, 0x1113), *range(0x1161, 0x1176), *range(0x11A8, 0x11C3))]
COMPAT = [chr(c) for c in range(0x3131, 0x3164)]
NBSP = chr(0xA0)
NOTICE = ROOT / "NOTICE"

def open_font(path):
    """폰트 파일을 엽니다. 파일에는 글리프 이름이 없으므로(post 형식 3) 빌더의 순서로 이름을 붙입니다."""
    ttf = TTFont(path)
    ttf.setGlyphOrder(font.glyph_order())
    return ttf


@functools.lru_cache(maxsize=1)
def built():
    """폰트를 한 번만 만들어 모든 테스트가 같이 씁니다."""
    directory = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(directory.cleanup)
    paths = font.write_font(directory.name)
    return paths, open_font(paths["ttf"])


@functools.lru_cache(maxsize=1)
def built_ghost():
    """꺼진 세그먼트가 보이는 폰트를 한 번만 만듭니다."""
    directory = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(directory.cleanup)
    paths = font.write_font(directory.name, ghost=font.GhostLayer())
    ttf = TTFont(paths["ttf"])
    ttf.setGlyphOrder(font.glyph_order(ghost=True))
    return paths, ttf


def contours_of(ttf, name: str) -> list[list[tuple[int, int]]]:
    glyph = ttf["glyf"][name]
    if glyph.numberOfContours <= 0:
        return []
    coordinates, ends, _ = glyph.getCoordinates(ttf["glyf"])
    result, start = [], 0
    for end in ends:
        result.append([tuple(point) for point in coordinates[start : end + 1]])
        start = end + 1
    return result


def signed_area(contour) -> int:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(contour, contour[1:] + contour[:1]))


def windows_names(ttf) -> dict[int, str]:
    return {n.nameID: n.toUnicode() for n in ttf["name"].names if n.platformID == 3 and n.langID == 0x409}


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class GlyphTest(unittest.TestCase):
    def test_glyph_order(self):
        order = font.glyph_order()
        self.assertEqual(order[:3], [".notdef", "space", "unshaped"])
        self.assertEqual(order[3:43], [font.cell_glyph_name(key) for key in cells.GLYPH_MASKS])
        self.assertEqual(len(order), 3 + 40 + 11 + 11 + 11172)
        self.assertEqual(len(set(order)), len(order))
        self.assertEqual(order[43], "final11AA")
        self.assertEqual(order[54], "compat3133")
        self.assertEqual((order[65], order[-1]), ("syllableAC00", "syllableD7A3"))

    def test_cell_outlines_come_from_the_glyph_table(self):
        _, ttf = built()
        style = font.SegmentStyle()
        for key, mask in cells.GLYPH_MASKS.items():
            lit = [segment for bit, segment in enumerate(font.SEGMENT_LINES) if mask >> bit & 1]
            contours = contours_of(ttf, font.cell_glyph_name(key))
            self.assertEqual(len(contours), mask.bit_count(), key)
            self.assertEqual(contours, [style.outline(segment) for segment in lit], key)

    def test_cell_outlines_are_all_different(self):
        _, ttf = built()
        shapes = {str(contours_of(ttf, font.cell_glyph_name(key))) for key in cells.GLYPH_MASKS}
        self.assertEqual(len(shapes), 40)

    def test_placeholder_is_a_small_diamond_no_segment_can_make(self):
        _, ttf = built()
        style = font.SegmentStyle()
        (diamond,) = contours_of(ttf, "unshaped")
        self.assertEqual(len(diamond), 4)
        self.assertLess(signed_area(diamond), 0)
        cx, cy = style.center()
        self.assertEqual({(abs(x - cx), abs(y - cy)) for x, y in diamond}, {(0, 93), (93, 0)})  # 칸 폭 580의 0.16배
        self.assertNotIn(diamond, [style.outline(segment) for segment in font.SEGMENT_LINES])

    def test_cells_whose_segments_overlap_are_marked(self):
        # 기본 굵기에서는 겹치는 쪽을 깎으므로 표시가 붙는 글리프가 없습니다.
        _, ttf = built()
        self.assertEqual(font.SegmentStyle().overlapping_pairs(), [])
        for key in cells.GLYPH_MASKS:
            _, _, flags = ttf["glyf"][font.cell_glyph_name(key)].getCoordinates(ttf["glyf"])
            self.assertFalse(flags[0] & 0x40, key)
        # 아주 굵으면 8자 테두리의 모서리가 겹칩니다(순서가 같은 세그먼트끼리는 깎지 않습니다).
        # 겹치는 세그먼트를 함께 켠 글리프에만 "윤곽이 겹친다"는 표시가 붙습니다.
        thick = font.SegmentStyle(stroke=24, advance=700)
        pairs = {frozenset(pair) for pair in thick.overlapping_pairs()}
        self.assertTrue(pairs)
        with tempfile.TemporaryDirectory() as directory:
            paths = font.write_font(directory, style=thick)
            sources = [open_font(paths["ttf"]), open_font(paths["woff2"])]
            marked = 0
            for key, mask in cells.GLYPH_MASKS.items():
                lit = [segment for bit, segment in enumerate(font.SEGMENT_LINES) if mask >> bit & 1]
                expected = any(frozenset((a, b)) in pairs for i, a in enumerate(lit) for b in lit[i + 1 :])
                for source in sources:
                    _, _, flags = source["glyf"][font.cell_glyph_name(key)].getCoordinates(source["glyf"])
                    self.assertEqual(bool(flags[0] & 0x40), expected, key)
                marked += expected
            self.assertGreater(marked, 0)
            self.assertLess(marked, len(cells.GLYPH_MASKS))
        for name in (".notdef", "unshaped"):
            _, _, flags = ttf["glyf"][name].getCoordinates(ttf["glyf"])
            self.assertFalse(flags[0] & 0x40, name)

    def test_thin_segments_leave_no_overlap_mark(self):
        ttf = font.build_font(font.SegmentStyle(stroke=8, advance=600))
        for key in cells.GLYPH_MASKS:
            _, _, flags = ttf["glyf"][font.cell_glyph_name(key)].getCoordinates(ttf["glyf"])
            self.assertFalse(flags[0] & 0x40, key)

    def test_notdef_is_a_frame_with_a_slash(self):
        _, ttf = built()
        outer, inner, slash = contours_of(ttf, ".notdef")
        self.assertLess(signed_area(outer), 0)  # 채움
        self.assertGreater(signed_area(inner), 0)  # 구멍
        self.assertLess(signed_area(slash), 0)
        self.assertEqual(contours_of(ttf, "space"), [])

    def test_unshaped_glyphs_point_at_the_placeholder(self):
        _, ttf = built()
        for name in ("syllableAC00", "syllableD7A3", "final11AA", "compat3133"):
            glyph = ttf["glyf"][name]
            self.assertTrue(glyph.isComposite(), name)
            self.assertEqual([component.glyphName for component in glyph.components], ["unshaped"])

    def test_horizontal_metrics(self):
        _, ttf = built()
        advance = font.SegmentStyle().advance
        for name, (width, bearing) in ttf["hmtx"].metrics.items():
            glyph = ttf["glyf"][name]
            self.assertEqual(width, advance, name)  # .notdef까지 모든 글리프가 칸 하나의 폭
            self.assertEqual(bearing, glyph.xMin if glyph.numberOfContours else 0, name)


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class MappingTest(unittest.TestCase):
    def test_character_map_covers_exactly_the_intended_code_points(self):
        _, ttf = built()
        expected = {0x20, 0xA0, *map(ord, CONJOINING), *map(ord, COMPAT), *map(ord, SYLLABLES)}
        self.assertEqual(len(expected), 2 + 67 + 51 + 11172)
        self.assertEqual(set(ttf.getBestCmap()), expected)

    def test_both_spaces_are_the_blank_cell(self):
        cmap = built()[1].getBestCmap()
        self.assertEqual((cmap[0x20], cmap[0xA0]), ("space", "space"))

    def test_single_jamo_map_straight_to_cell_glyphs(self):
        cmap = built()[1].getBestCmap()
        for char in CONJOINING + COMPAT:
            keys = jamo.decompose(char)
            if len(keys) == 1:
                self.assertEqual(cmap[ord(char)], font.cell_glyph_name(keys), f"U+{ord(char):04X}")
            else:
                self.assertRegex(cmap[ord(char)], r"^(final|compat)[0-9A-F]{4}$", f"U+{ord(char):04X}")

    def test_syllables_map_to_their_own_glyphs(self):
        cmap = built()[1].getBestCmap()
        for code in (0xAC00, 0xAC01, 0xB098, 0xD7A3):
            self.assertEqual(cmap[code], f"syllable{code:04X}")

    def test_glyph_names_for_follows_the_conversion_core(self):
        text = "값이 싸다"
        names = font.glyph_names_for(text)
        name_of_mask = {mask: font.cell_glyph_name(key) for key, mask in cells.GLYPH_MASKS.items()}
        name_of_mask[cells.BLANK] = "space"
        self.assertEqual(names, [name_of_mask[cell] for cell in cells.encode(text)])

    def test_glyph_names_for_only_names_glyphs_that_exist(self):
        order = set(font.glyph_order())
        names = font.glyph_names_for("가" + NBSP + "A1" + chr(0x3000) + chr(0x1160))
        self.assertLessEqual(set(names), order)
        self.assertEqual(names[2:], ["space", ".notdef", ".notdef", ".notdef", ".notdef"])

    def test_ccmp_is_registered_for_default_and_hangul_scripts(self):
        gsub = built()[1]["GSUB"].table
        features = {index: record.FeatureTag for index, record in enumerate(gsub.FeatureList.FeatureRecord)}
        systems = {}
        for record in gsub.ScriptList.ScriptRecord:
            script = record.Script
            systems[(record.ScriptTag, "dflt")] = script.DefaultLangSys
            for language in script.LangSysRecord:
                systems[(record.ScriptTag, language.LangSysTag.strip())] = language.LangSys
        self.assertEqual(set(systems), {("DFLT", "dflt"), ("hang", "dflt"), ("hang", "KOR")})
        for key, system in systems.items():
            self.assertEqual({features[i] for i in system.FeatureIndex}, {"ccmp"}, key)
        self.assertEqual(set(features.values()), {"ccmp"})


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class MetadataTest(unittest.TestCase):
    def test_name_records(self):
        _, ttf = built()
        names = windows_names(ttf)
        default = font.FontNames()
        self.assertEqual(set(names), {0, 1, 2, 3, 4, 5, 6, 13, 14})
        self.assertEqual(names[0], default.copyright)
        self.assertEqual(names[1], default.family)
        self.assertEqual(names[2], default.style)
        self.assertEqual(names[3], f"{default.postscript};{names[5]}")
        self.assertEqual(names[4], f"{default.family} {default.style}")
        self.assertEqual(names[6], default.postscript)
        self.assertEqual(names[13], default.license)
        self.assertEqual(names[14], default.license_url)
        self.assertRegex(names[6], r"^[!-~]{1,63}$")
        self.assertTrue(all(n.platformID == 3 for n in ttf["name"].names))

    def test_version_names_the_glyph_source_and_matches_the_revision(self):
        _, ttf = built()
        version = windows_names(ttf)[5]
        number = re.match(r"Version (\d+\.\d{3});", version)
        self.assertIsNotNone(number, version)
        self.assertEqual(round(ttf["head"].fontRevision, 3), float(number[1]))
        self.assertIn(cells.GLYPH_SOURCE_SHA256[:8], version)

    def test_version_mapping(self):
        cases = {"0.1.0": 0.010, "0.1.0.dev0": 0.010, "0.1.2": 0.012, "0.10.0": 0.100, "1.0.0": 1.000, "1.12.3": 1.123, "2.5": 2.050}
        revisions = []
        for package, expected in cases.items():
            revision, text = font._version(package)
            self.assertEqual(revision, expected, package)
            self.assertTrue(text.startswith(f"Version {expected:.3f}; {package}; glyphs "), text)
            revisions.append(revision)
        self.assertEqual(len(set(revisions)), len(revisions) - 1)  # 0.1.0과 0.1.0.dev0만 같습니다
        for bad in ("next", "1", "0.100.0", "0.1.10"):
            with self.assertRaises(ValueError):
                font._version(bad)

    @unittest.skipUnless(NOTICE.exists(), "NOTICE가 없습니다")
    def test_copyright_in_the_font_matches_the_notice_file(self):
        copyright_line = windows_names(built()[1])[0]
        self.assertIn(copyright_line, NOTICE.read_text(encoding="utf-8").splitlines())

    def test_flags(self):
        _, ttf = built()
        os2, post = ttf["OS/2"], ttf["post"]
        self.assertEqual(os2.fsType, 0)  # 설치 · 내장에 제한 없음
        self.assertEqual(os2.fsSelection, 0x40 | 0x80)  # Regular · USE_TYPO_METRICS
        self.assertGreaterEqual(os2.version, 4)
        self.assertEqual(os2.ulCodePageRange1, (1 << 19) | (1 << 21))  # 한국어 완성형 · 조합형
        self.assertEqual((os2.panose.bFamilyType, os2.panose.bProportion), (2, 9))  # 고정폭
        self.assertEqual(post.isFixedPitch, 1)
        self.assertEqual(post.formatType, 3.0)

    def test_unicode_ranges_name_hangul_and_not_latin(self):
        os2 = built()[1]["OS/2"]
        self.assertTrue(os2.ulUnicodeRange1 & (1 << 28))  # 한글 자모
        self.assertTrue(os2.ulUnicodeRange2 & (1 << (52 - 32)))  # 한글 호환 자모
        self.assertTrue(os2.ulUnicodeRange2 & (1 << (56 - 32)))  # 한글 음절
        self.assertFalse(os2.ulUnicodeRange1 & 0b11)  # 기본 라틴 · 라틴-1은 없습니다

    def test_vertical_metrics_agree(self):
        _, ttf = built()
        style = font.SegmentStyle()
        os2, hhea = ttf["OS/2"], ttf["hhea"]
        self.assertEqual((hhea.ascent, os2.sTypoAscender, os2.usWinAscent), (style.ascent,) * 3)
        self.assertEqual((hhea.descent, os2.sTypoDescender), (-style.descent,) * 2)
        self.assertEqual(os2.usWinDescent, style.descent)
        self.assertEqual((hhea.lineGap, os2.sTypoLineGap), (0, 0))
        self.assertEqual(os2.xAvgCharWidth, style.advance)
        self.assertEqual(hhea.advanceWidthMax, style.advance)
        self.assertLessEqual(ttf["head"].yMax, style.ascent)
        self.assertGreaterEqual(ttf["head"].yMin, -style.descent)

    def test_decoration_lines_are_placed(self):
        _, ttf = built()
        style = font.SegmentStyle()
        os2, post = ttf["OS/2"], ttf["post"]
        self.assertEqual(os2.yStrikeoutSize, style.line_thickness)
        self.assertEqual(post.underlineThickness, style.line_thickness)
        middle = style.center()[1]
        self.assertTrue(middle <= os2.yStrikeoutPosition <= middle + style.line_thickness)  # 칸의 가운데
        self.assertTrue(-style.descent < post.underlinePosition - post.underlineThickness)  # 디센더 안
        self.assertLess(post.underlinePosition, 0)  # 기준선 아래
        for field in ("ySubscriptXSize", "ySubscriptYSize", "ySubscriptYOffset", "ySuperscriptXSize", "ySuperscriptYSize", "ySuperscriptYOffset"):
            self.assertGreater(getattr(os2, field), 0, field)

    def test_gasp_table_asks_for_smoothing_at_every_size(self):
        self.assertEqual(built()[1]["gasp"].gaspRange, {0xFFFF: 0x000F})

    def test_creation_time_is_the_glyph_export_time(self):
        _, ttf = built()
        exported = time.strptime(cells.GLYPH_SOURCE_EXPORTED_AT[:19], "%Y-%m-%dT%H:%M:%S")
        since_1904 = calendar.timegm(exported) - calendar.timegm((1904, 1, 1, 0, 0, 0))
        self.assertEqual(ttf["head"].created, since_1904)
        self.assertEqual(ttf["head"].modified, since_1904)

    def test_custom_names(self):
        with tempfile.TemporaryDirectory() as directory:
            custom = font.FontNames(family="Sample Name", family_ko="표본 이름", copyright="Copyright Someone")
            paths = font.write_font(directory, names=custom)
            self.assertEqual(paths["ttf"].name, "SampleName-Regular.ttf")
            self.assertEqual(paths["woff2"].name, "SampleName-Regular.woff2")
            ttf = open_font(paths["ttf"])
            names = windows_names(ttf)
            self.assertEqual((names[0], names[1], names[4], names[6]), ("Copyright Someone", "Sample Name", "Sample Name Regular", "SampleName-Regular"))
            korean = {n.nameID: n.toUnicode() for n in ttf["name"].names if n.langID == 0x412}
            self.assertEqual(korean, {1: "표본 이름", 4: "표본 이름 Regular"})

    def test_names_that_cannot_be_written_are_refused(self):
        for label, values in {
            "한글 패밀리 이름": {"family": "한글"},
            "빈 이름": {"family": ""},
            "너무 긴 이름": {"family": "X" * 32},
            "PostScript 이름에 쓸 수 없는 글자": {"family": "Name (beta)"},
            "경로 구분자": {"family": "A/B"},
            "ASCII가 아닌 스타일": {"style": "보통"},
        }.items():
            with self.subTest(label):
                with self.assertRaises(ValueError):
                    font.FontNames(**values)


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class OutputTest(unittest.TestCase):
    def test_same_input_gives_the_same_bytes(self):
        paths, _ = built()
        with tempfile.TemporaryDirectory() as directory:
            again = font.write_font(directory)
            for kind in ("ttf", "woff2"):
                self.assertEqual(paths[kind].read_bytes(), again[kind].read_bytes(), kind)

    def test_woff2_is_woff2_and_holds_the_same_font(self):
        paths, ttf = built()
        self.assertEqual(paths["woff2"].read_bytes()[:4], b"wOF2")
        self.assertEqual(paths["ttf"].read_bytes()[:4], bytes([0, 1, 0, 0]))
        # 파일에 적힌 바이트끼리 비교합니다. (이미 풀어 본 테이블은 다시 싸면서 바이트가 달라질 수 있습니다.)
        plain, web = TTFont(paths["ttf"]), TTFont(paths["woff2"])
        self.assertEqual(web.flavor, "woff2")
        self.assertEqual(sorted(plain.keys()), sorted(web.keys()))
        for tag in ("GSUB", "cmap", "hmtx", "hhea", "name", "OS/2", "post", "maxp", "gasp"):
            self.assertEqual(plain.getTableData(tag), web.getTableData(tag), tag)
        # glyf · loca는 WOFF2 안에서 다른 모양으로 저장되므로 풀어서 비교합니다.
        web = open_font(paths["woff2"])
        for name in font.glyph_order()[:70]:
            self.assertEqual(ttf["glyf"][name], web["glyf"][name], name)
        self.assertEqual(ttf["head"].created, web["head"].created)
        self.assertEqual(ttf["head"].fontRevision, web["head"].fontRevision)
        self.assertLess(paths["woff2"].stat().st_size, 64 * 1024)

    def test_style_reaches_the_written_font(self):
        wide = font.SegmentStyle(stroke=12, advance=700)
        with tempfile.TemporaryDirectory() as directory:
            ttf = open_font(font.write_font(directory, style=wide)["ttf"])
        self.assertEqual({width for width, _ in ttf["hmtx"].metrics.values()}, {700})
        key, mask = next(iter(cells.GLYPH_MASKS.items()))
        lit = [segment for bit, segment in enumerate(font.SEGMENT_LINES) if mask >> bit & 1]
        self.assertEqual(contours_of(ttf, font.cell_glyph_name(key)), [wide.outline(segment) for segment in lit])
        self.assertNotEqual(contours_of(ttf, font.cell_glyph_name(key)), contours_of(built()[1], font.cell_glyph_name(key)))

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["font", "--out", directory])
            self.assertEqual(code, 0)
            self.assertEqual(sorted(p.suffix for p in Path(directory).iterdir()), [".ttf", ".woff2"])
            self.assertIn(".woff2", out.getvalue())


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class GhostTest(unittest.TestCase):
    """꺼진 세그먼트가 옅게 보이는 폰트. 칸 글리프 앞에 "옅은 13개"를 그리는 폭 없는 글리프(under)를 놓습니다."""

    def test_file_names_and_family(self):
        paths, ttf = built_ghost()
        self.assertEqual((paths["ttf"].name, paths["woff2"].name), ("Han13SegGhost-Regular.ttf", "Han13SegGhost-Regular.woff2"))
        self.assertEqual(windows_names(ttf)[1], "Han13Seg Ghost")
        self.assertEqual(windows_names(ttf)[6], "Han13SegGhost-Regular")

    def test_extra_glyphs_come_after_the_ordinary_ones(self):
        plain, ghost = font.glyph_order(), font.glyph_order(ghost=True)
        self.assertEqual(ghost[: len(plain)], plain)
        self.assertEqual(ghost[len(plain) :], [font.GHOST_GLYPH, font.UNDER_GLYPH])

    def test_only_the_underlay_and_the_blank_cell_are_colour_glyphs(self):
        _, ttf = built_ghost()
        colr = ttf["COLR"]
        self.assertEqual(colr.version, 0)
        layers = {name: [(layer.name, layer.colorID) for layer in records] for name, records in colr.ColorLayers.items()}
        self.assertEqual(layers, {font.UNDER_GLYPH: [(font.GHOST_GLYPH, 0)], "space": [(font.GHOST_GLYPH, 0)]})
        # 칸 글리프는 색 글리프가 아닙니다. 보통의 글리프라야 어느 엔진에서나 글자색으로 그려집니다
        # (색 층의 "글자색" 칠을 검정으로 그리는 엔진이 있습니다).
        for key in cells.GLYPH_MASKS:
            self.assertNotIn(font.cell_glyph_name(key), colr.ColorLayers)

    def test_palette_holds_the_faint_colour(self):
        _, ttf = built_ghost()
        colours = [[(c.red, c.green, c.blue, c.alpha) for c in palette] for palette in ttf["CPAL"].palettes]
        self.assertEqual(colours, [[(128, 128, 128, 64)]])  # 반투명한 회색
        custom = font.build_font(ghost=font.GhostLayer(red=1, green=0.5, blue=0, alpha=0.1))
        ((colour,),) = custom["CPAL"].palettes
        self.assertEqual((colour.red, colour.green, colour.blue, colour.alpha), (255, 128, 0, 26))

    def test_underlay_outlines_and_widths(self):
        _, ttf = built_ghost()
        style = font.SegmentStyle()
        # 옅은 층의 도형은 세그먼트 13개를 한 글리프에 담습니다. under 자신은 윤곽도 폭도 없습니다.
        self.assertEqual(contours_of(ttf, font.GHOST_GLYPH), [style.outline(segment) for segment in font.SEGMENT_LINES])
        self.assertEqual(contours_of(ttf, font.UNDER_GLYPH), [])
        metrics = ttf["hmtx"].metrics
        self.assertEqual(metrics[font.UNDER_GLYPH], (0, 0))
        self.assertEqual({advance for name, (advance, _) in metrics.items() if name != font.UNDER_GLYPH}, {style.advance})
        self.assertEqual(len(metrics), len(font.glyph_order(ghost=True)))

    def test_without_colour_support_it_is_the_ordinary_font(self):
        # 색 폰트를 그리지 않는 환경에서는 under가 아무것도 그리지 않으므로, 나머지 글리프가 보통 폰트와 같으면 됩니다.
        plain_paths, plain = built()
        ghost_paths, ghost = built_ghost()
        for name in font.glyph_order()[:70]:
            self.assertEqual(contours_of(ghost, name), contours_of(plain, name), name)
        self.assertEqual(contours_of(ghost, "space"), [])
        self.assertEqual(ghost.getBestCmap(), plain.getBestCmap())
        for name in font.glyph_order()[43:]:
            glyph = ghost["glyf"][name]
            self.assertTrue(glyph.isComposite(), name)
            self.assertEqual([component.glyphName for component in glyph.components], ["unshaped"], name)
        # 테이블은 파일 그대로의 바이트로 견줍니다(함께 쓰는 TTFont는 다른 테스트가 테이블을 풀어 봤을 수 있습니다).
        raw_plain, raw_ghost = TTFont(plain_paths["ttf"]), TTFont(ghost_paths["ttf"])
        for tag in ("OS/2", "post", "gasp"):
            self.assertEqual(raw_ghost.getTableData(tag), raw_plain.getTableData(tag), tag)

    def test_ordinary_font_has_no_colour_tables(self):
        _, ttf = built()
        self.assertNotIn("COLR", ttf)
        self.assertNotIn("CPAL", ttf)
        self.assertEqual(len(ttf.getGlyphOrder()), len(font.glyph_order()))

    def test_same_input_gives_the_same_bytes(self):
        paths, _ = built_ghost()
        with tempfile.TemporaryDirectory() as directory:
            again = font.write_font(directory, ghost=font.GhostLayer())
            for kind in ("ttf", "woff2"):
                self.assertEqual(again[kind].read_bytes(), paths[kind].read_bytes(), kind)

    def test_woff2_keeps_the_colour_tables(self):
        paths, _ = built_ghost()
        web, raw = TTFont(paths["woff2"]), TTFont(paths["ttf"])  # 둘 다 새로 열어 파일 그대로의 바이트를 견줍니다
        self.assertEqual(web.getTableData("COLR"), raw.getTableData("COLR"))
        self.assertEqual(web.getTableData("CPAL"), raw.getTableData("CPAL"))
        self.assertEqual(sorted(web["COLR"].ColorLayers), sorted(["space", web.getGlyphOrder()[-1]]))

    def test_colours_out_of_range_are_refused(self):
        for values in ({"alpha": 0}, {"alpha": 1.5}, {"red": -0.1}, {"blue": "0.5"}, {"green": True}, {"alpha": 0.001}):
            with self.assertRaises(ValueError, msg=str(values)):
                font.GhostLayer(**values)

    def test_custom_names_still_apply(self):
        ttf = font.build_font(names=font.FontNames(family="Lamp"), ghost=font.GhostLayer())
        self.assertEqual(windows_names(ttf)[1], "Lamp")
        self.assertIn("COLR", ttf)
        with tempfile.TemporaryDirectory() as directory:
            paths = font.write_font(directory, names=font.FontNames(family="Lamp"), ghost=font.GhostLayer())
            self.assertEqual((paths["ttf"].name, paths["woff2"].name), ("Lamp-Regular.ttf", "Lamp-Regular.woff2"))
            self.assertEqual(windows_names(TTFont(paths["ttf"]))[1], "Lamp")

    def test_underlay_follows_a_custom_style(self):
        # 두께와 칸 폭을 바꿔 만들면 옅은 층의 도형도 그 값으로 그려져야 합니다.
        style = font.SegmentStyle(stroke=10, advance=640)
        ttf = font.build_font(style, ghost=font.GhostLayer())
        self.assertEqual(contours_of(ttf, font.GHOST_GLYPH), [style.outline(segment) for segment in font.SEGMENT_LINES])
        self.assertNotEqual(contours_of(ttf, font.GHOST_GLYPH), contours_of(built_ghost()[1], font.GHOST_GLYPH))
        self.assertEqual({advance for name, (advance, _) in ttf["hmtx"].metrics.items() if name != font.UNDER_GLYPH}, {640})

    def test_ghost_glyph_is_marked_when_its_segments_overlap(self):
        def marked(ttf):
            return bool(ttf["glyf"][font.GHOST_GLYPH].getCoordinates(ttf["glyf"])[2][0] & 0x40)

        expected = []
        for style in (font.SegmentStyle(), font.SegmentStyle(stroke=8, advance=600), font.SegmentStyle(stroke=24, advance=700)):
            ttf = font.build_font(style, ghost=font.GhostLayer())
            self.assertEqual(marked(ttf), bool(style.overlapping_pairs()), style)
            expected.append(marked(ttf))
        self.assertEqual(expected, [False, False, True])  # 기본 굵기는 깎아서 겹치지 않고, 아주 굵을 때만 겹칩니다

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["font", "--ghost", "--out", directory]), 0)
                self.assertEqual(main(["font", "--ghost-alpha", "0.4", "--out", directory]), 0)
            self.assertIn("Han13SegGhost-Regular.ttf", out.getvalue())
            ttf = TTFont(Path(directory) / "Han13SegGhost-Regular.ttf")
            self.assertEqual(ttf["CPAL"].palettes[0][0].alpha, 102)
            self.assertFalse((Path(directory) / "Han13Seg-Regular.ttf").exists())
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["font", "--ghost-alpha", "7", "--out", directory]), 2)
            self.assertIn("alpha", err.getvalue())


def sample_ascii(level=None):
    """처음 세그먼트 체계 위의, 시험용으로 지어낸 ASCII 글리프 몇 개. 실제 글자의 모양이 아닙니다."""
    from han13seg import segsystem

    from .test_segsystem import sample

    return font.AsciiGlyphs(segsystem.parse(sample()), level)


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class AsciiTest(unittest.TestCase):
    """한글이 아닌 글자(ASCII)의 글리프를 세그먼트 글리프 파일에서 받아 넣은 폰트."""

    def test_ascii_glyphs_come_last_and_are_mapped(self):
        ascii_set = sample_ascii()
        ttf = font.build_font(ascii=ascii_set)
        order = font.glyph_order(ascii=ascii_set)
        self.assertEqual(order[: len(font.glyph_order())], font.glyph_order())
        self.assertEqual(order[len(font.glyph_order()) :], ["ascii002C", "ascii002E", "ascii0041", "ascii0078"])
        cmap = ttf.getBestCmap()
        self.assertEqual([cmap[code] for code in (44, 46, 65, 120)], ["ascii002C", "ascii002E", "ascii0041", "ascii0078"])
        self.assertNotIn(66, cmap)  # 정의하지 않은 글자는 넣지 않습니다
        plain = built()[1].getBestCmap()
        self.assertEqual({code: name for code, name in cmap.items() if code not in (44, 46, 65, 120)}, plain)
        self.assertEqual(ttf["OS/2"].ulUnicodeRange1 & 0b11, 0b01)  # "기본 라틴" 표시만
        self.assertEqual(built()[1]["OS/2"].ulUnicodeRange1 & 0b11, 0)

    def test_cells_are_drawn_with_the_segments_of_the_chosen_level(self):
        style = font.SegmentStyle()
        system = sample_ascii().glyphs.system

        def hexagon(name):  # 깎이지 않는 세그먼트(순서 0)의 윤곽
            corners = segments.bar_corners(system.segment(name).line, style.stroke)
            return segments.clockwise([style.to_font(x, y) for x, y in corners])

        fine = font.build_font(ascii=sample_ascii())
        self.assertEqual(contours_of(fine, "ascii0041"), [hexagon(name) for name in ("A1", "A2", "B", "G1")])
        coarse = font.build_font(ascii=sample_ascii(level=0))
        self.assertEqual(contours_of(coarse, "ascii0041"), [hexagon(name) for name in ("A", "B", "G")])
        middle = font.build_font(ascii=sample_ascii(level=1))
        self.assertEqual(contours_of(middle, "ascii0041"), [hexagon(name) for name in ("A", "B", "G1")])
        # 한글의 칸 글리프는 그대로입니다.
        for key in list(cells.GLYPH_MASKS)[:5]:
            self.assertEqual(contours_of(fine, font.cell_glyph_name(key)), contours_of(built()[1], font.cell_glyph_name(key)))

    def test_marks_have_no_width_and_sit_on_the_cell_boundary(self):
        style = font.SegmentStyle()
        ttf = font.build_font(ascii=sample_ascii())
        metrics = ttf["hmtx"].metrics
        self.assertEqual((metrics["ascii002E"][0], metrics["ascii002C"][0]), (0, 0))  # 추가(+) 묶음만 켠 글자
        self.assertEqual((metrics["ascii0041"][0], metrics["ascii0078"][0]), (style.advance, style.advance))  # 섞어 켠 글자는 제 칸
        glyf = ttf["glyf"]
        dot = glyf["ascii002E"]
        dot.recalcBounds(glyf)
        self.assertEqual(dot.xMin, -dot.xMax)  # 점의 가운데가 칸의 경계(펜의 자리)에 옵니다
        self.assertEqual(round(style.stroke * 0.6 * style.scale / 2), dot.xMax)
        mixed = glyf["ascii0078"]
        mixed.recalcBounds(glyf)
        self.assertEqual(mixed.xMax, style.advance + dot.xMax)  # 제 칸의 오른쪽 경계에 걸칩니다
        self.assertEqual({advance for name, (advance, _) in metrics.items() if not name.startswith("ascii")}, {style.advance})

    def test_dots_are_round(self):
        ttf = font.build_font(ascii=sample_ascii())
        glyph = ttf["glyf"]["ascii002E"]
        coordinates, ends, flags = glyph.getCoordinates(ttf["glyf"])
        self.assertEqual(len(ends), 1)
        self.assertEqual(sum(1 for flag in flags if flag & 1), 8)  # 곡선 위의 점 여덟
        self.assertEqual(sum(1 for flag in flags if not flag & 1), 8)  # 조절점 여덟
        radius = max(x for x, _ in coordinates)
        centre_y = sum(y for _, y in coordinates) / len(coordinates)
        for (x, y), flag in zip(coordinates, flags):
            if flag & 1:
                self.assertAlmostEqual((x * x + (y - centre_y) ** 2) ** 0.5, radius, delta=1.5)

    def test_levels_and_shapes_out_of_range_are_refused(self):
        from han13seg import segsystem

        from .test_segsystem import sample

        for level in (-1, 3, 1.5, True):
            with self.assertRaises(ValueError, msg=str(level)):
                font.AsciiGlyphs(segsystem.parse(sample()), level)
        data = sample()
        next(item for item in data["system"]["segments"] if item["id"] == "CM")["line"] = [[107, 171], [104, 250]]
        with self.assertRaises(ValueError):  # 세로 치수 밖으로 나가는 세그먼트
            font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(data)))

    def test_same_input_gives_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            a = font.write_font(first, ascii=sample_ascii())
            b = font.write_font(second, ascii=sample_ascii())
            for kind in ("ttf", "woff2"):
                self.assertEqual(a[kind].read_bytes(), b[kind].read_bytes(), kind)

    def test_ghost_font_gives_ascii_cells_their_own_faint_layer(self):
        ascii_set = sample_ascii()
        ttf = font.build_font(ghost=font.GhostLayer(), ascii=ascii_set)
        order = font.glyph_order(ghost=True, ascii=ascii_set)
        self.assertEqual(order[-2:], [font.ASCII_GHOST_GLYPH, font.ASCII_UNDER_GLYPH])
        layers = {name: [(layer.name, layer.colorID) for layer in records] for name, records in ttf["COLR"].ColorLayers.items()}
        self.assertEqual(layers[font.ASCII_UNDER_GLYPH], [(font.ASCII_GHOST_GLYPH, 0)])
        self.assertEqual(sorted(layers), sorted(["space", font.UNDER_GLYPH, font.ASCII_UNDER_GLYPH]))
        # 옅은 층은 그 단계에서 보이는 세그먼트 전부(16 + 2)입니다.
        self.assertEqual(ttf["glyf"][font.ASCII_GHOST_GLYPH].numberOfContours, 18)
        self.assertEqual(ttf["hmtx"].metrics[font.ASCII_UNDER_GLYPH], (0, 0))

    def test_command_line(self):
        from .test_segsystem import sample

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "glyphs.json"
            source.write_text(json.dumps(sample()), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["font", "--ascii", str(source), "--ascii-level", "13", "--out", directory]), 0)
            ttf = open_font(Path(directory) / "Han13Seg-Regular.ttf")
            self.assertIn(65, ttf.getBestCmap())
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["font", "--ascii", str(source), "--ascii-level", "15", "--out", directory]), 2)
                self.assertEqual(main(["font", "--ascii", str(Path(directory) / "none.json"), "--out", directory]), 2)
            self.assertIn("15세그먼트", err.getvalue())


@unittest.skipUnless(font and hb, "폰트 도구 또는 uharfbuzz가 없습니다")
class AsciiShapingTest(unittest.TestCase):
    def shape(self, ttf, order, text):
        data = io.BytesIO()
        ttf.save(data)
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(hb.Font(hb.Face(data.getvalue())), buffer, {})
        return [(order[info.codepoint], position.x_advance) for info, position in zip(buffer.glyph_infos, buffer.glyph_positions)]

    def test_marks_attach_and_hangul_still_decomposes(self):
        ascii_set = sample_ascii()
        advance = font.SegmentStyle().advance
        shaped = self.shape(font.build_font(ascii=ascii_set), font.glyph_order(ascii=ascii_set), "A.x, " + chr(0xAC00))
        self.assertEqual(shaped, [
            ("ascii0041", advance), ("ascii002E", 0), ("ascii0078", advance), ("ascii002C", 0), ("space", advance),
            (font.cell_glyph_name(jamo.CHOSEONG[0]), advance), (font.cell_glyph_name(jamo.JUNGSEONG[0]), advance),
        ])  # fmt: skip

    def test_ghost_font_puts_the_faint_layer_before_every_cell_but_not_before_marks(self):
        ascii_set = sample_ascii()
        ttf = font.build_font(ghost=font.GhostLayer(), ascii=ascii_set)
        shaped = [name for name, _ in self.shape(ttf, font.glyph_order(ghost=True, ascii=ascii_set), "A.x" + chr(0xAC00))]
        self.assertEqual(shaped, [
            font.ASCII_UNDER_GLYPH, "ascii0041", "ascii002E", font.ASCII_UNDER_GLYPH, "ascii0078",
            font.UNDER_GLYPH, font.cell_glyph_name(jamo.CHOSEONG[0]), font.UNDER_GLYPH, font.cell_glyph_name(jamo.JUNGSEONG[0]),
        ])  # fmt: skip


@unittest.skipUnless(font and hb, "폰트 도구 또는 uharfbuzz가 없습니다")
class GhostShapingTest(unittest.TestCase):
    """꺼진 세그먼트 폰트를 HarfBuzz로 셰이핑하면, 보통 폰트의 칸 열에서 칸마다 앞에 under가 하나씩 놓입니다."""

    TEXTS = [" ".join(SYLLABLES[::5]), "".join(CONJOINING), "".join(COMPAT), "값이 있다" + NBSP + "ㅋㅋ 닭"]

    @classmethod
    def setUpClass(cls):
        paths, _ = built_ghost()
        cls.hb_font = hb.Font(hb.Face(paths["ttf"].read_bytes()))
        cls.order = font.glyph_order(ghost=True)

    def shape(self, text: str):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.hb_font, buffer, {})
        return buffer

    def test_every_cell_is_preceded_by_the_underlay(self):
        for text in self.TEXTS:
            shaped = [self.order[info.codepoint] for info in self.shape(text).glyph_infos]
            expected = []
            for name in font.glyph_names_for(text):
                expected += [name] if name == "space" else [font.UNDER_GLYPH, name]
            self.assertEqual(shaped, expected, text[:12])

    def test_total_advance_is_still_one_cell_per_cell(self):
        advance = font.SegmentStyle().advance
        for text in self.TEXTS:
            positions = self.shape(text).glyph_positions
            self.assertEqual(sum(position.x_advance for position in positions), len(font.glyph_names_for(text)) * advance, text[:12])
            self.assertEqual({position.x_offset for position in positions} | {position.y_offset for position in positions}, {0})


@unittest.skipUnless(font and hb, "폰트 도구 또는 uharfbuzz가 없습니다")
class ShapingTest(unittest.TestCase):
    """HarfBuzz로 셰이핑한 결과가 변환 코어가 내는 칸 열과 같은지."""

    @classmethod
    def setUpClass(cls):
        paths, _ = built()
        cls.hb_font = hb.Font(hb.Face(paths["ttf"].read_bytes()))
        cls.order = font.glyph_order()

    def shape(self, text: str, features: dict | None = None):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.hb_font, buffer, features or {})
        return buffer

    def names(self, text: str, features: dict | None = None) -> list[str]:
        return [self.order[info.codepoint] for info in self.shape(text, features).glyph_infos]

    def assert_cells(self, text: str) -> None:
        shaped = self.names(text)
        if shaped != font.glyph_names_for(text):
            self.fail(f"칸 열이 다릅니다: {text[:20]!r} …")

    def test_every_syllable(self):
        self.assert_cells(" ".join(SYLLABLES))

    def test_every_syllable_decomposed(self):
        self.assert_cells(unicodedata.normalize("NFD", " ".join(SYLLABLES)))

    def test_every_jamo_alone(self):
        for char in CONJOINING + COMPAT:
            with self.subTest(char=f"U+{ord(char):04X}"):
                self.assertEqual(self.names(char), font.glyph_names_for(char))

    def test_random_sentences(self):
        rng = random.Random(1300)
        pool = SYLLABLES + COMPAT * 20 + [" "] * 2000 + [NBSP] * 200
        for _ in range(2000):
            self.assert_cells("".join(rng.choice(pool) for _ in range(rng.randint(1, 14))))

    def test_syllables_mixed_with_loose_conjoining_jamo(self):
        # HarfBuzz는 초 · 중 · 종 자모를 음절로 합쳤다가 다시 풉니다. 어떤 섞임에서도 칸 열이 같아야 합니다.
        rng = random.Random(1301)
        pool = CONJOINING * 6 + SYLLABLES[::97] + [" "] * 20
        for _ in range(3000):
            self.assert_cells("".join(rng.choice(pool) for _ in range(rng.randint(1, 8))))

    def test_shaped_cells_equal_the_encoded_cells(self):
        mask_of_name = {font.cell_glyph_name(key): mask for key, mask in cells.GLYPH_MASKS.items()}
        mask_of_name["space"] = cells.BLANK
        for text in ("값이 싸다", "닭고기 읽었다", "ㅋㅋ 왜", unicodedata.normalize("NFD", "깎아 앉아")):
            self.assertEqual([mask_of_name[name] for name in self.names(text)], cells.encode(text))

    def test_a_syllable_stays_one_cluster(self):
        infos = self.shape("값이").glyph_infos
        self.assertEqual([info.cluster for info in infos], [0, 0, 0, 0, 1, 1])

    def test_every_cell_takes_the_same_advance(self):
        buffer = self.shape("값이 싸다 ㅋㅋ" + NBSP)
        self.assertEqual({position.x_advance for position in buffer.glyph_positions}, {font.SegmentStyle().advance})

    def test_without_ccmp_the_placeholder_shows(self):
        # 치환이 꺼진 환경에서는 음절마다 "풀리지 않음" 표시가 보입니다.
        self.assertEqual(self.names("값이", {"ccmp": False}), ["syllableAC12", "syllableC774"])

    def test_other_features_do_not_matter(self):
        off = {"liga": False, "calt": False, "kern": False, "clig": False}
        self.assertEqual(self.names("값이 싸다", off), font.glyph_names_for("값이 싸다"))

    def test_characters_outside_the_font_are_notdef(self):
        self.assertEqual(self.names("A1"), [".notdef", ".notdef"])


if __name__ == "__main__":
    unittest.main()
