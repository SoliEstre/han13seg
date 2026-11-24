"""텍스트 ↔ 자모 키 테스트."""

import json
import random
import unicodedata
import unittest

from han13seg import jamo
from han13seg.jamo import Role, Token, decompose, recompose, tokenize

from . import ROOT

SYLLABLES = [chr(code) for code in range(0xAC00, 0xD7A4)]


def letter_name(char: str) -> str:
    """유니코드 글자 이름에서 자모의 이름 부분만 떼어 냅니다. 예: 'KIYEOK-SIOS'."""
    return unicodedata.name(char).rsplit(" ", 1)[1]


def compat_keys(conjoining: str) -> str:
    """결합형 자모 하나를 유니코드 DB만으로 자모 키로 옮깁니다 (코어의 표를 쓰지 않습니다)."""
    parts = letter_name(conjoining).split("-")
    return "".join(unicodedata.lookup(f"HANGUL LETTER {part}") for part in parts)


class TableTest(unittest.TestCase):
    """코어의 표가 유니코드 DB와 맞는지."""

    def test_sizes(self):
        self.assertEqual(len(jamo.CHOSEONG), 19)
        self.assertEqual(len(jamo.JUNGSEONG), 21)
        self.assertEqual(len(jamo.JONGSEONG), 27)
        self.assertEqual(len(jamo.JAMO_KEYS), 40)
        self.assertEqual(len(set(jamo.JAMO_KEYS)), 40)

    def test_jamo_keys_are_in_unicode_order(self):
        self.assertEqual(jamo.JAMO_KEYS, jamo.CHOSEONG + jamo.JUNGSEONG)
        self.assertEqual(jamo.CONSONANTS, "".join(sorted(jamo.CONSONANTS)))
        self.assertEqual(jamo.VOWELS, "".join(sorted(jamo.VOWELS)))

    def test_compound_finals_table_is_read_only(self):
        with self.assertRaises(TypeError):
            jamo.COMPOUND_FINALS["ㄳ"] = "ㄱㄱ"

    def test_choseong_matches_unicode_names(self):
        for offset, key in enumerate(jamo.CHOSEONG):
            self.assertEqual(letter_name(chr(0x1100 + offset)), letter_name(key))

    def test_jungseong_matches_unicode_names(self):
        for offset, key in enumerate(jamo.JUNGSEONG):
            self.assertEqual(letter_name(chr(0x1161 + offset)), letter_name(key))

    def test_jongseong_matches_unicode_names(self):
        for offset, key in enumerate(jamo.JONGSEONG):
            self.assertEqual(letter_name(chr(0x11A8 + offset)), letter_name(key))

    def test_compound_finals_are_exactly_the_hyphenated_compat_consonants(self):
        hyphenated = {
            chr(code) for code in range(0x3131, 0x314F) if "-" in letter_name(chr(code))
        }
        self.assertEqual(set(jamo.COMPOUND_FINALS), hyphenated)
        self.assertEqual(len(hyphenated), 11)

    def test_compound_finals_split_as_their_names_say(self):
        for compound, pair in jamo.COMPOUND_FINALS.items():
            names = [letter_name(part) for part in pair]
            self.assertEqual("-".join(names), letter_name(compound))

    def test_every_jamo_key_is_a_compat_jamo(self):
        for key in jamo.JAMO_KEYS:
            self.assertTrue(0x3131 <= ord(key) <= 0x3163)
            self.assertNotIn(key, jamo.COMPOUND_FINALS)


