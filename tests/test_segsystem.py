"""세그먼트 체계 · 세그먼트 글리프 파일을 읽는 모듈(`han13seg.segsystem`)의 테스트.

외부 패키지가 필요 없습니다. 작업대의 계산 구간(JavaScript)이 내보낸 것과 맞춰 보는 테스트는
Node.js가 있을 때만 돕니다. 여기서 쓰는 글리프는 시험용으로 지어낸 조합입니다.
"""

import copy
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from han13seg import segsystem

from . import ROOT
from .test_segment_lab import CHECK_SCRIPT, CORE, PAGE, load_generator

NODE = shutil.which("node")


def sample(**changes) -> dict:
    """처음 세그먼트 체계(13 → 14 → 16 + 2) 위의, 지어낸 글리프 몇 개."""
    data = {
        "format": segsystem.GLYPH_FORMAT,
        "version": 1,
        "system": copy.deepcopy(load_generator().default_system()),
        "rule": "any",
        "glyphs": [
            {"char": "A", "code": 65, "atoms": ["A1", "A2", "B", "G1"]},
            {"char": ".", "code": 46, "atoms": ["DP"]},
            {"char": ",", "code": 44, "atoms": ["CM", "DP"]},
            {"char": "x", "code": 120, "atoms": ["H", "M", "DP"]},
        ],
    }
    data.update(changes)
    return data


class SystemTest(unittest.TestCase):
    def test_levels_unfold_the_tree(self):
        system = segsystem.parse(sample()).system
        names = lambda level, extra=False: " ".join(item.id for item in system.frontier(level, extra=extra))  # noqa: E731
        self.assertEqual(names(0), "A B C D E F G H I J K L M")
        self.assertEqual(names(1), "A B C D E F G1 G2 H I J K L M")
        self.assertEqual(names(2), "A1 A2 B C D1 D2 E F G1 G2 H I J K L M")
        self.assertEqual(names(2, extra=True), "A1 A2 B C D1 D2 E F G1 G2 H I J K L M DP CM")
        self.assertEqual(system.counts(), [(13, 2), (14, 2), (16, 2)])
        self.assertEqual(system.leaves("A"), ["A1", "A2"])
        self.assertEqual(system.leaves("B"), ["B"])
        self.assertEqual(system.root("G2").id, "G")
        self.assertTrue(system.root("CM").extra)
        self.assertEqual(system.atoms(), names(2, extra=True).split())
        with self.assertRaises(ValueError):
            system.frontier(3)

    def test_segments_keep_their_geometry_and_rank(self):
        system = segsystem.parse(sample()).system
        self.assertEqual(system.segment("A").line, ((22, 12), (78, 12)))
        self.assertEqual((system.segment("DP").kind, system.segment("DP").weight), ("dot", 0.6))
        self.assertEqual([system.segment(name).rank for name in "AIH"], [0, 1, 2])
        self.assertEqual((system.segment("A").split, system.segment("A1").parent), (2, "A"))


