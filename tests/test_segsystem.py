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

from han13seg import segments, segsystem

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
        self.assertEqual((system.segment("DP").kind, system.segment("DP").weight), ("dot", 1.1))
        self.assertEqual([system.segment(name).rank for name in "AIH"], [0, 1, 3])
        self.assertEqual([system.segment(name).rank for name in ("A1", "D2", "G1")], [2, 2, 2])  # 가로를 나눈 조각은 그 사이
        self.assertEqual((system.segment("A").split, system.segment("A1").parent), (2, "A"))

    def test_aim_and_slice(self):
        system = segsystem.parse(sample()).system
        self.assertEqual(system.segment("CM").slice, ((106.06, 169.24), (101.36, 199.01)))
        self.assertIsNone(system.segment("G1").aim)
        jail = segsystem.parse_system(load_generator().default_system("jail"))
        self.assertEqual((jail.segment("G1").aim, jail.segment("G2").aim, jail.segment("G").aim), ((48, 86), (52, 86), None))
        line = [[0, 0], [0, 9]]
        for name, key, value in (
            ("DP", "aim", [1, 1]), ("DP", "slice", line), ("A", "aim", None), ("A", "aim", [1]), ("A", "aim", [1, 999]), ("A", "aim", "1,1"),
            ("A", "slice", None), ("A", "slice", [[0, 0]]), ("A", "slice", [[0, 0], [0, 1]]), ("A", "slice", [[0, 0], [0, True]]), ("A", "slice", "ab"),
            ("A", "slice", [[0, 0], [0, 9], [5, 5]]),
        ):  # fmt: skip
            data = sample()
            next(item for item in data["system"]["segments"] if item["id"] == name)[key] = value
            with self.assertRaises(ValueError, msg=(name, key, value)):
                segsystem.parse(data)

    def test_half_partners_reach_through_the_tree(self):
        # `half`: 겹치는 자리를 반씩 나누는 상대(막대)의 이름들. 처음 체계에서는 대각선마다 가운데 세로를 적어 두었습니다.
        system = segsystem.parse(sample()).system
        self.assertEqual([system.segment(name).half for name in "HJKMIAB"], [("I",), ("I",), ("L",), ("L",), (), (), ()])
        self.assertEqual({name: others for name, others in segments.SEGMENT_HALF.items()}, {item.id: item.half for item in system.segments if item.half})
        self.assertEqual((system.lineage("A1"), system.lineage("B")), (["A1", "A"], ["B"]))
        self.assertEqual(segsystem.MAX_HALF, 8)
        # 경계: 서로 다른 상대 여덟은 받고(작업대도 여덟까지 받아 내보냅니다), 아홉은 받지 않습니다.
        for count, accepted in ((segsystem.MAX_HALF, True), (segsystem.MAX_HALF + 1, False)):
            data = sample()
            next(item for item in data["system"]["segments"] if item["id"] == "H")["half"] = ["I", "A", "B", "C", "D", "E", "F", "G", "J"][:count]
            if accepted:
                self.assertEqual(len(segsystem.parse(data).system.segment("H").half), count)
            else:
                with self.assertRaises(ValueError):
                    segsystem.parse(data)

        def pairs(system, level, extra=True):
            visible = system.frontier(level, extra=extra)
            found = system.half_indices(visible)
            self.assertEqual(len(found), len(visible))
            return {item.id: [visible[other].id for other in found[index]] for index, item in enumerate(visible) if found[index]}

        # 쌍은 한쪽에만 적어도 양쪽에서 찾아집니다. 어느 단계에서나 같습니다(대각선과 가운데 세로는 나뉘지 않습니다).
        expected = {"H": ["I"], "I": ["H", "J"], "J": ["I"], "K": ["L"], "L": ["K", "M"], "M": ["L"]}
        self.assertEqual([pairs(system, level) for level in range(3)], [expected] * 3)
        self.assertEqual(pairs(system, 2, extra=False), expected)

        def changed(name, half):
            data = sample()
            next(item for item in data["system"]["segments"] if item["id"] == name)["half"] = half
            return segsystem.parse(data).system

        # 적힌 이름은 그 세그먼트의 조각도 가리킵니다: 오른쪽 세로에 위 가로를 적으면, 위 가로가 나뉜 단계에서는 두 조각이 상대입니다.
        named = changed("B", ["A"])
        self.assertEqual(pairs(named, 0)["B"], ["A"])
        self.assertEqual(pairs(named, 2)["B"], ["A1", "A2"])
        self.assertEqual((pairs(named, 2)["A1"], pairs(named, 2)["A2"]), (["B"], ["B"]))
        # 세그먼트에 적은 것은 그 조각에도 걸립니다: 위 가로에 오른쪽 세로를 적어도 같은 쌍입니다.
        declared = changed("A", ["B"])
        self.assertEqual([pairs(declared, level) for level in range(3)], [pairs(named, level) for level in range(3)])
        # 조각에 적으면 그 조각만입니다. 조각이 보이지 않는 단계에서는 쌍이 없습니다.
        piece = changed("A2", ["B"])
        self.assertEqual((pairs(piece, 0).get("B"), pairs(piece, 2)["B"]), (None, ["A2"]))
        # 뒤에 적힌 세그먼트를 가리켜도 됩니다(대각선 H가 그 뒤의 I를 가리킵니다). 여러 상대도 됩니다.
        many = changed("B", ["J", "A", "C"])
        self.assertEqual(many.segment("B").half, ("J", "A", "C"))
        self.assertEqual(pairs(many, 0)["B"], ["A", "C", "J"])  # 자리 번호의 순서(체계에 적힌 순서)
        # 추가 묶음을 빼고 봐도 자리 번호는 그때 보이는 것들 사이의 것입니다.
        self.assertEqual(pairs(many, 0, extra=False)["J"], ["B", "I"])
        # 쌍은 막대끼리만입니다. (읽을 때 걸러지는 값이지만, 직접 만든 체계로도 그런지 봅니다.)
        loose = segsystem.SegmentSystem(
            "",
            1,
            (
                segsystem.Segment("X", "bar", line=((0, 0), (40, 0)), half=("P", "Y")),
                segsystem.Segment("P", "dot", at=(20, 0), half=("Y",)),
                segsystem.Segment("Y", "bar", line=((0, 9), (40, 30))),
            ),
        )
        self.assertEqual(loose.half_indices(list(loose.segments)), [[2], [], [0]])

    def test_flat_ends_are_read_as_a_pair(self):
        # 파일의 `flat`("start" · "end" · "both")은 (첫 끝, 둘째 끝)이 평평한지로 읽습니다. 적지 않으면 둘 다 뾰족합니다.
        system = segsystem.parse(sample()).system
        self.assertEqual([system.segment(name).flat for name in ("A1", "A2", "D1", "D2")], [(False, True), (True, False), (False, True), (True, False)])
        self.assertEqual([system.segment(name).flat for name in ("G1", "G2")], [(False, True), (True, False)])
        self.assertEqual({item.id for item in system.frontier(2) if any(item.flat)}, {"A1", "A2", "D1", "D2", "G1", "G2"})
        self.assertEqual({item.id for item in system.frontier(1) if any(item.flat)}, {"G1", "G2"})
        self.assertEqual([system.segment(name).flat for name in ("A", "G", "H", "B", "DP")], [(False, False)] * 5)
        data = sample()
        next(item for item in data["system"]["segments"] if item["id"] == "B")["flat"] = "both"
        self.assertEqual(segsystem.parse(data).system.segment("B").flat, (True, True))
        self.assertEqual(segsystem.FLAT_ENDS, {"start": (True, False), "end": (False, True), "both": (True, True)})
        # 맞닿은 두 조각: 첫 조각의 둘째 끝과 둘째 조각의 첫 끝이 같은 점입니다.
        for first, second in (("A1", "A2"), ("D1", "D2"), ("G1", "G2")):
            self.assertEqual(system.segment(first).line[1], system.segment(second).line[0])


    def test_a_segment_appears_from_its_starting_level(self):
        data = sample()
        data["system"]["segments"].append({"id": "Z", "kind": "dot", "at": [50, 90], "from": 1})
        data["system"]["segments"].append({"id": "Y", "kind": "bar", "line": [[30, 100], [70, 140]], "extra": True, "from": 2})
        system = segsystem.parse(data).system
        present = lambda level: {item.id for item in system.frontier(level)} & {"Z", "Y"}  # noqa: E731
        self.assertEqual([present(level) for level in range(3)], [set(), {"Z"}, {"Z", "Y"}])
        self.assertEqual(system.counts(), [(13, 2), (15, 2), (17, 3)])
        self.assertEqual((system.segment("Z").start, system.segment("A").start), (1, 0))

    def test_limits_are_inclusive(self):
        def accepted(change) -> bool:
            data = sample()
            change(data)
            try:
                segsystem.parse(data)
            except ValueError:
                return False
            return True

        def segment(data, name):
            return next(item for item in data["system"]["segments"] if item["id"] == name)

        many = lambda count: lambda d: d["system"]["segments"].extend(  # noqa: E731
            {"id": f"N{index}", "kind": "dot", "at": [index, 5]} for index in range(count - len(d["system"]["segments"]))
        )
        cases = [
            (lambda d: segment(d, "B").update(rank=9), True), (lambda d: segment(d, "B").update(rank=10), False),
            (lambda d: segment(d, "B").update(rank=-1), False),
            (lambda d: segment(d, "B").update(weight=0.1), True), (lambda d: segment(d, "B").update(weight=0.09), False),
            (lambda d: segment(d, "B").update(weight=3), True), (lambda d: segment(d, "B").update(weight=3.01), False),
            (lambda d: d["system"].update(levels=6), True), (lambda d: d["system"].update(levels=7), False),
            (lambda d: segment(d, "B").update({"from": 2}), True), (lambda d: segment(d, "B").update({"from": 3}), False),
            (lambda d: segment(d, "B").update(line=[[-60, 22], [88, 76]]), True), (lambda d: segment(d, "B").update(line=[[-60.01, 22], [88, 76]]), False),
            (lambda d: segment(d, "B").update(line=[[88, 22], [88, 260]]), True), (lambda d: segment(d, "B").update(line=[[88, 22], [88, 260.01]]), False),
            (lambda d: segment(d, "B").update(line=[[0, 0], [2, 0]]), True), (lambda d: segment(d, "B").update(line=[[0, 0], [1.99, 0]]), False),
            (many(96), True), (many(97), False),
            (lambda d: d["glyphs"][0].update(code=0x21), True), (lambda d: d["glyphs"][0].update(code=0x20), False),
            (lambda d: d["glyphs"][0].update(code=0x7E), True), (lambda d: d["glyphs"][0].update(code=0x7F), False),
        ]
        for index, (change, expected) in enumerate(cases):
            self.assertEqual(accepted(change), expected, index)


