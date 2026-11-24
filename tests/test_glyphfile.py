"""글리프 JSON 검증기 테스트.

규칙을 시험하는 데이터는 여기서 지어낸 가짜 마스크(1, 2, 3 …)로 만듭니다.
실제 글리프의 패턴을 테스트에 옮겨 적지 않습니다. 실제 값은 정본 파일을 읽는
테스트에서만 다룹니다.
"""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from han13seg import glyphfile

from . import GLYPH_FILE

SEGMENTS = "ABCDEFGHIJKLM"


def entry_for(key: str, category: str, mask: int) -> dict:
    """에디터가 내보내는 모양 그대로의 글리프 항목 (파생 필드는 마스크에서 계산)."""
    return {
        "category": category,
        "compat": f"U+{ord(key):04X}",
        "defined": mask != 0,
        "mask": mask,
        "hex": "0x" + format(mask, "04X"),
        "bits": format(mask, "013b"),
        "segments": [SEGMENTS[bit] for bit in range(13) if mask & (1 << bit)],
        "note": "",
    }


def refresh_stats(data: dict) -> dict:
    """에디터가 내보낼 때 계산하는 요약을 본문에 맞춰 다시 채웁니다."""
    groups: dict[int, list[str]] = {}
    for key, entry in data["glyphs"].items():
        mask = entry.get("mask") if isinstance(entry, dict) else None
        if isinstance(mask, int) and not isinstance(mask, bool) and mask:
            groups.setdefault(mask, []).append(key)
    data["stats"] = {
        "total": len(data["glyphs"]),
        "defined": sum(len(keys) for keys in groups.values()),
        "duplicatePatterns": [keys for keys in groups.values() if len(keys) > 1],
    }
    return data


def make_data() -> dict:
    """모든 규칙을 통과하는 가짜 글리프 데이터. 마스크는 1부터 40까지입니다."""
    glyphs = {}
    mask = 0
    for category, keys in glyphfile.INVENTORY.items():
        for key in keys:
            mask += 1
            glyphs[key] = entry_for(key, category, mask)
    return refresh_stats(
        {
            "format": "hangul-13seg-glyphs",
            "version": 1,
            "exportedAt": "2000-01-01T00:00:00.000Z",
            "segments": [
                {"id": segment, "bit": bit, "name": ""} for bit, segment in enumerate(SEGMENTS)
            ],
            "bitOrder": "",
            "glyphs": glyphs,
        }
    )


def set_mask(data: dict, key: str, mask: int) -> None:
    """글리프 하나의 마스크를 바꾸고 파생 필드와 요약을 맞춥니다."""
    category = data["glyphs"][key]["category"]
    data["glyphs"][key] = entry_for(key, category, mask)
    refresh_stats(data)


class ValidDataTest(unittest.TestCase):
    def test_synthetic_data_passes(self):
        report = glyphfile.validate(make_data())
        self.assertEqual(report.findings, ())
        self.assertEqual(report.glyph_count, 40)
        self.assertTrue(report.passed())
        self.assertTrue(report.passed(strict=True))

    def test_inventory_is_40_distinct_keys(self):
        keys = "".join(glyphfile.INVENTORY.values())
        self.assertEqual(len(keys), 40)
        self.assertEqual(len(set(keys)), 40)
        self.assertEqual([len(v) for v in glyphfile.INVENTORY.values()], [14, 5, 10, 11])

    def test_inventory_is_read_only(self):
        with self.assertRaises(TypeError):
            glyphfile.INVENTORY["vowel"] = ""

    def test_test_helper_derives_fields_the_way_the_contract_says(self):
        # 가짜 패턴 0b101: bit 0(A)과 bit 2(C)가 켜진 값. 왼쪽이 M, 오른쪽이 A입니다.
        entry = entry_for("ㄱ", "consonant", 0b101)
        self.assertEqual(entry["hex"], "0x0005")
        self.assertEqual(entry["bits"], "0000000000101")
        self.assertEqual(entry["segments"], ["A", "C"])


