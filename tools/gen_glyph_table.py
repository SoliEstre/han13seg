"""글리프 JSON에서 `src/han13seg/_glyph_table.py`를 만듭니다.

글리프의 마스크 값은 `spec/glyphs/hangul-13seg-glyphs.json`에만 있습니다.
코드가 쓰는 표는 손으로 옮겨 적지 않고 이 스크립트로 만듭니다.

    python tools/gen_glyph_table.py           # 생성물을 다시 씁니다
    python tools/gen_glyph_table.py --check   # 생성물이 정본과 같은지만 봅니다

정본이 검증을 통과하지 못하면 아무것도 쓰지 않습니다.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "spec" / "glyphs" / "hangul-13seg-glyphs.json"
TARGET = ROOT / "src" / "han13seg" / "_glyph_table.py"


def _load_glyphfile():
    """검증 모듈을 파일 경로로 직접 읽습니다.

    `import han13seg`로 가져오면 패키지가 생성물(`_glyph_table.py`)을 함께 읽습니다.
    생성물이 아직 없거나 깨져 있어도 이 스크립트는 돌아야 하므로 패키지를 거치지 않습니다.
    """
    name = "_han13seg_glyphfile"
    spec = importlib.util.spec_from_file_location(name, ROOT / "src" / "han13seg" / "glyphfile.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclass가 모듈을 이름으로 찾기 때문에 먼저 등록합니다
    spec.loader.exec_module(module)
    return module


glyphfile = _load_glyphfile()


def render(source: Path = SOURCE) -> str:
    """정본을 읽어 생성물의 내용을 문자열로 만듭니다."""
    raw = source.read_bytes()
    data, duplicates = glyphfile.load(source)
    masks = glyphfile.masks_of(data, duplicate_keys=duplicates)
    # 생성물에는 레포 안의 상대 경로만 적습니다. 레포 밖의 파일이면 이름만 적습니다.
    source = source.resolve()
    shown = source.relative_to(ROOT).as_posix() if source.is_relative_to(ROOT) else source.name

    lines = [
        '"""글리프 마스크 표 — 생성물입니다. 손으로 고치지 않습니다.',
        "",
        f"원본: {shown}",
        "생성: python tools/gen_glyph_table.py",
        '"""',
        "",
        f'SOURCE_SHA256 = "{hashlib.sha256(raw).hexdigest()}"',
        # 파일에서 온 문자열은 그대로 끼워 넣지 않고 문자열 리터럴로 적습니다.
        f"SOURCE_EXPORTED_AT = {json.dumps(data['exportedAt'], ensure_ascii=True)}",
        "",
        "# 자모 키 → 13bit 마스크 (bit 0 = A … bit 12 = M)",
        "GLYPH_MASKS = {",
    ]
    lines += [f'    "{key}": 0x{mask:04X},' for key, mask in masks.items()]
    lines += ["}", ""]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="글리프 JSON에서 코드가 쓰는 마스크 표를 만듭니다")
    parser.add_argument("--check", action="store_true", help="쓰지 않고, 생성물이 정본과 같은지만 봅니다")
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        # 바이트로 견줍니다. 줄 끝이나 끝의 빈 줄만 달라도 다른 것입니다.
        current = TARGET.read_bytes() if TARGET.exists() else b""
        if current != content.encode("utf-8"):
            print("생성물이 정본과 다릅니다. python tools/gen_glyph_table.py 로 다시 만드세요.")
            return 1
        print("생성물이 정본과 같습니다.")
        return 0
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    print(f"{TARGET.relative_to(ROOT).as_posix()} 를 썼습니다 (글리프 {content.count('0x')}개).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