class ReadingTest(unittest.TestCase):
    """파일의 글을 읽는 자리: 작업대(브라우저)가 받지 않는 것은 여기서도 받지 않습니다."""

    def test_only_standard_json_is_read(self):
        self.assertEqual(segsystem.loads('{"a": [1, 2.5, "x", null, true]}'), {"a": [1, 2.5, "x", None, True]})
        for text in ('{"a": NaN}', '{"a": Infinity}', '[-Infinity]', "{", "", "[" * 200000, "{'a': 1}"):
            with self.assertRaises(ValueError, msg=text[:20]):
                segsystem.loads(text)
        text = json.dumps(sample())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "glyphs.json"
            for bad in (text.replace('"rule"', '"x": NaN, "rule"'), "[" * 200000):  # 읽지 않는 자리에 있어도 거절합니다
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    segsystem.load(path)

    def test_the_inset_is_checked_like_the_lab_checks_it(self):
        def accepted(change) -> bool:
            data = sample()
            change(data["system"])
            try:
                segsystem.parse(data)
            except ValueError:
                return False
            return True

        for value in (0, 40, 10.5, 3.0):
            self.assertTrue(accepted(lambda system, value=value: system.update(inset=value)), value)
        self.assertTrue(accepted(lambda system: system.pop("inset", None)))  # 없으면 처음 값
        for value in (41, -1, None, "10", True, float("nan"), [10]):
            self.assertFalse(accepted(lambda system, value=value: system.update(inset=value)), repr(value))

    def test_long_names_are_cut_by_characters(self):
        face = chr(0x1F600)
        for name, kept in (("가" * 61, "가" * 60), (face * 59 + "ab", face * 59 + "a"), ("짧은 이름", "짧은 이름"), (5, "")):
            data = sample()
            data["system"]["name"] = name
            self.assertEqual(segsystem.parse(data).system.name, kept)


