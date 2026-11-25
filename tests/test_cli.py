"""명령줄 도구와 문서 속 예제 테스트."""

import contextlib
import doctest
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import han13seg
from han13seg import asciitable, cells, jamo
from han13seg.__main__ import _prepare_stream, main

from . import GLYPH_FILE
from .test_glyphfile import make_data, set_mask


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ValidateCommandTest(unittest.TestCase):
    def write(self, data: dict) -> str:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "glyphs.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return str(path)

    @unittest.skipUnless(GLYPH_FILE.exists(), "글리프 정본이 없습니다")
    def test_canonical_file_passes(self):
        for extra in ((), ("--strict",)):
            code, out, _ = run("validate", str(GLYPH_FILE), *extra)
            self.assertEqual(code, 0)
            self.assertIn("통과", out)
            self.assertIn("글리프 40개", out)

    def test_confirmed_rule_fails_without_strict(self):
        data = make_data()
        set_mask(data, "ㅎ", data["glyphs"]["ㄱ"]["mask"])  # R2: 마스크 중복
        code, out, _ = run("validate", self.write(data))
        self.assertEqual(code, 1)
        self.assertIn("실패", out)
        self.assertIn("R2", out)

    def test_proposed_rule_fails_only_with_strict(self):
        data = make_data()
        data["glyphs"]["ㅎ"]["category"] = "vowel"  # R5: 제안 규칙
        path = self.write(data)
        code, out, _ = run("validate", path)
        self.assertEqual(code, 0)
        self.assertIn("제안", out)
        self.assertEqual(run("validate", path, "--strict")[0], 1)

    def test_missing_file(self):
        code, _, err = run("validate", str(GLYPH_FILE.with_name("no-such-file.json")))
        self.assertEqual(code, 2)
        self.assertTrue(err)


class ConvertCommandTest(unittest.TestCase):
    def test_encode_then_decode(self):
        code, out, _ = run("encode", "값이 싸다")
        self.assertEqual(code, 0)
        keys, words = out.splitlines()
        self.assertEqual(keys, "ㄱㅏㅂㅅㅇㅣ ㅆㅏㄷㅏ")
        self.assertEqual(len(words.split()), len(keys))
        code, out, _ = run("decode", *words.split())
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "값이 싸다")

    def test_encode_rejects_what_has_no_cell(self):
        code, out, err = run("encode", "가A")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("U+0041", err)

    def test_key_line_lines_up_with_the_cells(self):
        for mode, expected in (("ignore", "ㄱㅏㄴㅏ"), ("replace", "ㄱㅏ ㄴㅏ")):
            with self.subTest(errors=mode):
                code, out, _ = run("encode", "가A나", "--errors", mode)
                self.assertEqual(code, 0)
                keys, words = out.splitlines()
                self.assertEqual(keys, expected)
                self.assertEqual(len(words.split()), len(keys))

    def test_decode_rejects_bad_input(self):
        code, _, err = run("decode", "ㄱㅏ")  # encode의 첫 줄을 잘못 넣은 경우
        self.assertEqual(code, 1)
        self.assertIn("16진", err)
        code, _, err = run("decode", "FFFF")
        self.assertEqual(code, 1)
        self.assertIn("예약 비트", err)


class StreamTest(unittest.TestCase):
    """출력 스트림을 손보는 규칙: 한글을 담을 수 있으면 인코딩을 건드리지 않습니다."""

    def stream(self, encoding: str) -> io.TextIOWrapper:
        return io.TextIOWrapper(io.BytesIO(), encoding=encoding)

    def test_keeps_an_encoding_that_can_hold_hangul(self):
        for encoding in ("utf-8", "cp949"):
            stream = self.stream(encoding)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PYTHONIOENCODING", None)
                _prepare_stream(stream)
            self.assertEqual(stream.encoding.lower().replace("_", "-"), encoding)
            self.assertEqual(stream.errors, "backslashreplace")

    def test_switches_to_utf8_when_the_encoding_cannot_hold_hangul(self):
        stream = self.stream("cp1252")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PYTHONIOENCODING", None)
            _prepare_stream(stream)
        self.assertEqual(stream.encoding.lower(), "utf-8")

    def test_respects_an_explicit_choice(self):
        stream = self.stream("cp1252")
        with mock.patch.dict(os.environ, {"PYTHONIOENCODING": "cp1252"}):
            _prepare_stream(stream)
        self.assertEqual(stream.encoding.lower(), "cp1252")
        print("가", file=stream)  # 오류 대신 이스케이프로 적힙니다
        stream.flush()
        self.assertIn(rb"\uac00", stream.buffer.getvalue())

    def test_unencodable_text_does_not_crash(self):
        stream = self.stream("utf-8")
        _prepare_stream(stream)
        print(chr(0xD800), file=stream)  # 낱 대리 문자
        stream.flush()
        self.assertIn(rb"\ud800", stream.buffer.getvalue())

    def test_objects_without_reconfigure_are_left_alone(self):
        _prepare_stream(io.StringIO())


def load_tests(loader, tests, ignore):
    """문서 문자열 속의 예제(`>>>`)도 함께 돌립니다."""
    for module in (han13seg, jamo, cells, asciitable):
        tests.addTests(doctest.DocTestSuite(module))
    return tests


if __name__ == "__main__":
    unittest.main()
