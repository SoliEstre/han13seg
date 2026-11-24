"""글리프 JSON(`hangul-13seg-glyphs`, version 1) 읽기와 검증.

글리프 JSON은 40개 글리프가 각각 어느 세그먼트를 켜는지를 담은 파일이고,
이 프로젝트의 모든 파생물(변환 표 · 폰트 · 펌웨어 표)의 단일 공급원입니다.

이 모듈은 파일을 **읽기만** 합니다. 값을 고치지 않고, 어긋난 곳을 찾아 알려 줍니다.

검증 규칙:

| 규칙 | 내용 |
|---|---|
| format | 파일의 구조 · 필드의 형 · 형식 이름 · 버전이 맞습니다 |
| R1 | 글리프 40개가 모두 있고 모두 정의되어 있습니다 |
| R2 | 마스크가 서로 겹치지 않습니다 |
| R3 | 마스크가 13bit 안에 있습니다 (bit 13–15 = 0) |
| R4 | 파생 필드(`hex` · `bits` · `segments`)가 `mask`와 일치합니다 |
| R5 | (제안) 각 글리프의 분류가 인벤토리와 같습니다 (14 / 5 / 10 / 11) |
| R6 | (제안) 마스크가 0인 글리프가 없습니다 |

"제안" 규칙은 어긋나도 기본으로는 실패로 치지 않고 알리기만 합니다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

__all__ = [
    "FORMAT",
    "VERSION",
    "SEGMENT_IDS",
    "INVENTORY",
    "PROPOSED_RULES",
    "Finding",
    "Report",
    "load",
    "validate",
    "validate_file",
    "masks_of",
]

FORMAT = "hangul-13seg-glyphs"
VERSION = 1
SEGMENT_IDS = "ABCDEFGHIJKLM"  # bit 0 = A … bit 12 = M
MASK_LIMIT = 1 << len(SEGMENT_IDS)  # 0x2000

# 분류별 글리프 키. 키는 한글 호환 자모 문자 자체입니다. 읽기 전용입니다.
INVENTORY = MappingProxyType(
    {
        "consonant": "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ",
        "consonant-tense": "ㄲㄸㅃㅆㅉ",
        "vowel": "ㅏㅑㅓㅕㅗㅛㅜㅠㅡㅣ",
        "vowel-complex": "ㅐㅒㅔㅖㅘㅙㅚㅝㅞㅟㅢ",
    }
)
_CATEGORY_OF = {key: category for category, keys in INVENTORY.items() for key in keys}

PROPOSED_RULES = frozenset({"R5", "R6"})

_GLYPH_FIELDS = {
    "category": str,
    "compat": str,
    "defined": bool,
    "mask": int,
    "hex": str,
    "bits": str,
    "segments": list,
    "note": str,
}

# 에디터는 내보낸 시각을 ISO 8601 UTC로 적습니다. 예: 2026-01-02T03:04:05.678Z
_EXPORTED_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z")

Add = Callable[..., None]


@dataclass(frozen=True)
class Finding:
    """검증에서 찾은 어긋남 하나."""

    rule: str
    message: str
    key: str | None = None

    @property
    def proposed(self) -> bool:
        """아직 확정되지 않은 제안 규칙에서 나온 것인지."""
        return self.rule in PROPOSED_RULES

    def __str__(self) -> str:
        where = f" [{_show(self.key)}]" if self.key is not None else ""
        return f"{self.rule}{where}: {self.message}"


@dataclass(frozen=True)
class Report:
    """검증 결과."""

    findings: tuple[Finding, ...]
    glyph_count: int

    @property
    def errors(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if not finding.proposed)

    @property
    def proposals(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if finding.proposed)

    def passed(self, *, strict: bool = False) -> bool:
        """통과했는지. `strict`이면 제안 규칙의 어긋남도 실패로 칩니다."""
        return not (self.findings if strict else self.errors)


def _is_int(value: Any) -> bool:
    """정수인지. JSON의 true/false는 Python에서 int의 하위형이라 따로 뺍니다."""
    return isinstance(value, int) and not isinstance(value, bool)


def _show(key: Any) -> str:
    """글리프 키를 보고서에 적을 모양으로 바꿉니다. 인벤토리 밖의 키는 이스케이프해서 적습니다."""
    return key if key in _CATEGORY_OF else ascii(key)


def _show_int(value: int) -> str:
    """정수를 보고서에 적습니다. 터무니없이 큰 값은 자릿수만 적습니다."""
    return str(value) if -MASK_LIMIT * 16 < value < MASK_LIMIT * 16 else f"{value.bit_length()}bit 크기의 정수"


def load(path: str | Path) -> tuple[Any, list[str]]:
    """글리프 JSON을 읽습니다. `(데이터, 중복된 키 목록)`을 돌려줍니다.

    JSON 객체 안에 같은 키가 두 번 나오면 표준 파서는 뒤의 것만 남깁니다.
    글리프 하나가 조용히 가려질 수 있으므로 중복 키를 따로 모아 돌려줍니다.
    """
    duplicates: list[str] = []

    def collect(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                duplicates.append(key)
            result[key] = value
        return result

    with open(path, encoding="utf-8") as file:
        data = json.load(file, object_pairs_hook=collect)
    return data, duplicates


def _expected_segments(mask: int) -> list[str]:
    return [segment for bit, segment in enumerate(SEGMENT_IDS) if mask >> bit & 1]


def _check_header(data: dict[str, Any], add: Add) -> None:
    if data.get("format") != FORMAT:
        add("format", f"format이 {FORMAT!r}이어야 하는데 {data.get('format')!r}입니다")
    if not _is_int(data.get("version")) or data["version"] != VERSION:
        add("format", f"version이 {VERSION}이어야 하는데 {data.get('version')!r}입니다")

    exported_at = data.get("exportedAt")
    if not isinstance(exported_at, str) or not _EXPORTED_AT.fullmatch(exported_at):
        add("format", f"exportedAt이 ISO 8601 UTC 시각(…Z)이 아닙니다: {exported_at!r}")
    if not isinstance(data.get("bitOrder"), str):
        add("format", "bitOrder가 문자열이 아닙니다")

    segments = data.get("segments")
    well_formed = (
        isinstance(segments, list)
        and len(segments) == len(SEGMENT_IDS)
        and all(
            isinstance(item, dict)
            and item.get("id") == segment
            and _is_int(item.get("bit"))
            and item["bit"] == bit
            and isinstance(item.get("name"), str)
            for bit, (segment, item) in enumerate(zip(SEGMENT_IDS, segments))
        )
    )
    if not well_formed:
        add("format", "segments가 A-M, bit 0-12 순서의 13개 항목(id · bit · name)이 아닙니다")


def _check_glyph(key: str, entry: Any, add: Add) -> int | None:
    """글리프 항목 하나를 검사하고, 정수인 마스크가 있으면 돌려줍니다 (범위 밖이어도)."""
    if not isinstance(entry, dict):
        add("format", "글리프 항목이 객체가 아닙니다", key)
        return None

    for field, kind in _GLYPH_FIELDS.items():
        value = entry.get(field)
        well_typed = _is_int(value) if kind is int else isinstance(value, kind)
        if field not in entry:
            add("format", f"필드 {field!r}가 없습니다", key)
        elif not well_typed:
            add("format", f"필드 {field!r}의 형이 맞지 않습니다: {value!r}", key)

    if key in _CATEGORY_OF:
        compat = f"U+{ord(key):04X}"
        if entry.get("compat") != compat:
            add("format", f"compat이 {compat}이어야 하는데 {entry.get('compat')!r}입니다", key)
        if entry.get("category") != _CATEGORY_OF[key]:
            add(
                "R5",
                f"분류가 {_CATEGORY_OF[key]!r}이어야 하는데 {entry.get('category')!r}입니다",
                key,
            )

    if entry.get("defined") is not True:
        add("R1", "정의되지 않았습니다 (defined가 true가 아님)", key)

    mask = entry.get("mask")
    if not _is_int(mask):
        return None
    if not 0 <= mask < MASK_LIMIT:
        add("R3", f"마스크 {_show_int(mask)}가 13bit 범위(0-{MASK_LIMIT - 1})를 벗어납니다", key)
        return mask

    if mask == 0:
        add("R6", "마스크가 0입니다. 빈 칸과 구분할 수 없습니다", key)

    expected_hex = f"0x{mask:04X}"
    if entry.get("hex") != expected_hex:
        add("R4", f"hex가 {expected_hex}이어야 하는데 {entry.get('hex')!r}입니다", key)
    expected_bits = f"{mask:013b}"
    if entry.get("bits") != expected_bits:
        add("R4", f"bits가 {expected_bits}이어야 하는데 {entry.get('bits')!r}입니다", key)
    expected_segments = _expected_segments(mask)
    if entry.get("segments") != expected_segments:
        add(
            "R4",
            f"segments가 {expected_segments}이어야 하는데 {entry.get('segments')!r}입니다",
            key,
        )
    return mask


def _groups_by_mask(masks: dict[str, int]) -> list[list[str]]:
    """0이 아닌 마스크별로 그 마스크를 쓰는 글리프 키를 모읍니다."""
    groups: dict[int, list[str]] = {}
    for key, mask in masks.items():
        if mask != 0:
            groups.setdefault(mask, []).append(key)
    return list(groups.values())


def _check_stats(data: dict[str, Any], glyph_count: int, masks: dict[str, int], add: Add) -> None:
    """stats는 에디터가 내보낼 때 계산한 요약입니다. 본문과 어긋나는지 봅니다.

    에디터는 마스크가 0이 아닌 글리프를 "정의됨"으로 세고, 0이 아닌 같은 마스크를
    쓰는 글리프 키들을 한 묶음으로 적습니다.
    """
    stats = data.get("stats")
    if not isinstance(stats, dict):
        add("format", "stats가 객체가 아닙니다")
        return
    total = stats.get("total")
    if not _is_int(total) or total != glyph_count:
        add("format", f"stats.total({total!r})이 글리프 수({glyph_count})와 다릅니다")
    defined = sum(1 for mask in masks.values() if mask != 0)
    if not _is_int(stats.get("defined")) or stats["defined"] != defined:
        add("format", f"stats.defined({stats.get('defined')!r})가 정의된 글리프 수({defined})와 다릅니다")

    duplicates = sorted(sorted(keys) for keys in _groups_by_mask(masks) if len(keys) > 1)
    listed = stats.get("duplicatePatterns")
    normalized = None
    if isinstance(listed, list) and all(
        isinstance(group, list) and all(isinstance(key, str) for key in group) for group in listed
    ):
        normalized = sorted(sorted(group) for group in listed)
    if normalized != duplicates:
        add("format", "stats.duplicatePatterns가 실제 중복 패턴과 다릅니다")


def validate(data: Any, *, duplicate_keys: list[str] | tuple[str, ...] = ()) -> Report:
    """읽어 들인 글리프 JSON 데이터를 검증합니다.

    `duplicate_keys`에는 `load`가 돌려준 중복 키 목록을 넘깁니다.
    """
    findings: list[Finding] = []

    def add(rule: str, message: str, key: str | None = None) -> None:
        findings.append(Finding(rule, message, key))

    for key in duplicate_keys:
        add("format", f"JSON 객체 안에 키 {key!r}가 두 번 이상 나옵니다")

    if not isinstance(data, dict):
        add("format", "최상위가 JSON 객체가 아닙니다")
        return Report(tuple(findings), 0)

    _check_header(data, add)

    glyphs = data.get("glyphs")
    if not isinstance(glyphs, dict):
        add("format", "glyphs가 객체가 아닙니다")
        return Report(tuple(findings), 0)

    for key in _CATEGORY_OF:
        if key not in glyphs:
            add("R1", "글리프가 없습니다", key)

    masks: dict[str, int] = {}
    for key, entry in glyphs.items():
        if not isinstance(key, str):
            add("format", f"글리프 키가 문자열이 아닙니다: {key!r}")
            continue
        if key not in _CATEGORY_OF:
            add("format", "인벤토리 40자에 없는 키입니다", key)
        mask = _check_glyph(key, entry, add)
        if mask is not None:
            masks[key] = mask

    for keys in _groups_by_mask(masks):
        if len(keys) > 1:
            shared = masks[keys[0]]
            shown = f"0x{shared:04X}" if 0 <= shared < MASK_LIMIT else _show_int(shared)
            add("R2", f"마스크 {shown}를 {len(keys)}개 글리프가 함께 씁니다: {' '.join(map(_show, keys))}")

    _check_stats(data, len(glyphs), masks, add)
    return Report(tuple(findings), len(glyphs))


def validate_file(path: str | Path) -> Report:
    """글리프 JSON 파일을 읽어 검증합니다.

    파일을 열 수 없으면 `OSError`를 냅니다. 열었지만 JSON으로 풀 수 없으면
    (깨진 JSON · UTF-8이 아닌 내용 · 지나치게 깊거나 큰 값) `format` 규칙의 어긋남
    하나를 담은 보고서를 돌려줍니다.
    """
    try:
        data, duplicates = load(path)
    except (ValueError, RecursionError) as error:  # JSONDecodeError · UnicodeDecodeError는 ValueError입니다
        return Report((Finding("format", f"JSON으로 읽을 수 없습니다: {type(error).__name__}: {error}"),), 0)
    return validate(data, duplicate_keys=duplicates)


def masks_of(
    data: Any, *, duplicate_keys: list[str] | tuple[str, ...] = ()
) -> dict[str, int]:
    """검증을 통과한 데이터에서 `{글리프 키: 마스크}`를 인벤토리 순서로 뽑습니다.

    인벤토리 순서는 기본 자음 14 → 된소리 5 → 기본 모음 10 → 복합 모음 11이고,
    파일 안에서 글리프가 적힌 순서와 관계없이 항상 같습니다.

    통과하지 못한 데이터에서는 값을 뽑지 않고 `ValueError`를 냅니다. 제안 규칙도
    함께 봅니다 — 어긋난 표로 파생물을 만들지 않기 위해서입니다.
    """
    report = validate(data, duplicate_keys=duplicate_keys)
    if not report.passed(strict=True):
        problems = "; ".join(str(finding) for finding in report.findings)
        raise ValueError(f"검증을 통과하지 못한 글리프 데이터입니다: {problems}")
    return {key: data["glyphs"][key]["mask"] for key in _CATEGORY_OF}