class LegacyRankTest(unittest.TestCase):
    """깎임 순서(`rank`)가 생기기 전에 내보낸 파일: 세그먼트 어디에도 rank가 없습니다."""

    def old_file(self) -> dict:
        data = sample()
        for item in data["system"]["segments"]:
            item.pop("rank", None)
        return data

    def ranks(self, data) -> dict:
        return {item.id: item.rank for item in segsystem.parse_system(data["system"]).segments if item.rank}

    def test_the_first_system_gets_its_ranks_back(self):
        # 그때의 처음 체계의 순서입니다: 가운데 세로 1 · 대각선 2. (지금의 처음 체계와 꼭 같지는 않습니다 —
        # 쉼표의 꼬리는 그때 순서가 없었고, 지금은 점에 깎이도록 1입니다.)
        self.assertEqual(segsystem.LEGACY_RANKS, {"H": 2, "I": 1, "J": 2, "K": 2, "L": 1, "M": 2})
        self.assertEqual(self.ranks(self.old_file()), segsystem.LEGACY_RANKS)
        old, now = segsystem.parse(self.old_file()).system, segsystem.parse(sample()).system
        self.assertEqual((old.segment("CM").rank, now.segment("CM").rank), (0, 1))
        self.assertEqual(
            [(item.id, item.kind, item.line, item.at, item.weight, item.flat, item.parent) for item in old.segments],
            [(item.id, item.kind, item.line, item.at, item.weight, item.flat, item.parent) for item in now.segments],
        )  # 순서 말고는 그대로 읽습니다

    def test_pieces_follow_their_root_and_only_bars_get_a_rank(self):
        data = self.old_file()
        pieces = data["system"]["segments"]
        next(item for item in pieces if item["id"] == "H")["split"] = 2
        pieces.append({"id": "H1", "kind": "bar", "line": [[24, 26], [30, 44]], "parent": "H"})
        pieces.append({"id": "H2", "kind": "dot", "at": [36, 62], "parent": "H"})
        pieces.append({"id": "X", "kind": "bar", "line": [[30, 100], [70, 140]]})  # 처음 체계에 없는 이름
        index = next(i for i, item in enumerate(pieces) if item["id"] == "K")
        pieces[index] = {"id": "K", "kind": "dot", "at": [31, 124]}  # 이름은 같아도 점에는 주지 않습니다
        expected = dict(segsystem.LEGACY_RANKS, H1=2)
        del expected["K"]
        self.assertEqual(self.ranks(data), expected)

    def test_any_written_rank_makes_it_a_new_file(self):
        # 0이라도 한 군데 적혀 있으면 지금의 형식입니다: 적히지 않은 곳은 0입니다.
        data = self.old_file()
        data["system"]["segments"][0]["rank"] = 0
        self.assertEqual(self.ranks(data), {})
        data["system"]["segments"][1]["rank"] = 4
        self.assertEqual(self.ranks(data), {data["system"]["segments"][1]["id"]: 4})


