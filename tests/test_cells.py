"""자모 키 ↔ 셀 테스트.

글리프의 실제 마스크 값을 여기에 옮겨 적지 않습니다. 기대값은 글리프 표에서 가져옵니다.
"""

import array
import copy
import enum
import hashlib
import importlib.util
import json
import pickle
import random
import tempfile
import unittest
from pathlib import Path

import han13seg
from han13seg import _glyph_table, cells, glyphfile, jamo
from han13seg.cells import BLANK, GLYPH_MASKS, DecodeError, EncodeError, decode, encode

from . import GLYPH_FILE, ROOT
from .test_glyphfile import make_data

SYLLABLES = [chr(code) for code in range(0xAC00, 0xD7A4)]


def unused_mask() -> int:
    """글리프 표에 없는 13bit 값 하나."""
    used = set(GLYPH_MASKS.values())
    return next(mask for mask in range(1, 0x2000) if mask not in used)


def load_generator():
    path = ROOT / "tools" / "gen_glyph_table.py"
    spec = importlib.util.spec_from_file_location("gen_glyph_table", path)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    return generator


class IntLike:
    """`__index__`만 가진 정수형. numpy 정수처럼 int의 하위형이 아닌 값을 흉내 냅니다."""

    def __init__(self, value: int) -> None:
        self.value = value

    def __index__(self) -> int:
        return self.value


class TableTest(unittest.TestCase):
    def test_table_covers_exactly_the_40_jamo_keys(self):
        self.assertEqual(set(GLYPH_MASKS), set(jamo.JAMO_KEYS))

    def test_table_is_in_inventory_order(self):
        self.assertEqual("".join(GLYPH_MASKS), "".join(glyphfile.INVENTORY.values()))

    def test_masks_are_distinct_13bit_and_nonzero(self):
        masks = list(GLYPH_MASKS.values())
        self.assertEqual(len(set(masks)), 40)
        for mask in masks:
            self.assertTrue(0 < mask < 0x2000)

    def test_table_is_read_only(self):
        with self.assertRaises(TypeError):
            GLYPH_MASKS["ㄱ"] = 0

    def test_provenance_is_exported(self):
        self.assertEqual(cells.GLYPH_SOURCE_SHA256, _glyph_table.SOURCE_SHA256)
        self.assertEqual(cells.GLYPH_SOURCE_EXPORTED_AT, _glyph_table.SOURCE_EXPORTED_AT)
        self.assertRegex(cells.GLYPH_SOURCE_SHA256, r"^[0-9a-f]{64}$")

    def test_every_public_name_exists(self):
        for module in (han13seg, cells, jamo, glyphfile):
            for name in module.__all__:
                self.assertTrue(hasattr(module, name), f"{module.__name__}.{name}")
        self.assertLessEqual(set(cells.__all__), set(han13seg.__all__))


@unittest.skipUnless(GLYPH_FILE.exists(), "글리프 정본이 없습니다")
class GeneratedTableTest(unittest.TestCase):
    """커밋된 생성물이 정본과 같은지. 다르면 `python tools/gen_glyph_table.py`를 돌립니다."""

    def test_source_hash_matches_canonical_file(self):
        digest = hashlib.sha256(GLYPH_FILE.read_bytes()).hexdigest()
        self.assertEqual(_glyph_table.SOURCE_SHA256, digest)

    def test_generated_file_is_up_to_date(self):
        generator = load_generator()
        self.assertEqual(generator.TARGET.read_text(encoding="utf-8"), generator.render())


