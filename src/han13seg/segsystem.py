"""세그먼트 체계와 세그먼트 글리프 — 세그먼트 작업대(`tools/segment-lab`)가 내보낸 파일을 읽습니다.

한글이 아닌 글자(인쇄되는 ASCII)를 세그먼트로 어떻게 보일지를 담은 파일입니다.

- 세그먼트 체계: 세그먼트들이 나무를 이룹니다. 세그먼트를 자르면 그 아래에 조각이 달리고,
  "단계"는 그 나무를 얼마나 깊이 펼쳐 쓰는가입니다(예: 13 → 14 → 16세그먼트).
- 글리프: 글자마다, 켜진 맨 끝 조각(`atoms`)의 목록입니다. 거친 단계에서 세그먼트가 켜졌는지는
  그 아래 조각들에서 계산합니다.
- 추가(+) 묶음을 껐을 때의 모양(`noExtra`): 따로 정한 글자에만 있습니다(마침표 · 쉼표처럼, 추가 묶음
  없이는 다른 모양으로 보여야 하는 글자). 없으면 보통의 모양에서 추가 묶음의 조각만 빠집니다.

    from han13seg import segsystem
    glyphs = segsystem.load("ascii16seg.json")
    glyphs.shown(ord("A"), level=2)          # 그 단계에서 켜지는 세그먼트의 이름

작업대의 계산 구간(`tools/segment-lab/core.js`)과 같은 규칙입니다. 한쪽을 고치면 다른 쪽도 고칩니다.
파일을 읽기만 하고 고치지 않습니다. 외부 패키지가 필요 없습니다.

작업대는 불러온 값을 다듬어 받지만(모르는 조각을 빼고, 좌표를 소수 둘째 자리로 맞추는 등), 여기서는
다듬지 않고 말이 되지 않는 파일을 거절합니다. 어느 경우든 `ValueError`로 알립니다.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "SYSTEM_FORMAT",
    "GLYPH_FORMAT",
    "FIRST_CODE",
    "LAST_CODE",
    "LEGACY_RANKS",
    "FLAT_ENDS",
    "Segment",
    "SegmentSystem",
    "SegmentGlyphs",
    "parse",
    "parse_system",
    "loads",
    "load",
    "from_bytes",
    "read_bytes",
]

SYSTEM_FORMAT = "han13seg-segment-system"
GLYPH_FORMAT = "han13seg-segment-glyphs"
FIRST_CODE, LAST_CODE = 0x21, 0x7E  # 인쇄되는 ASCII. 공백은 언제나 빈 칸입니다
MAX_LEVELS, MAX_SEGMENTS, MAX_RANK = 6, 96, 9
MAX_INSET, MAX_NAME = 40, 60  # 끝 여백의 상한 · 체계 이름의 길이(글자 수)
COORD_MIN, COORD_MAX = -60, 260
WEIGHT_MIN, WEIGHT_MAX = 0.1, 3
MIN_LENGTH = 2
RULES = ("any", "all")
# 막대의 평평한 끝(파일의 `flat`): 중심선의 (첫 점 쪽, 둘째 점 쪽)이 평평한가
FLAT_ENDS = {"start": (True, False), "end": (False, True), "both": (True, True)}
_ID = re.compile(r"[A-Za-z][A-Za-z0-9]{0,5}\Z")

# 깎임 순서(`rank`)가 생기기 전에 내보낸 파일 — 세그먼트 어디에도 `rank`가 적혀 있지 않은 파일 — 에 주는 순서.
# 그때의 처음 체계를 지금 그리는 값입니다: 가운데 세로는 1, 대각선은 2, 나머지는 0. 막대에만 주고,
# 조각은 뿌리의 값을 따릅니다. 작업대는 이제 `rank`를 언제나 적으므로(0도), 새 파일에는 해당하지 않습니다.
MAX_HALF = 8  # 세그먼트 하나에 적을 수 있는, 반씩 나누는 상대의 수
LEGACY_RANKS = {"H": 2, "I": 1, "J": 2, "K": 2, "L": 1, "M": 2}


def _number(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # 소수로 옮길 수 없을 만큼 큰 정수
        return False


def _whole(value) -> int | None:
    """정수 값이면 그 정수를, 아니면 `None`. JSON에서는 3과 3.0이 같은 수이므로 둘 다 받습니다."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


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
    flat: tuple[bool, bool] = (False, False)  # 막대의 (첫 끝, 둘째 끝)이 평평한가. 기본은 둘 다 뾰족합니다
    parent: str | None = None
    split: int | None = None  # 이 단계부터 조각으로 보입니다
    extra: bool = False  # 추가(+) 묶음
    start: int = 0  # 이 단계부터 나타납니다 (파일의 `from`)
    # 겹치는 자리를 반씩 나누는 상대(막대)의 이름들. 이 세그먼트의 조각 모두에 걸리고, 적힌 이름은 그 세그먼트와 그 조각
    # 모두를 가리킵니다. 깎임 순서와 무관합니다(`segments.trim_outlines`).
    half: tuple[str, ...] = ()
    # 반씩 가르는 직선이 향하는 점. 그 쌍의 한쪽에만 있을 때 씁니다(나뉜 가운데 가로의 조각: 칸의 가운데)
    aim: tuple[float, float] | None = None
    # 막대를 비스듬히 자르는 선. 첫 점에서 둘째 점으로 갈 때 왼쪽(위에서 아래로 그은 선이면 화면의 오른쪽)이 남습니다
    slice: tuple[tuple[float, float], tuple[float, float]] | None = None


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

    def lineage(self, name: str) -> list[str]:
        """세그먼트와 그 어미들의 이름 (자기 자신부터 뿌리까지)."""
        out, item = [], self.segment(name)
        while True:
            out.append(item.id)
            if item.parent is None:
                return out
            item = self.segment(item.parent)

    def half_indices(self, visible: list[Segment]) -> list[list[int]]:
        """함께 보이는 세그먼트들 사이의 "반씩 나누는 쌍": 세그먼트마다, 그 상대들이 `visible`에서 놓인 자리 번호.

        세그먼트나 그 어미에 적힌 이름이 상대나 그 어미의 이름이면 쌍입니다. 한쪽에만 적혀 있어도 양쪽에 적힙니다.
        """
        names = [set(self.lineage(item.id)) for item in visible]
        wanted = [{other for name in self.lineage(item.id) for other in self.segment(name).half} for item in visible]
        return [
            [
                other
                for other in range(len(visible))
                if other != index and item.kind == "bar" and visible[other].kind == "bar" and (names[other] & wanted[index] or names[index] & wanted[other])
            ]
            for index, item in enumerate(visible)
        ]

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
    # 글자의 코드 → 추가(+) 묶음을 껐을 때 켜지는 맨 끝 조각. 따로 정한 글자에만 있습니다(빈 묶음 = 아무것도 켜지 않음)
    no_extra: dict[int, tuple[str, ...]] = field(default_factory=dict)

    def lit(self, code: int, *, extra: bool = True) -> tuple[str, ...]:
        """글자에서 켜진 맨 끝 조각. `extra`가 거짓이고 그때의 모양을 따로 정한 글자이면 그 모양입니다."""
        if not extra and code in self.no_extra:
            return self.no_extra[code]
        return self.glyphs.get(code, ())

    def state(self, code: int, name: str, *, extra: bool = True) -> str:
        """세그먼트의 상태: 그 아래 조각이 다 켜졌으면 "on", 다 꺼졌으면 "off", 섞였으면 "partial"."""
        lit = set(self.lit(code, extra=extra))
        leaves = self.system.leaves(name)
        count = sum(leaf in lit for leaf in leaves)
        return "off" if count == 0 else "on" if count == len(leaves) else "partial"

    def shown(self, code: int, level: int, *, extra: bool = True, rule: str | None = None) -> list[str]:
        """그 단계에서 켜진 것으로 보이는 세그먼트의 이름. 순서는 체계에 적힌 순서입니다.

        `extra`가 거짓이면 추가(+) 묶음을 뺍니다. 그때의 모양을 따로 정한 글자는 그 모양으로 봅니다.
        """
        rule = self.rule if rule is None else rule
        if rule not in RULES:
            raise ValueError(f"규칙은 any나 all입니다: {rule!r}")
        out = []
        for item in self.system.frontier(level, extra=extra):
            state = self.state(code, item.id, extra=extra)
            if state == "on" or (state == "partial" and rule == "any"):
                out.append(item.id)
        return out