class RuleTest(unittest.TestCase):
    def rules(self, data, **kwargs) -> list[str]:
        return [finding.rule for finding in glyphfile.validate(data, **kwargs).findings]

    def assert_only(self, data, rule: str, **kwargs) -> glyphfile.Report:
        """어긋남이 그 규칙에서만 나오고, 규칙의 무게대로 통과/실패가 갈리는지 봅니다."""
        report = glyphfile.validate(data, **kwargs)
        found = [finding.rule for finding in report.findings]
        self.assertTrue(found, "어긋남을 찾지 못했습니다")
        self.assertEqual(set(found), {rule}, [str(finding) for finding in report.findings])
        self.assertFalse(report.passed(strict=True))
        if rule in glyphfile.PROPOSED_RULES:
            self.assertTrue(report.passed(), "제안 규칙은 기본으로는 실패가 아닙니다")
            self.assertEqual(report.errors, ())
        else:
            self.assertFalse(report.passed(), "확정 규칙의 어긋남은 실패여야 합니다")
            self.assertTrue(report.errors)
        return report

    def test_only_r5_and_r6_are_proposals(self):
        self.assertEqual(glyphfile.PROPOSED_RULES, {"R5", "R6"})

    # R1 — 40개가 모두 정의되어 있습니다
    def test_r1_missing_glyph(self):
        data = make_data()
        del data["glyphs"]["ㅎ"]
        refresh_stats(data)
        report = self.assert_only(data, "R1")
        self.assertEqual(report.glyph_count, 39)

    def test_r1_undefined_glyph(self):
        data = make_data()
        data["glyphs"]["ㅎ"]["defined"] = False
        self.assert_only(data, "R1")

    # R2 — 마스크가 서로 겹치지 않습니다
    def test_r2_duplicate_mask(self):
        # ㅎ과 ㄲ: 파일에 적힌 순서(ㅎ → ㄲ)와 코드포인트 순서(ㄲ → ㅎ)가 반대인 쌍입니다.
        data = make_data()
        set_mask(data, "ㄲ", data["glyphs"]["ㅎ"]["mask"])
        self.assertEqual(data["stats"]["duplicatePatterns"], [["ㅎ", "ㄲ"]])
        report = self.assert_only(data, "R2")
        self.assertEqual(len(report.findings), 1)
        self.assertIn("ㅎ", report.findings[0].message)
        self.assertIn("ㄲ", report.findings[0].message)

    def test_r2_does_not_count_undefined_glyphs_as_duplicates(self):
        # 마스크 0은 "아직 정의하지 않음"입니다. 여러 개 있어도 중복으로 치지 않습니다.
        data = make_data()
        set_mask(data, "ㅎ", 0)
        set_mask(data, "ㅣ", 0)
        self.assertEqual(set(self.rules(data)), {"R1", "R6"})

    # R3 — bit 13–15가 0입니다
    def test_r3_reserved_bit_set(self):
        for mask in (0x2000, 0x4001, 0x8000, 0xFFFF, 0x10000, -1, 10**5000):
            with self.subTest(mask=mask if mask < 10**9 else "매우 큰 정수"):
                data = make_data()
                data["glyphs"]["ㅎ"] = {**entry_for("ㅎ", "consonant", 0), "defined": True, "mask": mask}
                refresh_stats(data)
                report = self.assert_only(data, "R3")
                self.assertEqual(report.glyph_count, 40)
                str(report.findings[0])  # 메시지를 만들 때 오류가 나지 않습니다

    def test_r3_largest_13bit_mask_is_allowed(self):
        data = make_data()
        set_mask(data, "ㅎ", 0x1FFF)
        self.assertEqual(self.rules(data), [])

    # R4 — 파생 필드가 mask와 일치합니다
    def test_r4_wrong_hex(self):
        data = make_data()
        data["glyphs"]["ㅎ"]["hex"] = "0x0000"
        self.assert_only(data, "R4")

    def test_r4_lowercase_hex(self):
        data = make_data()
        set_mask(data, "ㅎ", 0x0ABC)
        data["glyphs"]["ㅎ"]["hex"] = "0x0abc"
        self.assert_only(data, "R4")

    def test_r4_wrong_bits(self):
        data = make_data()
        data["glyphs"]["ㅎ"]["bits"] = "1" * 13
        self.assert_only(data, "R4")

    def test_r4_segments_in_wrong_order(self):
        data = make_data()
        set_mask(data, "ㅎ", 0b111 << 10)  # 가짜 마스크(1–40)와 겹치지 않는 값
        data["glyphs"]["ㅎ"]["segments"] = ["M", "L", "K"]
        self.assert_only(data, "R4")

    # R5 · R6 — 제안 규칙
    def test_r5_wrong_category_is_a_proposal(self):
        data = make_data()
        data["glyphs"]["ㅎ"]["category"] = "vowel"
        self.assert_only(data, "R5")

    def test_r6_zero_mask_is_a_proposal(self):
        data = make_data()
        set_mask(data, "ㅎ", 0)
        data["glyphs"]["ㅎ"]["defined"] = True
        self.assert_only(data, "R6")

    # format — 구조
    def test_format_name_and_version(self):
        for field, value in (("format", "other"), ("version", 2), ("version", 1.0), ("version", True)):
            with self.subTest(field=field, value=value):
                data = make_data()
                data[field] = value
                self.assert_only(data, "format")

    def test_format_exported_at_must_be_an_iso_utc_time(self):
        for value in (None, 0, "", "yesterday", "2000-01-01", "2000-01-01T00:00:00+09:00", 'x"; import os; "'):
            with self.subTest(value=value):
                data = make_data()
                data["exportedAt"] = value
                self.assert_only(data, "format")
        data = make_data()
        del data["exportedAt"]
        self.assert_only(data, "format")
        for value in ("2000-01-01T00:00:00Z", "2026-11-23T02:12:53.056Z"):
            data = make_data()
            data["exportedAt"] = value
            self.assertEqual(self.rules(data), [])

    def test_format_bit_order_must_be_text(self):
        data = make_data()
        data["bitOrder"] = None
        self.assert_only(data, "format")

    def test_format_segments_table(self):
        def broken(change) -> dict:
            data = make_data()
            change(data["segments"])
            return data

        cases = {
            "뒤집힌 순서": lambda s: s.reverse(),
            "12개뿐": lambda s: s.pop(),
            "bit 값이 다름": lambda s: s[0].update(bit=5),
            "bit가 true": lambda s: s[1].update(bit=True),
            "bit가 실수": lambda s: s[2].update(bit=2.0),
            "id가 다름": lambda s: s[0].update(id="a"),
            "name이 없음": lambda s: s[0].pop("name"),
            "항목이 객체가 아님": lambda s: s.__setitem__(0, "A"),
        }
        for label, change in cases.items():
            with self.subTest(label):
                self.assert_only(broken(change), "format")

    def test_format_unknown_key(self):
        data = make_data()
        old_letter = chr(0x317F)  # 옛한글 반시옷 — 인벤토리 밖
        data["glyphs"][old_letter] = entry_for(old_letter, "consonant", 0x1000)
        refresh_stats(data)
        self.assert_only(data, "format")

    def test_format_mask_must_be_an_integer(self):
        for value in (True, 1.0, "1", None, [1]):
            with self.subTest(value=value):
                data = make_data()
                data["glyphs"]["ㅎ"]["mask"] = value
                refresh_stats(data)  # 요약은 본문과 맞게 — 형 검사만 걸리게 합니다
                report = self.assert_only(data, "format")
                self.assertEqual(len(report.findings), 1)
                self.assertIn("'mask'", report.findings[0].message)

    def test_format_every_glyph_field_is_required(self):
        for field in ("category", "compat", "defined", "mask", "hex", "bits", "segments", "note"):
            with self.subTest(field=field):
                data = make_data()
                del data["glyphs"]["ㅎ"][field]
                refresh_stats(data)
                report = glyphfile.validate(data)
                messages = [f.message for f in report.findings if f.rule == "format"]
                self.assertTrue(any(repr(field) in message for message in messages), messages)
                self.assertFalse(report.passed())

    def test_format_wrong_compat(self):
        data = make_data()
        data["glyphs"]["ㅎ"]["compat"] = "U+0000"
        self.assert_only(data, "format")

    def test_format_stats_disagree_with_body(self):
        cases = (("total", 39), ("total", 40.0), ("defined", 39), ("defined", True), ("duplicatePatterns", [["ㄱ", "ㄴ"]]))
        for field, value in cases:
            with self.subTest(field=field, value=value):
                data = make_data()
                data["stats"][field] = value
                self.assert_only(data, "format")
        data = make_data()
        data["stats"] = []
        self.assert_only(data, "format")

    def test_format_not_an_object(self):
        self.assert_only([], "format")
        self.assert_only({"format": "hangul-13seg-glyphs", "version": 1}, "format")
        data = make_data()
        data["glyphs"]["ㅎ"] = 7
        refresh_stats(data)
        self.assertIn("format", self.rules(data))

    def test_format_duplicate_json_keys(self):
        self.assert_only(make_data(), "format", duplicate_keys=["ㄱ"])