class DecomposeTest(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(decompose("값"), "ㄱㅏㅂㅅ")
        self.assertEqual(decompose("깎"), "ㄲㅏㄲ")
        self.assertEqual(decompose("있다"), "ㅇㅣㅆㄷㅏ")
        self.assertEqual(decompose("값이 싸다"), "ㄱㅏㅂㅅㅇㅣ ㅆㅏㄷㅏ")
        self.assertEqual(decompose(""), "")

    def test_all_syllables_match_unicode_nfd(self):
        for syllable in SYLLABLES:
            expected = "".join(compat_keys(c) for c in unicodedata.normalize("NFD", syllable))
            self.assertEqual(decompose(syllable), expected, syllable)

    def test_already_decomposed_input_gives_the_same_keys(self):
        for syllable in SYLLABLES[::7]:
            nfd = unicodedata.normalize("NFD", syllable)
            self.assertEqual(decompose(nfd), decompose(syllable), syllable)

    def test_cell_count_is_two_to_four(self):
        lengths = {len(decompose(syllable)) for syllable in SYLLABLES}
        self.assertEqual(lengths, {2, 3, 4})

    def test_output_uses_only_jamo_keys(self):
        keys = set(jamo.JAMO_KEYS)
        for syllable in SYLLABLES:
            self.assertLessEqual(set(decompose(syllable)), keys)

    def test_compat_jamo_map_to_themselves(self):
        for key in jamo.JAMO_KEYS:
            self.assertEqual(decompose(key), key)

    def test_standalone_compound_consonant_takes_two_cells(self):
        self.assertEqual(decompose("ㄳ"), "ㄱㅅ")
        self.assertEqual(decompose("ㅄ"), "ㅂㅅ")

    def test_other_characters_pass_through_untouched(self):
        others = {
            "ASCII": "A1!",
            "탭과 줄바꿈": chr(0x09) + chr(0x0A),
            "합성된 라틴 글자": chr(0x00E9),
            "결합 부호가 붙은 라틴 글자": "e" + chr(0x0301),
            "옹스트롬 기호 (NFD를 걸면 바뀌는 글자)": chr(0x212B),
            "BMP 밖의 글자": chr(0x1F600),
            "한자": chr(0x6F22) + chr(0x5B57),
            "옛한글 호환 자모 (아래아)": chr(0x318D),
            "옛한글 초성": chr(0x1113),
            "중성 채움 문자": chr(0x1160),
            "한글 채움 문자": chr(0x3164),
            "반각 자모": chr(0xFFA1),
        }
        for label, text in others.items():
            with self.subTest(label):
                self.assertEqual(decompose(text), text)
                self.assertEqual(recompose(text), text)
        self.assertEqual(decompose("A가1"), "Aㄱㅏ1")

    def test_decompose_is_idempotent(self):
        for text in ("값이 싸다", "ㅋㅋ가", "가ㅋ", "A가1ㄳ"):
            self.assertEqual(decompose(decompose(text)), decompose(text))


class TokenizeTest(unittest.TestCase):
    def test_roles_and_indexes(self):
        self.assertEqual(
            tokenize("값이"),
            [
                Token("ㄱ", Role.INITIAL, 0),
                Token("ㅏ", Role.MEDIAL, 0),
                Token("ㅂ", Role.FINAL, 0),
                Token("ㅅ", Role.FINAL, 0),
                Token("ㅇ", Role.INITIAL, 1),
                Token("ㅣ", Role.MEDIAL, 1),
            ],
        )

    def test_source_index_points_at_the_source_character(self):
        text = "A값 ㄳ이"
        for token in tokenize(text):
            source = text[token.source_index]
            self.assertIn(token.char, decompose(source))
        self.assertEqual([t.source_index for t in tokenize(text)], [0, 1, 1, 1, 1, 2, 3, 3, 4, 4])

    def test_token_is_still_an_ordinary_tuple(self):
        token = Token("ㄱ", Role.LETTER, 0)
        self.assertEqual(token.index("ㄱ"), 0)  # 튜플의 index() 메서드가 가려지지 않았습니다
        self.assertEqual(token._fields, ("char", "role", "source_index"))

    def test_letters_and_others(self):
        self.assertEqual(
            tokenize("ㅋ ㄳA"),
            [
                Token("ㅋ", Role.LETTER, 0),
                Token(" ", Role.OTHER, 1),
                Token("ㄱ", Role.LETTER, 2),
                Token("ㅅ", Role.LETTER, 2),
                Token("A", Role.OTHER, 3),
            ],
        )

    def test_conjoining_jamo_roles(self):
        nfd = chr(0x1100) + chr(0x1161) + chr(0x11AA)  # 결합형 초성 ㄱ · 중성 ㅏ · 종성 ㄳ
        tokens = tokenize(nfd)
        self.assertEqual("".join(token.char for token in tokens), "ㄱㅏㄱㅅ")
        self.assertEqual([token.source_index for token in tokens], [0, 1, 2, 2])
        roles = [token.role for token in tokens]
        self.assertEqual(roles, [Role.INITIAL, Role.MEDIAL, Role.FINAL, Role.FINAL])

    def test_range_edges(self):
        # 각 범위의 양 끝은 자모 키가 되고, 바로 바깥은 그대로 지나갑니다.
        ranges = [(0x1100, 0x1112), (0x1161, 0x1175), (0x11A8, 0x11C2), (0x3131, 0x3163), (0xAC00, 0xD7A3)]
        for first, last in ranges:
            with self.subTest(range=f"U+{first:04X}–U+{last:04X}"):
                for code in (first, last):
                    roles = {token.role for token in tokenize(chr(code))}
                    self.assertNotIn(Role.OTHER, roles, f"U+{code:04X}")
                for code in (first - 1, last + 1):
                    self.assertEqual(tokenize(chr(code)), [Token(chr(code), Role.OTHER, 0)], f"U+{code:04X}")


class RecomposeTest(unittest.TestCase):
    def assert_round_trip(self, text: str) -> None:
        self.assertEqual(recompose(decompose(text)), text)

    def test_examples(self):
        for text in ("값이", "넋", "넉사", "닭이", "읽었다", "깎아", "뚫어", "앉아", "달기", "갑시", "닭고기"):
            with self.subTest(text=text):
                self.assert_round_trip(text)

    def test_every_syllable(self):
        for syllable in SYLLABLES:
            self.assertEqual(recompose(decompose(syllable)), syllable)

    def test_every_syllable_from_nfd(self):
        for syllable in SYLLABLES[::5]:
            nfd = unicodedata.normalize("NFD", syllable)
            self.assertEqual(recompose(decompose(nfd)), syllable)

    def test_every_boundary(self):
        """종성 28가지 × 다음 초성 19가지를 포함해, 음절 경계의 모든 조합을 봅니다.

        초성 19 × 종성 28(없음 포함)로 만든 532음절끼리의 모든 쌍(283,024쌍)입니다.
        """
        first = [chr(0xAC00 + (l * 21 + 0) * 28 + t) for l in range(19) for t in range(28)]
        second = [chr(0xAC00 + (l * 21 + 20) * 28 + t) for l in range(19) for t in range(28)]
        for a in first:
            line = " ".join(a + b for b in second)
            if recompose(decompose(line)) != line:  # 틀린 쌍을 찾아 알려 줍니다
                for b in second:
                    self.assertEqual(recompose(decompose(a + b)), a + b)

    def test_random_sentences(self):
        rng = random.Random(13)
        for _ in range(20000):
            words = [
                "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(1, 6)))
                for _ in range(rng.randint(1, 4))
            ]
            text = " ".join(words)
            if recompose(decompose(text)) != text:
                self.fail(f"왕복이 어긋납니다: {text!r} → {recompose(decompose(text))!r}")

    def test_non_jamo_characters_break_runs(self):
        self.assertEqual(recompose("ㄱㅏ ㄱ"), "가 ㄱ")
        self.assertEqual(recompose("ㄱㅏAㄱ"), "가Aㄱ")
        self.assertEqual(recompose("ㄱㅏ\nㄴㅏ"), "가\n나")

    def test_leftover_jamo_stay_as_they_are(self):
        self.assertEqual(recompose("ㅋㅋ"), "ㅋㅋ")
        self.assertEqual(recompose("ㅏ"), "ㅏ")
        self.assertEqual(recompose("ㅠㅠ"), "ㅠㅠ")
        self.assertEqual(recompose("ㅇㅏㅏ"), "아ㅏ")

    def test_tense_consonants_that_cannot_be_finals_stay_outside(self):
        # ㄸ · ㅃ · ㅉ은 받침이 될 수 없습니다.
        self.assertEqual(recompose("ㄱㅏㄸ"), "가ㄸ")
        self.assertEqual(recompose("ㄱㅏㅃ"), "가ㅃ")
        self.assertEqual(recompose("ㄱㅏㅉ"), "가ㅉ")

    def test_recompose_accepts_any_text(self):
        self.assertEqual(recompose("값이 싸다"), "값이 싸다")
        self.assertEqual(recompose(unicodedata.normalize("NFD", "값이 싸다")), "값이 싸다")

    def test_recompose_is_idempotent(self):
        rng = random.Random(7)
        alphabet = jamo.JAMO_KEYS + " " + "ㄳㅄ" + "가힣"
        for _ in range(5000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
            once = recompose(text)
            self.assertEqual(recompose(once), once, text)


class KnownAmbiguityTest(unittest.TestCase):
    """왕복이 깨지는 것으로 알려진 경우의 현재 동작.

    낱자모가 공백 없이 음절 뒤에 붙으면 받침으로 읽힙니다. 규격에서 이 경우의
    처리가 정해지면 이 테스트를 함께 고칩니다.
    """

    def test_stray_consonant_after_a_syllable_becomes_a_final(self):
        self.assertEqual(recompose(decompose("가ㅋ")), "갘")
        self.assertEqual(recompose(decompose("넉ㅅ")), "넋")

    def test_stray_vowel_after_a_syllable_takes_its_final(self):
        self.assertEqual(recompose("각ㅏ"), "가가")
        self.assertEqual(recompose("값ㅣ"), "갑시")
        self.assertEqual(recompose("닭ㅣ"), "달기")
        self.assertEqual(recompose("가ㅏ"), "가ㅏ")

    def test_three_or_more_consonants_after_a_syllable(self):
        self.assertEqual(recompose("ㄷㅏㄹㄱㅋ"), "닭ㅋ")
        self.assertEqual(recompose("ㄱㅏㄹㄱㅅㅎ"), "갉ㅅㅎ")
        self.assertEqual(recompose("ㄱㅏㄱㄱㄱㅏ"), "각ㄱ가")

    def test_stray_jamo_before_a_syllable_survive(self):
        self.assertEqual(recompose(decompose("ㅋㅋ가")), "ㅋㅋ가")

    def test_stray_consonant_then_vowel_becomes_a_syllable(self):
        self.assertEqual(recompose(decompose("ㄱㅏ")), "가")

    def test_standalone_compound_consonant_does_not_come_back(self):
        self.assertEqual(recompose(decompose("ㄳ")), "ㄱㅅ")


class EditorParityTest(unittest.TestCase):
    """글리프 에디터(JavaScript)가 낸 결과와 같은지.

    `tests/data/editor_parity.json`은 에디터의 변환 코드를 그대로 돌려 얻은 표입니다.
    낱자모가 섞인 입력 400건이 들어 있습니다. 재조합 규칙은 에디터에서 먼저 검증됐고,
    이 코어는 그 규칙을 그대로 옮긴 것이어야 합니다.
    """

    def test_same_results_as_the_editor(self):
        data = json.loads((ROOT / "tests" / "data" / "editor_parity.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["cases"]), 400)
        for text, keys, back in data["cases"]:
            with self.subTest(text=text):
                self.assertEqual(decompose(text), keys)
                self.assertEqual(recompose(text), back)


if __name__ == "__main__":
    unittest.main()