def parse_system(data) -> SegmentSystem:
    """세그먼트 체계를 읽고 검사합니다. 말이 되지 않으면 `ValueError`를 냅니다.

    세그먼트 어디에도 깎임 순서(`rank`)가 적혀 있지 않으면 그 항목이 생기기 전의 파일로 보고,
    `LEGACY_RANKS`의 순서를 줍니다.
    """
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise ValueError("세그먼트 체계의 모양이 아닙니다 (segments 목록이 없습니다)")
    levels = _whole(data.get("levels"))
    if levels is None or not 1 <= levels <= MAX_LEVELS:
        raise ValueError(f"단계는 1개에서 {MAX_LEVELS}개까지입니다")
    if not 1 <= len(data["segments"]) <= MAX_SEGMENTS:
        raise ValueError(f"세그먼트는 1개에서 {MAX_SEGMENTS}개까지입니다")
    # 끝 여백은 도구가 쓰는 값이라 여기서는 쓰지 않지만, 작업대가 받지 않는 값이면 여기서도 받지 않습니다.
    inset = data.get("inset", 10)
    if not (_number(inset) and 0 <= inset <= MAX_INSET):
        raise ValueError(f"끝 여백은 0에서 {MAX_INSET} 사이의 수입니다")
    # 어디에도 깎임 순서가 적혀 있지 않으면, 그 항목이 생기기 전의 파일입니다.
    legacy = all("rank" not in raw for raw in data["segments"] if isinstance(raw, dict))
    seen: dict[str, Segment] = {}
    roots: dict[str, str] = {}  # 세그먼트 → 그 뿌리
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
        rank = _whole(raw.get("rank", 0))
        if rank is None or not 0 <= rank <= MAX_RANK:
            raise ValueError(f"{name}: 깎임 순서는 0에서 {MAX_RANK} 사이의 정수입니다")
        flat = (False, False)
        if "flat" in raw:  # 평평한 끝: 그쪽에 이어질 세그먼트가 없는 끝(통짜를 세로로 나눈 자리)
            if raw["kind"] != "bar" or not isinstance(raw["flat"], str) or raw["flat"] not in FLAT_ENDS:
                raise ValueError(f"{name}: 평평한 끝은 막대에만, start · end · both 가운데 하나로 적습니다")
            flat = FLAT_ENDS[raw["flat"]]
        parent = raw.get("parent")
        extra, start = raw.get("extra", False), _whole(raw.get("from", 0))
        if parent is not None:
            if not isinstance(parent, str) or parent not in seen:
                raise ValueError(f"{name}: 어미 세그먼트가 앞에 없습니다")
            if seen[parent].kind != "bar":
                raise ValueError(f"{name}: 점 세그먼트는 조각을 가질 수 없습니다")
            if "extra" in raw or "from" in raw:
                raise ValueError(f"{name}: 조각에는 추가 묶음이나 시작 단계를 적지 않습니다")
        elif not isinstance(extra, bool) or start is None or not 0 <= start < levels:
            raise ValueError(f"{name}: 추가 묶음 표시나 시작 단계가 올바르지 않습니다")
        split = raw.get("split")
        if split is not None:
            split = _whole(split)
            if split is None or not 0 <= split < levels:
                raise ValueError(f"{name}: 절단 단계가 범위를 벗어납니다")
        half: tuple[str, ...] = ()
        if "half" in raw:  # 반씩 나누는 상대: 깎임 순서와 무관하게, 겹치는 자리를 둘 사이에서 가릅니다
            listed = raw["half"]
            if (
                raw["kind"] != "bar"
                or not isinstance(listed, list)
                or not 1 <= len(listed) <= MAX_HALF
                or not all(isinstance(other, str) for other in listed)
                or len(set(listed)) != len(listed)
            ):
                raise ValueError(f"{name}: 반씩 나누는 상대는 막대에만, 서로 다른 세그먼트 이름 {MAX_HALF}개까지의 목록으로 적습니다")
            half = tuple(listed)
        aim = cut = None
        try:
            if "aim" in raw:
                if raw["kind"] != "bar":
                    raise ValueError("겨누는 점은 막대에만 적습니다")
                aim = _point(raw["aim"])
            if "slice" in raw:
                if raw["kind"] != "bar" or not isinstance(raw["slice"], (list, tuple)) or len(raw["slice"]) != 2:
                    raise ValueError("자르는 선은 막대에만, 두 좌표로 적습니다")
                cut = (_point(raw["slice"][0]), _point(raw["slice"][1]))
                if math.hypot(cut[1][0] - cut[0][0], cut[1][1] - cut[0][1]) < MIN_LENGTH:
                    raise ValueError("자르는 선의 두 점이 너무 가깝습니다")
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
        roots[name] = name if parent is None else roots[parent]
        if legacy and raw["kind"] == "bar":
            rank = LEGACY_RANKS.get(roots[name], 0)
        seen[name] = Segment(name, raw["kind"], shape.get("line"), shape.get("at"), weight, rank, flat, parent, split, bool(extra), start or 0, half, aim, cut)
    parents = {item.parent for item in seen.values() if item.parent is not None}
    for item in seen.values():
        if (item.id in parents) != (item.split is not None):
            raise ValueError(f"{item.id}: 조각이 있는 세그먼트에만 절단 단계를 적습니다")
        if item.split is not None:
            floor = seen[item.parent].split if item.parent is not None else item.start
            if item.split < floor:
                raise ValueError(f"{item.id}: 절단 단계가 그 세그먼트가 나타나는 단계보다 앞설 수 없습니다")
    name = data.get("name")
    system = SegmentSystem(name[:MAX_NAME] if isinstance(name, str) else "", levels, tuple(seen.values()))
    for item in seen.values():
        for other in item.half:  # 상대는 뒤에 적힌 세그먼트여도 됩니다
            if other not in seen or seen[other].kind != "bar":
                raise ValueError(f"{item.id}: 반씩 나누는 상대 {other}는 이 체계의 막대가 아닙니다")
            if other in system.lineage(item.id) or item.id in system.lineage(other):
                raise ValueError(f"{item.id}: 자기 자신이나 자기의 어미 · 조각({other})과는 반씩 나눌 수 없습니다")
    return system


