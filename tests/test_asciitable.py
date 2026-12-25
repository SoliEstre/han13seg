"""패키지에 든 ASCII 글리프 표(`han13seg.asciitable`)와 그 생성 스크립트의 테스트.

외부 패키지가 필요 없습니다. 글리프의 값을 여기에 옮겨 적지 않습니다 — 기대값은 정본 파일을
다시 읽어 얻고, 생성 스크립트는 시험용으로 지어낸 글리프로 시험합니다.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from han13seg import _ascii_table, asciitable, segsystem

from . import ROOT
from .test_segsystem import sample, with_shapes_for_no_extra

ASCII_FILES = {count: ROOT / "spec" / "glyphs" / f"ascii-{count}seg-glyphs.json" for count in (13, 14, 16)}
TOOL = ROOT / "tools" / "gen_ascii_table.py"
EXPORTED_AT = "2026-01-02T03:04:05.000Z"


def load_generator():
    spec = importlib.util.spec_from_file_location("gen_ascii_table", TOOL)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    return generator


class TableTest(unittest.TestCase):
    def test_counts_and_default(self):
        self.assertEqual(asciitable.SEGMENT_COUNTS, (13, 14, 16))
        self.assertEqual(asciitable.DEFAULT_SEGMENTS, 16)  # 한글과 구분되도록 가장 잘게 나눈 단계가 기본입니다
        self.assertEqual(asciitable.table(), asciitable.table(asciitable.DEFAULT_SEGMENTS))
        for name in asciitable.__all__:
            self.assertTrue(hasattr(asciitable, name), name)

    def test_each_table_is_drawn_at_the_level_with_that_many_segments(self):
        for count in asciitable.SEGMENT_COUNTS:
            table = asciitable.table(count)
            system = table.glyphs.system
            self.assertEqual(table.segments, count)
            self.assertEqual(len(system.frontier(table.level, extra=False)), count)
            self.assertEqual(system.counts()[table.level][0], count)
            self.assertTrue(table.glyphs.glyphs, count)
            for code, atoms in table.glyphs.glyphs.items():
                self.assertTrue(segsystem.FIRST_CODE <= code <= segsystem.LAST_CODE, code)
                self.assertTrue(atoms, code)
                self.assertTrue(table.shown(code), code)  # 정해진 글자는 그 단계에서도 무언가 켜집니다 (규칙 any)

    def test_shown_is_the_reading_at_the_table_level(self):
        for count in asciitable.SEGMENT_COUNTS:
            table = asciitable.table(count)
            visible = {item.id for item in table.glyphs.system.frontier(table.level)}
            plain = {item.id for item in table.glyphs.system.frontier(table.level, extra=False)}
            for code in table.glyphs.glyphs:
                self.assertEqual(table.shown(code), table.glyphs.shown(code, table.level))
                self.assertLessEqual(set(table.shown(code)), visible)
                self.assertLessEqual(set(table.shown(code, extra=False)), plain)
            self.assertEqual(table.shown(0x20), [])  # 공백은 표에 없습니다. 언제나 빈 칸입니다

    def test_tables_are_shared_and_read_only(self):
        table = asciitable.table(13)
        self.assertIs(asciitable.table(13), table)
        code = next(iter(table.glyphs.glyphs))
        with self.assertRaises(TypeError):
            table.glyphs.glyphs[code] = ()
        with self.assertRaises(AttributeError):
            table.level = 5

    def test_provenance_is_kept(self):
        for count in asciitable.SEGMENT_COUNTS:
            table = asciitable.table(count)
            self.assertRegex(table.sha256, r"^[0-9a-f]{64}$")
            self.assertEqual(table.source, f"spec/glyphs/ascii-{count}seg-glyphs.json")
            self.assertRegex(table.exported_at, r"^\d{4}-\d{2}-\d{2}T")

    def test_unknown_counts_are_refused(self):
        for value in (15, 0, -13, "16", 16.0, True, None):
            with self.assertRaises(ValueError, msg=repr(value)):
                asciitable.table(value)

    def test_an_entry_that_does_not_fit_its_count_is_refused(self):
        entry = dict(_ascii_table.TABLES[13])
        for level in (1, 9, -1, True, "0"):
            with self.assertRaises(ValueError, msg=repr(level)):
                asciitable._build(13, {**entry, "level": level})
        with self.assertRaises(ValueError):
            asciitable._build(16, entry)


@unittest.skipUnless(all(path.exists() for path in ASCII_FILES.values()), "ASCII 글리프의 정본이 없습니다")
class GeneratedTableTest(unittest.TestCase):
    """커밋된 생성물이 정본과 같은지. 다르면 `python tools/gen_ascii_table.py`를 돌립니다."""

    def test_generator_reads_the_canonical_files(self):
        self.assertEqual(load_generator().SOURCES, ASCII_FILES)

    def test_source_hashes_match_the_canonical_files(self):
        for count, path in ASCII_FILES.items():
            self.assertEqual(asciitable.table(count).sha256, hashlib.sha256(path.read_bytes()).hexdigest(), count)

    def test_generated_file_is_up_to_date(self):
        generator = load_generator()
        self.assertEqual(generator.TARGET.read_text(encoding="utf-8"), generator.render())

    def test_tables_equal_the_canonical_files(self):
        for count, path in ASCII_FILES.items():
            table, loaded = asciitable.table(count), segsystem.load(path)
            self.assertEqual(table.glyphs, loaded, count)
            self.assertEqual(table.exported_at, json.loads(path.read_text(encoding="utf-8"))["exportedAt"])

    def test_tables_reproduce_what_the_tool_computed(self):
        # 파일에는 작업대가 단계마다 계산해 둔 표가 함께 들어 있습니다. 그 가운데 이 파일의 단계의 것과 같아야 합니다.
        for count, path in ASCII_FILES.items():
            table = asciitable.table(count)
            checked = 0
            for computed in json.loads(path.read_text(encoding="utf-8"))["tables"]:
                if computed["level"] != table.level:
                    continue
                visible = [item.id for item in table.glyphs.system.frontier(table.level, extra=computed["extra"])]
                self.assertEqual(visible, computed["segments"], (count, computed["extra"]))
                if not computed["extra"]:
                    self.assertEqual(len(visible), count)
                for row in computed["glyphs"]:
                    self.assertEqual(table.shown(row["code"], extra=computed["extra"]), row["segments"], (count, row["char"]))
                    checked += 1
            self.assertGreaterEqual(checked, len(table.glyphs.glyphs), count)

    def test_the_tool_runs_without_the_package(self):
        # 생성물이 없거나 깨져 있어도 돌 수 있도록, 스크립트는 패키지를 가져오지 않습니다.
        # (출력의 인코딩은 환경마다 달라서 풀어 읽지 않습니다.)
        run = subprocess.run([sys.executable, "-I", str(TOOL), "--check"], capture_output=True, timeout=120)
        self.assertEqual(run.returncode, 0, (run.stdout + run.stderr)[-400:])


def text_of(test, data) -> str:
    """그 정본으로 만든 표의 글."""
    return load_generator().render({17: test.source(data)})


class GeneratorTest(unittest.TestCase):
    """생성 스크립트 자체. 지어낸 글리프로 시험합니다."""

    def source(self, data, name: str = "glyphs.json") -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def tables(self, sources: dict) -> dict:
        namespace: dict = {}
        exec(load_generator().render(sources), namespace)
        return namespace["TABLES"]

    def test_output_is_a_module_the_package_can_read(self):
        data = sample(exportedAt=EXPORTED_AT)
        path = self.source(data)
        tables = self.tables({13: path, 16: path})
        self.assertEqual(sorted(tables), [13, 16])
        self.assertEqual((tables[13]["level"], tables[16]["level"]), (0, 2))
        for count in (13, 16):
            built = asciitable._build(count, tables[count])
            self.assertEqual(built.glyphs, segsystem.parse(data))
            self.assertEqual(built.sha256, hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual((built.exported_at, built.source), (EXPORTED_AT, "glyphs.json"))  # 레포 밖의 파일은 이름만 적습니다
        coarse, fine = asciitable._build(13, tables[13]), asciitable._build(16, tables[16])
        self.assertEqual(coarse.shown(65), ["A", "B", "G"])
        self.assertEqual(fine.shown(65), ["A1", "A2", "B", "G1"])
        self.assertEqual((coarse.shown(120), coarse.shown(120, extra=False)), (["H", "M", "DP"], ["H", "M"]))
        self.assertEqual(coarse.shown(48), [])  # 정의하지 않은 글자

    def test_shapes_for_no_extra_are_carried_into_the_table(self):
        data = dict(with_shapes_for_no_extra(), exportedAt=EXPORTED_AT)
        tables = self.tables({16: self.source(data), 13: self.source(sample(exportedAt=EXPORTED_AT))})
        self.assertEqual(tables[16]["noExtra"], {46: ["C", "F"], 120: []})
        self.assertEqual(tables[13]["noExtra"], {})  # 따로 정한 글자가 없어도 항목은 있습니다
        built = asciitable._build(16, tables[16])
        self.assertEqual(built.glyphs, segsystem.parse(data))
        self.assertEqual((built.shown(46), built.shown(46, extra=False)), (["DP"], ["C", "F"]))
        self.assertEqual((built.shown(120, extra=False), built.shown(44, extra=False)), ([], []))
        with self.assertRaises(TypeError):
            built.glyphs.no_extra[46] = ()

    def test_ranks_are_written_even_when_they_are_zero(self):
        # 순서가 모두 0인 정본: 표에 순서가 하나도 적히지 않으면, 읽을 때 "옛 파일"로 보고 처음 체계의 순서를 줍니다.
        data = sample(exportedAt=EXPORTED_AT)
        for item in data["system"]["segments"]:
            item["rank"] = 0
        parsed = segsystem.parse(data)
        self.assertFalse(any(item.rank for item in parsed.system.segments))
        generator = load_generator()
        text = generator.render({16: self.source(data)})
        self.assertEqual(text.count('"rank": 0'), len(parsed.system.segments))
        built = asciitable._build(16, self.tables({16: self.source(data)})[16])
        self.assertEqual(built.glyphs.system, parsed.system)
        self.assertFalse(any(item.rank for item in built.glyphs.system.segments))
        # 순서가 적힌 정본도 그대로입니다.
        ranked = asciitable._build(16, self.tables({16: self.source(sample(exportedAt=EXPORTED_AT))})[16])
        self.assertEqual(
            {item.id: item.rank for item in ranked.glyphs.system.segments if item.rank},
            # 처음 체계의 순서: 가운데 세로 1 · 가로를 나눈 조각 2 · 대각선 3, 그리고 점에 깎이는 쉼표의 꼬리 1
            {"I": 1, "L": 1, "CM": 1, **dict.fromkeys(["A1", "A2", "D1", "D2", "G1", "G2"], 2), **dict.fromkeys("HJKM", 3)},
        )

    def test_the_rule_and_a_split_at_the_first_level_survive(self):
        data = sample(exportedAt=EXPORTED_AT, rule="all")
        next(item for item in data["system"]["segments"] if item["id"] == "G")["split"] = 0  # 첫 단계부터 나뉜 세그먼트
        parsed = segsystem.parse(data)
        self.assertEqual([plain for plain, _ in parsed.system.counts()], [14, 14, 16])
        built = asciitable._build(16, self.tables({16: self.source(data)})[16])
        self.assertEqual(built.glyphs, parsed)
        self.assertEqual((built.glyphs.rule, built.glyphs.system.segment("G").split), ("all", 0))
        whole = asciitable._build(13, self.tables({13: self.source(sample(exportedAt=EXPORTED_AT, rule="all"))})[13])
        self.assertEqual(whole.shown(65), ["A", "B"])  # 규칙 all: 반쪽만 켠 가운데 가로는 꺼진 것

    def test_long_names_are_cut_by_characters(self):
        face = chr(0x1F600)
        for name, kept in (("가" * 70, "가" * 60), (face * 59 + "ab", face * 59 + "a")):
            data = sample(exportedAt=EXPORTED_AT)
            data["system"]["name"] = name
            self.assertEqual(self.tables({16: self.source(data)})[16]["system"]["name"], kept)

    def test_sources_are_read_the_way_the_reader_reads_them(self):
        generator = load_generator()
        text = json.dumps(sample(exportedAt=EXPORTED_AT))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        marked = Path(directory.name) / "bom.json"
        marked.write_bytes(bytes([0xEF, 0xBB, 0xBF]) + text.encode("utf-8"))  # 맨 앞에 BOM
        tables = self.tables({16: marked})
        self.assertEqual(tables[16]["sha256"], hashlib.sha256(marked.read_bytes()).hexdigest())  # 해시는 파일의 바이트 그대로
        self.assertEqual(asciitable._build(16, tables[16]).glyphs, segsystem.load(marked))
        # 표준 JSON에 없는 값 · 터무니없이 깊은 값은 판독 모듈과 똑같이 거절합니다.
        for bad in (text.replace('"rule"', '"x": NaN, "rule"'), text.replace('"rule"', '"x": -Infinity, "rule"'), "[" * 200000):
            with self.assertRaises(ValueError):
                generator.render({16: self.source(bad)})
            with self.assertRaises(ValueError):
                segsystem.load(self.source(bad))

    def test_every_detail_of_the_system_survives(self):
        data = sample(exportedAt=EXPORTED_AT)
        # 처음 체계에 없는 항목(늦게 나타나는 세그먼트 · 소수 좌표)도 그대로 옮겨져야 합니다.
        data["system"]["segments"].append({"id": "Z9", "kind": "dot", "at": [50.5, 90], "weight": 0.45, "rank": 3, "from": 1})
        data["system"]["segments"].append({"id": "Y", "kind": "bar", "line": [[30, 100.25], [70, 140]], "extra": True, "from": 2, "flat": "both", "half": ["L", "A2"], "aim": [50, 86.5], "slice": [[31, 100], [60, 140.25]]})
        parsed = segsystem.parse(data)
        self.assertEqual(parsed.system.counts(), [(13, 2), (15, 2), (17, 3)])
        built = asciitable._build(17, self.tables({17: self.source(data)})[17])
        self.assertEqual(built.glyphs.system, parsed.system)
        # 막대의 평평한 끝 세 가지(첫 끝 · 둘째 끝 · 양쪽)가 모두 그대로 옮겨집니다.
        flats = {item.id: item.flat for item in built.glyphs.system.frontier(2) if any(item.flat)}
        halves = {name + side: flat for name in "ADG" for side, flat in (("1", (False, True)), ("2", (True, False)))}
        self.assertEqual(flats, {**halves, "Y": (True, True)})
        self.assertEqual(built.level, 2)
        # 반씩 나누는 상대도 그대로 옮겨집니다(적은 세그먼트에만, 적은 순서대로).
        halves = {item.id: item.half for item in built.glyphs.system.segments if item.half}
        self.assertEqual(halves, {"H": ("I",), "J": ("I",), "K": ("L",), "M": ("L",), "Y": ("L", "A2")})
        self.assertEqual(text_of(self, data).count('"half": ['), 5)

    def test_output_is_deterministic(self):
        path = self.source(sample(exportedAt=EXPORTED_AT))
        generator = load_generator()
        self.assertEqual(generator.render({13: path}), generator.render({13: path}))
        self.assertEqual(generator.render({16: path, 13: path}), generator.render({13: path, 16: path}))

    def test_strings_from_the_file_are_written_as_literals(self):
        # 따옴표 · 줄바꿈 · 역슬래시 · 기본 평면 밖의 글자 · 짝 없는 대리 문자
        hostile = '"""' + chr(10) + "'; raise SystemExit; '" + chr(92) + chr(0x1F600) + chr(0xD800) + '"'
        data = sample(exportedAt=hostile)
        data["system"]["name"] = hostile
        tables = self.tables({16: self.source(data)})
        self.assertEqual(tables[16]["exportedAt"], hostile)
        self.assertEqual(tables[16]["system"]["name"], hostile)

    def test_refuses_what_it_cannot_use(self):
        generator = load_generator()
        good = sample(exportedAt=EXPORTED_AT)
        twice = sample(exportedAt=EXPORTED_AT)  # 13세그먼트인 단계가 둘인 체계
        next(item for item in twice["system"]["segments"] if item["id"] == "G")["split"] = 2
        self.assertEqual([plain for plain, _ in segsystem.parse(twice).system.counts()], [13, 13, 16])
        cases = {
            "없는 파일": {13: self.source(good).with_name("missing.json")},
            "JSON이 아님": {13: self.source("{")},
            "글리프 파일이 아님": {13: self.source(sample(exportedAt=EXPORTED_AT, format="other"))},
            "말이 되지 않는 글리프": {13: self.source(sample(exportedAt=EXPORTED_AT, glyphs=[{"code": 65, "atoms": ["ZZ"]}]))},
            "내보낸 시각 없음": {13: self.source(sample())},
            "내보낸 시각이 문자열이 아님": {13: self.source(sample(exportedAt=5))},
            "체계에 없는 수": {15: self.source(good)},
            "그 수의 단계가 둘": {13: self.source(twice)},
            "수가 아님": {"13": self.source(good)},
            "참 · 거짓": {True: self.source(good)},
            "하나만 나쁨": {13: self.source(good), 16: self.source("{")},
            "파일 없음": {},
        }
        for label, sources in cases.items():
            with self.assertRaises(ValueError, msg=label):
                generator.render(sources)

    def test_command_writes_checks_and_leaves_the_target_alone_on_failure(self):
        generator = load_generator()
        path = self.source(sample(exportedAt=EXPORTED_AT))
        generator.SOURCES = {13: path, 16: path}
        generator.TARGET = path.with_name("table.py")
        generator.ROOT = path.parent

        def run(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                return generator.main(list(argv)), out.getvalue()

        self.assertEqual(run("--check")[0], 1)  # 아직 없습니다
        self.assertFalse(generator.TARGET.exists())
        code, message = run()
        self.assertEqual(code, 0)
        self.assertIn("13세그먼트 4자", message)
        written = generator.TARGET.read_bytes()
        self.assertNotIn(b"\r", written)
        self.assertEqual(run("--check")[0], 0)
        # 바이트로 견줍니다: 끝의 빈 줄이나 줄 끝만 달라도 다른 것입니다.
        for changed in (written + b"\n", written.rstrip(b"\n"), written.replace(b"\n", b"\r\n")):
            generator.TARGET.write_bytes(changed)
            self.assertEqual(run("--check")[0], 1, changed[-12:])
        generator.TARGET.write_bytes(written + b"# changed\n")
        self.assertEqual(run("--check")[0], 1)
        path.write_text("{", encoding="utf-8")  # 정본이 깨지면 아무것도 쓰지 않습니다
        code, message = run()
        self.assertEqual(code, 1)
        self.assertIn("만들 수 없습니다", message)
        self.assertEqual(generator.TARGET.read_bytes(), written + b"# changed\n")


if __name__ == "__main__":
    unittest.main()
