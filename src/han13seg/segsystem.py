"""세그먼트 체계와 세그먼트 글리프 — 세그먼트 작업대(`tools/segment-lab`)가 내보낸 파일을 읽습니다.

한글이 아닌 글자(인쇄되는 ASCII)를 세그먼트로 어떻게 보일지를 담은 파일입니다.

- 세그먼트 체계: 세그먼트들이 나무를 이룹니다. 세그먼트를 자르면 그 아래에 조각이 달리고,
  "단계"는 그 나무를 얼마나 깊이 펼쳐 쓰는가입니다(예: 13 → 14 → 16세그먼트).
- 글리프: 글자마다, 켜진 맨 끝 조각(`atoms`)의 목록입니다. 거친 단계에서 세그먼트가 켜졌는지는
  그 아래 조각들에서 계산합니다.

    from han13seg import segsystem
    glyphs = segsystem.load("ascii16seg.json")
    glyphs.shown(ord("A"), level=2)          # 그 단계에서 켜지는 세그먼트의 이름

작업대의 계산 구간(`tools/segment-lab/core.js`)과 같은 규칙입니다. 한쪽을 고치면 다른 쪽도 고칩니다.
파일을 읽기만 하고 고치지 않습니다. 외부 패키지가 필요 없습니다.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "SYSTEM_FORMAT",
    "GLYPH_FORMAT",
    "FIRST_CODE",
    "LAST_CODE",
    "Segment",
    "SegmentSystem",
    "SegmentGlyphs",
    "parse",
    "parse_system",
    "load",
]

SYSTEM_FORMAT = "han13seg-segment-system"
GLYPH_FORMAT = "han13seg-segment-glyphs"
FIRST_CODE, LAST_CODE = 0x21, 0x7E  # 인쇄되는 ASCII. 공백은 언제나 빈 칸입니다
MAX_LEVELS, MAX_SEGMENTS, MAX_RANK = 6, 96, 9
COORD_MIN, COORD_MAX = -60, 260
WEIGHT_MIN, WEIGHT_MAX = 0.1, 3
MIN_LENGTH = 2
RULES = ("any", "all")
_ID = re.compile(r"[A-Za-z][A-Za-z0-9]{0,5}\Z")


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _point(value) -> tuple[float, float]:
    if not (isinstance(value, (list, tuple)) and len(value) == 2 and all(_number(v) and COORD_MIN <= v <= COORD_MAX for v in value)):
        raise ValueError("좌표가 올바르지 않습니다")
    return (value[0], value[1])


@dataclass(frozen=True)
class Segment:
    """세그먼트 하나. 막대는 `line`(중심선의 두 끝점), 점은 `at`(중심)을 가집니다. 좌표는 글리프 에디터의 칸입니다."""

    id: str
    kind: str  # "bar" | "dot"
    line: tuple[tuple[float, float], tuple[float, float]] | None = None
    at: tuple[float, float] | None = None
    weight: float = 1  # 굵기 배율
    rank: int = 0  # 겹칠 때 깎이는 순서 (큰 쪽이 깎입니다)
    parent: str | None = None
    split: int | None = None  # 이 단계부터 조각으로 보입니다
    extra: bool = False  # 추가(+) 묶음
    start: int = 0  # 이 단계부터 나타납니다 (파일의 `from`)


@dataclass(frozen=True)
class SegmentSystem:
    """세그먼트 체계."""

    name: str
    levels: int
    segments: tuple[Segment, ...]

    def segment(self, name: str) -> Segment:
        for item in self.segments:
            if item.id == name:
                return item
        raise KeyError(name)

    def children(self, name: str) -> list[Segment]:
        return [item for item in self.segments if item.parent == name]

    def leaves(self, name: str) -> list[str]:
        """세그먼트 아래의 맨 끝 조각들. 나뉘지 않았으면 자기 자신입니다."""
        children = self.children(name)
        return [leaf for child in children for leaf in self.leaves(child.id)] if children else [name]

    def root(self, name: str) -> Segment:
        item = self.segment(name)
        while item.parent is not None:
            item = self.segment(item.parent)
        return item

    def atoms(self) -> list[str]:
        parents = {item.parent for item in self.segments if item.parent is not None}
        return [item.id for item in self.segments if item.id not in parents]

    def frontier(self, level: int, *, extra: bool = True) -> list[Segment]:
        """어떤 단계에서 보이는 세그먼트들. `extra`가 거짓이면 추가(+) 묶음을 뺍니다."""
        if not 0 <= level < self.levels:
            raise ValueError(f"단계는 0에서 {self.levels - 1} 사이입니다: {level}")
        out: list[Segment] = []

        def expand(item: Segment) -> None:
            if item.split is not None and item.split <= level:
                for child in self.children(item.id):
                    expand(child)
            else:
                out.append(item)

        for item in self.segments:
            if item.parent is None and (extra or not item.extra) and item.start <= level:
                expand(item)
        return out

    def counts(self) -> list[tuple[int, int]]:
        """단계마다 (세그먼트의 수, 추가 묶음의 수)."""
        result = []
        for level in range(self.levels):
            plain = len(self.frontier(level, extra=False))
            result.append((plain, len(self.frontier(level)) - plain))
        return result


@dataclass(frozen=True)
class SegmentGlyphs:
    """세그먼트 체계와, 그 위에 정한 글리프."""

    system: SegmentSystem
    glyphs: dict[int, tuple[str, ...]]  # 글자의 코드 → 켜진 맨 끝 조각
    rule: str = "any"  # 낮은 단계에서, 조각이 일부만 켜진 세그먼트를 어떻게 볼지

    def state(self, code: int, name: str) -> str:
        """세그먼트의 상태: 그 아래 조각이 다 켜졌으면 "on", 다 꺼졌으면 "off", 섞였으면 "partial"."""
        lit = set(self.glyphs.get(code, ()))
        leaves = self.system.leaves(name)
        count = sum(leaf in lit for leaf in leaves)
        return "off" if count == 0 else "on" if count == len(leaves) else "partial"

    def shown(self, code: int, level: int, *, extra: bool = True, rule: str | None = None) -> list[str]:
        """그 단계에서 켜진 것으로 보이는 세그먼트의 이름. 순서는 체계에 적힌 순서입니다."""
        rule = self.rule if rule is None else rule
        if rule not in RULES:
            raise ValueError(f"규칙은 any나 all입니다: {rule!r}")
        out = []
        for item in self.system.frontier(level, extra=extra):
            state = self.state(code, item.id)
            if state == "on" or (state == "partial" and rule == "any"):
                out.append(item.id)
        return out


def parse_system(data) -> SegmentSystem:
    """세그먼트 체계를 읽고 검사합니다. 말이 되지 않으면 `ValueError`를 냅니다."""
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise ValueError("세그먼트 체계의 모양이 아닙니다 (segments 목록이 없습니다)")
    levels = data.get("levels")
    if not _integer(levels) or not 1 <= levels <= MAX_LEVELS:
        raise ValueError(f"단계는 1개에서 {MAX_LEVELS}개까지입니다")
    if not 1 <= len(data["segments"]) <= MAX_SEGMENTS:
        raise ValueError(f"세그먼트는 1개에서 {MAX_SEGMENTS}개까지입니다")
    seen: dict[str, Segment] = {}
    for raw in data["segments"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _ID.match(raw["id"]):
            raise ValueError("세그먼트 이름은 영문자로 시작하는 영문 · 숫자 6자까지입니다")
        name = raw["id"]
        if name in seen:
            raise ValueError(f"세그먼트 이름이 겹칩니다: {name}")
        try:
            if raw.get("kind") == "bar":
                line = raw.get("line")
                if not (isinstance(line, (list, tuple)) and len(line) == 2):
                    raise ValueError("좌표가 올바르지 않습니다")
                shape = {"line": (_point(line[0]), _point(line[1]))}
                (x0, y0), (x1, y1) = shape["line"]
                if math.hypot(x1 - x0, y1 - y0) < MIN_LENGTH:
                    raise ValueError("막대가 너무 짧습니다")
            elif raw.get("kind") == "dot":
                shape = {"at": _point(raw.get("at"))}
            else:
                raise ValueError("종류는 bar(막대)나 dot(점)입니다")
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
        weight = raw.get("weight", 1)
        if not (_number(weight) and WEIGHT_MIN <= weight <= WEIGHT_MAX):
            raise ValueError(f"{name}: 굵기 배율은 {WEIGHT_MIN}에서 {WEIGHT_MAX} 사이입니다")
        rank = raw.get("rank", 0)
        if not (_integer(rank) and 0 <= rank <= MAX_RANK):
            raise ValueError(f"{name}: 깎임 순서는 0에서 {MAX_RANK} 사이의 정수입니다")
        parent = raw.get("parent")
        extra, start = raw.get("extra", False), raw.get("from", 0)
        if parent is not None:
            if parent not in seen:
                raise ValueError(f"{name}: 어미 세그먼트가 앞에 없습니다")
            if seen[parent].kind != "bar":
                raise ValueError(f"{name}: 점 세그먼트는 조각을 가질 수 없습니다")
            if "extra" in raw or "from" in raw:
                raise ValueError(f"{name}: 조각에는 추가 묶음이나 시작 단계를 적지 않습니다")
        elif not isinstance(extra, bool) or not (_integer(start) and 0 <= start < levels):
            raise ValueError(f"{name}: 추가 묶음 표시나 시작 단계가 올바르지 않습니다")
        split = raw.get("split")
        if split is not None and not (_integer(split) and 0 <= split < levels):
            raise ValueError(f"{name}: 절단 단계가 범위를 벗어납니다")
        seen[name] = Segment(name, raw["kind"], shape.get("line"), shape.get("at"), weight, rank, parent, split, bool(extra), start)
    parents = {item.parent for item in seen.values() if item.parent is not None}
    for item in seen.values():
        if (item.id in parents) != (item.split is not None):
            raise ValueError(f"{item.id}: 조각이 있는 세그먼트에만 절단 단계를 적습니다")
        if item.split is not None:
            floor = seen[item.parent].split if item.parent is not None else item.start
            if item.split < floor:
                raise ValueError(f"{item.id}: 절단 단계가 그 세그먼트가 나타나는 단계보다 앞설 수 없습니다")
    name = data.get("name")
    return SegmentSystem(name[:60] if isinstance(name, str) else "", levels, tuple(seen.values()))


def parse(data) -> SegmentGlyphs:
    """세그먼트 글리프 파일의 내용을 읽고 검사합니다. 말이 되지 않으면 `ValueError`를 냅니다.

    글리프의 정본은 `glyphs[].atoms`입니다. 파일에 함께 든 `tables`(단계마다의 표)는 읽지 않습니다.
    """
    if not isinstance(data, dict) or data.get("format") != GLYPH_FORMAT:
        raise ValueError(f"세그먼트 글리프 파일이 아닙니다 (format이 {GLYPH_FORMAT!r}이어야 합니다)")
    if data.get("version") != 1:
        raise ValueError(f"모르는 버전입니다: {data.get('version')!r}")
    system = parse_system(data.get("system"))
    rule = data.get("rule", "any")
    if rule not in RULES:
        raise ValueError(f"규칙은 any나 all입니다: {rule!r}")
    if not isinstance(data.get("glyphs"), list):
        raise ValueError("glyphs 목록이 없습니다")
    order = system.atoms()
    known = set(order)
    glyphs: dict[int, tuple[str, ...]] = {}
    for raw in data["glyphs"]:
        if not isinstance(raw, dict) or not _integer(raw.get("code")) or not FIRST_CODE <= raw["code"] <= LAST_CODE:
            raise ValueError("글리프의 글자 코드가 올바르지 않습니다 (0x21–0x7E)")
        code, atoms = raw["code"], raw.get("atoms")
        if code in glyphs:
            raise ValueError(f"글자가 두 번 나옵니다: U+{code:04X}")
        if not isinstance(atoms, list) or not atoms or not all(isinstance(atom, str) for atom in atoms):
            raise ValueError(f"U+{code:04X}: atoms 목록이 올바르지 않습니다")
        unknown = [atom for atom in atoms if atom not in known]
        if unknown:
            raise ValueError(f"U+{code:04X}: 체계에 없는 조각입니다: {', '.join(unknown[:3])}")
        lit = set(atoms)
        glyphs[code] = tuple(atom for atom in order if atom in lit)
    return SegmentGlyphs(system, glyphs, rule)


def load(path: str | Path) -> SegmentGlyphs:
    """세그먼트 글리프 파일을 읽습니다. 읽을 수 없거나 말이 되지 않으면 `ValueError`를 냅니다."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f"세그먼트 글리프 파일을 읽을 수 없습니다: {error}") from None
    return parse(data)
