"""세그먼트 글리프 파일에서 `src/han13seg/_ascii_table.py`를 만듭니다.

한글이 아닌 글자(인쇄되는 ASCII)의 글리프는 `spec/glyphs/ascii-NNseg-glyphs.json`에만 있습니다
(세그먼트의 수마다 파일 하나). 코드가 쓰는 표는 손으로 옮겨 적지 않고 이 스크립트로 만듭니다.

    python tools/gen_ascii_table.py           # 생성물을 다시 씁니다
    python tools/gen_ascii_table.py --check   # 생성물이 정본과 같은지만 봅니다

정본 가운데 하나라도 읽을 수 없거나 말이 되지 않으면 아무것도 쓰지 않습니다.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 세그먼트의 수 → 그 수로 그릴 글리프를 정한 파일. 파일 이름에 적힌 수가 그 파일을 그릴 단계입니다.
SOURCES = {count: ROOT / "spec" / "glyphs" / f"ascii-{count}seg-glyphs.json" for count in (13, 14, 16)}
TARGET = ROOT / "src" / "han13seg" / "_ascii_table.py"


def _load_segsystem():
    """판독 모듈을 파일 경로로 직접 읽습니다.

    `import han13seg`로 가져오면 패키지가 생성물을 함께 읽습니다. 생성물이 아직 없거나
    깨져 있어도 이 스크립트는 돌아야 하므로 패키지를 거치지 않습니다.
    """
    name = "_han13seg_segsystem"
    spec = importlib.util.spec_from_file_location(name, ROOT / "src" / "han13seg" / "segsystem.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclass가 모듈을 이름으로 찾기 때문에 먼저 등록합니다
    spec.loader.exec_module(module)
    return module


segsystem = _load_segsystem()


def _shown_path(path: Path) -> str:
    """생성물에 적는 경로. 레포 안의 상대 경로만 적고, 레포 밖의 파일이면 이름만 적습니다."""
    path = path.resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name


def _segment(item) -> str:
    """세그먼트 하나를 파일과 같은 항목 이름으로 적습니다. 이름과 종류는 판독 모듈이 검사한 값입니다."""
    parts = [f'"id": "{item.id}"', f'"kind": "{item.kind}"']
    if item.kind == "bar":
        (x0, y0), (x1, y1) = item.line
        parts.append(f'"line": [[{x0!r}, {y0!r}], [{x1!r}, {y1!r}]]')
    else:
        parts.append(f'"at": [{item.at[0]!r}, {item.at[1]!r}]')
    if item.weight != 1:
        parts.append(f'"weight": {item.weight!r}')
    # 깎임 순서는 0이어도 적습니다. 순서가 하나도 적히지 않은 체계는 그 항목이 생기기 전의 파일로 읽히므로,
    # 0을 빼면 "순서가 모두 0"인 정본이 표를 거치면서 옛 파일의 순서로 바뀝니다.
    parts.append(f'"rank": {item.rank!r}')
    if any(item.flat):
        parts.append(f'"flat": "{"both" if all(item.flat) else "start" if item.flat[0] else "end"}"')
    if item.parent is not None:
        parts.append(f'"parent": "{item.parent}"')
    if item.split is not None:
        parts.append(f'"split": {item.split!r}')
    if item.extra:
        parts.append('"extra": True')
    if item.start != 0:
        parts.append(f'"from": {item.start!r}')
    if item.half:  # 반씩 나누는 상대. 이름은 판독 모듈이 검사한 값입니다
        parts.append('"half": [' + ", ".join(f'"{other}"' for other in item.half) + "]")
    if item.aim is not None:
        parts.append(f'"aim": [{item.aim[0]!r}, {item.aim[1]!r}]')
    if item.slice is not None:
        (x0, y0), (x1, y1) = item.slice
        parts.append(f'"slice": [[{x0!r}, {y0!r}], [{x1!r}, {y1!r}]]')
    return "{" + ", ".join(parts) + "}"


def _entry(count: int, path: Path) -> tuple[list[str], int]:
    """파일 하나를 읽어 생성물의 한 항목(줄의 목록)과 글리프의 수를 만듭니다."""
    try:
        raw = path.read_bytes()
        data = segsystem.loads(raw.decode("utf-8-sig"))  # 판독 모듈과 같은 방식으로 읽습니다 (맨 앞의 BOM은 있어도 됩니다)
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"{path.name}: 읽을 수 없습니다: {error}") from None
    except ValueError as error:
        raise ValueError(f"{path.name}: {error}") from None
    try:
        glyphs = segsystem.parse(data)
    except ValueError as error:
        raise ValueError(f"{path.name}: {error}") from None
    exported_at = data.get("exportedAt")
    if not isinstance(exported_at, str):
        raise ValueError(f"{path.name}: 내보낸 시각(exportedAt)이 없습니다")
    counts = [plain for plain, _ in glyphs.system.counts()]
    if not isinstance(count, int) or isinstance(count, bool) or counts.count(count) != 1:
        raise ValueError(f"{path.name}: 이 파일의 체계에는 {count}세그먼트 단계가 하나가 아닙니다 (있는 것: {', '.join(map(str, counts))})")

    system = glyphs.system
    lines = [
        f"    {count}: {{",
        # 파일에서 온 문자열은 그대로 끼워 넣지 않고 문자열 리터럴로 적습니다.
        f'        "source": {ascii(_shown_path(path))},',
        f'        "sha256": "{hashlib.sha256(raw).hexdigest()}",',
        f'        "exportedAt": {ascii(exported_at)},',
        f'        "level": {counts.index(count)},',
        f'        "rule": "{glyphs.rule}",',
        '        "system": {',
        f'            "name": {ascii(system.name)},',
        f'            "levels": {system.levels},',
        '            "segments": [',
        *(f"                {_segment(item)}," for item in system.segments),
        "            ],",
        "        },",
        '        "glyphs": {',
    ]
    for code in sorted(glyphs.glyphs):
        atoms = ", ".join(f'"{atom}"' for atom in glyphs.glyphs[code])
        lines.append(f"            0x{code:02X}: [{atoms}],  # {chr(code)}")
    lines += ["        },", '        "noExtra": {']
    for code in sorted(glyphs.no_extra):
        atoms = ", ".join(f'"{atom}"' for atom in glyphs.no_extra[code])
        lines.append(f"            0x{code:02X}: [{atoms}],  # {chr(code)}")
    lines += ["        },", "    },"]
    return lines, len(glyphs.glyphs)


def render(sources: dict[int, Path] | None = None) -> str:
    """정본들을 읽어 생성물의 내용을 문자열로 만듭니다."""
    return _render(SOURCES if sources is None else sources)[0]


def _render(sources: dict[int, Path]) -> tuple[str, dict[int, int]]:
    if not sources:
        raise ValueError("읽을 파일이 없습니다")
    entries: list[str] = []
    sizes: dict[int, int] = {}
    for count in sorted(sources):
        lines, sizes[count] = _entry(count, Path(sources[count]))
        entries += lines
    header = [
        '"""ASCII 세그먼트 글리프 표 — 생성물입니다. 손으로 고치지 않습니다.',
        "",
        *(f"원본: {_shown_path(Path(sources[count]))}" for count in sorted(sources)),
        "생성: python tools/gen_ascii_table.py",
        '"""',
        "",
        "# 세그먼트의 수 → 그 수로 그릴 때의 글리프.",
        "# `system`은 세그먼트 체계, `level`은 체계의 단계 가운데 그 수에 해당하는 것,",
        "# `glyphs`는 글자의 코드 → 켜진 맨 끝 조각, `noExtra`는 추가(+) 묶음을 껐을 때의 모양을 따로 정한 글자의 것입니다.",
        "# 항목의 이름은 세그먼트 글리프 파일과 같습니다.",
        "TABLES = {",
    ]
    return "\n".join([*header, *entries, "}", ""]), sizes


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="세그먼트 글리프 파일에서 코드가 쓰는 ASCII 글리프 표를 만듭니다")
    parser.add_argument("--check", action="store_true", help="쓰지 않고, 생성물이 정본과 같은지만 봅니다")
    args = parser.parse_args(argv)
    try:
        content, sizes = _render(SOURCES)
    except ValueError as error:
        print(f"생성물을 만들 수 없습니다: {error}", file=sys.stderr)
        return 1
    if args.check:
        # 바이트로 견줍니다. 줄 끝이나 끝의 빈 줄만 달라도 다른 것입니다.
        current = TARGET.read_bytes() if TARGET.exists() else b""
        if current != content.encode("utf-8"):
            print("생성물이 정본과 다릅니다. python tools/gen_ascii_table.py 로 다시 만드세요.")
            return 1
        print("생성물이 정본과 같습니다.")
        return 0
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    summary = " · ".join(f"{count}세그먼트 {size}자" for count, size in sizes.items())
    print(f"{TARGET.relative_to(ROOT).as_posix()} 를 썼습니다 ({summary}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