def parse(data) -> SegmentGlyphs:
    """세그먼트 글리프 파일의 내용을 읽고 검사합니다. 말이 되지 않으면 `ValueError`를 냅니다.

    글리프의 정본은 `glyphs[].atoms`(와, 있으면 `glyphs[].noExtra`)입니다. 파일에 함께 든 `tables`(단계마다의 표)는 읽지 않습니다.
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
    extras = {atom for atom in order if system.root(atom).extra}
    glyphs: dict[int, tuple[str, ...]] = {}
    no_extra: dict[int, tuple[str, ...]] = {}
    for raw in data["glyphs"]:
        code = _whole(raw.get("code")) if isinstance(raw, dict) else None
        if code is None or not FIRST_CODE <= code <= LAST_CODE:
            raise ValueError("글리프의 글자 코드가 올바르지 않습니다 (0x21–0x7E)")
        atoms = raw.get("atoms")
        if code in glyphs:
            raise ValueError(f"글자가 두 번 나옵니다: U+{code:04X}")
        if not isinstance(atoms, list) or not atoms or not all(isinstance(atom, str) for atom in atoms):
            raise ValueError(f"U+{code:04X}: atoms 목록이 올바르지 않습니다")
        unknown = [atom for atom in atoms if atom not in known]
        if unknown:
            raise ValueError(f"U+{code:04X}: 체계에 없는 조각입니다: {', '.join(unknown[:3])}")
        lit = set(atoms)
        glyphs[code] = tuple(atom for atom in order if atom in lit)
        if "noExtra" in raw:  # 추가 묶음을 껐을 때의 모양. 빈 목록이면 아무것도 켜지 않습니다
            bare = raw["noExtra"]
            if not isinstance(bare, list) or not all(isinstance(atom, str) for atom in bare):
                raise ValueError(f"U+{code:04X}: noExtra 목록이 올바르지 않습니다")
            unknown = [atom for atom in bare if atom not in known]
            if unknown:
                raise ValueError(f"U+{code:04X}: noExtra에 체계에 없는 조각이 있습니다: {', '.join(unknown[:3])}")
            inside = [atom for atom in bare if atom in extras]
            if inside:
                raise ValueError(f"U+{code:04X}: noExtra에는 추가 묶음의 조각을 넣지 않습니다: {', '.join(inside[:3])}")
            chosen = set(bare)
            no_extra[code] = tuple(atom for atom in order if atom in chosen)
    return SegmentGlyphs(system, glyphs, rule, no_extra)


def _no_constant(token: str):
    raise ValueError(f"JSON에 없는 값입니다: {token}")


def loads(text: str):
    """파일의 글을 JSON으로 읽습니다. JSON이 아니면 `ValueError`를 냅니다.

    표준 JSON에 없는 `NaN` · `Infinity`는 어디에 적혀 있든 받지 않습니다(작업대의 브라우저도 받지 않습니다).
    """
    try:
        return json.loads(text, parse_constant=_no_constant)
    except RecursionError:  # 터무니없이 깊게 겹친 값
        raise ValueError("JSON으로 읽을 수 없습니다: 값이 너무 깊게 겹쳐 있습니다") from None
    except json.JSONDecodeError as error:
        raise ValueError(f"JSON으로 읽을 수 없습니다: {error}") from None


def from_bytes(raw: bytes) -> SegmentGlyphs:
    """세그먼트 글리프 파일의 내용(바이트)을 읽습니다. 읽을 수 없거나 말이 되지 않으면 `ValueError`를 냅니다."""
    try:
        text = raw.decode("utf-8-sig")  # 맨 앞의 BOM은 있어도 됩니다
    except UnicodeDecodeError as error:
        raise ValueError(f"세그먼트 글리프 파일을 읽을 수 없습니다: {error}") from None
    try:
        data = loads(text)
    except ValueError as error:
        raise ValueError(f"세그먼트 글리프 파일을 읽을 수 없습니다: {error}") from None
    return parse(data)


def read_bytes(path: str | Path) -> bytes:
    """파일의 내용. 읽을 수 없으면 `ValueError`를 냅니다."""
    try:
        return Path(path).read_bytes()
    except OSError as error:
        raise ValueError(f"세그먼트 글리프 파일을 읽을 수 없습니다: {error}") from None


def load(path: str | Path) -> SegmentGlyphs:
    """세그먼트 글리프 파일을 읽습니다. 읽을 수 없거나 말이 되지 않으면 `ValueError`를 냅니다."""
    return from_bytes(read_bytes(path))