class RobustnessTest(unittest.TestCase):
    """이상한 입력에도 예외 대신 어긋남을 돌려주는지."""

    def test_glyph_key_that_is_not_text(self):
        data = make_data()
        data["glyphs"][1] = entry_for("ㄱ", "consonant", 1)
        report = glyphfile.validate(data)
        self.assertIn("format", [f.rule for f in report.findings])
        self.assertFalse(report.passed())

    def test_lone_surrogate_key_can_be_printed(self):
        data = make_data()
        surrogate = chr(0xD800)
        data["glyphs"][surrogate] = {**entry_for("ㄱ", "consonant", 1), "compat": "U+D800"}
        refresh_stats(data)
        report = glyphfile.validate(data)
        for finding in report.findings:
            str(finding).encode("utf-8")  # 낱 대리 문자가 그대로 나오면 여기서 오류가 납니다

    def test_validate_does_not_modify_its_input(self):
        data = make_data()
        before = copy.deepcopy(data)
        glyphfile.validate(data)
        glyphfile.masks_of(data)
        self.assertEqual(data, before)


class FileTest(unittest.TestCase):
    def write(self, content: str | bytes) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "glyphs.json"
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)
        return path

    def assert_unreadable(self, content: str | bytes) -> None:
        report = glyphfile.validate_file(self.write(content))
        self.assertEqual([f.rule for f in report.findings], ["format"])
        self.assertFalse(report.passed())

    def test_load_reports_duplicate_keys(self):
        path = self.write('{"version": 2, "version": 1, "glyphs": {"ㄱ": {"mask": 1}, "ㄱ": {"mask": 2}}}')
        data, duplicates = glyphfile.load(path)
        self.assertEqual(sorted(duplicates), ["version", "ㄱ"])
        self.assertEqual(data["glyphs"]["ㄱ"]["mask"], 2)
        self.assertEqual(data["version"], 1)

    def test_validate_file_round_trip(self):
        path = self.write(json.dumps(make_data(), ensure_ascii=False))
        self.assertTrue(glyphfile.validate_file(path).passed(strict=True))

    def test_validate_file_with_broken_json(self):
        self.assert_unreadable("{not json")

    def test_validate_file_with_text_that_is_not_utf8(self):
        self.assert_unreadable(json.dumps(make_data(), ensure_ascii=False).encode("cp949"))

    def test_validate_file_with_pathological_json(self):
        self.assert_unreadable("[" * 100_000)  # 지나치게 깊은 중첩
        self.assert_unreadable('{"version": ' + "9" * 5000 + "}")  # 자릿수가 지나치게 많은 정수

    def test_validate_file_missing_file_raises(self):
        with self.assertRaises(OSError):
            glyphfile.validate_file(GLYPH_FILE.with_name("no-such-file.json"))


