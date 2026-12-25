"""배포 묶음 도구(tools/build_release.py). 폰트 자체는 test_font가 봅니다. 여기서는 무엇을 어디에 담는지를 봅니다."""

import contextlib
import importlib.util
import io
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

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
class ReadmeImagesTest(unittest.TestCase):
    def test_the_pictures_are_drawn_from_the_current_fonts_and_all_are_shown(self):
        spec = importlib.util.spec_from_file_location("gen_readme_images", ROOT / "tools" / "gen_readme_images.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        made = tool.images()
        self.assertEqual(len(made), 1 + 24 + 4)
        there = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "docs" / "images").iterdir()}
        self.assertEqual(sorted(there), sorted(made))
        self.assertEqual([name for name in made if made[name] != there[name]], [], "python tools/gen_readme_images.py로 다시 만듭니다")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r"docs/images/([\w.-]+\.svg)", readme)), sorted(made))  # 저마다 한 번씩
        for name, text in made.items():
            self.assertIsNotNone(ElementTree.fromstring(text), name)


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

    def test_each_font_is_built_the_way_its_folder_says(self):
        for folder, kind in release.jobs():
            ghost = release.GHOSTS[folder]
            with mock.patch.object(font, "write_font", return_value={}) as plain, mock.patch.object(font, "write_variant", return_value={}) as variant:
                release.make(folder, kind, "unused")
            if kind is None:
                plain.assert_called_once_with(Path("unused") / folder, ghost=ghost)
            else:
                variant.assert_called_once_with(Path("unused") / folder, kind[1], kind[0], ghost=ghost, extras=kind[2])

    def test_the_bundle_carries_the_license_and_every_font(self):
        class Inline:  # 다른 프로세스를 띄우지 않습니다
            def __init__(self, count): ...
            def __enter__(self): return self
            def __exit__(self, *error): ...
            map = staticmethod(map)

        def fake(folder, kind, out):
            path = Path(out) / folder / f"{kind}.ttf"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"font")
            return [f"{folder}/{kind}.ttf", f"{folder}/{kind}.woff2"]

        with tempfile.TemporaryDirectory() as out, mock.patch.object(release, "ProcessPoolExecutor", Inline), mock.patch.object(release, "make", fake):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(release.main(["--out", out]), 0)
            (archive,) = Path(out).glob("*.zip")
            with zipfile.ZipFile(archive) as bundle:
                names = bundle.namelist()
                self.assertEqual(bundle.read(f"{archive.stem}/OFL.txt"), (ROOT / "OFL.txt").read_bytes())
                self.assertIn(release.__version__, bundle.read(f"{archive.stem}/README.txt").decode("utf-8"))
        self.assertEqual(len(names), len(release.jobs()) + 2)
        self.assertEqual(names, sorted(names))  # 대문자로 시작하는 파일이 앞입니다: 운영체제와 관계없는 차례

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
