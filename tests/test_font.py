"""폰트 빌더 테스트.

fontTools나 brotli가 없으면 통째로 건너뜁니다. 셰이핑 검증에는 uharfbuzz도 필요합니다.
모두 `pip install "han13seg[dev]"`로 설치됩니다.

글리프의 실제 마스크 값을 여기에 옮겨 적지 않습니다. 기대값은 글리프 표와 변환 코어에서 가져옵니다.
"""

import calendar
import contextlib
import dataclasses
import hashlib
import functools
import io
import json
import math
import random
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import unittest
from unittest import mock
from pathlib import Path

from han13seg import asciitable, cells, jamo, segments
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
NODE = shutil.which("node")
LAB_PAGE = ROOT / "tools" / "segment-lab" / "index.html"
LAB_CORE = ROOT / "tools" / "segment-lab" / "core.js"
LAB_CHECK = ROOT / "tests" / "data" / "segment_lab_check.mjs"

def open_font(path, **order):
    """폰트 파일을 엽니다. 파일에는 글리프 이름이 없으므로(post 형식 3) 빌더의 순서로 이름을 붙입니다."""
    ttf = TTFont(path)
    ttf.setGlyphOrder(font.glyph_order(**order))
    return ttf


@functools.lru_cache(maxsize=1)
def built_hangul():
    """한글과 공백만 든 폰트(ASCII 없이)를 한 번만 만듭니다."""
    return font.build_font(ascii=None)


def ascii_codes() -> list[int]:
    """기본 구성에 든 ASCII 글자의 코드."""
    return sorted(asciitable.table().glyphs.glyphs)


def attaching_codes() -> list[int]:
    """기본 구성에서 앞 칸에 붙을 수 있는 글자의 코드: 켜진 자리가 모두 추가(+) 묶음인 글자.

    폰트 빌더를 거치지 않고 표에서 직접 셉니다.
    """
    table = asciitable.table()
    system = table.glyphs.system
    return [code for code in ascii_codes() if all(system.root(name).extra for name in table.shown(code))]