class MasksOfTest(unittest.TestCase):
    def test_returns_masks_in_inventory_order_whatever_the_file_order(self):
        data = make_data()
        data["glyphs"] = dict(reversed(list(data["glyphs"].items())))
        masks = glyphfile.masks_of(data)
        self.assertEqual("".join(masks), "".join(glyphfile.INVENTORY.values()))
        self.assertEqual(list(masks.values()), list(range(1, 41)))

    def test_refuses_data_that_fails_any_rule(self):
        broken = make_data()
        set_mask(broken, "ㅎ", broken["glyphs"]["ㄱ"]["mask"])
        with self.assertRaises(ValueError):
            glyphfile.masks_of(broken)
        proposal_only = make_data()
        proposal_only["glyphs"]["ㅎ"]["category"] = "vowel"
        with self.assertRaises(ValueError):
            glyphfile.masks_of(proposal_only)
        with self.assertRaises(ValueError):
            glyphfile.masks_of(make_data(), duplicate_keys=["ㄱ"])


@unittest.skipUnless(GLYPH_FILE.exists(), "글리프 정본이 없습니다")
class CanonicalFileTest(unittest.TestCase):
    """레포에 들어 있는 정본이 모든 규칙을 통과하는지."""

    def test_canonical_file_passes_every_rule(self):
        report = glyphfile.validate_file(GLYPH_FILE)
        self.assertEqual([str(finding) for finding in report.findings], [])
        self.assertEqual(report.glyph_count, 40)


if __name__ == "__main__":
    unittest.main()