def with_shapes_for_no_extra() -> dict:
    """시험용 글리프에, 추가(+) 묶음을 껐을 때의 모양을 지어 넣은 것."""
    data = sample()
    by_code = {item["code"]: item for item in data["glyphs"]}
    by_code[46]["noExtra"] = ["F", "C"]  # 마침표: 조각 둘
    by_code[120]["noExtra"] = []  # x: 아무것도 켜지 않음
    return data


class NoExtraTest(unittest.TestCase):
    """추가(+) 묶음을 껐을 때의 모양을 따로 정한 글자."""

    def test_the_shape_is_used_only_when_extras_are_off(self):
        glyphs = segsystem.parse(with_shapes_for_no_extra())
        self.assertEqual(glyphs.no_extra, {46: ("C", "F"), 120: ()})  # 체계에 적힌 순서로 정리됩니다
        self.assertEqual((glyphs.shown(46, 2), glyphs.shown(46, 2, extra=False)), (["DP"], ["C", "F"]))
        self.assertEqual(glyphs.shown(46, 0, extra=False), ["C", "F"])
        self.assertEqual((glyphs.shown(120, 2), glyphs.shown(120, 2, extra=False)), (["H", "M", "DP"], []))
        # 따로 정하지 않은 글자는 추가 묶음의 조각만 빠집니다.
        self.assertEqual(glyphs.shown(44, 2, extra=False), [])
        self.assertEqual(glyphs.shown(65, 2, extra=False), ["A1", "A2", "B", "G1"])
        self.assertEqual((glyphs.lit(46), glyphs.lit(46, extra=False), glyphs.lit(44, extra=False)), (("DP",), ("C", "F"), ("DP", "CM")))
        self.assertEqual((glyphs.state(46, "F"), glyphs.state(46, "F", extra=False)), ("off", "on"))
        self.assertEqual(segsystem.parse(sample()).no_extra, {})

    def test_coarse_levels_follow_the_rule(self):
        data = with_shapes_for_no_extra()
        next(item for item in data["glyphs"] if item["code"] == 46)["noExtra"] = ["G1", "A1", "A2"]
        glyphs = segsystem.parse(data)
        self.assertEqual(glyphs.shown(46, 0, extra=False), ["A", "G"])
        self.assertEqual(glyphs.shown(46, 0, extra=False, rule="all"), ["A"])
        self.assertEqual(glyphs.shown(46, 1, extra=False), ["A", "G1"])

    def test_nonsense_shapes_are_refused(self):
        for value in ("F", [1], ["ZZ"], ["A"], ["DP"], ["F", "CM"], None, {"F": 1}, 5):
            data = sample()
            data["glyphs"][1]["noExtra"] = value
            with self.assertRaises(ValueError, msg=repr(value)):
                segsystem.parse(data)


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

    def test_bytes_are_read_like_a_file(self):
        raw = json.dumps(sample()).encode("utf-8")
        self.assertEqual(segsystem.from_bytes(raw).glyphs, segsystem.parse(sample()).glyphs)
        self.assertEqual(segsystem.from_bytes(b"\xef\xbb\xbf" + raw).glyphs, segsystem.parse(sample()).glyphs)  # 맨 앞의 BOM
        for broken in (b"\xff\xfe{", b"{", b"[1, 2]", b"", raw.replace(b'"any"', b"NaN")):
            with self.assertRaises(ValueError, msg=repr(broken[:20])):
                segsystem.from_bytes(broken)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError) as caught:
                segsystem.read_bytes(Path(directory) / "missing.json")
            self.assertIn("읽을 수 없습니다", str(caught.exception))
            with self.assertRaises(ValueError):
                segsystem.read_bytes(directory)  # 폴더

    def test_load_reads_a_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "glyphs.json"
            path.write_text(json.dumps(sample()), encoding="utf-8")
            self.assertEqual(segsystem.load(path).shown(46, 2), ["DP"])
            path.write_bytes(bytes([0xEF, 0xBB, 0xBF]) + json.dumps(sample()).encode("utf-8"))  # 맨 앞에 BOM이 붙은 파일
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
            "평평한 끝의 값": lambda d: segment(d, "B").update(flat="round"),
            "평평한 끝이 빈 글": lambda d: segment(d, "B").update(flat=""),
            "평평한 끝이 참": lambda d: segment(d, "B").update(flat=True),
            "평평한 끝이 목록": lambda d: segment(d, "B").update(flat=["end"]),
            "평평한 끝이 없음 값": lambda d: segment(d, "B").update(flat=None),
            "점의 평평한 끝": lambda d: segment(d, "DP").update(flat="end"),
            "반씩 나누는 상대가 글": lambda d: segment(d, "B").update(half="J"),
            "반씩 나누는 상대가 빈 목록": lambda d: segment(d, "B").update(half=[]),
            "반씩 나누는 상대가 없음 값": lambda d: segment(d, "B").update(half=None),
            "반씩 나누는 상대의 이름이 수": lambda d: segment(d, "B").update(half=[3]),
            "반씩 나누는 상대가 없는 세그먼트": lambda d: segment(d, "B").update(half=["ZZ"]),
            "반씩 나누는 상대가 점": lambda d: segment(d, "B").update(half=["DP"]),
            "반씩 나누는 상대가 자기 자신": lambda d: segment(d, "B").update(half=["B"]),
            "반씩 나누는 상대가 제 조각": lambda d: segment(d, "A").update(half=["A1"]),
            "반씩 나누는 상대가 제 어미": lambda d: segment(d, "A1").update(half=["A"]),
            "반씩 나누는 상대를 겹쳐 적음": lambda d: segment(d, "B").update(half=["J", "J"]),
            "반씩 나누는 상대가 너무 많음": lambda d: segment(d, "B").update(half=["A", "C", "D", "E", "F", "G", "H", "I", "J"]),
            "점에 적은 반씩 나누는 상대": lambda d: segment(d, "DP").update(half=["B"]),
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

    def test_whole_numbers_written_as_decimals_are_whole_numbers(self):
        # JSON에서 3과 3.0은 같은 수입니다. 다른 도구가 고쳐 쓴 파일에 흔합니다.
        data = sample()
        data["version"] = 1.0
        data["system"]["levels"] = 3.0
        for item in data["system"]["segments"]:
            for key in ("rank", "split", "from"):
                if key in item:
                    item[key] = float(item[key])
        data["system"]["segments"].append({"id": "Z", "kind": "dot", "at": [50, 90], "from": 1.0, "rank": 2.0})
        data["glyphs"][0]["code"] = 65.0
        plain = sample()
        plain["system"]["segments"].append({"id": "Z", "kind": "dot", "at": [50, 90], "from": 1, "rank": 2})
        parsed = segsystem.parse(data)
        self.assertEqual(parsed, segsystem.parse(plain))
        self.assertTrue(all(type(value) is int for item in parsed.system.segments for value in (item.rank, item.start)))
        self.assertTrue(all(type(code) is int for code in parsed.glyphs))
        for key, value in (("levels", 2.5), ("levels", float("inf")), ("levels", float("nan"))):
            with self.assertRaises(ValueError, msg=str(value)):
                segsystem.parse(sample(system=dict(sample()["system"], **{key: value})))

    def test_no_value_can_make_it_fail_any_other_way(self):
        # 어떤 값이 어느 자리에 오든 ValueError로 알립니다. 다른 오류가 새어 나오면 명령줄 도구가 안내문 없이 끝납니다.
        odd = [None, True, False, 0, -1, 7, 2.5, 10**400, -(10**400), 1e308, float("inf"), float("nan"), "", "A", "ZZ", [], [1], ["A"], [[1, 2], [3, 4]], {}, {"id": "A"}]

        def places(data):
            yield lambda value: data.update(format=value)
            yield lambda value: data.update(version=value)
            yield lambda value: data.update(rule=value)
            yield lambda value: data.update(system=value)
            yield lambda value: data.update(glyphs=value)
            for key in ("name", "levels", "inset", "segments"):
                yield lambda value, key=key: data["system"].update({key: value})
            for name in ("A", "A1", "DP", "CM"):
                item = next(item for item in data["system"]["segments"] if item["id"] == name)
                for key in ("id", "kind", "line", "at", "weight", "rank", "flat", "parent", "split", "extra", "from"):
                    yield lambda value, item=item, key=key: item.update({key: value})
            yield lambda value: data["system"]["segments"].__setitem__(3, value)
            for key in ("char", "code", "atoms", "noExtra"):
                yield lambda value, key=key: data["glyphs"][0].update({key: value})
            yield lambda value: data["glyphs"][0].update(noExtra=[value])
            yield lambda value: data["glyphs"][0].update(atoms=[value])
            yield lambda value: data["glyphs"].__setitem__(1, value)
            yield lambda value: next(item for item in data["system"]["segments"] if item["id"] == "B").update(line=[[0, value], [50, 50]])
            yield lambda value: next(item for item in data["system"]["segments"] if item["id"] == "DP").update(at=[value, 5])

        tried = accepted = 0
        count = sum(1 for _ in places(sample()))
        for index in range(count):
            for value in odd:
                data = sample()
                change = list(places(data))[index]
                change(value)
                tried += 1
                try:
                    segsystem.parse(data)
                    accepted += 1
                except ValueError:
                    pass
        self.assertGreater(tried, 1000)
        self.assertGreater(accepted, 20)  # 뜻이 없는 항목(name · inset · char)과 우연히 맞는 값은 받아들여집니다
        self.assertLess(accepted, tried / 5)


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
        # 추가 묶음을 껐을 때의 모양을 따로 정한 글자가 들어 있어야, 추가 묶음을 뺀 표의 비교가 뜻이 있습니다.
        self.assertEqual(sorted(len(atoms) for atoms in glyphs.no_extra.values()), [0, 1, 5])
        self.assertEqual({code: list(atoms) for code, atoms in glyphs.no_extra.items()}, {item["code"]: item["noExtra"] for item in self.export["glyphs"] if "noExtra" in item})
        # 내보낸 파일에는 세그먼트마다 깎임 순서가 적혀 있습니다(0도). 적힌 그대로 읽습니다.
        self.assertTrue(all("rank" in item for item in self.export["system"]["segments"]))
        self.assertEqual({item.id: item.rank for item in glyphs.system.segments}, {item["id"]: item["rank"] for item in self.export["system"]["segments"]})
        self.assertTrue(any(glyphs.state(code, item.id) == "partial" for code in glyphs.glyphs for item in glyphs.system.frontier(0)))