def zero_width_names() -> set[str]:
    """기본 구성에서 폭이 없는 글리프: 앞 칸에 붙은 모양들과, 마침표 · 쉼표에 자리를 내준 빈 칸."""
    return {font.FILLER_GLYPH} | {font.attached_glyph_name(code) for code in attaching_codes()} | {font.SPACE_GONE_GLYPH}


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
        hangul = font.glyph_order(ascii=None)
        self.assertEqual(hangul[:3], [".notdef", "space", "unshaped"])
        self.assertEqual(hangul[3:43], [font.cell_glyph_name(key) for key in cells.GLYPH_MASKS])
        self.assertEqual(len(hangul), 3 + 40 + 11 + 11 + 11172 + 2)
        self.assertEqual(hangul[43], "final11AA")
        self.assertEqual(hangul[54], "compat3133")
        self.assertEqual((hangul[65], hangul[-3:]), ("syllableAC00", ["syllableD7A3", font.FILLER_GLYPH, font.WIDE_SPACE_GLYPH]))
        # 기본 구성에는 그 뒤에 ASCII가 붙습니다: 제 칸을 가진 모양, 이어서 앞 칸에 붙은 모양.
        order = font.glyph_order()
        self.assertEqual(order[: len(hangul)], hangul)
        self.assertEqual(
            order[len(hangul) :],
            [font.ascii_glyph_name(code) for code in ascii_codes()]
            + [font.attached_glyph_name(code) for code in attaching_codes()]
            + [font.SPACE_GONE_GLYPH],  # 마침표 · 쉼표에 자리를 내준 빈 칸
        )
        # 붙을 수 있는 글자가 없으면 그 글리프도 없습니다.
        self.assertNotIn(font.SPACE_GONE_GLYPH, font.glyph_order(ascii=font.AsciiGlyphs.builtin(extras=False)))
        self.assertNotIn(font.SPACE_GONE_GLYPH, hangul)
        self.assertTrue(attaching_codes())
        self.assertLess(len(attaching_codes()), len(ascii_codes()))
        self.assertEqual(len(set(order)), len(order))
        self.assertEqual(order, font.glyph_order(ascii=font.DEFAULT_ASCII))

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

    def test_the_default_font_is_the_same_whichever_way_it_is_made(self):
        # 아무것도 고르지 않으면 어느 함수로 만들든 기본 구성(ASCII 포함)입니다.
        paths, _ = built()
        made = font.build_font()
        self.assertEqual(made.getGlyphOrder(), font.glyph_order())
        self.assertTrue(set(ascii_codes()) <= set(made.getBestCmap()))
        data = io.BytesIO()
        made.save(data)
        self.assertEqual(data.getvalue(), paths["ttf"].read_bytes())
        self.assertEqual(font.glyph_names_for("A"), [font.ascii_glyph_name(0x41)] if 0x41 in ascii_codes() else [".notdef"])
        self.assertEqual(built_hangul().getGlyphOrder(), font.glyph_order(ascii=None))

    def test_horizontal_metrics(self):
        _, ttf = built()
        advance = font.SegmentStyle().advance
        narrow = zero_width_names()
        for name, (width, bearing) in ttf["hmtx"].metrics.items():
            glyph = ttf["glyf"][name]
            self.assertEqual(width, 0 if name in narrow else advance, name)  # 폭 없는 것들만 빼고, .notdef까지 모두 칸 하나의 폭
            self.assertEqual(bearing, glyph.xMin if glyph.numberOfContours else 0, name)
        for name in narrow - {font.SPACE_GONE_GLYPH, font.FILLER_GLYPH}:  # 붙은 모양은 펜의 자리 앞뒤에 걸쳐 그려집니다
            self.assertLess(ttf["hmtx"].metrics[name][1], 0, name)
        self.assertEqual(ttf["hmtx"].metrics[font.SPACE_GONE_GLYPH], (0, 0))  # 자리를 내준 빈 칸: 폭도 윤곽도 없습니다
        self.assertEqual(contours_of(ttf, font.SPACE_GONE_GLYPH), [])
        ring = font.build_font(ghost=font.GhostOutline(2), ascii=None)  # 전각 공백의 빈 칸은 어느 구성에서나 보통 공백의 것과 같습니다
        self.assertTrue(contours_of(ring, "space"))
        self.assertEqual(ring["glyf"][font.WIDE_SPACE_GLYPH], ring["glyf"]["space"])
        self.assertEqual({width for name, (width, _) in built_hangul()["hmtx"].metrics.items() if name != font.FILLER_GLYPH}, {advance})


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class MappingTest(unittest.TestCase):
    def test_character_map_covers_exactly_the_intended_code_points(self):
        _, ttf = built()
        hangul = {*font.BLANK_CODES, *font.FILLER_CODES, *map(ord, CONJOINING), *map(ord, COMPAT), *map(ord, SYLLABLES)}
        self.assertEqual(len(hangul), 18 + 2 + 67 + 51 + 11172)
        self.assertEqual(set(built_hangul().getBestCmap()), hangul)
        # 기본 구성에는 표에 있는 ASCII 글자가 더 들어갑니다. 글자마다 제 칸을 가진 모양에 대응합니다.
        cmap = ttf.getBestCmap()
        self.assertEqual(set(cmap), hangul | set(ascii_codes()))
        self.assertTrue(set(ascii_codes()) <= set(range(0x21, 0x7F)))
        self.assertEqual({code: cmap[code] for code in ascii_codes()}, {code: font.ascii_glyph_name(code) for code in ascii_codes()})
        self.assertEqual({code: name for code, name in cmap.items() if code in hangul}, built_hangul().getBestCmap())

    def test_every_space_is_the_blank_cell(self):
        # 공백으로 분류되는 글자(제어 문자 · 줄과 문단을 나누는 것 · 보이는 획이 있는 오검 공백은 빼고)와 "빈 글자"로 쓰이는 채움 문자 둘.
        spaces = {code for code in range(0x10000) if unicodedata.category(chr(code)) == "Zs"} - {0x1680}
        self.assertEqual(set(font.BLANK_CODES), spaces | {0x3164, 0xFFA0})
        for ttf in (built()[1], built_hangul()):
            cmap = ttf.getBestCmap()
            self.assertEqual({cmap[code] for code in font.BLANK_CODES if code != 0x3000}, {"space"})
            # 전각 공백만 글리프가 따로입니다(모양과 폭은 같습니다): 보통 공백과 같으면 Chrome · Edge가 폰트의 폭을 쓰지 않습니다.
            self.assertEqual(cmap[0x3000], font.WIDE_SPACE_GLYPH)
            self.assertEqual(ttf["hmtx"].metrics[font.WIDE_SPACE_GLYPH], ttf["hmtx"].metrics["space"])
            self.assertEqual({cmap[code] for code in font.FILLER_CODES}, {font.FILLER_GLYPH})
            self.assertEqual(ttf["hmtx"].metrics[font.FILLER_GLYPH], (0, 0))
            self.assertEqual(contours_of(ttf, font.FILLER_GLYPH), [])
            self.assertFalse(ttf["OS/2"].getUnicodeRanges() & {1, 31, 48, 68})  # 공백만으로 그 문자 묶음을 가졌다고 하지 않습니다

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
        text = "가" + NBSP + "A1" + chr(0x3000) + chr(0x1160) + chr(0xE9)
        names = font.glyph_names_for(text)
        self.assertLessEqual(set(names), order)
        known = set(ascii_codes())
        letters = [font.ascii_glyph_name(ord(char)) if ord(char) in known else ".notdef" for char in "A1"]
        self.assertEqual(names[2:], ["space", *letters, font.WIDE_SPACE_GLYPH, font.FILLER_GLYPH, ".notdef"])
        self.assertEqual(font.glyph_names_for(text, ascii=None)[2:], ["space", ".notdef", ".notdef", font.WIDE_SPACE_GLYPH, font.FILLER_GLYPH, ".notdef"])

    def test_ccmp_is_registered_for_default_and_hangul_scripts(self):
        gsub = built()[1]["GSUB"].table
        features = {index: record.FeatureTag for index, record in enumerate(gsub.FeatureList.FeatureRecord)}
        systems = {}
        for record in gsub.ScriptList.ScriptRecord:
            script = record.Script
            systems[(record.ScriptTag, "dflt")] = script.DefaultLangSys
            for language in script.LangSysRecord:
                systems[(record.ScriptTag, language.LangSysTag.strip())] = language.LangSys
        # ASCII가 있으면 라틴 글자의 글에도 치환이 걸리도록 그 문자 체계가 함께 적힙니다.
        self.assertEqual(set(systems), {("DFLT", "dflt"), ("latn", "dflt"), ("hang", "dflt"), ("hang", "KOR")})
        for key, system in systems.items():
            self.assertEqual({features[i] for i in system.FeatureIndex}, {"ccmp"}, key)
        self.assertEqual(set(features.values()), {"ccmp"})
        scripts = {record.ScriptTag for record in built_hangul()["GSUB"].table.ScriptList.ScriptRecord}
        self.assertEqual(scripts, {"DFLT", "hang"})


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
        # 폰트 파일은 SIL OFL 1.1입니다. 폰트에 적힌 저작권 · 라이선스가 레포의 전문과 같은 것을 가리킵니다.
        text = (ROOT / "OFL.txt").read_text(encoding="ascii")
        self.assertEqual(text.splitlines()[0], default.copyright)
        self.assertIn("SIL Open Font License, Version 1.1", names[13])
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007", text)
        self.assertIn(default.license_url, text)
        self.assertNotIn("with Reserved Font Name", text)
        self.assertRegex(names[6], r"^[!-~]{1,63}$")
        self.assertTrue(all(n.platformID == 3 for n in ttf["name"].names))

    def test_version_names_the_glyph_source_and_matches_the_revision(self):
        _, ttf = built()
        version = windows_names(ttf)[5]
        number = re.match(r"Version (\d+\.\d{3});", version)
        self.assertIsNotNone(number, version)
        self.assertEqual(round(ttf["head"].fontRevision, 3), float(number[1]))
        self.assertIn(cells.GLYPH_SOURCE_SHA256[:8], version)
        # ASCII 글리프의 출처도 적힙니다: 세그먼트의 수와 그 파일의 해시 앞자리, 도형의 변형.
        table = asciitable.table()
        self.assertTrue(version.endswith(f"; glyphs {cells.GLYPH_SOURCE_SHA256[:8]}; ascii{table.segments}+2 {table.sha256[:8]} casket"), version)
        plain = windows_names(built_hangul())[5]
        self.assertTrue(plain.endswith(f"; glyphs {cells.GLYPH_SOURCE_SHA256[:8]}"), plain)
        coarse = font._version("0.1.0", font.AsciiGlyphs.builtin(13))[1]
        self.assertTrue(coarse.endswith(f"; ascii13+2 {asciitable.table(13).sha256[:8]} casket"), coarse)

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

    def test_unicode_ranges_name_hangul_and_basic_latin(self):
        for os2 in (built()[1]["OS/2"], built_hangul()["OS/2"]):
            self.assertTrue(os2.ulUnicodeRange1 & (1 << 28))  # 한글 자모
            self.assertTrue(os2.ulUnicodeRange2 & (1 << (52 - 32)))  # 한글 호환 자모
            self.assertTrue(os2.ulUnicodeRange2 & (1 << (56 - 32)))  # 한글 음절
        self.assertEqual(built()[1]["OS/2"].ulUnicodeRange1 & 0b11, 0b01)  # 기본 라틴은 있고, 라틴-1은 없습니다
        self.assertEqual(built_hangul()["OS/2"].ulUnicodeRange1 & 0b11, 0)  # ASCII를 넣지 않으면 둘 다 없습니다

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
        self.assertEqual({width for name, (width, _) in ttf["hmtx"].metrics.items() if name not in zero_width_names()}, {700})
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
            # 따로 고르지 않으면 기본 구성(ASCII 16세그먼트)입니다. 파이썬에서 만든 것과 같은 파일입니다.
            self.assertEqual((Path(directory) / "Han13Seg-Regular.ttf").read_bytes(), built()[0]["ttf"].read_bytes())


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
        self.assertEqual(ghost[: len(plain)], plain)  # 보통 폰트의 글리프 번호가 그대로입니다
        self.assertEqual(ghost[len(plain) :], [font.GHOST_GLYPH, font.UNDER_GLYPH, font.ASCII_GHOST_GLYPH, font.ASCII_UNDER_GLYPH])
        plain, ghost = font.glyph_order(ascii=None), font.glyph_order(ghost=True, ascii=None)
        self.assertEqual(ghost[: len(plain)], plain)
        self.assertEqual(ghost[len(plain) :], [font.GHOST_GLYPH, font.UNDER_GLYPH])

    def test_only_the_underlay_and_the_blank_cell_are_colour_glyphs(self):
        _, ttf = built_ghost()
        colr = ttf["COLR"]
        self.assertEqual(colr.version, 0)
        layers = {name: [(layer.name, layer.colorID) for layer in records] for name, records in colr.ColorLayers.items()}
        hangul = {font.UNDER_GLYPH: [(font.GHOST_GLYPH, 0)], "space": [(font.GHOST_GLYPH, 0)], font.WIDE_SPACE_GLYPH: [(font.GHOST_GLYPH, 0)]}
        self.assertEqual(layers, dict(hangul, **{font.ASCII_UNDER_GLYPH: [(font.ASCII_GHOST_GLYPH, 0)]}))
        # 칸 글리프는 색 글리프가 아닙니다. 보통의 글리프라야 어느 엔진에서나 글자색으로 그려집니다
        # (색 층의 "글자색" 칠을 검정으로 그리는 엔진이 있습니다). ASCII의 글리프도 마찬가지입니다.
        for name in font.glyph_order()[3:43] + font.glyph_order()[len(font.glyph_order(ascii=None)) :]:
            self.assertNotIn(name, colr.ColorLayers)
        only = font.build_font(ghost=font.GhostLayer(), ascii=None)["COLR"]
        self.assertEqual({name: [(layer.name, layer.colorID) for layer in records] for name, records in only.ColorLayers.items()}, hangul)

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
        self.assertEqual((metrics[font.UNDER_GLYPH], metrics[font.ASCII_UNDER_GLYPH]), ((0, 0), (0, 0)))
        narrow = zero_width_names() | {font.UNDER_GLYPH, font.ASCII_UNDER_GLYPH}
        self.assertEqual({name for name, (advance, _) in metrics.items() if advance == 0}, narrow)
        self.assertEqual({advance for name, (advance, _) in metrics.items() if name not in narrow}, {style.advance})
        self.assertEqual(len(metrics), len(font.glyph_order(ghost=True)))

    def test_without_colour_support_it_is_the_ordinary_font(self):
        # 색 폰트를 그리지 않는 환경에서는 under가 아무것도 그리지 않으므로, 나머지 글리프가 보통 폰트와 같으면 됩니다.
        plain_paths, plain = built()
        ghost_paths, ghost = built_ghost()
        hangul = font.glyph_order(ascii=None)
        for name in font.glyph_order()[:70] + font.glyph_order()[len(hangul) :]:  # 한글의 칸과 ASCII의 글리프 전부
            self.assertEqual(contours_of(ghost, name), contours_of(plain, name), name)
        self.assertEqual(ghost["hmtx"].metrics | {}, dict(plain["hmtx"].metrics, **{name: ghost["hmtx"].metrics[name] for name in font.glyph_order(ghost=True)[len(font.glyph_order()) :]}))
        self.assertEqual(contours_of(ghost, "space"), [])
        self.assertEqual(ghost.getBestCmap(), plain.getBestCmap())
        for name in hangul[43:-2]:  # 맨 끝의 둘은 채움 문자와 전각 공백의 글리프입니다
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
        names = web.getGlyphOrder()  # 맨 끝의 넷: ghost · under · ghostascii · underascii
        self.assertEqual(sorted(web["COLR"].ColorLayers), sorted(["space", web.getBestCmap()[0x3000], names[-3], names[-1]]))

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
        narrow = zero_width_names() | {font.UNDER_GLYPH, font.ASCII_UNDER_GLYPH}
        self.assertEqual({advance for name, (advance, _) in ttf["hmtx"].metrics.items() if name not in narrow}, {640})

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


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class UnlitVariantTest(unittest.TestCase):
    """꺼진 세그먼트를 색 층 없이 보이는 구성: 가는 테두리(`GhostOutline`)."""

    @classmethod
    def setUpClass(cls):
        cls.style = font.SegmentStyle()
        cls.plain = built()[1]
        cls.outline = font.build_font(ghost=font.GhostOutline(2))
        cls.segments = [cls.style.outline(segment) for segment in font.SEGMENT_LINES]

    def test_names_and_files(self):
        self.assertEqual(windows_names(self.outline)[1], "Han13Seg Outline2")
        self.assertEqual(windows_names(self.outline)[6], "Han13SegOutline2-Regular")
        with tempfile.TemporaryDirectory() as directory:
            paths = font.write_font(directory, ghost=font.GhostOutline(3), ascii=None)
            self.assertEqual((paths["ttf"].name, paths["woff2"].name), ("Han13SegOutline3-Regular.ttf", "Han13SegOutline3-Regular.woff2"))
            custom = font.write_font(directory, names=font.FontNames(family="Lamp"), ghost=font.GhostOutline(2), ascii=None)
            self.assertEqual(custom["ttf"].name, "Lamp-Regular.ttf")
        # 굵기마다 이름이 다르고, 보통 폰트 · 색 폰트와도 다릅니다(한 컴퓨터에 함께 깔 수 있습니다).
        kinds = (None, font.GhostLayer(), *(font.GhostOutline(width) for width in (1, 2, 3, 5, font.MAX_OUTLINE)))
        names = [font._default_family(kind) for kind in kinds]
        self.assertEqual(len(set(names)), len(kinds))
        self.assertEqual(names[-1], f"Han13Seg Outline{font.MAX_OUTLINE}")
        self.assertFalse(hasattr(font, "GhostFill"))  # 겹쳐 쓰기용 폰트는 내지 않습니다

    def test_the_glyphs_and_the_rules_are_those_of_the_ordinary_font(self):
        # 글리프의 순서 · 문자 대응 · 폭 · 치환 규칙이 보통 폰트와 같습니다(칸의 윤곽만 다릅니다).
        # 테이블은 파일 그대로의 바이트로 견줍니다. 보통 폰트는 파일에서 새로 엽니다 — 함께 쓰는 TTFont는 다른 테스트가
        # 테이블을 풀어 봤을 수 있고, 그것을 다시 싸면 같은 내용이어도 바이트가 달라질 수 있습니다.
        plain = TTFont(built()[0]["ttf"])
        data = io.BytesIO()
        font.build_font(ghost=font.GhostOutline(2)).save(data)
        ttf = TTFont(io.BytesIO(data.getvalue()))
        self.assertEqual(len(ttf.getGlyphOrder()), len(font.glyph_order()))
        self.assertEqual(ttf.getBestCmap(), plain.getBestCmap())
        self.assertEqual(ttf.getTableData("GSUB"), plain.getTableData("GSUB"))
        self.assertEqual({name: advance for name, (advance, _) in ttf["hmtx"].metrics.items()}, {name: advance for name, (advance, _) in plain["hmtx"].metrics.items()})
        self.assertNotIn("COLR", ttf)
        self.assertNotIn("CPAL", ttf)
        order = font.glyph_order()
        texts = ["HELLO, WORLD. 3.14", "값 .5", "한글 A.,", " .", "가 나"]
        self.assertEqual(shape_with(self.outline, order, texts), shape_with(self.plain, order, texts))

    def test_the_outline_font_draws_unlit_segments_as_thin_rings(self):
        outline, plain, width = self.outline, self.plain, 2
        letters = list(font.SEGMENT_LINES)
        for key, mask in list(cells.GLYPH_MASKS.items())[::3]:
            name = font.cell_glyph_name(key)
            lit = [segment for bit, segment in enumerate(letters) if mask >> bit & 1]
            unlit = [segment for segment in letters if segment not in lit]
            drawn = contours_of(outline, name)
            self.assertEqual(drawn[: len(lit)], contours_of(plain, name), name)  # 켜진 세그먼트는 보통 폰트 그대로
            rings = drawn[len(lit) :]
            self.assertEqual(len(rings), 2 * len(unlit), name)
            for index, segment in enumerate(unlit):
                outer, inner = rings[2 * index], rings[2 * index + 1]
                self.assertEqual(outer, self.style.outline(segment), (name, segment))
                assert_thin_ring(self, outer, inner, width, (name, segment))
        # 빈 칸: 꺼진 13개의 테두리.
        blank = contours_of(outline, "space")
        self.assertEqual(blank[::2], self.segments)
        self.assertEqual(len(blank), 26)
        # 굵기가 다르면 안쪽 윤곽이 다릅니다. 바깥 윤곽은 같습니다.
        thicker = contours_of(font.build_font(ghost=font.GhostOutline(3), ascii=None), "space")
        self.assertEqual(thicker[::2], blank[::2])
        self.assertNotEqual(thicker[1::2], blank[1::2])
        for thin, thick in zip(blank[1::2], thicker[1::2]):
            self.assertGreater(abs(signed_area(thin)), abs(signed_area(thick)))

    def test_rings_stay_thin_where_rounding_bends_an_outline(self):
        # 깎은 세그먼트의 짧은 변은 좌표를 반올림하면 1단위쯤 거꾸로 꺾이거나(오목한 꼭짓점), 같은 점을 오가는 가시가
        # 됩니다. 그런 변으로 안쪽을 자르면 테두리가 속까지 칠해지거나, 넓은 세그먼트인데도 테두리를 못 그린다고 합니다.
        # 독립 검토에서 찾은 굵기 · 틈들입니다(한글: I · L과 대각선, 처음 체계의 14단계: I · L의 뾰족한 끝).
        for stroke, gap in ((13.75, 0.75), (20, 5), (19.5, 5.5), (21.5, 1.75), (24.75, 0.75)):
            style = font.SegmentStyle(stroke=stroke, gap=gap)
            for width in (1, 2, 3):
                ghost = font.GhostOutline(width)
                for segment in font.SEGMENT_LINES:
                    outer = style.outline(segment)
                    assert_thin_ring(self, outer, font._unlit(outer, ghost)[1], width, (stroke, gap, width, segment))
        from han13seg import segsystem

        from .test_segsystem import sample

        level14 = font.AsciiGlyphs(segsystem.parse(sample()), 1)
        style = font.SegmentStyle(stroke=17, gap=6)
        for name, outer in font._ascii_outlines(level14, style).items():
            if not isinstance(outer, font._Dot):
                assert_thin_ring(self, outer, font._unlit(outer, font.GhostOutline(1))[1], 1, name)
        self.assertIsNotNone(font.build_font(style, ghost=font.GhostOutline(1), ascii=level14))

    def test_ascii_cells_get_rings_for_their_own_segments(self):
        # ASCII의 칸: 그 단계에서 보이는 세그먼트 가운데 꺼진 것(추가 묶음의 점과 꼬리 포함)이 테두리로 그려집니다.
        ascii_set = sample_ascii()
        ttf, plain = font.build_font(ghost=font.GhostOutline(2), ascii=ascii_set), font.build_font(ascii=ascii_set)
        visible = ascii_set.glyphs.system.frontier(ascii_set.resolved_level)
        for code in (0x41, 0x78, 0x2E):
            name, lit = font.ascii_glyph_name(code), ascii_set.glyphs.shown(code, ascii_set.resolved_level)
            drawn = contours_of(ttf, name)
            self.assertEqual(drawn[: len(lit)], contours_of(plain, name), name)
            self.assertEqual(len(drawn), len(lit) + 2 * (len(visible) - len(lit)), name)
        # 점의 테두리: 원 둘(바깥과, 반지름이 굵기만큼 작은 구멍). 시험용 "A"는 점을 켜지 않습니다.
        glyph = ttf["glyf"]["ascii0041"]
        coordinates, ends, flags = glyph.getCoordinates(ttf["glyf"])
        curved = [index for index, end in enumerate(ends) if not all(flag & 1 for flag in flags[(ends[index - 1] + 1 if index else 0) : end + 1])]  # 곡선의 조절점이 든 윤곽
        self.assertEqual(len(curved), 2)
        outer, inner = (contours_of(ttf, "ascii0041")[index] for index in curved)
        self.assertEqual(max(x for x, _ in outer) - max(x for x, _ in inner), 2)
        self.assertLess(signed_area(outer) * signed_area(inner), 0)
        # 앞 칸에 붙은 모양은 켜진 것만 그립니다(그 칸의 꺼진 세그먼트는 앞 칸이 그립니다).
        for name in ("attached002E", "attached002C"):
            self.assertEqual(contours_of(ttf, name), contours_of(plain, name), name)

    def test_rings_that_do_not_fit_are_refused(self):
        for width in (0, -1, 21, 2.5, "2", True, None):
            with self.assertRaises(ValueError, msg=repr(width)):
                font.GhostOutline(width)
        self.assertEqual(font.GhostOutline().width, 2)
        # 세그먼트가 테두리 둘보다 가늘면 들일 자리가 없습니다.
        thin = font.SegmentStyle(stroke=1, advance=600)
        with self.assertRaises(ValueError) as caught:
            font.build_font(thin, ghost=font.GhostOutline(4), ascii=None)
        self.assertIn("테두리", str(caught.exception))
        with self.assertRaises(ValueError):
            font.build_font(ghost="outline", ascii=None)
        # 안쪽으로 들이기: 정사각형은 정사각형으로, 짧은 변이 사라지는 도형도 볼록한 채로.
        self.assertEqual(sorted(font._inset([(0, 100), (100, 100), (100, 0), (0, 0)], 10)), [(10, 10), (10, 90), (90, 10), (90, 90)])
        clipped = font._inset([(0, 100), (96, 100), (100, 96), (100, 0), (0, 0)], 10)  # 한 모서리가 조금 잘린 정사각형
        self.assertEqual(len(clipped), 4)
        with self.assertRaises(ValueError):
            font._inset([(0, 10), (100, 10), (100, 0), (0, 0)], 5)
        # 반올림이 만든 오목한 꼭짓점과 가시: 껍질에서 들이므로 정사각형과 같습니다.
        bent = [(0, 100), (100, 100), (100, 51), (99, 50), (100, 49), (100, 0), (0, 0)]  # 오른쪽 변 가운데가 1단위 안으로 꺾임
        self.assertEqual(sorted(font._inset(bent, 10)), [(10, 10), (10, 90), (90, 10), (90, 90)])
        spiked = [(0, 100), (100, 100), (100, 0), (50, 0), (50, -1), (50, 0), (0, 0)]  # 아래 변에 같은 점을 오가는 가시
        self.assertEqual(sorted(font._inset(spiked, 10)), [(10, 10), (10, 90), (50, 9), (90, 10), (90, 90)])  # 가시의 끝(1단위)은 껍질에 남습니다

    def test_a_ring_wider_than_a_dot_is_refused(self):
        # 점은 반지름이 테두리의 굵기보다 커야 구멍이 남습니다. 지어낸 체계입니다: 처음 체계의 점을 가늘게 한 것.
        from han13seg import segsystem

        from .test_segsystem import sample

        data = sample()
        next(item for item in data["system"]["segments"] if item["id"] == "DP")["weight"] = 0.2
        small = font.AsciiGlyphs(segsystem.parse(data))
        radius = font._ascii_outlines(small, self.style)["DP"].r
        self.assertLess(radius + 1, font.MAX_OUTLINE)
        self.assertIsNotNone(font.build_font(ghost=font.GhostOutline(radius - 1), ascii=small))
        for width in (radius, radius + 1):
            with self.assertRaises(ValueError, msg=width) as caught:
                font.build_font(ghost=font.GhostOutline(width), ascii=small)
            self.assertIn("점", str(caught.exception))

    def test_overlap_marks_cover_the_unlit_shapes_too(self):
        def marked(ttf, name):
            return bool(ttf["glyf"][name].getCoordinates(ttf["glyf"])[2][0] & 0x40)

        thick = font.SegmentStyle(stroke=24, advance=700)  # 8자 테두리의 모서리가 겹치는 굵기
        self.assertTrue(thick.overlapping_pairs())
        ttf = font.build_font(thick, ghost=font.GhostOutline(2), ascii=None)
        self.assertTrue(all(marked(ttf, font.cell_glyph_name(key)) for key in cells.GLYPH_MASKS))
        self.assertTrue(marked(ttf, "space"))
        usual = font.build_font(ghost=font.GhostOutline(2), ascii=None)
        self.assertFalse(any(marked(usual, font.cell_glyph_name(key)) for key in cells.GLYPH_MASKS))
        # ASCII의 칸도 같습니다. 켜진 것끼리는 겹치지 않는 글자(시험용 마침표 — 점 하나)에도, 꺼진 것이 함께 그려지면 표시가 붙습니다.
        # 앞 칸에 붙은 모양은 켜진 것만 그리므로 붙지 않습니다.
        ascii_set = sample_ascii()
        self.assertFalse(marked(font.build_font(thick, ascii=ascii_set), "ascii002E"))
        ttf = font.build_font(thick, ghost=font.GhostOutline(2), ascii=ascii_set)
        self.assertTrue(marked(ttf, "ascii002E"))
        self.assertTrue(marked(ttf, "ascii0041"))
        self.assertFalse(marked(ttf, "attached002E"))
        self.assertFalse(marked(font.build_font(ghost=font.GhostOutline(2), ascii=ascii_set), "ascii002E"))
        # ASCII 칸의 표시는 ASCII 쪽의 겹침을 따릅니다(한글의 겹침이 아니라). 지어낸 체계: 쉼표의 꼬리를 점과 같은 순서로
        # 두면 둘이 겹친 채 남습니다. 한글의 세그먼트는 이 굵기에서 겹치지 않습니다.
        from han13seg import segsystem

        from .test_segsystem import sample

        data = sample()
        next(item for item in data["system"]["segments"] if item["id"] == "CM")["rank"] = 0
        ttf = font.build_font(ghost=font.GhostOutline(2), ascii=font.AsciiGlyphs(segsystem.parse(data)))
        self.assertFalse(self.style.overlapping_pairs())
        self.assertTrue(marked(ttf, "ascii0041"))
        self.assertFalse(marked(ttf, font.cell_glyph_name("ㄱ")))

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["font", "--ghost-outline", "3", "--no-ascii", "--out", directory]), 0)
            self.assertIn("Han13SegOutline3-Regular.ttf", out.getvalue())
            ring = open_font(Path(directory) / "Han13SegOutline3-Regular.ttf", ascii=None)
            self.assertEqual(contours_of(ring, "space"), contours_of(font.build_font(ghost=font.GhostOutline(3), ascii=None), "space"))
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["font", "--ghost-alpha", "0.3", "--ghost-outline", "2", "--out", directory]), 2)
            self.assertIn("하나만", err.getvalue())
            for width in ("0", "21", "99"):  # 범위 밖의 굵기: 보통 폰트로 바꿔 쓰거나 잘라 쓰지 않고 거절합니다
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(["font", "--ghost-outline", width, "--no-ascii", "--out", directory]), 2, width)
                self.assertIn(f"1에서 {font.MAX_OUTLINE}", err.getvalue(), width)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(["font", "--ghost-fill", "--out", directory])  # 겹쳐 쓰기용 폰트는 없습니다(모르는 옵션)
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()), ["Han13SegOutline3-Regular.ttf", "Han13SegOutline3-Regular.woff2"])