class GlyphTest(unittest.TestCase):
    def test_coarse_levels_are_computed_from_the_pieces(self):
        glyphs = segsystem.parse(sample())
        self.assertEqual(glyphs.shown(65, 2), ["A1", "A2", "B", "G1"])
        self.assertEqual(glyphs.shown(65, 1), ["A", "B", "G1"])
        self.assertEqual(glyphs.shown(65, 0), ["A", "B", "G"])  # 반쪽만 켠 G: 규칙 any에서는 켜진 것
        self.assertEqual(glyphs.shown(65, 0, rule="all"), ["A", "B"])
        self.assertEqual((glyphs.state(65, "G"), glyphs.state(65, "A"), glyphs.state(65, "C")), ("partial", "on", "off"))
        self.assertEqual(glyphs.shown(120, 2), ["H", "M", "DP"])
        self.assertEqual(glyphs.shown(120, 2, extra=False), ["H", "M"])
        self.assertEqual(glyphs.shown(48, 2), [])  # 정의하지 않은 글자
        self.assertEqual(glyphs.glyphs[44], ("DP", "CM"))  # 체계에 적힌 순서로 정리됩니다
        with self.assertRaises(ValueError):
            glyphs.shown(65, 0, rule="most")

    def test_the_rule_in_the_file_is_the_default(self):
        self.assertEqual(segsystem.parse(sample(rule="all")).shown(65, 0), ["A", "B"])

    def test_load_reads_a_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "glyphs.json"
            path.write_text(json.dumps(sample()), encoding="utf-8")
            self.assertEqual(segsystem.load(path).shown(46, 2), ["DP"])
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                segsystem.load(path)
            with self.assertRaises(ValueError):
                segsystem.load(Path(directory) / "missing.json")

    def test_nonsense_is_refused_with_a_value_error(self):
        def broken(change):
            data = sample()
            change(data)
            return data

        def segment(data, name):
            return next(item for item in data["system"]["segments"] if item["id"] == name)

        cases = {
            "형식 이름": lambda d: d.update(format="other"),
            "버전": lambda d: d.update(version=2),
            "규칙": lambda d: d.update(rule="most"),
            "글리프 목록 없음": lambda d: d.pop("glyphs"),
            "체계 없음": lambda d: d.pop("system"),
            "단계 0": lambda d: d["system"].update(levels=0),
            "단계 소수": lambda d: d["system"].update(levels=2.5),
            "세그먼트 없음": lambda d: d["system"].update(segments=[]),
            "이름 겹침": lambda d: d["system"]["segments"].append(dict(segment(d, "B"))),
            "이름 모양": lambda d: segment(d, "B").update(id="__proto__"),
            "좌표 NaN": lambda d: segment(d, "B").update(line=[[0, 0], [float("nan"), 5]]),
            "좌표 범위": lambda d: segment(d, "B").update(line=[[0, 0], [9999, 5]]),
            "짧은 막대": lambda d: segment(d, "B").update(line=[[0, 0], [1, 0]]),
            "종류": lambda d: segment(d, "B").update(kind="blob"),
            "굵기 배율": lambda d: segment(d, "B").update(weight=0),
            "깎임 순서": lambda d: segment(d, "B").update(rank=12),
            "어미 없음": lambda d: segment(d, "A1").update(parent="ZZ"),
            "점의 조각": lambda d: segment(d, "A1").update(parent="DP"),
            "조각에 추가 묶음": lambda d: segment(d, "A1").update(extra=True),
            "절단 단계 없이 조각": lambda d: segment(d, "A").pop("split"),
            "조각 없이 절단 단계": lambda d: segment(d, "B").update(split=1),
            "절단 단계 범위": lambda d: segment(d, "A").update(split=7),
            "시작 단계보다 앞선 절단": lambda d: segment(d, "A").update({"from": 2, "split": 1}),
            "글자 코드": lambda d: d["glyphs"][0].update(code=7),
            "글자 두 번": lambda d: d["glyphs"].append(dict(d["glyphs"][0])),
            "빈 조각 목록": lambda d: d["glyphs"][0].update(atoms=[]),
            "없는 조각": lambda d: d["glyphs"][0].update(atoms=["A1", "ZZ"]),
            "잎이 아닌 조각": lambda d: d["glyphs"][0].update(atoms=["A"]),
        }
        for label, change in cases.items():
            with self.assertRaises(ValueError, msg=label):
                segsystem.parse(broken(change))
        for value in (None, [], "x", 5):
            with self.assertRaises(ValueError):
                segsystem.parse(value)


@unittest.skipUnless(NODE, "Node.js가 없습니다")
class ToolParityTest(unittest.TestCase):
    """작업대(JavaScript)가 내보낸 파일을 읽어, 작업대가 계산한 표와 같은 결과가 나오는지."""

    @classmethod
    def setUpClass(cls):
        run = subprocess.run([NODE, str(CHECK_SCRIPT), str(PAGE), str(CORE)], capture_output=True, encoding="utf-8", timeout=120)
        if run.returncode != 0:
            raise AssertionError(f"Node.js 실행 실패: {run.stderr[-800:]}")
        cls.export = json.loads(run.stdout)["facts"]["export"]

    def test_tables_exported_by_the_tool_are_reproduced(self):
        glyphs = segsystem.parse(self.export)
        self.assertEqual(glyphs.rule, self.export["rule"])
        self.assertEqual(len(glyphs.glyphs), len(self.export["glyphs"]))
        checked = 0
        for table in self.export["tables"]:
            visible = [item.id for item in glyphs.system.frontier(table["level"], extra=table["extra"])]
            self.assertEqual(visible, table["segments"], (table["level"], table["extra"]))
            for row in table["glyphs"]:
                shown = glyphs.shown(row["code"], table["level"], extra=table["extra"], rule=table["rule"])
                self.assertEqual(shown, row["segments"], (row["char"], table["level"], table["extra"]))
                checked += 1
        self.assertGreater(checked, 100)
        # 체계를 고친 것(자르기 · 점으로 떼기 · 조각으로 넣기)이 들어 있어야 뜻이 있습니다.
        self.assertNotEqual(glyphs.system.counts(), [(13, 2), (14, 2), (16, 2)])
        self.assertTrue(any(glyphs.state(code, item.id) == "partial" for code in glyphs.glyphs for item in glyphs.system.frontier(0)))


class RepositoryTest(unittest.TestCase):
    def test_no_ascii_glyph_file_is_kept_in_the_repository_by_this_module(self):
        # 글리프 파일은 실행할 때 읽습니다. 모듈에 글리프의 값이 들어 있지 않습니다.
        source = (ROOT / "src" / "han13seg" / "segsystem.py").read_text(encoding="utf-8")
        self.assertNotIn('"atoms": [', source)