@unittest.skipUnless(NODE, "Node.js가 없습니다")
class LegacyParityTest(unittest.TestCase):
    """깎임 순서가 없던 때의 파일을 작업대와 같은 규칙으로 읽는지."""

    def test_old_files_get_the_same_ranks_on_both_sides(self):
        run = subprocess.run([NODE, str(CHECK_SCRIPT), str(PAGE), str(CORE)], capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        facts = json.loads(run.stdout)["facts"]
        self.assertEqual(facts["legacyRanks"], segsystem.LEGACY_RANKS)
        # 긴 이름을 자르는 자리도 같습니다(글자 단위).
        self.assertEqual([case["kept"] for case in facts["names"]], [segsystem.parse_system(dict(facts["legacy"][0]["raw"], name=case["name"])).name for case in facts["names"]])
        self.assertTrue(any(case["kept"] != case["name"] for case in facts["names"]))
        self.assertGreaterEqual(len(facts["legacy"]), 3)
        for case in facts["legacy"]:
            ours = {item.id: item.rank for item in segsystem.parse_system(case["raw"]).segments}
            self.assertEqual(ours, case["ranks"], case["label"])
        self.assertTrue(any(any(case["ranks"].values()) for case in facts["legacy"]))
        self.assertTrue(any(not any(case["ranks"].values()) for case in facts["legacy"]))


class RepositoryTest(unittest.TestCase):
    def test_no_ascii_glyph_file_is_kept_in_the_repository_by_this_module(self):
        # 글리프 파일은 실행할 때 읽습니다. 모듈에 글리프의 값이 들어 있지 않습니다.
        source = (ROOT / "src" / "han13seg" / "segsystem.py").read_text(encoding="utf-8")
        self.assertNotIn('"atoms": [', source)