class GeneratorTest(unittest.TestCase):
    """생성 스크립트 자체. 가짜 글리프 데이터로 시험합니다."""

    def source(self, data: dict) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "glyphs.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def test_output_is_a_module_holding_the_same_masks(self):
        data = make_data()
        path = self.source(data)
        namespace: dict = {}
        exec(load_generator().render(path), namespace)
        self.assertEqual(namespace["GLYPH_MASKS"], glyphfile.masks_of(data))
        self.assertEqual(namespace["SOURCE_EXPORTED_AT"], data["exportedAt"])
        self.assertEqual(namespace["SOURCE_SHA256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_output_is_deterministic(self):
        path = self.source(make_data())
        generator = load_generator()
        self.assertEqual(generator.render(path), generator.render(path))

    def test_refuses_a_file_that_fails_validation(self):
        generator = load_generator()
        duplicate = make_data()
        duplicate["glyphs"]["ㅎ"]["mask"] = duplicate["glyphs"]["ㄱ"]["mask"]
        unsafe_text = make_data()
        unsafe_text["exportedAt"] = 'x"; raise SystemExit; "'
        for data in (duplicate, unsafe_text):
            with self.assertRaises(ValueError):
                generator.render(self.source(data))


class EncodeTest(unittest.TestCase):
    def test_one_cell_per_jamo_key(self):
        self.assertEqual(encode("가"), [GLYPH_MASKS["ㄱ"], GLYPH_MASKS["ㅏ"]])
        self.assertEqual(encode("값"), [GLYPH_MASKS[key] for key in "ㄱㅏㅂㅅ"])
        self.assertEqual(encode(""), [])

    def test_initial_and_final_share_a_glyph(self):
        first, _, last = encode("각")
        self.assertEqual(first, last)

    def test_space_is_a_blank_cell(self):
        self.assertEqual(encode(" "), [BLANK])
        self.assertEqual(encode("가 나"), [*encode("가"), BLANK, *encode("나")])

    def test_cells_are_13bit_values_from_the_table(self):
        known = set(GLYPH_MASKS.values())
        for syllable in SYLLABLES:
            for cell in encode(syllable):
                self.assertIn(cell, known)

    def test_strict_rejects_what_has_no_cell(self):
        cases = (("가A", "A", 1), ("1", "1", 0), ("값A", "A", 1), ("값이 A", "A", 3))
        for text, char, index in cases:
            with self.subTest(text=text):
                with self.assertRaises(EncodeError) as caught:
                    encode(text)
                self.assertEqual(caught.exception.char, char)
                self.assertEqual(caught.exception.index, index)

    def test_only_u0020_is_a_blank_cell(self):
        # 탭 · 줄바꿈 · 캐리지 리턴 · 줄 바꿈 없는 공백 · 전각 공백에는 셀이 없습니다.
        for code in (0x09, 0x0A, 0x0D, 0xA0, 0x3000):
            with self.subTest(code=f"U+{code:04X}"):
                with self.assertRaises(EncodeError) as caught:
                    encode("가" + chr(code))
                self.assertEqual(caught.exception.char, chr(code))
                self.assertEqual(caught.exception.index, 1)

    def test_replace_and_ignore(self):
        self.assertEqual(encode("가A나", errors="replace"), [*encode("가"), BLANK, *encode("나")])
        self.assertEqual(encode("가A나", errors="ignore"), [*encode("가"), *encode("나")])

    def test_unknown_error_mode(self):
        with self.assertRaises(ValueError):
            encode("가", errors="skip")
        with self.assertRaises(ValueError):
            decode([], errors="skip")


class DecodeTest(unittest.TestCase):
    def test_blank_is_a_space(self):
        self.assertEqual(decode([BLANK]), " ")
        self.assertEqual(decode([]), "")

    def test_accepts_any_iterable_of_integers(self):
        stream = encode("값이 싸다")
        self.assertEqual(decode(iter(stream)), "값이 싸다")
        self.assertEqual(decode(tuple(stream)), "값이 싸다")
        self.assertEqual(decode(array.array("H", stream)), "값이 싸다")
        self.assertEqual(decode([IntLike(cell) for cell in stream]), "값이 싸다")
        self.assertEqual(decode([IntLike(cell) for cell in stream], errors="replace"), "값이 싸다")
        named = enum.IntEnum("Named", {"KIYEOK": GLYPH_MASKS["ㄱ"]})
        self.assertEqual(decode([named.KIYEOK]), "ㄱ")

    def test_strict_names_the_reason(self):
        mask = GLYPH_MASKS["ㄱ"]
        cases = (
            (unused_mask(), "unknown-cell", "글리프 표에 없는"),
            (mask | 0x2000, "reserved-bits", "예약 비트"),
            (0x8000, "reserved-bits", "예약 비트"),
            (0x10000, "out-of-range", "16bit"),
            (-1, "out-of-range", "16bit"),
        )
        for bad, reason, text in cases:
            with self.subTest(cell=bad):
                with self.assertRaises(DecodeError) as caught:
                    decode([mask, bad])
                self.assertEqual(caught.exception.reason, reason)
                self.assertEqual(caught.exception.cell, bad)
                self.assertEqual(caught.exception.index, 1)
                self.assertIn(text, str(caught.exception))
        with self.assertRaises(DecodeError) as caught:
            decode([-1])
        self.assertIn("-0x1", str(caught.exception))

    def test_values_that_are_not_integers_are_always_rejected(self):
        mask = GLYPH_MASKS["ㄱ"]
        for bad in (1.5, 0.0, float(mask), "ㄱ", None, [1], True, False):
            for mode in ("strict", "replace", "ignore"):
                with self.subTest(cell=bad, errors=mode):
                    with self.assertRaises(DecodeError) as caught:
                        decode([mask, bad], errors=mode)
                    self.assertEqual(caught.exception.reason, "not-int")
                    self.assertEqual(caught.exception.index, 1)

    def test_replace_and_ignore(self):
        stream = [*encode("가"), unused_mask(), 0x4000, 0x10000, *encode("나")]
        self.assertEqual(decode(stream, errors="replace"), "가" + cells.REPLACEMENT * 3 + "나")
        self.assertEqual(decode(stream, errors="ignore"), "가나")

    def test_errors_are_value_errors(self):
        self.assertTrue(issubclass(EncodeError, cells.CellError))
        self.assertTrue(issubclass(DecodeError, cells.CellError))
        self.assertTrue(issubclass(cells.CellError, ValueError))

    def test_errors_survive_pickling_and_copying(self):
        # 다른 프로세스에서 난 오류를 되돌려받으려면 pickle이 되어야 합니다.
        # 여기서 pickle로 되읽는 것은 이 테스트가 방금 만든 객체뿐입니다.
        encode_error = EncodeError("A", 3)
        decode_error = DecodeError(0x4000, 5, "reserved-bits")
        for error in (encode_error, decode_error):
            for clone in (pickle.loads(pickle.dumps(error)), copy.copy(error)):
                self.assertIs(type(clone), type(error))
                self.assertEqual(str(clone), str(error))
                self.assertEqual(vars(clone), vars(error))
        self.assertIn("U+0041", str(encode_error))
        self.assertIn("0x4000", str(decode_error))


class RoundTripTest(unittest.TestCase):
    """성공 지표: 텍스트 → 13bit 코드 → 텍스트가 100% 일치합니다."""

    def test_every_syllable(self):
        for syllable in SYLLABLES:
            self.assertEqual(decode(encode(syllable)), syllable)

    def test_all_syllables_in_one_text(self):
        text = " ".join("".join(SYLLABLES[start : start + 28]) for start in range(0, 11172, 28))
        self.assertEqual(decode(encode(text)), text)

    def test_every_boundary(self):
        first = [chr(0xAC00 + (l * 21 + 8) * 28 + t) for l in range(19) for t in range(28)]
        second = [chr(0xAC00 + (l * 21 + 13) * 28 + t) for l in range(19) for t in range(28)]
        for a in first:
            line = " ".join(a + b for b in second)
            if decode(encode(line)) != line:
                for b in second:
                    self.assertEqual(decode(encode(a + b)), a + b)

    def test_random_sentences(self):
        rng = random.Random(1313)
        for _ in range(20000):
            words = [
                "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(1, 6)))
                for _ in range(rng.randint(1, 5))
            ]
            text = " ".join(words)
            if decode(encode(text)) != text:
                self.fail(f"왕복이 어긋납니다: {text!r} → {decode(encode(text))!r}")

    def test_decode_then_encode_gives_the_same_cells(self):
        rng = random.Random(99)
        pool = [*GLYPH_MASKS.values(), BLANK]
        for _ in range(5000):
            stream = [rng.choice(pool) for _ in range(rng.randint(0, 12))]
            self.assertEqual(encode(decode(stream)), stream)


if __name__ == "__main__":
    unittest.main()