@unittest.skipUnless(font, "fontTools 또는 brotli가 없습니다")
class DiagonalVariantTest(unittest.TestCase):
    """대각선 처리의 변형 폰트: Jack · Jail · Cage · Crack · Casket."""

    def test_which_fonts_are_made(self):
        self.assertEqual([name for count, name, extras in font.variant_kinds() if count == 13 and not extras], ["jack", "jail", "cage", "crack"])
        for count in (14, 16):
            for extras in (False, True):
                self.assertEqual([name for n, name, plus in font.variant_kinds() if (n, plus) == (count, extras)], ["jack", "jail", "cage", "crack", "casket"])
        names = {font.variant_family(name, count, ghost, extras=extras) for count, name, extras in font.variant_kinds() for ghost in (None, font.GhostLayer(), font.GhostOutline(2), font.GhostOutline(3))}
        self.assertEqual(len(names), 24 * 4)
        self.assertLessEqual({"Han13Seg 16 Jail", "Han13Seg 16.2 Jail"}, names)
        self.assertIn("Han13Seg 13 Crack Outline2", names)
        for count, name in ((13, "casket"), (12, "jail"), (16, "nope")):
            with self.assertRaises(ValueError):
                font.write_variant("unused", name, count)

    def test_thirteen_carries_hangul_only_and_the_others_add_ascii(self):
        with tempfile.TemporaryDirectory() as directory:
            hangul = TTFont(font.write_variant(directory, "crack", 13)["ttf"])
            both = TTFont(font.write_variant(directory, "crack", 14, ghost=font.GhostLayer())["ttf"])
        self.assertEqual([code for code in hangul.getBestCmap() if 0x21 <= code <= 0x7E], [])  # 없는 글자라 다음 폰트로 넘어갑니다
        self.assertIn(0xAC00, hangul.getBestCmap())
        self.assertEqual(len([code for code in both.getBestCmap() if 0x21 <= code <= 0x7E]), 94)
        self.assertEqual((windows_names(hangul)[1], windows_names(both)[1]), ("Han13Seg 13 Crack", "Han13Seg 14.2 Crack Ghost"))
        self.assertIn("COLR", both)

    def test_the_glyphs_are_the_packaged_ones(self):
        # 변형은 도형만 바꿉니다: 어느 세그먼트를 켜는지는 패키지에 든 표 그대로입니다.
        for variant in font.VARIANTS:
            for count in (14, 16):
                ascii_set, table = font.AsciiGlyphs.for_variant(variant, count), font.asciitable.table(count)
                self.assertEqual(ascii_set.glyphs.glyphs, table.glyphs.glyphs)
                for code in table.glyphs.glyphs:
                    self.assertEqual(ascii_set.glyphs.shown(code, ascii_set.resolved_level), table.shown(code), (variant, count, chr(code)))
                self.assertTrue(ascii_set.source.endswith(" " + variant))

    def test_periods_and_commas_are_either_with_or_without_the_extras(self):
        # 추가 묶음이 있으면 그 조각만, 없으면 다른 조각만 켜집니다. 14세그먼트의 파일처럼 둘이 함께 켜져 있어도 그렇습니다.
        for count in (13, 14, 16):
            for extras in (True, False):
                ascii_set = font.AsciiGlyphs.builtin(count, extras=extras)
                shown, system = font._ascii_shown(ascii_set), ascii_set.glyphs.system
                for code in (0x2C, 0x2E):
                    self.assertTrue(shown[code], (count, extras))
                    self.assertEqual({system.root(name).extra for name in shown[code]}, {extras}, (count, extras, chr(code)))
                self.assertEqual(font._ascii_marks(ascii_set), [0x2C, 0x2E] if extras else [], count)
        # 다른 글자는 섞어 켜도 그대로입니다.
        mixed = made_up_ascii([{"char": c, "code": ord(c), "atoms": ["E", "DP"]} for c in "!."])
        self.assertEqual({chr(code): names for code, names in font._ascii_shown(mixed).items()}, {"!": ["E", "DP"], ".": ["DP"]})
        comma = made_up_ascii([{"char": ",", "code": 0x2C, "atoms": ["E", "DP", "CM"]}])
        self.assertEqual(font._ascii_shown(comma), {0x2C: ["DP", "CM"]})
        # 추가 묶음의 조각을 더 나눈 체계에서도 그렇습니다(묶음인지는 뿌리에 적혀 있습니다).
        from han13seg import segsystem

        from .test_segsystem import sample

        data = sample(glyphs=[{"char": ",", "code": 0x2C, "atoms": ["E", "CM1", "CM2"]}])
        tail = next(item for item in data["system"]["segments"] if item["id"] == "CM")
        tail["split"] = 2
        (x0, y0), (x1, y1) = tail["line"]
        middle = [(x0 + x1) / 2, (y0 + y1) / 2]
        data["system"]["segments"] += [{"id": name, "kind": "bar", "line": line, "parent": "CM"} for name, line in (("CM1", [[x0, y0], middle]), ("CM2", [middle, [x1, y1]]))]
        self.assertEqual(font._ascii_shown(font.AsciiGlyphs(segsystem.parse(data))), {0x2C: ["CM1", "CM2"]})

    def test_what_a_variant_font_is_built_from(self):
        # 폰트를 만들지 않고, 만드는 함수에 넘기는 것을 봅니다: 한글의 도형 · ASCII의 도형과 단계 · 추가 묶음 · 두께.
        given = font.SegmentStyle(stroke=12, gap=2)
        for count, variant, extras in font.variant_kinds():
            for style in (None, given):
                with mock.patch.object(font, "write_font") as write:
                    font.write_variant("unused", variant, count, style=style, extras=extras)
                used, label = write.call_args.kwargs, (count, variant, extras)
                self.assertEqual(used["style"], dataclasses.replace(style or font.SegmentStyle(), variant=variant), label)
                if count == 13:
                    self.assertIsNone(used["ascii"], label)
                    continue
                table, ascii_set = font.asciitable.table(count), used["ascii"]
                self.assertEqual(ascii_set.glyphs.system, segsystem_of(variant), label)
                self.assertEqual((ascii_set.glyphs.glyphs, ascii_set.extras), (table.glyphs.glyphs, extras), label)
                self.assertEqual(ascii_set.glyphs.system.counts()[ascii_set.resolved_level][0], count, label)
                self.assertEqual(ascii_set.source, f"ascii{count}{'+2' if extras else '-noextra'} {table.sha256[:8]} {variant}", label)

    def test_the_comma_in_the_font_has_the_sliced_tail(self):
        style = font.SegmentStyle()
        ascii_set = font.AsciiGlyphs.for_variant("casket")
        self.assertIsNotNone(ascii_set.glyphs.system.segment("CM").slice)
        self.assertEqual(font._ascii_outlines(ascii_set, style)["CM"], drawn_outlines(ascii_set, style)["CM"])

    def test_the_center_fills_without_overlap(self):
        # 14 · 16세그먼트에서 보이는 세그먼트끼리 겹치지 않고, 조각이 칸의 가운데에 틈의 몇 배 안까지 모입니다.
        reach = {}
        for variant in font.VARIANTS:
            style = font.SegmentStyle(variant=variant)
            for count in (14, 16):
                ascii_set = font.AsciiGlyphs.for_variant(variant, count)
                self.assertFalse(font._ascii_parts(ascii_set, style).overlaps, (variant, count))
                outlines = font._ascii_outlines(ascii_set, style)
                cx, cy = style.center()
                reach[variant, count] = [round(min(math.hypot(x - cx, y - cy) for x, y in outlines[name])) for name in ("G1", "H", "I")]
        for variant in ("jail", "cage", "crack"):
            self.assertTrue(all(value <= 25 for value in reach[variant, 16]), reach[variant, 16])
        self.assertGreater(reach["casket", 16][1], 40)  # 늘리지 않은 대각선은 가운데까지 오지 않습니다

    def test_command_line_passes_the_choices_on(self):
        def asked(*argv):
            with mock.patch.object(font, "write_variant", return_value={}) as write, contextlib.redirect_stderr(io.StringIO()):
                code = main(["font", "--out", "unused", *argv])
            return code, [(call.args[2], call.args[1], call.kwargs["extras"]) for call in write.call_args_list], [call.kwargs["style"] for call in write.call_args_list]

        self.assertEqual(asked("--variant", "jail")[1], [(16, "jail", True)])
        self.assertEqual(asked("--variant", "jail", "--ascii-no-extra")[1], [(16, "jail", False)])
        self.assertEqual(asked("--variant", "all")[1], font.variant_kinds())
        self.assertEqual(asked("--variant", "all", "--ascii-no-extra")[1], [kind for kind in font.variant_kinds() if not kind[2]])
        self.assertEqual(asked("--variant", "all", "--ghost-outline", "2")[:2], (0, font.variant_kinds()))
        thin = asked("--variant", "all", "--stroke", "12")
        self.assertEqual(thin[2], [font.SegmentStyle(stroke=12, variant=variant) for _, variant, _ in thin[1]])
        # 한글은 되지만 16세그먼트의 ASCII가 안 되는 두께: 13세그먼트 폰트도 쓰지 않습니다.
        self.assertEqual(asked("--variant", "all", "--stroke", "29")[:2], (2, []))
        self.assertEqual(asked("--variant", "all", "--ascii-level", "13", "--stroke", "29")[0], 0)
        self.assertEqual(asked("--variant", "cage", "--stroke", "12", "--gap", "2", "--advance", "640")[2], [font.SegmentStyle(stroke=12, gap=2, advance=640, variant="cage")])
        # 받을 수 있는 틈은 변형마다 다릅니다: 기본 변형이 못 받는 값도 그 변형이 받으면 만듭니다. all이면 하나라도 안 될 때 아무것도 쓰지 않습니다.
        self.assertEqual(asked("--variant", "cage", "--ascii-level", "13", "--gap", "12")[:2], (0, [(13, "cage", True)]))
        for refused in (("--variant", "casket"), ("--variant", "all"), ()):
            self.assertEqual(asked(*refused, "--gap", "12")[:2], (2, []), refused)
        # 테두리 폰트의 이름까지 모두 쓸 수 있는 이름입니다.
        for count, variant, extras in font.variant_kinds():
            font.FontNames(family=font.variant_family(variant, count, font.GhostOutline(font.MAX_OUTLINE), extras=extras))

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["font", "--variant", "jail", "--out", directory]), 0)
                self.assertEqual(main(["font", "--variant", "all", "--ascii-level", "13", "--ghost-outline", "2", "--out", directory]), 0)
            made = sorted(path.stem for path in Path(directory).glob("*.ttf"))
            self.assertEqual(made, sorted(["Han13Seg16.2Jail-Regular", *(f"Han13Seg13{name}Outline2-Regular" for name in ("Jack", "Jail", "Cage", "Crack"))]))
            for wrong in (["--no-ascii"], ["--ascii", "x.json"], ["--ascii-level", "15"]):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(main(["font", "--variant", "all", *wrong, "--out", directory]), 2, wrong)
                self.assertTrue(err.getvalue())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["font", "--variant", "casket", "--ascii-level", "13", "--out", directory]), 2)


