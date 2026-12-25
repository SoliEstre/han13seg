"""배포 묶음 도구(tools/build_release.py). 폰트 자체는 test_font가 봅니다. 여기서는 무엇을 어디에 담는지를 봅니다."""

import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

from . import ROOT

try:
    import brotli  # noqa: F401

    from han13seg import font

    _spec = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
    release = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(release)
except ImportError:
    release = None


@unittest.skipUnless(release, "fontTools 또는 brotli가 없습니다")
class ReleaseTest(unittest.TestCase):
    def test_every_kind_is_made_for_every_way_of_showing_unlit_segments(self):
        jobs = release.jobs()
        self.assertEqual(len(jobs), 4 * (1 + 24))
        self.assertEqual(len(set(jobs)), len(jobs))
        families = [
            font._default_family(release.GHOSTS[folder]) if kind is None else font.variant_family(kind[1], kind[0], release.GHOSTS[folder], extras=kind[2])
            for folder, kind in jobs
        ]
        self.assertEqual(len(set(families)), len(jobs))  # 함께 설치해도 이름이 겹치지 않습니다

    def test_files_are_sorted_by_format(self):
        with tempfile.TemporaryDirectory() as out:
            made = release.make("plain", (13, "jack", False), out)
            self.assertEqual(sorted(made), ["plain/ttf/Han13Seg13Jack-Regular.ttf", "plain/woff2/Han13Seg13Jack-Regular.woff2"])
            self.assertTrue(all((Path(out) / path).is_file() for path in made))

    def test_the_archive_does_not_depend_on_when_it_is_made(self):
        with tempfile.TemporaryDirectory() as out:
            folder = Path(out) / "x"
            (folder / "b").mkdir(parents=True)
            (folder / "b" / "2.txt").write_bytes(b"two")
            (folder / "1.txt").write_bytes(b"one")
            release.pack(folder, Path(out) / "a.zip")
            (folder / "1.txt").write_bytes(b"one")  # 시각만 바뀝니다
            release.pack(folder, Path(out) / "b.zip")
            self.assertEqual((Path(out) / "a.zip").read_bytes(), (Path(out) / "b.zip").read_bytes())
            with zipfile.ZipFile(Path(out) / "a.zip") as bundle:
                self.assertEqual(bundle.namelist(), ["x/1.txt", "x/b/2.txt"])
