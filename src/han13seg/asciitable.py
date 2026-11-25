"""한글이 아닌 글자(인쇄되는 ASCII)의 세그먼트 글리프 — 패키지에 든 표.

글리프는 세그먼트의 수(13 · 14 · 16)마다 따로 정해져 있습니다. 한글(13세그먼트)과 구분되도록,
기본은 가장 잘게 나눈 16세그먼트입니다.

    >>> from han13seg import asciitable
    >>> asciitable.SEGMENT_COUNTS, asciitable.DEFAULT_SEGMENTS
    ((13, 14, 16), 16)
    >>> table = asciitable.table(13)
    >>> table.segments, len(table.glyphs.system.frontier(table.level, extra=False))
    (13, 13)
    >>> table.shown(0x20)        # 공백은 언제나 빈 칸입니다
    []

어느 조각을 켜는지는 `spec/glyphs/ascii-NNseg-glyphs.json`이 정합니다. 여기서 읽는 표
(`_ascii_table.py`)는 그 파일들에서 만든 생성물입니다(`python tools/gen_ascii_table.py`).
외부 패키지가 필요 없습니다.
"""

from __future__ import annotations

import dataclasses
import functools
from dataclasses import dataclass
from types import MappingProxyType

from . import _ascii_table, segsystem

__all__ = ["SEGMENT_COUNTS", "DEFAULT_SEGMENTS", "AsciiTable", "table"]

# 표가 있는 세그먼트의 수.
SEGMENT_COUNTS = tuple(sorted(_ascii_table.TABLES))
DEFAULT_SEGMENTS = 16


@dataclass(frozen=True)
class AsciiTable:
    """세그먼트의 수 하나에 대한 글리프 표. 읽기 전용입니다."""

    segments: int  # 세그먼트의 수 (추가 묶음은 세지 않습니다)
    level: int  # 세그먼트 체계의 단계 가운데 그 수에 해당하는 것
    glyphs: segsystem.SegmentGlyphs
    # 이 표를 만든 파일(레포 안의 경로)과 그 SHA-256, 내보낸 시각. 파생물에 출처를 남길 때 씁니다.
    source: str
    sha256: str
    exported_at: str

    def shown(self, code: int, *, extra: bool = True) -> list[str]:
        """글자 하나에서 켜지는 세그먼트의 이름(체계에 적힌 순서). 표에 없는 글자는 빈 목록입니다.

        `extra`가 거짓이면 추가(+) 묶음을 뺍니다. 그때의 모양을 따로 정한 글자(마침표 · 쉼표)는 그 모양으로 봅니다.
        """
        return self.glyphs.shown(code, self.level, extra=extra)


def _build(segments: int, entry: dict) -> AsciiTable:
    """생성물의 항목 하나를 판독 모듈의 검사에 통과시켜 표로 만듭니다."""
    parsed = segsystem.parse(
        {
            "format": segsystem.GLYPH_FORMAT,
            "version": 1,
            "system": entry["system"],
            "rule": entry["rule"],
            "glyphs": [
                {"code": code, "atoms": list(atoms), **({"noExtra": list(entry["noExtra"][code])} if code in entry["noExtra"] else {})}
                for code, atoms in entry["glyphs"].items()
            ],
        }
    )
    level = entry["level"]
    counts = [plain for plain, _ in parsed.system.counts()]
    if not (isinstance(level, int) and not isinstance(level, bool) and 0 <= level < len(counts) and counts[level] == segments):
        raise ValueError(f"생성물이 어긋났습니다: {segments}세그먼트 표의 단계가 맞지 않습니다")
    glyphs = dataclasses.replace(parsed, glyphs=MappingProxyType(dict(parsed.glyphs)), no_extra=MappingProxyType(dict(parsed.no_extra)))
    return AsciiTable(segments, level, glyphs, entry["source"], entry["sha256"], entry["exportedAt"])


@functools.lru_cache(maxsize=None)
def _table(segments: int) -> AsciiTable:
    return _build(segments, _ascii_table.TABLES[segments])


def table(segments: int = DEFAULT_SEGMENTS) -> AsciiTable:
    """세그먼트의 수에 맞는 글리프 표. 주지 않으면 기본 단계(16세그먼트)입니다.

    표가 없는 수이면 `ValueError`를 냅니다(`SEGMENT_COUNTS`에 있는 수만 됩니다).
    """
    if isinstance(segments, bool) or not isinstance(segments, int) or segments not in _ascii_table.TABLES:
        raise ValueError(f"{segments!r}세그먼트의 ASCII 글리프 표는 없습니다 (있는 것: {' · '.join(map(str, SEGMENT_COUNTS))})")
    return _table(segments)