def assert_thin_ring(test, outer, inner, width, label) -> None:
    """테두리가 굵기쯤인가: 안쪽 윤곽이 구멍(방향이 반대)이고, 바깥 윤곽의 변마다(짧은 변은 빼고) 그 가운데에서 안쪽 윤곽까지가
    굵기 ± 1.6 안입니다(가장 얇은 자리와 가장 두꺼운 자리를 다 봅니다). 넓이도 "둘레 × 굵기"쯤입니다."""
    test.assertLess(signed_area(outer) * signed_area(inner), 0, label)
    test.assertGreaterEqual(len(set(inner)), 3, label)

    def to_edge(px, py, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        size = dx * dx + dy * dy
        t = 0.0 if size == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / size))
        return math.hypot(px - (a[0] + dx * t), py - (a[1] + dy * t))

    for a, b in zip(outer, outer[1:] + outer[:1]):
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 6:
            continue
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        distance = min(to_edge(mx, my, c, d) for c, d in zip(inner, inner[1:] + inner[:1]))
        test.assertTrue(width - 1.6 <= distance <= width + 1.6, (label, a, b, distance))
    around = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(outer, outer[1:] + outer[:1]))
    ink = (abs(signed_area(outer)) - abs(signed_area(inner))) / 2
    test.assertTrue(around * (width - 1) < ink < around * (width + 0.8), (label, ink, around))


def segsystem_of(variant):
    from han13seg import basesystem, segsystem

    return segsystem.parse_system(basesystem.default_system(variant))


