"""배포용 폰트 묶음을 만듭니다: 기본 폰트와 변형 24종을, 꺼진 세그먼트를 보이는 방법마다 TTF와 WOFF2로.

    python tools/build_release.py                    # build/release/ 에 폴더와 zip을 만듭니다
    python tools/build_release.py --out 폴더 --jobs 4

묶음에는 폰트의 라이선스 전문(`OFL.txt`)과 짧은 안내(`README.txt`)가 함께 듭니다. 같은 소스에서는 같은 zip이 나옵니다
(폰트의 시각과 zip에 적는 시각이 고정되어 있습니다).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from han13seg import __version__, font  # noqa: E402

# 폴더 이름 → 꺼진 세그먼트를 보이는 방법
GHOSTS = {"plain": None, "ghost": font.GhostLayer(), "outline2": font.GhostOutline(2), "outline3": font.GhostOutline(3)}
NOTE = """Han13Seg {version}

한글을 13세그먼트 디스플레이처럼 보여 주는 폰트입니다. 한글은 자모를 한 칸에 하나씩 풀어 보입니다.

폴더
  plain      켜진 세그먼트만
  ghost      꺼진 세그먼트가 옅게 보임 (색 폰트)
  outline2   꺼진 세그먼트를 가는 테두리로 (굵기 2)
  outline3   꺼진 세그먼트를 가는 테두리로 (굵기 3)
  저마다 ttf(설치용)와 woff2(웹용)가 있습니다.

이름
  Han13Seg              기본 (Casket 모양, 영문과 숫자는 16세그먼트 + 마침표 · 쉼표 자리)
  Han13Seg 16.2 Jail    영문과 숫자의 세그먼트 수 · 마침표와 쉼표가 칸 사이에 놓임(.2) · 대각선의 모양
  Han13Seg 13 Jail      한글과 공백만
  모양: Jack · Jail · Cage · Crack · Casket

웹에서는 이름에 숫자와 점이 있으므로 따옴표로 감쌉니다: font-family: "Han13Seg 16.2 Jail";

라이선스: SIL Open Font License 1.1 (OFL.txt)
"""


def jobs() -> list[tuple[str, tuple[int, str, bool] | None]]:
    """만들 폰트들: (폴더, 변형 폰트의 종류). 종류가 None이면 기본 폰트입니다."""
    return [(folder, kind) for folder in GHOSTS for kind in (None, *font.variant_kinds())]


def make(folder: str, kind: tuple[int, str, bool] | None, out: str) -> list[str]:
    ghost, target = GHOSTS[folder], Path(out) / folder
    if kind is None:
        paths = font.write_font(target, ghost=ghost)
    else:
        count, variant, extras = kind
        paths = font.write_variant(target, variant, count, ghost=ghost, extras=extras)
    made = []
    for suffix, path in paths.items():  # ttf와 woff2를 나눠 둡니다
        home = target / suffix
        home.mkdir(exist_ok=True)
        made.append(path.replace(home / path.name).relative_to(out).as_posix())
    return made


def pack(folder: Path, archive: Path) -> None:
    """폴더를 zip으로. 차례와 시각을 고정해서 같은 내용이면 같은 바이트가 나옵니다."""
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(folder.rglob("*"), key=lambda path: path.relative_to(folder).as_posix()):  # 운영체제마다 다른 경로의 차례를 쓰지 않습니다
            if path.is_file():
                entry = zipfile.ZipInfo(f"{folder.name}/{path.relative_to(folder).as_posix()}", (1980, 1, 1, 0, 0, 0))
                entry.compress_type, entry.create_system, entry.external_attr = zipfile.ZIP_DEFLATED, 3, 0o644 << 16
                bundle.writestr(entry, path.read_bytes())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="배포용 폰트 묶음을 만듭니다")
    parser.add_argument("--out", default=str(ROOT / "build" / "release"), help="결과를 둘 폴더 (기본: build/release)")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1), help="함께 돌릴 수")
    args = parser.parse_args(argv)
    name = f"Han13Seg-{__version__}"
    folder, archive = Path(args.out) / name, Path(args.out) / f"{name}.zip"
    if folder.exists():
        shutil.rmtree(folder)  # 이 도구가 만든 같은 버전의 폴더만 지웁니다
    folder.mkdir(parents=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        made = [path for paths in pool.map(make, *zip(*jobs()), [str(folder)] * len(jobs())) for path in paths]
    if len(set(made)) != 2 * len(jobs()):
        raise SystemExit("이름이 겹치는 폰트가 있습니다")
    shutil.copyfile(ROOT / "OFL.txt", folder / "OFL.txt")
    (folder / "README.txt").write_text(NOTE.format(version=__version__), encoding="utf-8", newline="\n")
    pack(folder, archive)
    print(f"{archive} — 폰트 {len(made)}개, {archive.stat().st_size:,} bytes, sha256 {hashlib.sha256(archive.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