def drawn_outlines(ascii_set, style) -> dict:
    """그 단계에서 보이는 막대의 윤곽(폰트 좌표): 판독 결과를 깎은 것. 폰트의 글리프는 이 윤곽으로 그려져야 합니다."""
    system = ascii_set.glyphs.system
    visible = system.frontier(ascii_set.resolved_level, extra=ascii_set.extras)
    halves = system.half_indices(visible)
    shapes = [
        {
            "kind": item.kind, "line": item.line, "at": item.at, "thickness": style.stroke * item.weight,
            "rank": item.rank, "flat": item.flat, "half": halves[index], "aim": item.aim, "slice": item.slice,
        }  # fmt: skip
        for index, item in enumerate(visible)
    ]
    return {
        item.id: segments.clockwise(segments._tidy([style.to_font(x, y) for x, y in outline]))
        for item, outline in zip(visible, segments.trim_outlines(shapes, style.gap))
        if outline is not None
    }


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
        order, hangul = font.glyph_order(ascii=ascii_set), font.glyph_order(ascii=None)
        self.assertEqual(order[: len(hangul)], hangul)
        # 제 칸을 가진 모양이 코드의 순서로, 이어서 앞 칸에 붙은 모양(추가 묶음만 켠 글자의 것)이 붙습니다.
        self.assertEqual(order[len(hangul) :], ["ascii002C", "ascii002E", "ascii0041", "ascii0078", "attached002C", "attached002E", font.SPACE_GONE_GLYPH])
        self.assertEqual(ttf["hmtx"].metrics[font.SPACE_GONE_GLYPH], (0, 0))  # 마침표 · 쉼표에 자리를 내준 빈 칸: 폭도 윤곽도 없습니다
        self.assertEqual(contours_of(ttf, font.SPACE_GONE_GLYPH), [])
        self.assertNotIn(font.SPACE_GONE_GLYPH, cmap_names(ttf))  # 치환으로만 나옵니다
        self.assertEqual(ttf.getGlyphOrder(), order)
        cmap = ttf.getBestCmap()
        self.assertEqual([cmap[code] for code in (44, 46, 65, 120)], ["ascii002C", "ascii002E", "ascii0041", "ascii0078"])
        self.assertNotIn(66, cmap)  # 정의하지 않은 글자는 넣지 않습니다
        self.assertNotIn("attached002E", cmap.values())  # 붙은 모양은 치환으로만 나옵니다
        self.assertEqual({code: name for code, name in cmap.items() if code not in (44, 46, 65, 120)}, built_hangul().getBestCmap())
        self.assertEqual(ttf["OS/2"].ulUnicodeRange1 & 0b11, 0b01)  # "기본 라틴" 표시만
        self.assertNotIn("ascii", windows_names(ttf)[5])  # 출처 표시가 없는 글리프는 버전 문자열에 적히지 않습니다

    def test_cells_are_drawn_with_the_segments_of_the_chosen_level(self):
        style = font.SegmentStyle()
        system = sample_ascii().glyphs.system

        def hexagon(name):  # 깎이지 않는 세그먼트(순서 0)의 윤곽
            corners = segments.bar_corners(system.segment(name).line, style.stroke, system.segment(name).flat)
            return segments.clockwise([style.to_font(x, y) for x, y in corners])

        fine = font.build_font(ascii=sample_ascii())
        drawn = drawn_outlines(sample_ascii(), style)
        self.assertEqual(contours_of(fine, "ascii0041"), [drawn[name] for name in ("A1", "A2", "B", "G1")])
        self.assertEqual(drawn["B"], hexagon("B"))
        coarse = font.build_font(ascii=sample_ascii(level=0))
        self.assertEqual(contours_of(coarse, "ascii0041"), [hexagon(name) for name in ("A", "B", "G")])
        middle = font.build_font(ascii=sample_ascii(level=1))
        self.assertEqual(contours_of(middle, "ascii0041"), [hexagon("A"), hexagon("B"), drawn_outlines(sample_ascii(level=1), style)["G1"]])
        # 가로를 나눈 조각: 위 가로의 조각은 모서리 하나가 파여 점 여섯, 가운데 가로의 조각은 위아래로 파여 점 일곱.
        self.assertEqual([len(contour) for contour in contours_of(fine, "ascii0041")], [6, 6, 6, 7])
        self.assertEqual(drawn["G1"], drawn_outlines(sample_ascii(level=1), style)["G1"])  # 14 · 16세그먼트에서 같은 모양
        # 한글의 칸 글리프는 그대로입니다.
        for key in list(cells.GLYPH_MASKS)[:5]:
            self.assertEqual(contours_of(fine, font.cell_glyph_name(key)), contours_of(built()[1], font.cell_glyph_name(key)))

    def test_split_bars_give_way_to_the_middle_upright(self):
        # 가로가 통짜이면 가운데 세로가 그 가로에 깎이고, 가로를 둘로 나눈 단계에서는 그 조각이 가운데 세로의 뾰족한 끝에
        # 자리를 내줍니다: 조각 사이에 틈이 있고, 가운데 세로가 들어오는 모서리만 비스듬히 빠집니다. 가운데 세로선이 이어집니다.
        from han13seg import segsystem

        from .test_segsystem import sample

        data = sample()
        data["glyphs"].append({"char": "T", "code": 84, "atoms": ["A1", "A2", "I"]})  # 시험용으로 지어낸 조합
        glyphs, style = segsystem.parse(data), font.SegmentStyle()
        coarse, middle, fine = (contours_of(font.build_font(ascii=font.AsciiGlyphs(glyphs, level)), "ascii0054") for level in (0, 1, 2))
        self.assertEqual([len(contours) for contours in (coarse, middle, fine)], [2, 2, 3])
        first, second, bar = fine
        drawn = drawn_outlines(font.AsciiGlyphs(glyphs, 2), style)
        self.assertEqual([first, second, bar], [drawn["A1"], drawn["A2"], drawn["I"]])
        centre = style.to_font(segments.SEGMENT_LINES["I"][0][0], 0)[0]
        left_edge, right_edge = (style.to_font(segments.SEGMENT_LINES["I"][0][0] + side * style.gap / 2, 0)[0] for side in (-1, 1))
        # 조각 사이의 틈: 평평한 끝이 틈의 절반씩 물러납니다.
        self.assertEqual((max(x for x, _ in first), min(x for x, _ in second)), (left_edge, right_edge))
        self.assertGreater(right_edge - left_edge, 0)
        # 조각: 통짜를 세로로 나눈 다섯 점에서, 가운데 세로가 들어오는 아래쪽 모서리가 빠져 점이 여섯입니다.
        self.assertEqual((len(first), len(second)), (6, 6))
        top_edge, low_edge = (style.to_font(0, segments.SEGMENT_LINES["A"][0][1] + side * style.stroke / 2)[1] for side in (-1, 1))
        wall = sorted(y for x, y in first if x == left_edge)  # 세로로 나뉜 채 남은 변
        self.assertEqual((len(wall), wall[1]), (2, top_edge))
        self.assertTrue(low_edge < wall[0] < top_edge)
        self.assertEqual(min(y for _, y in first), low_edge)  # 아래 변은 남아 있습니다(모서리만 빠집니다)
        self.assertEqual(sorted((2 * centre - x, y) for x, y in second), sorted(first))  # 좌우가 같은 모양
        # 가운데 세로: 16세그먼트 단계에서는 가로에 깎이지 않습니다(뾰족한 끝 둘 다 그대로). 옆은 대각선과 반씩 나눕니다.
        whole = segments.clockwise([style.to_font(x, y) for x, y in segments.bar_corners(segments.SEGMENT_LINES["I"], style.stroke)])
        self.assertEqual((max(y for _, y in bar), min(y for _, y in bar)), (max(y for _, y in whole), min(y for _, y in whole)))
        self.assertEqual(len(bar), 8)
        self.assertEqual({point for point in whole if point[0] == centre}, {point for point in bar if point[0] == centre})  # 두 꼭짓점
        self.assertEqual(sorted((2 * centre - x, y) for x, y in bar), sorted(bar))  # 좌우가 같은 모양
        # 14세그먼트 단계(위 가로는 통짜, 가운데 가로는 나뉨): 위 끝은 위 가로의 가장자리에서 틈만큼 아래로 깎이고, 가운데 쪽 끝은 그대로입니다.
        top = style.to_font(0, segments.SEGMENT_LINES["A"][0][1] + style.stroke / 2 + style.gap)[1]
        self.assertEqual((max(y for _, y in middle[-1]), min(y for _, y in middle[-1])), (top, min(y for _, y in whole)))
        # 13세그먼트 단계(가로가 모두 통짜): 위아래가 모두 깎입니다. 한글의 칸과 같은 윤곽입니다.
        self.assertEqual(coarse[-1], style.outline("I"))
        self.assertEqual(max(y for _, y in coarse[-1]), top)
        self.assertGreater(min(y for _, y in coarse[-1]), min(y for _, y in whole))
        # 조각과 가운데 세로는 겹치지 않습니다: "윤곽이 겹친다"는 표시가 붙지 않습니다.
        fine_font = font.build_font(ascii=font.AsciiGlyphs(glyphs, 2))
        self.assertFalse(fine_font["glyf"]["ascii0054"].getCoordinates(fine_font["glyf"])[2][0] & 0x40)

    def test_what_is_left_of_a_thin_bar_is_measured_against_the_thin_bar(self):
        # 굵기 배율이 있는 막대: 깎고 남은 넓이는 그 막대의 넓이에 견줍니다(기본 굵기의 넓이가 아닙니다).
        from han13seg import segsystem

        def build(y, gap=5, **more):
            system = {
                "format": segsystem.SYSTEM_FORMAT, "version": 1, "name": "", "levels": 1, "inset": 10,
                "segments": [
                    {"id": "A", "kind": "bar", "line": [[10, 80], [90, 80]], "rank": 0},
                    dict({"id": "B", "kind": "bar", "line": [[10, y], [90, y]], "weight": 0.5, "rank": 1}, **more),
                ],
            }  # fmt: skip
            data = {"format": segsystem.GLYPH_FORMAT, "version": 1, "system": system, "rule": "any", "glyphs": [{"char": "A", "code": 65, "atoms": ["A", "B"]}]}
            return font.build_font(font.SegmentStyle(gap=gap), ascii=font.AsciiGlyphs(segsystem.parse(data)))

        thin = contours_of(build(91), "ascii0041")[1]  # 얇은 막대(두께 9)의 16%쯤이 남습니다 — 굵은 막대의 넓이로 따지면 10%에 못 미칩니다
        self.assertEqual(len(thin), 4)
        with self.assertRaises(ValueError) as caught:
            build(90)  # 5%쯤만 남습니다
        self.assertIn("B: 겹치는 쪽을 깎고 나면 거의 남지 않습니다", str(caught.exception))
        # 끝이 평평한 막대는 뾰족한 막대보다 넓이가 작습니다. 남은 넓이는 그 평평한 도형(체계에 적힌 그대로)의 넓이에 견줍니다:
        # y = 90.48에서 남는 것은 평평한 막대의 넓이(720)의 10.2%라서 받습니다 — 뾰족한 도형의 넓이(760.5)로 따지면 9.7%입니다.
        # (평평한 끝은 틈의 절반씩 물러나므로 남는 길이는 80 − 5입니다.)
        left = contours_of(build(90.48, flat="both"), "ascii0041")[1]
        self.assertEqual(len(left), 4)
        to_font = font.SegmentStyle(gap=5).to_font  # 막대는 x 10–90, 평평한 끝이 2.5씩 물러납니다
        self.assertEqual((min(x for x, _ in left), max(x for x, _ in left)), (to_font(12.5, 0)[0], to_font(87.5, 0)[0]))
        with self.assertRaises(ValueError):
            build(90.42)  # 뾰족한 막대: 제 넓이의 9.8%
        with self.assertRaises(ValueError):
            build(90.48, gap=5.2, flat="both")  # 틈이 커지면 더 깎이고, 물러나는 몫도 커집니다

    def test_ranked_segments_are_trimmed_like_the_hangul_cells(self):
        # 13세그먼트 단계에서 대각선은 한글의 칸에서와 똑같이 깎입니다(8자 테두리와 가운데 세로에 닿는 쪽).
        style = font.SegmentStyle()
        coarse = font.build_font(ascii=sample_ascii(level=0))
        bars = contours_of(coarse, "ascii0078")[:2]
        self.assertEqual(bars, [style.outline("H"), style.outline("M")])
        whole = segments.clockwise([style.to_font(x, y) for x, y in segments.bar_corners(segments.SEGMENT_LINES["H"], style.stroke)])
        self.assertNotEqual(bars[0], whole)
        # 깎임 순서와 반씩 나누는 상대를 모두 없앤 체계에서는 깎이지 않습니다.
        from han13seg import segsystem

        from .test_segsystem import sample

        data = sample()
        for item in data["system"]["segments"]:
            item["rank"] = 0
        halved = font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(data), 0))
        for item in data["system"]["segments"]:
            item.pop("half", None)
        flat = font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(data), 0))
        self.assertEqual(contours_of(flat, "ascii0078")[0], whole)
        # 반씩 나누는 상대는 깎임 순서와 무관합니다: 순서를 모두 0으로 해도 대각선과 가운데 세로는 반씩 나눕니다.
        # (가로에는 깎이지 않으므로 한글의 칸의 윤곽과는 다르고, 깎이지 않은 육각형과도 다릅니다.)
        only_halved = contours_of(halved, "ascii0078")[0]
        self.assertNotEqual(only_halved, whole)
        self.assertNotEqual(only_halved, bars[0])
        self.assertEqual(len(only_halved), 7)  # 육각형에서 가운데 세로 쪽 옆이 비스듬히 빠집니다
        self.assertEqual((max(y for _, y in only_halved), min(y for _, y in only_halved)), (max(y for _, y in whole), min(y for _, y in whole)))

    def test_the_rule_in_the_file_decides_the_coarse_levels(self):
        from han13seg import segsystem

        from .test_segsystem import sample

        # 시험용 글리프 "A"는 가운데 가로의 반쪽만 켭니다. 13세그먼트 단계에서 그것을 켜진 것으로 볼지는 파일의 규칙이 정합니다.
        either = font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(sample(rule="any")), 0))
        every = font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(sample(rule="all")), 0))
        self.assertEqual((len(contours_of(either, "ascii0041")), len(contours_of(every, "ascii0041"))), (3, 2))

    def test_segments_trimmed_down_to_almost_nothing_are_refused(self):
        from han13seg import segsystem

        from .test_segsystem import sample

        data = sample()
        next(item for item in data["system"]["segments"] if item["id"] == "G")["rank"] = 2  # 가운데 가로가 가운데 세로에 자리를 내줍니다
        for item in data["system"]["segments"]:
            if item.get("parent") == "G":
                item["rank"] = 2
        with self.assertRaises(ValueError) as caught:
            font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(data), 0))
        self.assertIn("남지 않습니다", str(caught.exception))

    def test_marks_have_no_width_and_sit_on_the_cell_boundary(self):
        style = font.SegmentStyle()
        ttf = font.build_font(ascii=sample_ascii())
        metrics = ttf["hmtx"].metrics
        # 추가(+) 묶음만 켠 글자는 모양이 둘입니다: 폭 없이 앞 칸에 붙은 것과, 제 칸을 가진 것.
        self.assertEqual((metrics["attached002E"][0], metrics["attached002C"][0]), (0, 0))
        self.assertEqual({metrics[name][0] for name in ("ascii002E", "ascii002C", "ascii0041", "ascii0078")}, {style.advance})
        self.assertNotIn("attached0041", metrics)  # 섞어 켠 글자에는 붙은 모양이 없습니다
        self.assertNotIn("attached0078", metrics)
        glyf = ttf["glyf"]
        dot = glyf["attached002E"]
        dot.recalcBounds(glyf)
        self.assertEqual(dot.xMin, -dot.xMax)  # 점의 가운데가 칸의 경계(펜의 자리)에 옵니다
        self.assertEqual(round(style.stroke * 1.1 * style.scale / 2), dot.xMax)
        self.assertEqual(metrics["attached002E"][1], dot.xMin)  # 왼쪽 여백은 윤곽의 왼쪽 끝(음수) 그대로
        self.assertLess(metrics["attached002C"][1], 0)
        # 제 칸을 가진 모양은 같은 도형을 한 칸 뒤에 — 제 칸의 오른쪽 경계에 — 그립니다.
        for code in ("002E", "002C"):
            moved = [[(x - style.advance, y) for x, y in contour] for contour in contours_of(ttf, "ascii" + code)]
            self.assertEqual(contours_of(ttf, "attached" + code), moved, code)
        mixed = glyf["ascii0078"]
        mixed.recalcBounds(glyf)
        self.assertEqual(mixed.xMax, style.advance + dot.xMax)  # 제 칸의 오른쪽 경계에 걸칩니다
        self.assertEqual({advance for name, (advance, _) in metrics.items() if not name.startswith(("ascii", "attached")) and name not in (font.SPACE_GONE_GLYPH, font.FILLER_GLYPH)}, {style.advance})

    def test_dots_are_round(self):
        ttf = font.build_font(ascii=sample_ascii())
        glyph = ttf["glyf"]["attached002E"]  # 가운데가 x = 0인 모양
        coordinates, ends, flags = glyph.getCoordinates(ttf["glyf"])
        self.assertEqual(len(ends), 1)
        self.assertEqual([flag & 1 for flag in flags], [1, 0] * 8)  # 곡선 위의 점과 조절점이 번갈아 여덟씩
        on = [tuple(point) for point, flag in zip(coordinates, flags) if flag & 1]
        off = [tuple(point) for point, flag in zip(coordinates, flags) if not flag & 1]
        radius = max(x for x, _ in on)
        centre_y = sum(y for _, y in on) / len(on)
        for x, y in on:
            self.assertAlmostEqual(math.hypot(x, y - centre_y), radius, delta=1.5)
        for x, y in off:  # 조절점은 이웃한 두 점의 접선이 만나는 자리 — 반지름보다 바깥입니다
            self.assertAlmostEqual(math.hypot(x, y - centre_y), radius / math.cos(math.pi / 8), delta=1.5)
        self.assertLess(signed_area(on), 0)  # 시계 방향: 다른 윤곽과 겹쳐도 구멍이 나지 않습니다
        self.assertLess(signed_area([tuple(point) for point in coordinates]), 0)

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
        for source in ("a;b", "표", 5, None, "줄" + chr(10)):  # 출처 표시는 버전 문자열에 들어갑니다
            with self.assertRaises(ValueError, msg=repr(source)):
                font.AsciiGlyphs(segsystem.parse(sample()), source=source)
        labelled = font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(sample()), source="sample 1"))
        self.assertTrue(windows_names(labelled)[5].endswith("; sample 1"))

    def test_glyphs_read_from_a_file_name_their_source(self):
        # 파일에서 읽은 글리프의 출처 표시: 그 단계의 세그먼트 수와 파일 내용의 해시 앞자리. 경로는 적지 않습니다.
        import hashlib

        from han13seg import segsystem

        from .test_segsystem import sample

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "my glyphs.json"
            raw = json.dumps(sample()).encode("utf-8")
            path.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()[:8]
            fine = font.AsciiGlyphs.from_file(path)
            self.assertEqual((fine.source, fine.level, fine.extras), (f"ascii16+2 {digest}", None, True))
            self.assertEqual(fine.glyphs.glyphs, segsystem.parse(sample()).glyphs)
            self.assertEqual(font.AsciiGlyphs.from_file(str(path), 0).source, f"ascii13+2 {digest}")
            self.assertEqual(font.AsciiGlyphs.from_file(path, 1).source, f"ascii14+2 {digest}")
            self.assertEqual(font.AsciiGlyphs.from_file(path, 2, extras=False).source, f"ascii16-noextra {digest}")
            self.assertNotIn("my", fine.source)
            # 내용이 다르면 표시가 다릅니다 (BOM 하나만 달라도 — 파일의 바이트로 따집니다).
            path.write_bytes(b"\xef\xbb\xbf" + raw)
            marked = font.AsciiGlyphs.from_file(path)
            self.assertNotEqual(marked.source, fine.source)
            self.assertEqual(marked.glyphs.glyphs, fine.glyphs.glyphs)
            # 폰트의 버전 문자열에 들어갑니다.
            self.assertTrue(windows_names(font.build_font(ascii=fine))[5].endswith(f"; ascii16+2 {digest}"))
            # 세그먼트의 수는 같고 추가 묶음의 수만 다른 두 단계: 서로 다른 폰트이므로 표시도 달라야 합니다.
            data = sample()
            data["system"]["levels"] = 4
            data["system"]["segments"].append({"id": "Y", "kind": "dot", "at": [108, 100], "weight": 0.6, "extra": True, "from": 3})
            data["glyphs"].append({"char": "!", "code": 33, "atoms": ["B", "Y"]})
            path.write_text(json.dumps(data), encoding="utf-8")
            third, fourth = font.AsciiGlyphs.from_file(path, 2), font.AsciiGlyphs.from_file(path, 3)
            self.assertEqual(third.glyphs.system.counts()[2:], [(16, 2), (16, 3)])
            self.assertEqual((third.source[:9], fourth.source[:9]), ("ascii16+2", "ascii16+3"))
            self.assertNotEqual(third.source, fourth.source)
            self.assertEqual(font.AsciiGlyphs.from_file(path, 3, extras=False).source[:15], "ascii16-noextra")
            for level in (4, -1):  # 이 파일의 단계는 넷(0 – 3)입니다
                with self.assertRaises(ValueError, msg=str(level)):
                    font.AsciiGlyphs.from_file(path, level)
            with self.assertRaises(ValueError):
                font.AsciiGlyphs.from_file(Path(directory) / "none.json")
            path.write_bytes(b"{")
            with self.assertRaises(ValueError):
                font.AsciiGlyphs.from_file(path)

    def test_without_extras_every_glyph_is_a_plain_cell(self):
        from han13seg import segsystem

        from .test_segsystem import with_shapes_for_no_extra

        style = font.SegmentStyle()
        parsed = segsystem.parse(with_shapes_for_no_extra())  # 마침표에는 추가 묶음을 껐을 때의 모양(지어낸 것)이 있고, 쉼표에는 없습니다
        plain = font.AsciiGlyphs(parsed, extras=False)
        ttf = font.build_font(ascii=plain)
        hangul = font.glyph_order(ascii=None)
        # 붙은 모양이 없습니다: 추가 묶음이 없으니 붙을 것도 없습니다.
        self.assertEqual(font.glyph_order(ascii=plain)[len(hangul) :], ["ascii002C", "ascii002E", "ascii0041", "ascii0078"])
        self.assertEqual({advance for name, (advance, _) in ttf["hmtx"].metrics.items() if name != font.FILLER_GLYPH}, {style.advance})

        def hexagon(name):
            corners = segments.bar_corners(parsed.system.segment(name).line, style.stroke)
            return segments.clockwise([style.to_font(x, y) for x, y in corners])

        self.assertEqual(contours_of(ttf, "ascii002E"), [hexagon("C"), hexagon("F")])  # 따로 정한 모양
        self.assertEqual(contours_of(ttf, "ascii002C"), [])  # 따로 정하지 않은 쉼표: 켜지는 것이 없어 빈 칸
        self.assertEqual(contours_of(ttf, "ascii0078"), [])  # 빈 모양으로 정해 둔 글자
        self.assertEqual(len(contours_of(ttf, "ascii0041")), 4)
        self.assertEqual(plain.blank_codes(), [44, 120])
        self.assertEqual(font.AsciiGlyphs(parsed).blank_codes(), [])
        self.assertEqual(font.glyph_names_for("A.,", ascii=plain), ["ascii0041", "ascii002E", "ascii002C"])
        # 추가 묶음을 켠 폰트에서는 보통의 모양 그대로입니다.
        with_extras = font.build_font(ascii=font.AsciiGlyphs(parsed))
        self.assertEqual(with_extras["glyf"]["ascii002E"].numberOfContours, 1)
        self.assertIn("attached002E", with_extras.getGlyphOrder())
        # 꺼진 세그먼트 폰트의 ASCII 칸에도 추가 묶음이 없습니다(16개).
        ghost = font.build_font(ghost=font.GhostLayer(), ascii=plain)
        self.assertEqual(ghost["glyf"][font.ASCII_GHOST_GLYPH].numberOfContours, 16)
        # 출처 표시와 값의 형
        table = asciitable.table()
        self.assertEqual(font.AsciiGlyphs.builtin(extras=False).source, f"ascii{table.segments}-noextra {table.sha256[:8]} casket")
        self.assertFalse(font.AsciiGlyphs.builtin(13, extras=False).extras)
        for value in ("no", 0, None):
            with self.assertRaises(ValueError, msg=repr(value)):
                font.AsciiGlyphs(parsed, extras=value)

    @unittest.skipUnless(hb, "uharfbuzz가 없습니다")
    def test_without_extras_nothing_attaches(self):
        from han13seg import segsystem

        from .test_segsystem import with_shapes_for_no_extra

        plain = font.AsciiGlyphs(segsystem.parse(with_shapes_for_no_extra()), extras=False)
        advance = font.SegmentStyle().advance
        shaped = shape_with(font.build_font(ascii=plain), font.glyph_order(ascii=plain), "A.," + chr(0xAC00) + ".")
        self.assertEqual([name for name, _ in shaped][:3], ["ascii0041", "ascii002E", "ascii002C"])
        self.assertEqual(shaped[-1], ("ascii002E", advance))
        self.assertEqual({width for _, width in shaped}, {advance})

    def test_the_built_in_table_is_drawn_at_its_own_level(self):
        style = font.SegmentStyle()
        for count in asciitable.SEGMENT_COUNTS:
            table = asciitable.table(count)
            ascii_set = font.AsciiGlyphs.builtin(count)
            # 켜는 세그먼트는 표 그대로이고, 도형은 한글의 기본 모양과 같은 변형의 것입니다.
            drawn = font.AsciiGlyphs.for_variant(style.variant, count)
            self.assertEqual((ascii_set.glyphs, ascii_set.level), (drawn.glyphs, drawn.level))
            self.assertEqual(ascii_set.glyphs.glyphs, table.glyphs.glyphs)
            self.assertEqual(ascii_set.source, f"ascii{count}+2 {table.sha256[:8]} casket")  # 도형이 다르면 표시도 다릅니다
            ttf = font.build_font(ascii=ascii_set)
            outlines = font._ascii_outlines(ascii_set, style)
            self.assertEqual(len(outlines), count + 2)
            for code in table.glyphs.glyphs:
                lit = font._ascii_shown(ascii_set)[code]  # 표 그대로이되, 마침표 · 쉼표는 추가 묶음의 조각만
                self.assertTrue(lit == table.shown(code) or code in (0x2C, 0x2E), (count, code))
                self.assertEqual(ttf["glyf"][font.ascii_glyph_name(code)].numberOfContours, len(lit), (count, code))
                bars = [outlines[name] for name in lit if not isinstance(outlines[name], font._Dot)]
                self.assertEqual([c for c in contours_of(ttf, font.ascii_glyph_name(code)) if c in bars], bars, (count, code))
        self.assertEqual(font.DEFAULT_ASCII, font.AsciiGlyphs.builtin(asciitable.DEFAULT_SEGMENTS))
        with self.assertRaises(ValueError):
            font.AsciiGlyphs.builtin(15)

    def test_overlap_marks_follow_the_shapes(self):
        # 아주 굵으면 8자 테두리의 조각끼리 겹칩니다. 겹치는 세그먼트를 함께 켠 글리프와 옅은 층에만 표시가 붙습니다.
        def marked(ttf, name):
            return bool(ttf["glyf"][name].getCoordinates(ttf["glyf"])[2][0] & 0x40)

        def overlap(p, q):  # 볼록한 두 윤곽이 넓이를 가지고 겹치는가 (분리축)
            for contour in (p, q):
                for (x0, y0), (x1, y1) in zip(contour, contour[1:] + contour[:1]):
                    ax, ay = y0 - y1, x1 - x0
                    a, b = [x * ax + y * ay for x, y in p], [x * ax + y * ay for x, y in q]
                    if max(a) <= min(b) or max(b) <= min(a):
                        return False
            return True

        from .test_segsystem import sample

        # 시험용 글리프에 "L"(오른쪽 세로 둘 — 순서가 같아 서로 깎지 않습니다)을 더합니다. 지어낸 조합입니다.
        glyphs = made_up_ascii([*sample()["glyphs"], {"char": "L", "code": 76, "atoms": ["B", "C"]}])
        seen = set()
        for style in (font.SegmentStyle(), font.SegmentStyle(stroke=24, advance=700)):
            ttf = font.build_font(style, ghost=font.GhostLayer(), ascii=glyphs)
            bars = contours_of(ttf, "ascii004C")  # "L": 막대 둘. 아주 굵으면 끝과 끝이 겹칩니다
            expected = any(overlap(p, q) for index, p in enumerate(bars) for q in bars[index + 1 :])
            self.assertEqual(marked(ttf, "ascii004C"), expected, style)
            # 시험용 "A"(가로의 조각 셋과 오른쪽 세로): 조각은 세로에 자리를 내주므로 아주 굵어도 겹치지 않습니다.
            pieces = contours_of(ttf, "ascii0041")
            self.assertFalse(any(overlap(p, q) for index, p in enumerate(pieces) for q in pieces[index + 1 :]), style)
            self.assertFalse(marked(ttf, "ascii0041"), style)
            everything = [contour for contour in contours_of(ttf, font.ASCII_GHOST_GLYPH) if len(contour) < 12]  # 점(곡선 16점)은 빼고
            crowded = any(overlap(p, q) for index, p in enumerate(everything) for q in everything[index + 1 :])
            self.assertEqual(marked(ttf, font.ASCII_GHOST_GLYPH), crowded, style)
            self.assertEqual(marked(ttf, "attached002C"), marked(ttf, "ascii002C"), style)
            self.assertFalse(marked(ttf, "attached002C"), style)  # 처음 체계의 쉼표: 점과 꼬리가 겹치지 않습니다
            seen.add((expected, crowded))
        self.assertEqual(seen, {(False, False), (True, True)})

    def test_the_attached_form_carries_the_same_overlap_mark(self):
        # 앞 칸에 붙은 모양은 제 칸의 모양을 옮긴 것이므로, "윤곽이 겹친다"는 표시도 같아야 합니다.
        from han13seg import segsystem

        from .test_segsystem import sample

        def marked(ttf, name):
            return bool(ttf["glyf"][name].getCoordinates(ttf["glyf"])[2][0] & 0x40)

        data = sample()
        next(item for item in data["system"]["segments"] if item["id"] == "DP")["at"] = [106, 168]  # 점을 꼬리 위로 옮긴, 지어낸 체계
        next(item for item in data["system"]["segments"] if item["id"] == "CM")["rank"] = 0  # 점이 꼬리를 깎지 않게: 겹친 채로 남습니다
        ttf = font.build_font(ascii=font.AsciiGlyphs(segsystem.parse(data)))
        self.assertTrue(marked(ttf, "ascii002C"))
        self.assertTrue(marked(ttf, "attached002C"))
        self.assertFalse(marked(ttf, "ascii002E"))  # 점 하나뿐인 글리프
        self.assertFalse(marked(ttf, "attached002E"))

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
        self.assertEqual(sorted(layers), sorted(["space", font.WIDE_SPACE_GLYPH, font.UNDER_GLYPH, font.ASCII_UNDER_GLYPH]))
        # 옅은 층은 그 단계에서 보이는 세그먼트 전부(16 + 2)입니다.
        self.assertEqual(ttf["glyf"][font.ASCII_GHOST_GLYPH].numberOfContours, 18)
        self.assertEqual(ttf["hmtx"].metrics[font.ASCII_UNDER_GLYPH], (0, 0))

    def test_command_line(self):
        from .test_segsystem import sample

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "glyphs.json"
            source.write_text(json.dumps(sample()), encoding="utf-8")
            made = Path(directory) / "Han13Seg-Regular.ttf"
            def made_with(*argv):
                """명령줄로 만들고, 만든 파일에서 볼 것만 읽어 둡니다 (같은 이름으로 다시 쓰므로 바로 닫습니다)."""
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):  # 알림은 stderr로 나옵니다
                    self.assertEqual(main(["font", *argv, "--out", directory]), 0, argv)
                with TTFont(made) as ttf:
                    cmap = ttf.getBestCmap()
                    names = windows_names(ttf)
                    return cmap, contours_of(ttf, cmap[65]) if 65 in cmap else None, names[5], names[3]

            cmap, coarse, coarse_version, coarse_id = made_with("--ascii", str(source), "--ascii-level", "13")
            self.assertIn(65, cmap)
            self.assertNotIn(66, cmap)  # 파일을 주면 그 파일의 글자만 듭니다
            # 고른 단계(13세그먼트)로 그려집니다: 파이썬에서 그 단계로 만든 것과 같은 윤곽이고, 가장 세밀한 단계와는 다릅니다.
            self.assertEqual(coarse, contours_of(font.build_font(ascii=sample_ascii(level=0)), "ascii0041"))
            self.assertEqual(len(coarse), 3)
            _, fine, fine_version, fine_id = made_with("--ascii", str(source))
            self.assertEqual(fine, contours_of(font.build_font(ascii=sample_ascii()), "ascii0041"))
            self.assertEqual(len(fine), 4)
            # 버전 문자열이 글리프의 출처(세그먼트의 수 · 파일의 해시 앞자리)를 가리킵니다: 단계가 다르면, ASCII가 없으면 다릅니다.
            digest = hashlib.sha256(source.read_bytes()).hexdigest()[:8]
            self.assertTrue(coarse_version.endswith(f"; ascii13+2 {digest}"), coarse_version)
            self.assertTrue(fine_version.endswith(f"; ascii16+2 {digest}"), fine_version)
            self.assertTrue(made_with("--ascii", str(source), "--ascii-no-extra")[2].endswith(f"; ascii16-noextra {digest}"))
            cmap, none, bare_version, bare_id = made_with("--no-ascii")
            self.assertIsNone(none)
            self.assertNotIn("ascii", bare_version)
            self.assertEqual(len({bare_version, coarse_version, fine_version}), 3)
            self.assertEqual(len({bare_id, coarse_id, fine_id}), 3)  # 고유 이름도 서로 다릅니다
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["font", "--ascii", str(source), "--ascii-level", "15", "--out", directory]), 2)
                self.assertEqual(main(["font", "--ascii", str(Path(directory) / "none.json"), "--out", directory]), 2)
            self.assertIn("15세그먼트", err.getvalue())

    def test_command_line_built_in_table(self):
        def run(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                return main(["font", *argv]), out.getvalue()

        with tempfile.TemporaryDirectory() as directory:
            made = Path(directory) / "Han13Seg-Regular.ttf"
            # 단계를 세그먼트의 수로 고릅니다. 파이썬에서 고른 것과 같은 파일이 나옵니다.
            for count in (13, 16):
                self.assertEqual(run("--ascii-level", str(count), "--out", directory)[0], 0)
                expected = io.BytesIO()
                font.build_font(ascii=font.AsciiGlyphs.builtin(count)).save(expected)
                self.assertEqual(made.read_bytes(), expected.getvalue(), count)
            # 넣지 않기
            self.assertEqual(run("--no-ascii", "--out", directory)[0], 0)
            self.assertEqual(set(TTFont(made).getBestCmap()), set(built_hangul().getBestCmap()))
            # 없는 단계 · 함께 쓸 수 없는 선택지
            before = made.read_bytes()
            code, message = run("--ascii-level", "15", "--out", directory)
            self.assertEqual(code, 2)
            self.assertIn("15세그먼트", message)
            self.assertIn("13 · 14 · 16", message)
            for extra in (("--ascii-level", "13"), ("--ascii", "glyphs.json"), ("--ascii-no-extra",)):
                code, message = run("--no-ascii", *extra, "--out", directory)
                self.assertEqual(code, 2, extra)
                self.assertIn("--no-ascii", message)
            self.assertEqual(made.read_bytes(), before)  # 거절한 뒤에는 아무것도 쓰지 않습니다

    def test_command_line_without_extras(self):
        from .test_segsystem import with_shapes_for_no_extra

        def run(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                return main(["font", *argv]), out.getvalue()

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "glyphs.json"
            source.write_text(json.dumps(with_shapes_for_no_extra()), encoding="utf-8")
            made = Path(directory) / "Han13Seg-Regular.ttf"
            code, message = run("--ascii", str(source), "--ascii-no-extra", "--out", directory)
            self.assertEqual(code, 0)
            self.assertIn("빈 칸으로 들어간 글자가 있습니다: , x", message)  # 만들기는 하고, 알려 줍니다
            ttf = TTFont(made)
            self.assertEqual(len(ttf.getGlyphOrder()), len(font.glyph_order(ascii=None)) + 4)
            # 추가 묶음을 켠 채로는 알릴 것이 없습니다.
            code, message = run("--ascii", str(source), "--out", directory)
            self.assertEqual(code, 0)
            self.assertNotIn("알림", message)
            self.assertEqual(len(TTFont(made).getGlyphOrder()), len(font.glyph_order(ascii=None)) + 7)  # 글자 넷 · 붙은 모양 둘 · 자리를 내준 빈 칸
            # 패키지에 든 표에서도 고를 수 있습니다. 파이썬에서 고른 것과 같은 파일입니다.
            self.assertEqual(run("--ascii-no-extra", "--ascii-level", "13", "--out", directory)[0], 0)
            expected = io.BytesIO()
            font.build_font(ascii=font.AsciiGlyphs.builtin(13, extras=False)).save(expected)
            self.assertEqual(made.read_bytes(), expected.getvalue())
            self.assertEqual(run("--ascii-no-extra", "--out", directory)[0], 0)
            expected = io.BytesIO()
            font.build_font(ascii=font.AsciiGlyphs.builtin(extras=False)).save(expected)
            self.assertEqual(made.read_bytes(), expected.getvalue())

    def test_command_line_refuses_files_it_cannot_use_with_a_message(self):
        from .test_segsystem import sample

        def run(data, *extra):
            with tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "glyphs.json"
                source.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = main(["font", "--ascii", str(source), *extra, "--out", directory])
                return code, out.getvalue(), sorted(p.suffix for p in Path(directory).iterdir())

        # 어미 이름이 목록인 파일 · 터무니없이 큰 수가 든 파일: 안내문과 함께 끝나야 합니다(파이썬 오류가 아니라).
        bad_parent = sample()
        next(item for item in bad_parent["system"]["segments"] if item["id"] == "A1")["parent"] = ["A"]
        huge = json.dumps(sample()).replace('"weight": 0.6', '"weight": 1' + "0" * 400)
        self.assertIn("0" * 400, huge)
        for data in (bad_parent, huge, "{", sample(format="other")):
            code, message, files = run(data)
            self.assertEqual(code, 2)
            self.assertIn("ASCII 글리프를 쓸 수 없습니다", message)
            self.assertEqual(files, [".json"])
        # 세그먼트의 수가 같은 단계가 둘이면(추가 묶음만 다른 단계) 수로는 고를 수 없습니다.
        twice = sample()
        twice["system"]["levels"] = 4
        twice["system"]["segments"].append({"id": "CL", "kind": "dot", "at": [108, 60], "weight": 0.6, "extra": True, "from": 3})
        twice["glyphs"].append({"char": ":", "code": 58, "atoms": ["CL", "DP"]})
        code, message, files = run(twice, "--ascii-level", "16")
        self.assertEqual(code, 2)
        self.assertIn("16+2, 16+3", message)
        self.assertEqual(files, [".json"])
        code, _, files = run(twice)  # 고르지 않으면 가장 세밀한 단계로 만들어집니다
        self.assertEqual((code, files), (0, [".json", ".ttf", ".woff2"]))
        self.assertEqual(run(twice, "--ascii-level", "14")[0], 0)


def shape_with(ttf, order, text):
    """폰트 하나로 글을 셰이핑합니다. (글리프 이름, 나아가는 폭)의 열을 돌려줍니다."""
    data = io.BytesIO()
    ttf.save(data)
    hb_font = hb.Font(hb.Face(data.getvalue()))

    def run(line):
        if not line:  # 빈 글에는 셰이핑할 것이 없습니다
            return []
        buffer = hb.Buffer()
        buffer.add_str(line)
        buffer.guess_segment_properties()
        hb.shape(hb_font, buffer, {})
        return [(order[info.codepoint], position.x_advance) for info, position in zip(buffer.glyph_infos, buffer.glyph_positions)]

    return run(text) if isinstance(text, str) else [run(line) for line in text]


# 시험용 글리프(A · 마침표 · 쉼표 · x)로 쓸 수 있는 글자만 든 문장들. x는 마침표의 점을 스스로 켭니다.
OUTSIDE = chr(0xE9)  # 폰트에 없는 글자 (é). 붙을 칸이 아닙니다
ATTACH_TEXTS = [
    "A.", "A...", ".A", "A.,", "A,.", "x.", "x,", ". .", "A. x.", " .", " ,", "..", ",,", ".,", ",.", "x", "", "A" + NBSP + ",",
    "가.", "가,.", "값.", "ㅋ.,", "A가.", "가A.", ".가", "x가.", "가 . ,", "A.A.A,", "xx..", ",x,",
    " .A", "A .", "  .", " ..", "A. .", "x ,", " , .", "가  ,", NBSP + ".", "." + NBSP + NBSP + ",",
    chr(0x1100) + chr(0x1160) + ".,", chr(0x115F) + chr(0x1161) + ".", chr(0x3000) + ".", " " + chr(0x1160) + ".", OUTSIDE + chr(0x1160) + ".", chr(0x1160) + ".",
    OUTSIDE + ".", "A" + OUTSIDE + ",", OUTSIDE + " .", " " + OUTSIDE + ".", "가" + OUTSIDE + ".,", OUTSIDE + OUTSIDE + ".",
]  # fmt: skip


# 지어낸 글리프 한 벌 더: 마침표는 점만, 쉼표는 꼬리만 켭니다(둘은 세그먼트를 나눠 갖지 않습니다). 작은따옴표는 둘 다 켭니다 —
# 마침표 · 쉼표가 아닌 "추가 묶음만 켠 글자"입니다. 실제 글자의 모양이 아닙니다.
MARK_GLYPHS = [
    {"char": "A", "code": 65, "atoms": ["A1", "A2", "B", "G1"]},
    {"char": "5", "code": 53, "atoms": ["F", "D1"]},
    {"char": "x", "code": 120, "atoms": ["H", "M", "DP"]},
    {"char": ".", "code": 46, "atoms": ["DP"]},
    {"char": ",", "code": 44, "atoms": ["CM"]},
    {"char": "'", "code": 39, "atoms": ["CM", "DP"]},
]


def mark_texts() -> list[str]:
    rng = random.Random(27)
    pool = ["A", "5", "x", ".", ",", "'", ".", ",", "'", " ", " ", "가", OUTSIDE]
    return ["".join(rng.choice(pool) for _ in range(rng.randint(1, 9))) for _ in range(300)]


def made_up_ascii(glyphs, level=None, extras=True):
    """지어낸 글리프를 처음 세그먼트 체계에 놓은 것."""
    from han13seg import segsystem

    from .test_segsystem import sample

    return font.AsciiGlyphs(segsystem.parse(sample(glyphs=glyphs)), level, extras=extras)


def preview_cells(text: str, ascii_set) -> list[list]:
    """`font.glyph_names_for`가 푼 것을 작업대의 미리보기가 내는 칸의 꼴로 옮깁니다: [종류, 글자, 붙은 세그먼트]."""
    level, laid = ascii_set.resolved_level, []
    for name in font.glyph_names_for(text, ascii=ascii_set):
        if name.startswith("attached"):
            laid[-1][2] = font._ascii_shown(ascii_set)[int(name[len("attached") :], 16)]
        elif name in (font.SPACE_GONE_GLYPH, font.FILLER_GLYPH):
            continue  # 채움 문자, 그리고 자리를 내준 빈 칸: 미리보기에서도 칸이 없습니다(뒤의 글자가 그 자리에 놓입니다)
        elif name == ".notdef":
            laid.append(["unknown", None, []])  # 폰트에 없는 글자: 미리보기에서도 붙을 칸이 아닙니다
        elif name in ("space", font.WIDE_SPACE_GLYPH):
            laid.append(["blank", None, []])
        elif name.startswith("cell"):
            laid.append(["hangul", chr(int(name[len("cell") :], 16)), []])
        else:
            laid.append(["ascii", int(name[len("ascii") :], 16), []])
    return laid


def widthless(name: str) -> bool:
    """폭이 없는 글리프: 앞 칸에 붙은 모양과, 마침표 · 쉼표에 자리를 내준 빈 칸, 채움 문자."""
    return name.startswith("attached") or name in (font.SPACE_GONE_GLYPH, font.FILLER_GLYPH)


def cmap_names(ttf) -> set[str]:
    return set(ttf.getBestCmap().values())


def attach_texts() -> list[str]:
    rng = random.Random(1302)
    pool = ["A", "x", ".", ",", ".", ",", " ", chr(0x3000), chr(0x3164), "가", "ㅋ", chr(0x1100) + chr(0x1160), chr(0x115F), OUTSIDE]
    return ATTACH_TEXTS + ["".join(rng.choice(pool) for _ in range(rng.randint(1, 9))) for _ in range(400)]


@unittest.skipUnless(font and hb, "폰트 도구 또는 uharfbuzz가 없습니다")
class AsciiShapingTest(unittest.TestCase):
    """마침표 · 쉼표처럼 추가(+) 묶음만 켠 글자가 앞 칸에 붙는 규칙. 시험용으로 지어낸 글리프를 씁니다."""

    @classmethod
    def setUpClass(cls):
        cls.ascii_set = sample_ascii()
        cls.order = font.glyph_order(ascii=cls.ascii_set)
        cls.ttf = font.build_font(ascii=cls.ascii_set)
        cls.advance = font.SegmentStyle().advance

    def names(self, text):
        return [name for name, _ in shape_with(self.ttf, self.order, text)]

    def test_marks_attach_and_hangul_still_decomposes(self):
        advance = self.advance
        shaped = shape_with(self.ttf, self.order, "A.x, " + chr(0xAC00))
        self.assertEqual(shaped, [
            ("ascii0041", advance), ("attached002E", 0),  # A 뒤의 마침표는 A의 칸에 붙습니다
            ("ascii0078", advance), ("ascii002C", advance),  # x는 그 점을 이미 켜고 있어서, 쉼표는 제 칸을 가집니다
            ("space", advance),
            (font.cell_glyph_name(jamo.CHOSEONG[0]), advance), (font.cell_glyph_name(jamo.JUNGSEONG[0]), advance),
        ])  # fmt: skip

    def test_a_mark_takes_its_own_cell_when_it_cannot_attach(self):
        dot, comma, own_dot, own_comma, gone = "attached002E", "attached002C", "ascii002E", "ascii002C", font.SPACE_GONE_GLYPH
        ga = [font.cell_glyph_name(jamo.CHOSEONG[0]), font.cell_glyph_name(jamo.JUNGSEONG[0])]
        for text, expected in {
            "A.": ["ascii0041", dot],
            "A...": ["ascii0041", dot, own_dot, own_dot],  # 한 칸에는 하나만 붙고, 같은 점을 켠 칸에는 붙지 않습니다
            ".A": [own_dot, "ascii0041"],  # 줄의 처음: 붙을 칸이 없습니다
            "A.,": ["ascii0041", dot, own_comma],
            "A,.": ["ascii0041", comma, own_dot],
            "x.": ["ascii0078", own_dot],
            # 빈 칸 바로 뒤에서는 그 빈 칸의 자리에 놓입니다: 빈 칸은 폭이 없어지고, 글자가 제 칸을 가집니다.
            # (폭 없는 모양으로 빈 칸에 붙이지 않는 까닭: 브라우저가 줄의 처음 · 끝에서 공백을 없애면 줄 밖에 그려집니다)
            " .": [gone, own_dot],
            ". .": [own_dot, gone, own_dot],
            "A .": ["ascii0041", gone, own_dot],
            "가 ,": [*ga, gone, own_comma],
            "  .": ["space", gone, own_dot],  # 바로 앞의 빈 칸 하나만
            " ..": [gone, own_dot, own_dot],  # 그 칸은 이미 그 점을 켜고 있습니다
            "A. .": ["ascii0041", dot, gone, own_dot],
            "A . x": ["ascii0041", gone, own_dot, "space", "ascii0078"],
            "..": [own_dot, own_dot],
            "가.": [*ga, dot],  # 한글의 칸에도 붙습니다
            "가,.": [*ga, comma, own_dot],
            "A" + NBSP + ",": ["ascii0041", gone, own_comma],  # 줄바꿈 없는 공백도 빈 칸입니다
        }.items():
            self.assertEqual(self.names(text), expected, text)

    def test_a_mark_does_not_attach_across_an_invisible_character(self):
        # 텍스트 엔진은 보이지 않는 서식 문자(소프트 하이픈 · 폭 없는 공백 · 결합 표시 등)를 문맥에서 건너뜁니다. 건너뛰어 붙이면,
        # 그 자리에서 줄이 바뀔 때 줄의 처음에 폭 없는 글자가 남는 브라우저가 있습니다. 그런 글자 뒤에서는 붙지 않습니다.
        own_dot, own_comma = ("ascii002E", self.advance), ("ascii002C", self.advance)
        for code in (0xAD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x034F, 0xFE0F):
            hidden = chr(code)
            for host in ("A", "가"):
                shaped = shape_with(self.ttf, self.order, host + hidden + ".")
                self.assertEqual(shaped[-1], own_dot, (host, hex(code)))
                self.assertEqual(shaped[-2][1], 0, (host, hex(code)))  # 그 글자 자체는 엔진이 폭 없이 숨깁니다
            self.assertEqual(shape_with(self.ttf, self.order, "A" + hidden + ",")[-1], own_comma, hex(code))
            # 빈 칸과 마침표 사이에 있을 때: 빈 칸은 자리를 내주지 않습니다(둘 다 제 칸).
            self.assertEqual([item for item in shape_with(self.ttf, self.order, " " + hidden + ".") if item[1]], [("space", self.advance), own_dot], hex(code))
            self.assertEqual([item for item in shape_with(self.ttf, self.order, chr(0x3000) + hidden + ".") if item[1]], [(font.WIDE_SPACE_GLYPH, self.advance), own_dot], hex(code))
        # 폰트에 없는 보통의 글자 뒤에서도 붙지 않습니다. Python의 규칙과 같습니다.
        for text in (OUTSIDE + ".", "A" + OUTSIDE + ".", chr(0x4E2D) + ",", OUTSIDE + " ."):
            names = [name for name, _ in shape_with(self.ttf, self.order, text)]
            self.assertEqual(names, font.glyph_names_for(text, ascii=self.ascii_set), text)
            self.assertFalse(any(name.startswith("attached") for name in names), text)
        self.assertEqual(font.glyph_names_for(OUTSIDE + " .", ascii=self.ascii_set), [".notdef", font.SPACE_GONE_GLYPH, "ascii002E"])
        self.assertEqual(font.glyph_names_for(" " + OUTSIDE + ".", ascii=self.ascii_set), ["space", ".notdef", "ascii002E"])

    def test_other_marks_follow_the_same_rule(self):
        # 마침표 · 쉼표만이 아닙니다: 추가 묶음만 켠 글자는 무엇이든 같은 규칙을 따릅니다. 그리고 제 칸을 가진 그런 글자에도,
        # 세그먼트가 겹치지 않으면 다음 것이 붙습니다. 글리프는 지어낸 것입니다(마침표는 점만, 쉼표는 꼬리만, 작은따옴표는 둘 다).
        marks = made_up_ascii(MARK_GLYPHS)
        order, ttf = font.glyph_order(ascii=marks), font.build_font(ascii=marks)
        gone = font.SPACE_GONE_GLYPH
        for text, expected in {
            " '5": [gone, "ascii0027", "ascii0035"],  # 빈 칸은 마침표 · 쉼표가 아닌 글자에도 자리를 내줍니다
            " .,": [gone, "ascii002E", "attached002C"],  # 빈 칸의 자리에 놓인 글자에도 붙습니다
            ".,": ["ascii002E", "attached002C"],  # 제 칸을 가진 마침표에 쉼표가 붙습니다
            ",.": ["ascii002C", "attached002E"],
            ".'": ["ascii002E", "ascii0027"],  # 같은 점을 켜는 글자는 붙지 않습니다
            "',": ["ascii0027", "ascii002C"],
            "A'": ["ascii0041", "attached0027"],
            "x,": ["ascii0078", "attached002C"],  # x는 점만 켜고 있습니다
            "x'": ["ascii0078", "ascii0027"],
            "A.,": ["ascii0041", "attached002E", "ascii002C"],  # 한 칸에는 하나만 붙습니다
            "A.,.": ["ascii0041", "attached002E", "ascii002C", "attached002E"],
            "5 ,'": ["ascii0035", gone, "ascii002C", "ascii0027"],
        }.items():
            self.assertEqual([name for name, _ in shape_with(ttf, order, text)], expected, text)
            self.assertEqual(font.glyph_names_for(text, ascii=marks), expected, text)
        texts = mark_texts()
        seen = set()
        for text, shaped in zip(texts, shape_with(ttf, order, texts)):
            names = [name for name, _ in shaped]
            self.assertEqual(names, font.glyph_names_for(text, ascii=marks), text)
            self.assertEqual([width for _, width in shaped], [0 if widthless(name) else self.advance for name in names], text)
            seen.update(name for name in names if name.startswith("attached"))
        self.assertEqual(seen, {"attached0027", "attached002C", "attached002E"})

    def test_the_font_follows_the_rule_written_in_python(self):
        texts = attach_texts()
        for text, shaped in zip(texts, shape_with(self.ttf, self.order, texts)):
            names = [name for name, _ in shaped]
            self.assertEqual(names, font.glyph_names_for(text, ascii=self.ascii_set), text)
            # 폭: 붙은 모양만 폭이 없고, 나머지는 칸 하나씩입니다.
            self.assertEqual([width for _, width in shaped], [0 if widthless(name) else self.advance for name in names], text)
        attached = sum(name.startswith("attached") for text in texts for name in font.glyph_names_for(text, ascii=self.ascii_set))
        own = sum(name in ("ascii002E", "ascii002C") for text in texts for name in font.glyph_names_for(text, ascii=self.ascii_set))
        merged = sum(name == font.SPACE_GONE_GLYPH for text in texts for name in font.glyph_names_for(text, ascii=self.ascii_set))
        self.assertGreater(attached, 150)  # 세 가지 경우가 모두 넉넉히 들어 있습니다
        self.assertGreater(own, 200)
        self.assertGreater(merged, 50)

    @unittest.skipUnless(NODE, "Node.js가 없습니다")
    def test_the_lab_preview_lays_the_same_cells(self):
        # 세그먼트 작업대의 미리보기(JavaScript)가 같은 글리프 · 같은 문장을 푼 칸과 맞춰 봅니다.
        from .test_segsystem import sample

        # 글리프 두 벌 × 단계 × 추가 묶음. (가장 세밀한 단계에서만 견주면, 거친 단계에서만 틀리는 미리보기를 놓칩니다)
        first, texts, others = sample()["glyphs"], attach_texts(), mark_texts()
        sets = [
            (first, texts, 2, True), (first, texts, 1, True), (first, texts, 0, True), (first, texts, 2, False),
            (MARK_GLYPHS, others, 2, True), (MARK_GLYPHS, others, 0, True), (MARK_GLYPHS, others, 1, False),
            # 마침표 · 쉼표에 추가 묶음의 조각과 다른 조각이 섞인 것
            ([{**item, "atoms": ["E", *item["atoms"]]} if item["char"] in ".," else item for item in first], texts, 2, True),
        ]  # fmt: skip
        asked = [
            {"glyphs": [{"code": item["code"], "atoms": item["atoms"]} for item in glyphs], "texts": lines, "level": level, "extra": extras}
            for glyphs, lines, level, extras in sets
        ]
        with tempfile.TemporaryDirectory() as directory:
            cases = Path(directory) / "cases.json"
            cases.write_text(json.dumps({"attach": asked}), encoding="utf-8")
            run = subprocess.run([NODE, str(LAB_CHECK), str(LAB_PAGE), str(LAB_CORE), str(cases)], capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        laid = json.loads(run.stdout)["facts"]["attach"]
        self.assertEqual(len(laid), len(sets))
        for (glyphs, lines, level, extras), theirs in zip(sets, laid):
            ascii_set = made_up_ascii(glyphs, level, extras)
            self.assertEqual(len(theirs), len(lines))
            attached = 0
            for text, cells_there in zip(lines, theirs):
                self.assertEqual(preview_cells(text, ascii_set), cells_there, (text, level, extras))
                attached += sum(1 for cell in cells_there if cell[2])
            # 추가 묶음을 켠 구성에서는 붙는 경우가 넉넉히 들어 있고, 끈 구성에서는 붙는 것이 없습니다.
            self.assertTrue(attached > 100 if extras else attached == 0, (level, extras, attached))
        self.assertEqual(made_up_ascii(first), self.ascii_set)  # 첫 묶음은 이 시험의 폰트와 같은 글리프입니다

    def test_without_ccmp_every_mark_keeps_its_own_cell(self):
        data = io.BytesIO()
        self.ttf.save(data)
        buffer = hb.Buffer()
        buffer.add_str("A.,")
        buffer.guess_segment_properties()
        hb.shape(hb.Font(hb.Face(data.getvalue())), buffer, {"ccmp": False})
        self.assertEqual([self.order[info.codepoint] for info in buffer.glyph_infos], ["ascii0041", "ascii002E", "ascii002C"])
        self.assertEqual({position.x_advance for position in buffer.glyph_positions}, {self.advance})

    def test_ghost_font_puts_the_faint_layer_before_every_cell_but_not_before_attached_marks(self):
        ttf = font.build_font(ghost=font.GhostLayer(), ascii=self.ascii_set)
        order = font.glyph_order(ghost=True, ascii=self.ascii_set)
        texts = attach_texts()[:120]
        for text, shaped in zip(texts, shape_with(ttf, order, texts)):
            expected, cells_count = [], 0
            for name in font.glyph_names_for(text, ascii=self.ascii_set):
                if name in ("space", font.WIDE_SPACE_GLYPH, ".notdef") or widthless(name):  # 빈 칸 · 폰트에 없는 글자 · 폭 없는 것 앞에는 놓이지 않습니다
                    expected.append(name)
                elif name.startswith("ascii"):  # 제 칸을 가진 마침표 · 쉼표도 칸입니다
                    expected += [font.ASCII_UNDER_GLYPH, name]
                else:
                    expected += [font.UNDER_GLYPH, name]
                cells_count += not widthless(name)
            self.assertEqual([name for name, _ in shaped], expected, text)
            self.assertEqual(sum(width for _, width in shaped), cells_count * self.advance, text)
        shaped = [name for name, _ in shape_with(ttf, order, "A.x" + chr(0xAC00))]
        self.assertEqual(shaped, [
            font.ASCII_UNDER_GLYPH, "ascii0041", "attached002E", font.ASCII_UNDER_GLYPH, "ascii0078",
            font.UNDER_GLYPH, font.cell_glyph_name(jamo.CHOSEONG[0]), font.UNDER_GLYPH, font.cell_glyph_name(jamo.JUNGSEONG[0]),
        ])  # fmt: skip


@unittest.skipUnless(font and hb, "폰트 도구 또는 uharfbuzz가 없습니다")
class DefaultAsciiShapingTest(unittest.TestCase):
    """기본 구성의 폰트(패키지에 든 ASCII 16세그먼트)로 한글과 ASCII가 섞인 글을 셰이핑합니다."""

    @classmethod
    def setUpClass(cls):
        cls.order = font.glyph_order()
        cls.ttf = TTFont(built()[0]["ttf"])
        cls.ttf.setGlyphOrder(cls.order)
        cls.advance = font.SegmentStyle().advance

    def texts(self) -> list[str]:
        rng = random.Random(1303)
        letters = [chr(code) for code in ascii_codes()]
        marks = [chr(code) for code in attaching_codes()]
        pool = letters + marks * 12 + [" "] * 12 + SYLLABLES[::211] + COMPAT[:10]
        fixed = ["".join(letters), "".join(marks) * 3, " ".join(letters), "".join(char + mark for char in letters for mark in marks)]
        return fixed + ["".join(rng.choice(pool) for _ in range(rng.randint(1, 16))) for _ in range(600)]

    def test_mixed_text_gives_the_expected_glyphs_and_widths(self):
        texts = self.texts()
        attached = 0
        for text, shaped in zip(texts, shape_with(self.ttf, self.order, texts)):
            names = [name for name, _ in shaped]
            self.assertEqual(names, font.glyph_names_for(text), text)
            self.assertEqual([width for _, width in shaped], [0 if widthless(name) else self.advance for name in names], text)
            attached += sum(name.startswith("attached") for name in names)
        self.assertGreater(attached, 300)

    def test_every_ascii_character_has_a_cell_of_its_own_at_the_start_of_a_line(self):
        for code in ascii_codes():
            self.assertEqual(shape_with(self.ttf, self.order, chr(code)), [(font.ascii_glyph_name(code), self.advance)], code)

    def test_marks_attach_after_cells_that_do_not_light_them(self):
        table = asciitable.table()
        for mark in attaching_codes():
            lit = set(table.shown(mark))
            for host in ascii_codes():
                expected = font.ascii_glyph_name(mark) if lit & set(table.shown(host)) else font.attached_glyph_name(mark)
                names = [name for name, _ in shape_with(self.ttf, self.order, chr(host) + chr(mark))]
                self.assertEqual(names, [font.ascii_glyph_name(host), expected], (host, mark))
            for host in ("가", "ㅋ"):
                self.assertEqual(shape_with(self.ttf, self.order, host + chr(mark))[-1], (font.attached_glyph_name(mark), 0), (host, mark))
            for blank in (" ", NBSP):  # 빈 칸 바로 뒤: 빈 칸의 폭이 없어지고, 글자가 제 칸을 가집니다 (보이는 것은 "빈 칸의 점")
                merged = [(font.SPACE_GONE_GLYPH, 0), (font.ascii_glyph_name(mark), self.advance)]
                self.assertEqual(shape_with(self.ttf, self.order, "A" + blank + chr(mark))[-2:], merged, (blank, mark))
                self.assertEqual(shape_with(self.ttf, self.order, blank + chr(mark)), merged, (blank, mark))
                self.assertEqual(shape_with(self.ttf, self.order, "가" + blank + blank + chr(mark))[-3:], [("space", self.advance), *merged], (blank, mark))
            # 마침표 · 쉼표가 아닌 글자 앞의 빈 칸은 그대로입니다.
            self.assertEqual(shape_with(self.ttf, self.order, " A"), [("space", self.advance), (font.ascii_glyph_name(65), self.advance)])

    def test_the_ghost_font_shapes_the_same_cells(self):
        paths, ghost = built_ghost()
        order = font.glyph_order(ghost=True)
        texts = self.texts()[:150]
        for text, shaped in zip(texts, shape_with(ghost, order, texts)):
            expected = []
            for name in font.glyph_names_for(text):
                if name == "space" or widthless(name):
                    expected.append(name)
                else:
                    expected += [font.ASCII_UNDER_GLYPH if name.startswith("ascii") else font.UNDER_GLYPH, name]
            self.assertEqual([name for name, _ in shaped], expected, text)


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
        self.assertEqual(self.names(chr(0xE9) + chr(0x4E00)), [".notdef", ".notdef"])


if __name__ == "__main__":
    unittest.main()
