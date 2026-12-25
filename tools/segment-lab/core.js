// 세그먼트 작업대의 계산 구간입니다. 화면(DOM)을 모르고, Node.js에서도 그대로 돕니다.
// 고친 뒤에는 python tools/gen_segment_lab_page.py 로 페이지를 다시 만듭니다.
//
// 다루는 것은 둘입니다.
//   세그먼트 체계(system): 세그먼트들이 나무를 이룹니다. 세그먼트를 자르면 그 아래에 조각이 달립니다.
//     "단계"는 그 나무를 얼마나 깊이 펼쳐 보느냐입니다(예: 13 → 14 → 16세그먼트).
//   글리프(glyphs): 글자마다, 켜진 맨 끝 조각(잎)의 목록입니다.
// 거친 단계의 세그먼트가 켜졌는지는 그 아래 잎들에서 계산합니다. 그래서 단계를 오가도 글리프는 그대로입니다.

const LIMITS = Object.freeze({
  levels: 6, segments: 96, coordMin: -60, coordMax: 260, weightMin: 0.1, weightMax: 3, insetMax: 40, minLength: 2, rankMax: 9, half: 8,
});
const ID_PATTERN = /^[A-Za-z][A-Za-z0-9]{0,5}$/;
const FIRST_CODE = 0x21, LAST_CODE = 0x7e; // 인쇄되는 ASCII. 공백(0x20)은 언제나 빈 칸입니다
const SYSTEM_FORMAT = 'han13seg-segment-system', GLYPH_FORMAT = 'han13seg-segment-glyphs', FORMAT_VERSION = 1;

const FLAT_VALUES = ['start', 'end', 'both']; // 막대의 평평한 끝: 중심선의 첫 점 쪽 · 둘째 점 쪽 · 둘 다
function fail(message) { throw new Error(message); }
// 평평한 끝을 [첫 끝, 둘째 끝]으로 받아 적는 값으로 바꿉니다(둘 다 뾰족하면 undefined).
function flatValue(startFlat, endFlat) { return startFlat && endFlat ? 'both' : startFlat ? 'start' : endFlat ? 'end' : undefined; }
function r2(value) { return Math.round(value * 100) / 100; }
function clone(value) { return JSON.parse(JSON.stringify(value)); }
function isNum(value) { return typeof value === 'number' && Number.isFinite(value); }
function isInt(value) { return Number.isInteger(value); }
function allCodes() { const out = []; for (let code = FIRST_CODE; code <= LAST_CODE; code++) out.push(code); return out; }

// ---------- 세그먼트 체계 읽기 ----------

function segmentMap(system) { return new Map(system.segments.map(seg => [seg.id, seg])); }
function childrenOf(system, id) { return system.segments.filter(seg => seg.parent === id); }
function descendantsOf(system, id) { return childrenOf(system, id).flatMap(kid => [kid, ...descendantsOf(system, kid.id)]); }
function leavesOf(system, id) {
  const kids = childrenOf(system, id);
  return kids.length ? kids.flatMap(kid => leavesOf(system, kid.id)) : [id];
}
function rootOf(system, id) {
  const map = segmentMap(system);
  let seg = map.get(id);
  while (seg && seg.parent != null) seg = map.get(seg.parent);
  return seg;
}
// 맨 끝 조각(잎)들. 글리프가 기억하는 단위입니다.
function atomsOf(system) {
  const parents = new Set(system.segments.map(seg => seg.parent).filter(parent => parent != null));
  return system.segments.filter(seg => !parents.has(seg.id)).map(seg => seg.id);
}
// 어떤 단계에서 보이는 세그먼트들. extra가 false면 추가(+) 묶음을 뺍니다.
function frontier(system, level, extra) {
  const out = [];
  const expand = seg => {
    if (seg.split !== undefined && seg.split <= level) childrenOf(system, seg.id).forEach(expand);
    else out.push(seg);
  };
  for (const seg of system.segments) {
    if (seg.parent != null || (seg.extra && !extra) || (seg.from || 0) > level) continue;
    expand(seg);
  }
  return out;
}
// 단계마다 세그먼트가 몇 개인지. 이름("13세그 +2")은 여기서 나옵니다.
function modesOf(system) {
  return Array.from({length: system.levels}, (_, level) => {
    const count = frontier(system, level, false).length;
    return {level, count, extra: frontier(system, level, true).length - count};
  });
}

// ---------- 도형 ----------

function measure(line) {
  const [[x0, y0], [x1, y1]] = line;
  const length = Math.hypot(x1 - x0, y1 - y0);
  return {x0, y0, x1, y1, length, ux: (x1 - x0) / length, uy: (y1 - y0) / length};
}
function along(line, distance) {
  const m = measure(line);
  return [r2(m.x0 + m.ux * distance), r2(m.y0 + m.uy * distance)];
}
// 점에서 가장 가까운 선 위의 자리(t: 0–1)와 거리.
function nearest(line, point) {
  const m = measure(line);
  const d = Math.max(0, Math.min(m.length, (point[0] - m.x0) * m.ux + (point[1] - m.y0) * m.uy));
  return {t: d / m.length, distance: Math.hypot(point[0] - (m.x0 + m.ux * d), point[1] - (m.y0 + m.uy * d))};
}
// 아래의 도형 계산은 폰트 빌더(han13seg.segments)와 조정 도구에 같은 것이 있습니다. 한쪽을 고치면 다른 쪽도 고칩니다.
// 막대의 윤곽(에디터 좌표): 중심선을 따라가는, 양 끝이 뾰족한 육각형.
// 길이. Math.hypot을 쓰지 않습니다 — Python의 것과 마지막 자리가 다를 수 있어서, 경계에서 두 쪽의 결과가 갈립니다.
function lengthOf(dx, dy) { return Math.sqrt(dx * dx + dy * dy); }
// 막대의 두 끝(중심선의 첫 점 쪽, 둘째 점 쪽)이 평평한가. flat은 'start' · 'end' · 'both'이거나 없습니다([참 · 거짓 둘]도 받습니다).
function flatEnds(flat) {
  if (Array.isArray(flat)) return [Boolean(flat[0]), Boolean(flat[1])];
  return [flat === 'start' || flat === 'both', flat === 'end' || flat === 'both'];
}
// 막대의 윤곽: 중심선을 따라가는, 끝이 뾰족한 육각형. 뾰족한 끝은 중심선의 끝점보다 두께의 절반만큼 더 나갑니다.
// 평평한 끝은 끝점에서 중심선에 수직으로 잘린 모양입니다 — 그쪽에 이어질 세그먼트가 없는 끝(통짜 막대를 세로로 나눈 자리)에 씁니다.
function barPolygon(line, thickness, flat) {
  const [[x0, y0], [x1, y1]] = line;
  const length = lengthOf(x1 - x0, y1 - y0);
  const ux = (x1 - x0) / length, uy = (y1 - y0) / length, nx = -uy, ny = ux, half = thickness / 2;
  const [startFlat, endFlat] = flatEnds(flat);
  const corners = [];
  if (!startFlat) corners.push([x0 - ux * half, y0 - uy * half]);
  corners.push([x0 + nx * half, y0 + ny * half], [x1 + nx * half, y1 + ny * half]);
  if (!endFlat) corners.push([x1 + ux * half, y1 + uy * half]);
  corners.push([x1 - nx * half, y1 - ny * half], [x0 - nx * half, y0 - ny * half]);
  return corners;
}
function shoelace(contour) {
  let sum = 0;
  for (let i = 0; i < contour.length; i++) {
    const a = contour[i], b = contour[(i + 1) % contour.length];
    sum += a[0] * b[1] - b[0] * a[1];
  }
  return sum;
}
// 볼록한 두 윤곽이 넓이를 가지고 겹치는가 (분리축 검사). 맞닿기만 한 것은 겹침이 아닙니다.
function convexOverlap(first, second) {
  for (const contour of [first, second]) {
    for (let i = 0; i < contour.length; i++) {
      const a = contour[i], b = contour[(i + 1) % contour.length];
      const ax = a[1] - b[1], ay = b[0] - a[0];
      if (ax === 0 && ay === 0) continue;
      let min1 = Infinity, max1 = -Infinity, min2 = Infinity, max2 = -Infinity;
      for (const p of first) { const v = p[0] * ax + p[1] * ay; if (v < min1) min1 = v; if (v > max1) max1 = v; }
      for (const p of second) { const v = p[0] * ax + p[1] * ay; if (v < min2) min2 = v; if (v > max2) max2 = v; }
      if (max1 <= min2 + 1e-9 || max2 <= min1 + 1e-9) return false;
    }
  }
  return true;
}
// 볼록한 윤곽에서 (p − o)·n ≥ limit 인 쪽만 남깁니다.
function clipPolygon(polygon, ox, oy, nx, ny, limit) {
  const out = [];
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i], b = polygon[(i + 1) % polygon.length];
    const fa = (a[0] - ox) * nx + (a[1] - oy) * ny - limit;
    const fb = (b[0] - ox) * nx + (b[1] - oy) * ny - limit;
    if (fa >= 0) out.push([a[0], a[1]]);
    if ((fa >= 0) !== (fb >= 0)) {
      const t = fa / (fa - fb);
      out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
    }
  }
  return out;
}
// 볼록한 윤곽이 원과 넓이를 가지고 겹치는가.
function touchesCircle(polygon, cx, cy, radius) {
  let positive = true, negative = true;
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i], b = polygon[(i + 1) % polygon.length];
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const turn = dx * (cy - a[1]) - dy * (cx - a[0]);
    if (!(turn > 0)) positive = false;
    if (!(turn < 0)) negative = false;
    const size = dx * dx + dy * dy;
    const t = size === 0 ? 0 : Math.max(0, Math.min(1, ((cx - a[0]) * dx + (cy - a[1]) * dy) / size));
    if (Math.hypot(cx - (a[0] + dx * t), cy - (a[1] + dy * t)) < radius - 1e-9) return true;
  }
  return positive || negative;
}
// 두 방향으로 다 자를 수 있을 때, 끝에서 자르는 쪽은 이만큼은 더 남아야 고릅니다. 거의 같게 남으면 긴 변에 나란한 쪽입니다
// — 그런 자리에서 결과가 계산의 마지막 자리에 따라 갈리지 않게 합니다 (Python의 segments.CLEARLY_MORE와 같은 값).
const CLEARLY_MORE = 1 + 1e-9;
// 경계에 꼭 놓인 자리를 가를 때의 여유 (segments.py의 BOUNDARY와 같습니다)
const BOUNDARY = 1e-9;
const ROOT_HALF = Math.sqrt(0.5); // 뾰족한 끝의 비스듬한 변은 중심선과 45°를 이룹니다
// 막대의 두 긴 변 가운데 점 toward를 마주 보는 쪽: [변 위의 한 점 x · y, 변의 방향 x · y, 막대 안쪽을 가리키는 법선 x · y].
// 그 점이 막대의 띠(중심선을 길게 늘인 것) 안에 있으면 마주 보는 변이 없습니다(null).
function facingEdge(line, half, toward) {
  const [[x0, y0], [x1, y1]] = line;
  const length = lengthOf(x1 - x0, y1 - y0);
  const ux = (x1 - x0) / length, uy = (y1 - y0) / length, nx = -uy, ny = ux;
  const side = (toward[0] - x0) * nx + (toward[1] - y0) * ny;
  if (Math.abs(side) <= half + BOUNDARY) return null;
  const sign = side > 0 ? 1 : -1;
  return [x0 + sign * nx * half, y0 + sign * ny * half, ux, uy, -sign * nx, -sign * ny];
}
// 두 막대가 겹치는 자리를 반씩 나누는 직선: [지나는 점 x · y, 첫 막대 쪽을 가리키는 단위 법선 x · y].
// 두 막대의 마주 보는 긴 변이 만나는 점을 지나고, 두 변 사이(겹치는 쐐기)를 가릅니다. 한쪽의 가운데가 상대의 띠 안에
// 있거나(가로질러 놓인 배치) 두 변이 나란하면 나눌 수 없습니다(null).
function halfLine(first, firstHalf, second, secondHalf) {
  const one = facingEdge(first, firstHalf, [(second[0][0] + second[1][0]) / 2, (second[0][1] + second[1][1]) / 2]);
  const two = facingEdge(second, secondHalf, [(first[0][0] + first[1][0]) / 2, (first[0][1] + first[1][1]) / 2]);
  if (one === null || two === null) return null;
  const [px, py, ux, uy, ix, iy] = one, [qx, qy, vx, vy, jx, jy] = two;
  const cross = ux * vy - uy * vx;
  if (Math.abs(cross) < 1e-9) return null;
  const t = ((qx - px) * vy - (qy - py) * vx) / cross;
  const mx = ix - jx, my = iy - jy; // 두 안쪽 법선의 차: 가르는 직선에 수직이고, 첫 막대 쪽을 가리킵니다
  const size = lengthOf(mx, my);
  if (size < 1e-9) return null;
  return [px + ux * t, py + uy * t, mx / size, my / size];
}
// 겨누는 점(aim)이 있는 막대 piece와 상대를 가르는 직선: [지나는 점 x · y, piece 쪽을 가리키는 단위 법선 x · y] (Python의 _aimed_line).
// piece의 긴 변(상대를 마주 보는 쪽)과 상대의 긴 변(piece의 가운데가 있는 쪽)이 만나는 점에서 aim으로 갑니다.
function aimedLine(piece, half, other, otherHalf, aim) {
  const [[ax0, ay0], [ax1, ay1]] = piece, [[bx0, by0], [bx1, by1]] = other;
  const mx = (ax0 + ax1) / 2, my = (ay0 + ay1) / 2, ox = (bx0 + bx1) / 2, oy = (by0 + by1) / 2;
  const one = facingEdge(piece, half, [ox, oy]);
  const length = lengthOf(bx1 - bx0, by1 - by0), vx = (bx1 - bx0) / length, vy = (by1 - by0) / length;
  const side = (my - by0) * vx - (mx - bx0) * vy;
  if (one === null || Math.abs(side) <= BOUNDARY) return null;
  const sign = side > 0 ? 1 : -1, [px, py, ux, uy] = one;
  const qx = bx0 - sign * vy * otherHalf, qy = by0 + sign * vx * otherHalf;
  const cross = ux * vy - uy * vx;
  if (Math.abs(cross) < 1e-9) return null;
  const t = ((qx - px) * vy - (qy - py) * vx) / cross, x = px + ux * t, y = py + uy * t;
  const dx = aim[0] - x, dy = aim[1] - y, size = lengthOf(dx, dy);
  if (size < 1e-9) return null;
  let nx = -dy / size, ny = dx / size;
  if ((mx - x) * nx + (my - y) * ny < 0) { nx = -nx; ny = -ny; }
  if ((mx - x) * nx + (my - y) * ny <= BOUNDARY || (ox - x) * nx + (oy - y) * ny >= -BOUNDARY) return null; // 두 가운데가 직선의 양쪽에
  return [x, y, nx, ny];
}
// 그릴 때의 중심선: 평평한 끝은 틈의 절반만큼 물러납니다. 남는 길이가 없으면 null입니다.
// 평평한 끝은 통짜 막대를 나눈 자리입니다. 체계에는 두 조각의 끝점이 같은 자리로 적혀 있고(맞닿음), 그릴 때 저마다
// 절반씩 물러나 그 사이에 다른 세그먼트 사이와 같은 틈이 생깁니다.
function setBack(line, flats, gap) {
  if (!(flats[0] || flats[1])) return line;
  const [[x0, y0], [x1, y1]] = line;
  const length = lengthOf(x1 - x0, y1 - y0), back = gap / 2;
  if (length - back * ((flats[0] ? 1 : 0) + (flats[1] ? 1 : 0)) <= 0) return null;
  const ux = (x1 - x0) / length, uy = (y1 - y0) / length;
  return [flats[0] ? [x0 + ux * back, y0 + uy * back] : [x0, y0], flats[1] ? [x1 - ux * back, y1 - uy * back] : [x1, y1]];
}
// 윤곽을 직선 하나(cut: [ox, oy, nx, ny, limit])로 잘랐을 때 남는 넓이(의 두 배).
function keptArea(polygon, cut) {
  const clipped = clipPolygon(polygon, cut[0], cut[1], cut[2], cut[3], cut[4]);
  return clipped.length >= 3 ? Math.abs(shoelace(clipped)) : 0;
}
// 겹치는 세그먼트를 깎은 윤곽들. 막대마다 윤곽을, 점은 null을 돌려줍니다(점은 깎지 않습니다).
//   shapes: {kind: 'bar', line, thickness, rank, flat?, half?} 또는 {kind: 'dot', at, thickness, rank}
//           (half: 반씩 나누는 상대들의 자리 번호. 한쪽에만 적어도 됩니다)
// 순서(rank)가 큰 막대는, 순서가 작은 세그먼트 가운데 깎기 전의 도형이 겹치는 것마다 직선 하나로 잘립니다.
// 막대의 가운데가 있는 쪽이 남습니다. 자를지와 어느 직선으로 자를지는 깎기 전의 도형으로만 정하므로,
// 세그먼트를 적은 순서와 무관합니다.
//   - 상대의 긴 변에 나란한 직선: 상대의 가장자리에서 gap만큼 떨어진 자리. 막대의 가운데가 상대의 띠
//     (중심선을 길게 늘인 것) 밖에 있을 때 쓸 수 있습니다.
//   - 상대의 축에 수직인 직선: 상대의 끝(뾰족한 끝이면 그 끝)에서 gap만큼 떨어진 자리. 막대의 가운데가
//     축 방향으로 상대의 끝 너머에 있을 때 쓸 수 있습니다(끝과 끝이 마주 보는 배치).
//   - 상대의 뾰족한 끝의 비스듬한 변에 나란한 직선: 그 변에서 gap만큼 떨어진 자리. 막대의 가운데가 상대의 띠 밖에
//     있으면서 축 방향으로 그 뾰족한 끝 너머에 있을 때 쓸 수 있습니다(끝의 옆 모서리에 걸친 배치 — 둘로 나뉜 가로의
//     조각이 가운데 세로의 뾰족한 끝에 파이는 자리). 모서리만 비스듬히 깎입니다.
//   - 여럿을 쓸 수 있으면 막대가 가장 많이 남는 쪽을 고릅니다. 거의 같게 남으면 위에 적은 차례에서 앞의 것입니다(CLEARLY_MORE).
//   - 막대의 가운데가 상대의 도형 안에 있으면(가로질러 놓인 배치) 깎지 않습니다. 이때는 겹침이 남습니다.
// 반씩 나누는 쌍(half)은 깎임 순서와 무관합니다. 깎기 전의 도형이 겹치면, 두 막대의 마주 보는 긴 변 사이를 가르는
// 직선(halfLine)에서 양쪽이 gap의 절반씩 물러납니다. 나눌 수 없는 배치(가로질러 놓였거나 나란한 것)이면 위의 순서대로 깎습니다.
// 평평한 끝은 깎기 전에 gap의 절반만큼 물러납니다(setBack). 깎이지 않는 막대도 그렇습니다. 위의 "깎기 전의 도형"은
// 그렇게 물러난 도형입니다.
// 자르고 나서(또는 물러나고 나서) 남는 것이 없으면 그 막대의 윤곽은 빈 배열입니다.
function trimOutlines(shapes, gap) {
  const flats = shapes.map(shape => (shape.kind === 'bar' ? flatEnds(shape.flat) : null));
  const lines = shapes.map((shape, index) => (shape.kind === 'bar' ? setBack(shape.line, flats[index], gap) : null));
  const whole = shapes.map((shape, index) => (shape.kind !== 'bar' ? null : (lines[index] === null ? [] : barPolygon(lines[index], shape.thickness, shape.flat))));
  // 반씩 나누는 쌍마다 가르는 직선을 한 번만 구합니다(자리 번호가 작은 쪽을 첫 막대로). 두 막대가 같은 직선을 씁니다.
  const halves = new Map(), shared = new Set();
  shapes.forEach((shape, index) => {
    for (const otherIndex of (shape.kind === 'bar' && shape.half) || []) {
      if (typeof otherIndex !== 'number' || !Number.isInteger(otherIndex) || otherIndex < 0 || otherIndex >= shapes.length) continue; // 없는 자리 번호는 없는 것으로 봅니다
      const low = Math.min(index, otherIndex), high = Math.max(index, otherIndex), key = low + ':' + high;
      if (low === high || halves.has(key) || !whole[low] || !whole[low].length || !whole[high] || !whole[high].length) continue;
      let line = null;
      if (convexOverlap(whole[low], whole[high])) {
        const lowHalf = shapes[low].thickness / 2, highHalf = shapes[high].thickness / 2, lowAim = shapes[low].aim, highAim = shapes[high].aim;
        if (lowAim && !highAim) line = aimedLine(lines[low], lowHalf, lines[high], highHalf, lowAim);
        else if (highAim && !lowAim) {
          line = aimedLine(lines[high], highHalf, lines[low], lowHalf, highAim);
          if (line) line = [line[0], line[1], -line[2], -line[3]];
        }
        if (line === null) line = halfLine(lines[low], lowHalf, lines[high], highHalf);
      }
      halves.set(key, line);
      if (line !== null) { shared.add(low); shared.add(high); }
    }
  });
  return shapes.map((shape, index) => {
    let polygon = whole[index];
    if (polygon === null || !polygon.length || (!(shape.rank > 0) && !shared.has(index) && !shape.slice)) return polygon; // 점 · 남지 않은 막대 · 깎이지 않는 막대
    const mx = (lines[index][0][0] + lines[index][1][0]) / 2, my = (lines[index][0][1] + lines[index][1][1]) / 2;
    const cuts = [];
    shapes.forEach((other, otherIndex) => {
      if (otherIndex === index) return;
      const line = halves.get(Math.min(index, otherIndex) + ':' + Math.max(index, otherIndex));
      if (line) { // 반씩 나누는 상대: 가르는 직선에서 틈의 절반만큼
        const side = index < otherIndex ? 1 : -1;
        cuts.push([line[0], line[1], side * line[2], side * line[3], gap / 2]);
        return;
      }
      if (other.rank >= shape.rank) return;
      const half = other.thickness / 2;
      if (other.kind === 'bar') {
        if (!whole[otherIndex].length || !convexOverlap(polygon, whole[otherIndex])) return;
        const [[ox, oy], [px, py]] = lines[otherIndex];
        const length = lengthOf(px - ox, py - oy);
        const ux = (px - ox) / length, uy = (py - oy) / length, nx = -uy, ny = ux;
        const side = (mx - ox) * nx + (my - oy) * ny;
        const along = (mx - ox) * ux + (my - oy) * uy;
        const [startFlat, endFlat] = flats[otherIndex];
        const inside = Math.abs(side) <= half + BOUNDARY; // 가운데가 상대의 띠 안(변 위 포함)
        const beyondStart = along < -BOUNDARY, beyondEnd = along > length + BOUNDARY;
        if (inside) {
          // 가운데가 상대의 띠 안에 있습니다. 뾰족한 끝은 이 옆자리에서 끝점 너머로 (half − |side|)만큼 나갑니다.
          const before = startFlat ? 0 : Math.max(0, half - Math.abs(side)), after = endFlat ? 0 : Math.max(0, half - Math.abs(side));
          if (along >= -before - BOUNDARY && along <= length + after + BOUNDARY) return; // 상대의 도형 안: 가로질러 놓인 배치
        }
        const candidates = [];
        const sign = side > 0 ? 1 : -1;
        if (!inside) candidates.push([ox, oy, sign * nx, sign * ny, half + gap]);
        if (beyondStart) candidates.push([ox, oy, -ux, -uy, (startFlat ? 0 : half) + gap]);
        if (beyondEnd) candidates.push([px, py, ux, uy, (endFlat ? 0 : half) + gap]);
        if (!inside) {
          // 띠 밖이면서 뾰족한 끝 너머: 그 끝의 비스듬한 변(막대가 있는 쪽의 것)에 나란히. 뾰족한 끝의 꼭짓점을 지납니다.
          if (beyondStart && !startFlat) candidates.push([ox - ux * half, oy - uy * half, (sign * nx - ux) * ROOT_HALF, (sign * ny - uy) * ROOT_HALF, gap]);
          if (beyondEnd && !endFlat) candidates.push([px + ux * half, py + uy * half, (sign * nx + ux) * ROOT_HALF, (sign * ny + uy) * ROOT_HALF, gap]);
        }
        let best = candidates[0];
        for (const candidate of candidates.slice(1)) {
          if (keptArea(polygon, candidate) > keptArea(polygon, best) * CLEARLY_MORE) best = candidate;
        }
        cuts.push(best);
      } else {
        const [ox, oy] = other.at;
        if (!touchesCircle(polygon, ox, oy, half)) return;
        const distance = lengthOf(mx - ox, my - oy);
        if (distance <= half + BOUNDARY) return;
        cuts.push([ox, oy, (mx - ox) / distance, (my - oy) / distance, half + gap]);
      }
    });
    if (shape.slice) { // 자르는 선: 첫 점에서 둘째 점으로 갈 때 왼쪽(위에서 아래로 그은 선이면 화면의 오른쪽)이 남습니다. 틈은 없습니다
      const [[sx, sy], [ex, ey]] = shape.slice, size = lengthOf(ex - sx, ey - sy);
      cuts.push([sx, sy, (ey - sy) / size, (sx - ex) / size, 0]);
    }
    for (const cut of cuts) {
      if (!polygon.length) break; // 이미 남은 것이 없습니다
      const clipped = clipPolygon(polygon, cut[0], cut[1], cut[2], cut[3], cut[4]);
      polygon = clipped.length >= 3 && Math.abs(shoelace(clipped)) > 1e-6 ? clipped : [];
    }
    return polygon;
  });
}
// 함께 보이는 세그먼트들 사이의 "반씩 나누는 쌍": 세그먼트마다, 그 상대들이 segments에서 놓인 자리 번호.
// half는 세그먼트와 그 조각 모두에 걸리고, 적힌 이름은 그 세그먼트와 그 조각 모두를 가리킵니다. 한쪽에만 적혀 있어도 쌍입니다.
// system을 주지 않으면 어미를 알 수 없어, segments에 든 것끼리 이름 그대로만 봅니다. (Python의 SegmentSystem.half_indices와 같습니다)
function halfIndices(segments, system) {
  const map = system ? segmentMap(system) : new Map(segments.map(seg => [seg.id, seg]));
  const lineage = seg => { const out = []; for (let item = seg; item; item = item.parent != null ? map.get(item.parent) : null) out.push(item); return out; };
  const lines = segments.map(lineage);
  const names = lines.map(list => new Set(list.map(item => item.id)));
  const wanted = lines.map(list => new Set(list.flatMap(item => item.half || [])));
  const meets = (first, second) => Array.from(names[second]).some(id => wanted[first].has(id));
  return segments.map((seg, index) => segments.map((other, otherIndex) => otherIndex)
    .filter(otherIndex => otherIndex !== index && seg.kind === 'bar' && segments[otherIndex].kind === 'bar' && (meets(index, otherIndex) || meets(otherIndex, index))));
}
// 세그먼트들(어떤 단계에서 보이는 것들)의 윤곽. 겹치는 쪽을 깎은 것입니다. 이름 → 윤곽(점은 null).
// system은 그 세그먼트들이 든 체계입니다(반씩 나누는 쌍을 어미까지 따라가 찾는 데 씁니다).
function outlinesOf(segments, stroke, gap, system) {
  const halves = halfIndices(segments, system);
  const shapes = segments.map((seg, index) => ({kind: seg.kind, line: seg.line, at: seg.at, thickness: stroke * (seg.weight || 1), rank: seg.rank || 0, flat: seg.flat, half: halves[index], aim: seg.aim, slice: seg.slice}));
  const polygons = trimOutlines(shapes, gap);
  return new Map(segments.map((seg, index) => [seg.id, polygons[index]]));
}
// 겹치는 쪽을 깎고 나면 거의 남지 않는 막대들의 이름. 원래 넓이의 minKept보다 적게 남은 것입니다(빈 윤곽 포함).
// 그런 세그먼트가 보이는 단계는 폰트로 만들 수 없습니다 (Python의 segments.too_little_left와 같습니다).
function wornOut(segments, stroke, gap, minKept, system) {
  const outlines = outlinesOf(segments, stroke, gap, system);
  return segments.filter(seg => seg.kind === 'bar'
    && Math.abs(shoelace(outlines.get(seg.id))) < minKept * Math.abs(shoelace(barPolygon(seg.line, stroke * (seg.weight || 1), seg.flat))))
    .map(seg => seg.id);
}
function centerOf(seg) {
  return seg.kind === 'dot' ? seg.at.slice() : [(seg.line[0][0] + seg.line[1][0]) / 2, (seg.line[0][1] + seg.line[1][1]) / 2];
}

// ---------- 글리프 ----------

// 글자의 모양은 둘까지 있습니다.
//   glyphs[code] — 보통의 모양: 켜진 맨 끝 조각의 목록
//   bare[code]   — 추가(+) 묶음을 껐을 때의 모양. 따로 정한 글자에만 있습니다(빈 목록이면 "아무것도 켜지 않음").
//                  없으면, 보통의 모양에서 추가 묶음의 조각만 빠진 것이 그 모양입니다.
function litOf(doc, code) { return new Set(doc.glyphs[code] || []); }
function hasBare(doc, code) { return Boolean(doc.bare) && doc.bare[code] !== undefined; }
// 어떤 모드에서 볼 때의 켜진 조각. 추가 묶음을 끈 모드에서 그때의 모양을 따로 정한 글자이면 그 모양입니다.
function litFor(doc, code, mode) {
  return mode.extra === false && hasBare(doc, code) ? new Set(doc.bare[code]) : litOf(doc, code);
}
// 세그먼트 하나의 상태: 그 아래 잎이 다 켜졌으면 on, 다 꺼졌으면 off, 섞였으면 partial.
function stateOf(system, lit, id) {
  const leaves = leavesOf(system, id);
  const count = leaves.filter(leaf => lit.has(leaf)).length;
  return count === 0 ? 'off' : count === leaves.length ? 'on' : 'partial';
}
// 거친 단계에서 볼 때, 일부만 켜진 세그먼트를 켜진 것으로 볼지.
//   'any' — 조각이 하나라도 켜졌으면 켜진 것 (모양이 넘치는 쪽으로 잃습니다)
//   'all' — 조각이 모두 켜져야 켜진 것 (모양이 모자란 쪽으로 잃습니다)
// 낮은 단계로 내려갈 때 정보를 잃는 자리가 여기 하나입니다. 다른 규칙이 필요하면 여기를 고칩니다.
function isShown(state, rule) { return state === 'on' || (state === 'partial' && rule === 'any'); }
function shownIds(doc, code, mode) {
  const lit = litFor(doc, code, mode);
  return frontier(doc.system, mode.level, mode.extra)
    .filter(seg => isShown(stateOf(doc.system, lit, seg.id), mode.rule)).map(seg => seg.id);
}
// 글리프를 잎의 순서대로 정리하고, 없어진 잎을 뺍니다.
// 추가 묶음을 껐을 때의 모양에는 추가 묶음의 조각을 두지 않고, 보통의 모양이 없는 글자에는 그 모양도 두지 않습니다.
function tidy(doc) {
  const order = atomsOf(doc.system);
  const extra = new Set(order.filter(id => rootOf(doc.system, id).extra));
  const glyphs = {}, bare = {};
  for (const code of Object.keys(doc.glyphs)) {
    const lit = new Set(doc.glyphs[code]);
    const list = order.filter(id => lit.has(id));
    if (list.length) glyphs[code] = list;
  }
  for (const code of Object.keys(doc.bare || {})) {
    if (glyphs[code] === undefined) continue;
    const lit = new Set(doc.bare[code]);
    bare[code] = order.filter(id => lit.has(id) && !extra.has(id));
  }
  doc.glyphs = glyphs;
  doc.bare = bare;
  return doc;
}
function setGlyph(doc, code, atoms) {
  const glyphs = Object.assign({}, doc.glyphs);
  glyphs[code] = Array.from(atoms);
  return tidy({system: doc.system, glyphs, bare: Object.assign({}, doc.bare)});
}
// 추가 묶음을 껐을 때의 모양을 따로 정합니다. atoms가 null이면 따로 정한 것을 없앱니다(보통의 모양을 따릅니다).
function setBare(doc, code, atoms) {
  if (doc.glyphs[code] === undefined) fail('먼저 이 글자의 모양을 정하세요');
  const bare = Object.assign({}, doc.bare);
  if (atoms === null) delete bare[code]; else bare[code] = Array.from(atoms);
  return tidy({system: doc.system, glyphs: Object.assign({}, doc.glyphs), bare});
}
// 추가 묶음을 끈 채로 이 글자를 고치면 "추가 묶음을 껐을 때의 모양"이 바뀌는가.
//   - 그 모양을 따로 정해 둔 글자: 그렇습니다.
//   - 따로 정하지 않았어도 보통의 모양이 추가 묶음의 조각을 쓰는 글자(마침표 · 쉼표): 그렇습니다. 고치는 순간 따로 정하기
//     시작합니다 — 그러지 않으면 추가 묶음을 켠 모양까지 함께 바뀝니다.
//   - 추가 묶음을 쓰지 않는 글자: 두 모양이 같으므로 보통의 모양을 고칩니다.
function editsBare(doc, code) {
  return hasBare(doc, code) || (doc.glyphs[code] || []).some(atom => rootOf(doc.system, atom).extra);
}
// 추가 묶음을 끈 모드에서 지금 보이는 모양(맨 끝 조각). 따로 정한 것이 있으면 그것, 없으면 보통의 모양에서 추가 묶음의 조각을 뺀 것.
function bareShape(doc, code) {
  return hasBare(doc, code) ? doc.bare[code].slice() : (doc.glyphs[code] || []).filter(atom => !rootOf(doc.system, atom).extra);
}
// 보이는 세그먼트 하나를 누릅니다. 그 아래 잎이 모두 함께 바뀝니다.
// offExtra가 참이면 추가 묶음을 끈 채로 고치는 것입니다(위의 editsBare).
function toggle(doc, code, id, rule, offExtra) {
  const target = Boolean(offExtra) && editsBare(doc, code);
  const lit = target ? new Set(bareShape(doc, code)) : litOf(doc, code);
  const on = isShown(stateOf(doc.system, lit, id), rule);
  for (const leaf of leavesOf(doc.system, id)) { if (on) lit.delete(leaf); else lit.add(leaf); }
  return target ? setBare(doc, code, lit) : setGlyph(doc, code, lit);
}

// ---------- 세그먼트 체계 검사 ----------

function checkSystem(system) {
  if (!isInt(system.levels) || system.levels < 1 || system.levels > LIMITS.levels) fail(`단계는 1개에서 ${LIMITS.levels}개까지입니다`);
  if (!isNum(system.inset) || system.inset < 0 || system.inset > LIMITS.insetMax) fail(`끝 여백은 0에서 ${LIMITS.insetMax} 사이의 수입니다`);
  if (!Array.isArray(system.segments) || !system.segments.length) fail('세그먼트가 하나도 없습니다');
  if (system.segments.length > LIMITS.segments) fail(`세그먼트는 ${LIMITS.segments}개까지입니다`);
  const inRange = value => isNum(value) && value >= LIMITS.coordMin && value <= LIMITS.coordMax;
  const pointOk = point => Array.isArray(point) && point.length === 2 && inRange(point[0]) && inRange(point[1]);
  const seen = new Map();
  for (const seg of system.segments) {
    if (!seg || typeof seg.id !== 'string' || !ID_PATTERN.test(seg.id)) fail('세그먼트 이름은 영문자로 시작하는 영문 · 숫자 6자까지입니다');
    if (seen.has(seg.id)) fail(`세그먼트 이름이 겹칩니다: ${seg.id}`);
    if (seg.kind === 'bar') {
      if (!Array.isArray(seg.line) || seg.line.length !== 2 || !seg.line.every(pointOk)) fail(`${seg.id}: 막대의 좌표가 올바르지 않습니다`);
      if (measure(seg.line).length < LIMITS.minLength) fail(`${seg.id}: 막대가 너무 짧습니다`);
    } else if (seg.kind === 'dot') {
      if (!pointOk(seg.at)) fail(`${seg.id}: 점의 좌표가 올바르지 않습니다`);
    } else fail(`${seg.id}: 종류는 bar(막대)나 dot(점)입니다`);
    if (seg.weight !== undefined && !(isNum(seg.weight) && seg.weight >= LIMITS.weightMin && seg.weight <= LIMITS.weightMax)) {
      fail(`${seg.id}: 굵기 배율은 ${LIMITS.weightMin}에서 ${LIMITS.weightMax} 사이입니다`);
    }
    if (seg.rank !== undefined && !(isInt(seg.rank) && seg.rank > 0 && seg.rank <= LIMITS.rankMax)) {
      fail(`${seg.id}: 깎임 순서는 0에서 ${LIMITS.rankMax} 사이의 정수입니다`);
    }
    if (seg.flat !== undefined && !(seg.kind === 'bar' && FLAT_VALUES.includes(seg.flat))) {
      fail(`${seg.id}: 평평한 끝은 막대에만, start · end · both 가운데 하나로 적습니다`);
    }
    if (seg.half !== undefined && !(seg.kind === 'bar' && Array.isArray(seg.half) && seg.half.length >= 1 && seg.half.length <= LIMITS.half
      && seg.half.every(id => typeof id === 'string') && new Set(seg.half).size === seg.half.length)) {
      fail(`${seg.id}: 반씩 나누는 상대는 막대에만, 서로 다른 세그먼트 이름 ${LIMITS.half}개까지의 목록으로 적습니다`);
    }
    if (seg.aim !== undefined && !(seg.kind === 'bar' && pointOk(seg.aim))) fail(`${seg.id}: 겨누는 점(aim)은 막대에만, 좌표 하나로 적습니다`);
    if (seg.slice !== undefined && !(seg.kind === 'bar' && Array.isArray(seg.slice) && seg.slice.length === 2 && seg.slice.every(pointOk)
      && measure(seg.slice).length >= LIMITS.minLength)) {
      fail(`${seg.id}: 자르는 선(slice)은 막대에만, 서로 떨어진 두 좌표로 적습니다`);
    }
    if (seg.parent != null) {
      const parent = seen.get(seg.parent);
      if (!parent) fail(`${seg.id}: 어미 세그먼트가 앞에 없습니다`);
      if (parent.kind !== 'bar') fail(`${seg.id}: 점 세그먼트는 조각을 가질 수 없습니다`);
      if (seg.extra !== undefined || seg.from !== undefined) fail(`${seg.id}: 조각에는 추가 묶음이나 시작 단계를 적지 않습니다`);
    } else {
      if (seg.extra !== undefined && seg.extra !== true) fail(`${seg.id}: extra는 true만 적습니다`);
      if (seg.from !== undefined && !(isInt(seg.from) && seg.from > 0 && seg.from < system.levels)) fail(`${seg.id}: 시작 단계가 범위를 벗어납니다`);
    }
    seen.set(seg.id, seg);
  }
  const lineage = seg => { const out = []; for (let item = seg; item; item = item.parent != null ? seen.get(item.parent) : null) out.push(item.id); return out; };
  for (const seg of system.segments) {
    for (const other of seg.half || []) { // 상대는 뒤에 적힌 세그먼트여도 됩니다
      if (!seen.has(other) || seen.get(other).kind !== 'bar') fail(`${seg.id}: 반씩 나누는 상대 ${other}는 이 체계의 막대가 아닙니다`);
      if (lineage(seg).includes(other) || lineage(seen.get(other)).includes(seg.id)) fail(`${seg.id}: 자기 자신이나 자기의 어미 · 조각(${other})과는 반씩 나눌 수 없습니다`);
    }
  }
  const parents = new Set(system.segments.map(seg => seg.parent).filter(parent => parent != null));
  for (const seg of system.segments) {
    if (parents.has(seg.id) !== (seg.split !== undefined)) fail(`${seg.id}: 조각이 있는 세그먼트에만 절단 단계를 적습니다`);
    if (seg.split === undefined) continue;
    if (!isInt(seg.split) || seg.split < 0 || seg.split >= system.levels) fail(`${seg.id}: 절단 단계가 범위를 벗어납니다`);
    const floor = seg.parent != null ? seen.get(seg.parent).split : (seg.from || 0);
    if (seg.split < floor) fail(`${seg.id}: 절단 단계가 그 세그먼트가 나타나는 단계보다 앞설 수 없습니다`);
  }
  return system;
}

// 깎임 순서(rank)가 생기기 전에 내보낸 파일 · 저장해 둔 상태 — 세그먼트 어디에도 rank가 적혀 있지 않은 것 — 에 주는 순서.
// 그때의 처음 체계를 지금 그리는 값입니다: 가운데 세로는 1, 대각선은 2, 나머지는 0. 막대에만 주고, 조각은 뿌리의 값을 따릅니다.
// 내보낼 때와 저장할 때는 rank를 언제나 적으므로(0도), 새로 쓴 것에는 해당하지 않습니다. Python의 segsystem.LEGACY_RANKS와 같습니다.
const LEGACY_RANKS = {H: 2, I: 1, J: 2, K: 2, L: 1, M: 2};

// 체계의 이름은 60자까지입니다. 글자 단위로 자릅니다(코드 단위로 자르면 한 글자가 반으로 잘릴 수 있습니다). Python과 같습니다.
function clipName(name) { return Array.from(name).slice(0, 60).join(''); }

// 밖에서 온 값(파일 · 붙여넣기 · 저장해 둔 상태)을 받아들일 때: 아는 항목만 옮기고 검사합니다.
// 반씩 나누는 상대의 목록을 다듬습니다: 체계에 없는 이름 · 막대가 아닌 것 · 자기 자신과 제 어미 · 조각 · 겹쳐 적은 이름을 빼고,
// 남는 것이 없으면 항목을 지웁니다. 막대가 아닌 세그먼트의 것도 지웁니다. 세그먼트를 지우거나 점으로 바꾸거나 다른 세그먼트의
// 조각으로 넣은 뒤에 남은 이름을 치우는 데 씁니다. (목록의 꼴이 아닌 값은 그대로 두어, 검사에서 걸리게 합니다.)
function tidyHalf(segments) {
  const map = new Map(segments.filter(seg => seg && typeof seg.id === 'string').map(seg => [seg.id, seg]));
  const lineage = seg => { const out = new Set(); for (let item = seg, turns = 0; item && turns < 99; item = item.parent != null ? map.get(item.parent) : null, turns += 1) out.add(item.id); return out; };
  for (const seg of segments) {
    if (!seg || seg.half === undefined || !Array.isArray(seg.half)) continue;
    const mine = lineage(seg), seen = new Set(); // 겹쳐 적은 이름은 한 번에 걸러 냅니다(목록이 길어도 한 번 훑기)
    const kept = seg.kind !== 'bar' ? [] : seg.half.filter(id => {
      if (typeof id !== 'string' || seen.has(id)) return false;
      seen.add(id);
      return map.has(id) && map.get(id).kind === 'bar' && !mine.has(id) && !lineage(map.get(id)).has(seg.id);
    });
    if (kept.length) seg.half = kept; else delete seg.half;
  }
}
function normalizeSystem(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) fail('세그먼트 체계의 모양이 아닙니다');
  if (!Array.isArray(raw.segments)) fail('segments 목록이 없습니다');
  if (raw.segments.length > LIMITS.segments) fail(`세그먼트는 ${LIMITS.segments}개까지입니다`);
  const point = value => (Array.isArray(value) && value.length === 2 && isNum(value[0]) && isNum(value[1]) ? [r2(value[0]), r2(value[1])] : null);
  const segments = raw.segments.map(item => {
    if (!item || typeof item !== 'object') fail('세그먼트 항목의 모양이 올바르지 않습니다');
    const seg = {id: item.id, kind: item.kind};
    if (item.kind === 'bar') seg.line = Array.isArray(item.line) ? item.line.map(point) : null;
    if (item.kind === 'dot') seg.at = point(item.at);
    if (item.weight !== undefined && item.weight !== 1) seg.weight = item.weight;
    if (item.rank !== undefined && item.rank !== 0) seg.rank = item.rank;
    if (item.flat !== undefined && item.flat !== null) seg.flat = item.flat;
    if (item.aim !== undefined && item.aim !== null) seg.aim = point(item.aim);
    if (item.slice !== undefined && item.slice !== null) seg.slice = Array.isArray(item.slice) ? item.slice.map(point) : null;
    if (item.parent != null) seg.parent = item.parent;
    else {
      if (item.extra !== undefined && item.extra !== false) seg.extra = item.extra;
      if (item.from !== undefined && item.from !== 0) seg.from = item.from;
    }
    if (item.split !== undefined && item.split !== null) seg.split = item.split;
    if (item.half !== undefined && item.half !== null) {
      // 다듬기 전에 길이를 봅니다: 서로 다른 상대는 세그먼트의 수보다 많을 수 없으니, 그보다 긴 목록은 다듬지 않고 거절합니다.
      if (Array.isArray(item.half) && item.half.length > LIMITS.segments) fail(`${clipName(String(item.id))}: 반씩 나누는 상대의 목록이 너무 깁니다`);
      seg.half = Array.isArray(item.half) ? item.half.slice() : item.half;
    }
    return seg;
  });
  tidyHalf(segments); // 없는 세그먼트 · 점 · 제 어미나 조각을 가리키는 것은 빼고 받습니다
  if (raw.segments.every(item => item.rank === undefined)) { // 깎임 순서가 생기기 전의 것
    const roots = new Map();
    for (const seg of segments) {
      const root = seg.parent != null && roots.has(seg.parent) ? roots.get(seg.parent) : seg.id;
      roots.set(seg.id, root);
      if (seg.kind === 'bar' && typeof root === 'string' && Object.prototype.hasOwnProperty.call(LEGACY_RANKS, root)) seg.rank = LEGACY_RANKS[root];
    }
  }
  return checkSystem({
    name: typeof raw.name === 'string' ? clipName(raw.name) : '',
    levels: raw.levels,
    inset: raw.inset === undefined ? 10 : raw.inset,
    segments,
  });
}
function normalizeDoc(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) fail('작업 내용의 모양이 아닙니다');
  const system = normalizeSystem(raw.system);
  const atoms = new Set(atomsOf(system));
  const glyphs = {}, bare = {};
  const clean = list => list.filter(id => typeof id === 'string' && atoms.has(id));
  const put = (code, list) => {
    if (!isInt(code) || code < FIRST_CODE || code > LAST_CODE || !Array.isArray(list)) return;
    const lit = clean(list);
    if (lit.length) glyphs[code] = lit;
  };
  // 추가 묶음을 껐을 때의 모양: 파일에서는 글자마다의 noExtra, 저장해 둔 상태에서는 bare
  const putBare = (code, list) => { if (isInt(code) && Array.isArray(list)) bare[code] = clean(list); };
  if (Array.isArray(raw.glyphs)) {
    for (const item of raw.glyphs) {
      if (!item || typeof item !== 'object') continue;
      const code = isInt(item.code) ? item.code : (typeof item.char === 'string' && item.char.length === 1 ? item.char.charCodeAt(0) : NaN);
      put(code, item.atoms);
      putBare(code, item.noExtra);
    }
  } else if (raw.glyphs && typeof raw.glyphs === 'object') {
    for (const key of Object.keys(raw.glyphs)) put(Number(key), raw.glyphs[key]);
  }
  if (raw.bare && typeof raw.bare === 'object' && !Array.isArray(raw.bare)) {
    for (const key of Object.keys(raw.bare)) putBare(Number(key), raw.bare[key]);
  }
  return tidy({system, glyphs, bare});
}

// ---------- 세그먼트 체계 고치기 ----------
// 모두 새 작업 내용을 돌려주고, 받은 것은 건드리지 않습니다. 할 수 없는 일이면 Error를 던집니다.

function edit(doc, change) {
  const next = clone(doc);
  if (!next.bare) next.bare = {};
  change(next, next.system);
  tidyHalf(next.system.segments); // 지우거나 바꾼 세그먼트를 가리키던 "반씩 나누는 상대"를 치웁니다
  checkSystem(next.system);
  return tidy(next);
}
// 글자의 모양마다(보통의 모양과, 추가 묶음을 껐을 때의 모양) 같은 일을 합니다. change: 조각의 목록 → 조각의 목록
function eachShape(next, change) {
  for (const shapes of [next.glyphs, next.bare]) {
    for (const code of Object.keys(shapes)) shapes[code] = change(shapes[code]);
  }
}
function need(system, id) {
  const seg = segmentMap(system).get(id);
  if (!seg) fail('그런 세그먼트가 없습니다');
  return seg;
}
// 이 세그먼트가 처음 보이는 단계. 이보다 앞선 단계에서는 자를 수 없습니다.
function floorLevel(system, seg) { return seg.parent != null ? need(system, seg.parent).split : (seg.from || 0); }
function newIds(system, base, count) {
  const used = new Set(system.segments.map(seg => seg.id));
  const stem = base.slice(0, 4), out = [];
  for (let n = 1; out.length < count && n < 100; n++) {
    if (!used.has(stem + n)) { used.add(stem + n); out.push(stem + n); }
  }
  if (out.length < count) fail('조각의 이름을 더 만들 수 없습니다');
  return out;
}
function splitInto(next, seg, pieces, level) {
  const system = next.system;
  checkSplitLevel(system, seg, level);
  for (const piece of pieces) {
    piece.parent = seg.id;
    if (seg.weight !== undefined) piece.weight = seg.weight;
    if (seg.rank !== undefined) piece.rank = seg.rank; // 조각은 어미의 깎임 순서를 물려받습니다
    if (piece.kind === 'bar') { // 자르는 선과 겨누는 점도 물려받습니다(점에는 쓰지 않습니다)
      if (seg.aim) piece.aim = clone(seg.aim);
      if (seg.slice) piece.slice = clone(seg.slice);
    }
  }
  seg.split = level;
  system.segments.splice(system.segments.indexOf(seg) + 1, 0, ...pieces);
  // 켜져 있던 세그먼트는 조각이 모두 켜진 것으로 옮깁니다. 모양이 그대로 남습니다.
  eachShape(next, list => (list.includes(seg.id) ? list.concat(pieces.map(piece => piece.id)) : list));
}
function checkSplitLevel(system, seg, level) {
  if (!isInt(level) || level < floorLevel(system, seg) || level >= system.levels) fail('이 단계에서는 자를 수 없습니다');
}
function leafBar(system, id) {
  const seg = need(system, id);
  if (seg.kind !== 'bar') fail('점 세그먼트에는 쓸 수 없습니다');
  if (seg.split !== undefined) fail('이미 나뉜 세그먼트입니다. 조각을 고르세요');
  return seg;
}

// 막대를 t(0–1) 자리에서 둘로 자릅니다. 자른 끝의 모양(style)은 둘입니다.
//   'point'(기본) — 두 조각이 자른 자리에서 끝 여백(inset)만큼씩 물러나고, 자른 끝이 뾰족합니다.
//                   자른 자리에 다른 세그먼트가 이어질 때 씁니다(가운데 가로와 가운데 세로가 만나는 자리).
//   'flat'        — 자른 자리에서 중심선에 수직으로 나눕니다. 두 조각은 물러나지 않고 맞닿습니다.
//                   자른 자리에 이어질 세그먼트가 없을 때 씁니다(위 가로 · 아래 가로의 가운데).
// 조각의 바깥쪽 끝은 어미의 끝 모양을 물려받습니다.
function cut(doc, id, t, level, style) {
  return edit(doc, (next, system) => {
    const seg = leafBar(system, id);
    checkSplitLevel(system, seg, level);
    if (!(t >= 0 && t <= 1)) fail('자르는 자리가 막대 밖입니다');
    if (style !== undefined && style !== 'point' && style !== 'flat') fail('자른 끝의 모양은 point나 flat입니다');
    const blunt = style === 'flat', back = blunt ? 0 : system.inset;
    const length = measure(seg.line).length, at = length * t, a = at - back, b = at + back;
    if (!(a >= LIMITS.minLength && length - b >= LIMITS.minLength)) fail('자르는 자리가 끝에 너무 가깝습니다. 가운데 쪽을 고르거나 끝 여백을 줄이세요');
    const [first, second] = newIds(system, id, 2);
    const [startFlat, endFlat] = flatEnds(seg.flat);
    const pieces = [
      {id: first, kind: 'bar', line: [seg.line[0].slice(), along(seg.line, a)]},
      {id: second, kind: 'bar', line: [along(seg.line, b), seg.line[1].slice()]},
    ];
    const ends = [flatValue(startFlat, blunt), flatValue(blunt, endFlat)];
    pieces.forEach((piece, index) => { if (ends[index] !== undefined) piece.flat = ends[index]; });
    splitInto(next, seg, pieces, level);
  });
}
// 막대의 t 자리를 점으로 떼어 냅니다. 남는 막대 조각이 너무 짧으면 그 조각은 만들지 않습니다.
function carve(doc, id, t, level, stroke) {
  return edit(doc, (next, system) => {
    const seg = leafBar(system, id);
    checkSplitLevel(system, seg, level);
    if (!(t >= 0 && t <= 1)) fail('떼어 낼 자리가 막대 밖입니다');
    const length = measure(seg.line).length, at = length * t;
    const room = stroke * (seg.weight || 1) / 2 + system.inset; // 점의 반지름 + 끝 여백
    const pieces = [];
    if (at - room >= LIMITS.minLength) pieces.push({kind: 'bar', line: [seg.line[0].slice(), along(seg.line, at - room)]});
    pieces.push({kind: 'dot', at: along(seg.line, at)});
    if (length - (at + room) >= LIMITS.minLength) pieces.push({kind: 'bar', line: [along(seg.line, at + room), seg.line[1].slice()]});
    if (pieces.length < 2) fail('세그먼트가 짧아 점만 남습니다. "점으로 바꾸기"를 쓰세요');
    // 바깥쪽 끝은 어미의 끝 모양을 물려받습니다(점 쪽 끝은 뾰족합니다).
    const [startFlat, endFlat] = flatEnds(seg.flat);
    if (startFlat && pieces[0].kind === 'bar') pieces[0].flat = 'start';
    if (endFlat && pieces[pieces.length - 1].kind === 'bar') pieces[pieces.length - 1].flat = 'end';
    newIds(system, id, pieces.length).forEach((pieceId, index) => { pieces[index] = Object.assign({id: pieceId}, pieces[index]); });
    splitInto(next, seg, pieces, level);
  });
}
// 막대 전체를 그 가운데의 점 하나로 바꿉니다.
function toDot(doc, id) {
  return edit(doc, (next, system) => {
    const seg = leafBar(system, id);
    seg.at = along(seg.line, measure(seg.line).length / 2);
    seg.kind = 'dot';
    delete seg.line;
    delete seg.flat;
    delete seg.aim;
    delete seg.slice;
  });
}
// 새 세그먼트를 놓습니다. spec: {kind, line | at, extra?, from?, weight?}
function addSegment(doc, spec) {
  return edit(doc, (next, system) => {
    const seg = {id: newIds(system, spec.kind === 'dot' ? 'P' : 'S', 1)[0], kind: spec.kind};
    if (spec.kind === 'bar') seg.line = spec.line.map(point => [r2(point[0]), r2(point[1])]);
    else seg.at = [r2(spec.at[0]), r2(spec.at[1])];
    if (spec.weight !== undefined && spec.weight !== 1) seg.weight = spec.weight;
    if (spec.rank) seg.rank = spec.rank;
    if (spec.extra) seg.extra = true;
    if (spec.from) seg.from = spec.from;
    system.segments.push(seg);
  });
}
// 세그먼트를 지웁니다. 조각만 따로 지울 수는 없습니다(절단을 되돌리세요).
function removeSegment(doc, id) {
  return edit(doc, (next, system) => {
    const seg = need(system, id);
    if (seg.parent != null) fail('조각은 따로 지울 수 없습니다. 어미 세그먼트의 절단을 되돌리세요');
    const gone = new Set([id, ...descendantsOf(system, id).map(item => item.id)]);
    system.segments = system.segments.filter(item => !gone.has(item.id));
  });
}
// 절단을 되돌립니다. 조각이 일부만 켜져 있던 글리프는 rule에 따라 켜지거나 꺼집니다(여기서 잃습니다).
function unsplit(doc, id, rule) {
  const seg = need(doc.system, id);
  if (seg.split === undefined) fail('나뉘지 않은 세그먼트입니다');
  return edit(doc, (next, system) => {
    // 조각을 없애기 전에, 그 세그먼트가 켜진 것으로 보이던 모양에는 세그먼트 자체를 켜 둡니다.
    eachShape(next, list => (isShown(stateOf(system, new Set(list), id), rule) ? list.concat(id) : list));
    const gone = new Set(descendantsOf(system, id).map(item => item.id));
    system.segments = system.segments.filter(item => !gone.has(item.id));
    delete need(system, id).split;
  });
}
// 따로 놓인 세그먼트를 다른 세그먼트의 조각으로 넣습니다("기존 세그먼트에서 할당").
// 어미가 아직 나뉘지 않았으면 level 단계에서 나뉜 것으로 합니다. 어미가 온전히 켜져 있던 글리프에서는 새 조각을 켭니다.
function adopt(doc, id, parentId, level) {
  return edit(doc, (next, system) => {
    const seg = need(system, id), parent = need(system, parentId);
    if (seg.parent != null) fail('이미 다른 세그먼트의 조각입니다');
    if (parent.kind !== 'bar') fail('점 세그먼트는 조각을 가질 수 없습니다');
    const family = [seg, ...descendantsOf(system, id)];
    if (family.includes(parent)) fail('자기 자신이나 자기 조각 아래로는 넣을 수 없습니다');
    if (parent.split === undefined) checkSplitLevel(system, parent, level);
    // 어미가 온전히 켜져 있던 글리프에서는 새 조각도 켭니다. 거친 단계에서 본 모양이 그대로 남습니다.
    const leaves = leavesOf(system, id);
    eachShape(next, list => (stateOf(system, new Set(list), parentId) === 'on' ? list.concat(leaves) : list));
    if (parent.split === undefined) parent.split = level;
    delete seg.extra;
    delete seg.from;
    seg.parent = parentId;
    const rest = system.segments.filter(item => !family.includes(item));
    const anchors = [parent, ...descendantsOf({segments: rest}, parentId)];
    rest.splice(Math.max(...anchors.map(item => rest.indexOf(item))) + 1, 0, ...family);
    system.segments = rest;
  });
}
// 세그먼트의 값을 바꿉니다. patch: {line, at, moveBy:[dx,dy], weight, rank, extra, from, split} 가운데 필요한 것.
function updateSegment(doc, id, patch) {
  return edit(doc, (next, system) => {
    const seg = need(system, id);
    const point = value => [r2(value[0]), r2(value[1])];
    if (patch.line !== undefined) {
      if (seg.kind !== 'bar') fail('막대가 아닙니다');
      const line = patch.line.map(point), pieces = descendantsOf(system, id);
      if (pieces.length || seg.aim || seg.slice) {
        // 나뉜 막대의 끝점을 옮기면 조각도 같은 비율로 따라옵니다: 옛 선 위에서의 자리(비율)와
        // 선에서 벗어난 거리를 새 선에 그대로 옮깁니다. 거친 단계와 세밀한 단계가 같은 자리에 그려집니다.
        // 겨누는 점과 자르는 선은 그 막대 자신의 것까지 함께 옮깁니다.
        const from = measure(seg.line), to = measure(line);
        if (!(to.length >= LIMITS.minLength)) fail(`${seg.id}: 막대가 너무 짧습니다`);
        const carry = p => {
          const along = ((p[0] - from.x0) * from.ux + (p[1] - from.y0) * from.uy) / from.length * to.length;
          const off = -(p[0] - from.x0) * from.uy + (p[1] - from.y0) * from.ux;
          return point([to.x0 + to.ux * along - to.uy * off, to.y0 + to.uy * along + to.ux * off]);
        };
        for (const item of pieces) {
          if (item.kind === 'bar') item.line = item.line.map(carry);
          else item.at = carry(item.at);
        }
        for (const item of [seg, ...pieces]) {
          if (item.aim) item.aim = carry(item.aim);
          if (item.slice) item.slice = item.slice.map(carry);
        }
      }
      seg.line = line;
    }
    if (patch.at !== undefined) { if (seg.kind !== 'dot') fail('점이 아닙니다'); seg.at = point(patch.at); }
    if (patch.moveBy !== undefined) {
      const [dx, dy] = patch.moveBy;
      for (const item of [seg, ...descendantsOf(system, id)]) { // 조각도 함께 옮깁니다
        if (item.kind === 'bar') item.line = item.line.map(p => point([p[0] + dx, p[1] + dy]));
        else item.at = point([item.at[0] + dx, item.at[1] + dy]);
        if (item.aim) item.aim = point([item.aim[0] + dx, item.aim[1] + dy]);
        if (item.slice) item.slice = item.slice.map(p => point([p[0] + dx, p[1] + dy]));
      }
    }
    if (patch.weight !== undefined) { if (patch.weight === 1) delete seg.weight; else seg.weight = patch.weight; }
    if (patch.rank !== undefined) { if (patch.rank === 0) delete seg.rank; else seg.rank = patch.rank; }
    if (patch.flat !== undefined) { // 'none' · 'start' · 'end' · 'both'
      if (seg.kind !== 'bar') fail('막대가 아닙니다');
      if (patch.flat === 'none') delete seg.flat; else seg.flat = patch.flat;
    }
    if (patch.extra !== undefined) { if (seg.parent != null) fail('조각에는 쓸 수 없습니다'); if (patch.extra) seg.extra = true; else delete seg.extra; }
    if (patch.from !== undefined) { if (seg.parent != null) fail('조각에는 쓸 수 없습니다'); if (patch.from) seg.from = patch.from; else delete seg.from; }
    if (patch.split !== undefined) { if (seg.split === undefined) fail('나뉘지 않은 세그먼트입니다'); seg.split = patch.split; }
    if (patch.half !== undefined) { // 반씩 나누는 상대의 이름들. 빈 목록이면 없앱니다
      if (seg.kind !== 'bar') fail('막대가 아닙니다');
      if (!Array.isArray(patch.half) || !patch.half.every(other => typeof other === 'string')) fail('반씩 나누는 상대는 세그먼트 이름의 목록입니다');
      const map = segmentMap(system);
      for (const other of patch.half) { // 고칠 때는 다듬지 않고 알려 줍니다(이름을 잘못 적은 것을 조용히 버리지 않습니다)
        if (!map.has(other) || map.get(other).kind !== 'bar') fail(`반씩 나누는 상대 ${other}는 이 체계의 막대가 아닙니다`);
        if (other === id || descendantsOf(system, id).some(item => item.id === other) || descendantsOf(system, other).some(item => item.id === id)) {
          fail(`자기 자신이나 자기의 어미 · 조각(${other})과는 반씩 나눌 수 없습니다`);
        }
      }
      if (new Set(patch.half).size !== patch.half.length) fail('반씩 나누는 상대를 겹쳐 적었습니다');
      if (patch.half.length > LIMITS.half) fail(`반씩 나누는 상대는 ${LIMITS.half}개까지입니다`);
      if (patch.half.length) seg.half = patch.half.slice(); else delete seg.half;
    }
  });
}
function renameSegment(doc, id, name) {
  if (typeof name !== 'string' || !ID_PATTERN.test(name)) fail('세그먼트 이름은 영문자로 시작하는 영문 · 숫자 6자까지입니다');
  if (name === id) return doc;
  return edit(doc, (next, system) => {
    if (segmentMap(system).has(name)) fail(`이미 있는 이름입니다: ${name}`);
    need(system, id).id = name;
    for (const seg of system.segments) if (seg.parent === id) seg.parent = name;
    for (const seg of system.segments) if (seg.half !== undefined) seg.half = seg.half.map(other => (other === id ? name : other));
    eachShape(next, list => list.map(atom => (atom === id ? name : atom)));
  });
}
function setInset(doc, value) { return edit(doc, (next, system) => { system.inset = value; }); }
function setName(doc, value) { return edit(doc, (next, system) => { system.name = clipName(String(value)); }); }
// 더 세밀한 단계를 하나 더합니다. 처음에는 바로 앞 단계와 같습니다.
function addLevel(doc) { return edit(doc, (next, system) => { system.levels += 1; }); }
// 단계를 지웁니다.
//   가운데 단계: 그 단계의 절단은 다음(더 세밀한) 단계로 넘어갑니다. 잃는 것이 없습니다.
//   가장 세밀한 단계: 그 단계의 절단을 되돌리고, 그 단계에서 시작하는 세그먼트를 지웁니다. rule에 따라 잃습니다.
function removeLevel(doc, level, rule) {
  const last = doc.system.levels - 1;
  if (last < 1) fail('단계가 하나뿐입니다');
  if (!isInt(level) || level < 0 || level > last) fail('그런 단계가 없습니다');
  if (level < last) {
    return edit(doc, (next, system) => {
      for (const seg of system.segments) {
        if (seg.split !== undefined && seg.split > level) seg.split -= 1;
        if (seg.from !== undefined && seg.from > level) seg.from -= 1;
        if (seg.from === 0) delete seg.from;
      }
      system.levels -= 1;
    });
  }
  let work = doc;
  for (;;) {
    const target = work.system.segments.find(seg => seg.split === last);
    if (!target) break;
    work = unsplit(work, target.id, rule);
  }
  return edit(work, (next, system) => {
    const gone = new Set();
    for (const seg of system.segments) {
      if (seg.parent == null && seg.from === last) { gone.add(seg.id); descendantsOf(system, seg.id).forEach(item => gone.add(item.id)); }
    }
    system.segments = system.segments.filter(seg => !gone.has(seg.id));
    system.levels = last;
  });
}

// ---------- 점검 ----------

// 한글 글자 하나를 자모 키로 풉니다. 한글이 아니면 null. jamo: {choseong, jungseong, jongseong, compound}
function hangulKeys(char, jamo) {
  const code = char.codePointAt(0);
  const split = key => (jamo.compound[key] ? Array.from(jamo.compound[key]) : [key]);
  if (code >= 0xAC00 && code <= 0xD7A3) {
    const syllable = code - 0xAC00, final = syllable % 28;
    const keys = [jamo.choseong[Math.floor(syllable / 588)], jamo.jungseong[Math.floor((syllable % 588) / 28)]];
    return final ? keys.concat(split(jamo.jongseong[final - 1])) : keys;
  }
  if (code >= 0x1100 && code <= 0x1112) return [jamo.choseong[code - 0x1100]];
  if (code >= 0x1161 && code <= 0x1175) return [jamo.jungseong[code - 0x1161]];
  if (code >= 0x11A8 && code <= 0x11C2) return split(jamo.jongseong[code - 0x11A8]);
  if (code >= 0x3131 && code <= 0x3163) return split(char);
  return null;
}
// 빈 칸 하나로 그리는 글자들과, 폭도 윤곽도 없는 채움 문자들 (폰트의 BLANK_CODES · FILLER_CODES와 같습니다).
const BLANK_CODES = new Set([0x20, 0xA0, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200A, 0x202F, 0x205F, 0x3000, 0x3164, 0xFFA0]);
const FILLER_CODES = new Set([0x115F, 0x1160]);
// 미리보기 문장을 칸의 열로 풉니다.
//   attach가 켜져 있으면, 켜진 자리가 모두 추가(+) 묶음인 글자(마침표 · 쉼표)는 새 칸을 차지하지 않고 앞 칸에 붙습니다.
//   한 칸에는 하나만 붙고, 앞 칸이 같은 세그먼트를 이미 켜고 있으면 제 칸을 씁니다("..."은 점 셋으로 보입니다).
//   빈 칸(공백) 바로 뒤에서는 그 빈 칸의 자리에 놓입니다: 빈 칸은 없어지고 그 글자가 칸을 가집니다(overBlank).
//   보이는 모습은 "빈 칸의 점이 켜진 것"과 같습니다(" .5"는 두 칸). 폰트가 빈 칸의 폭을 없애고 글자에 제 칸을 주는
//   방식이라서 이렇게 맞춥니다 — 브라우저가 줄의 처음과 끝에서 공백을 없애도 글자가 줄 밖으로 나가지 않습니다.
//   폰트(blank_mark · mark_attach)와 같은 규칙입니다.
//   마침표 · 쉼표에 추가 묶음의 조각과 다른 조각이 함께 켜져 있으면 추가 묶음의 조각만 보입니다(폰트의 _ascii_shown과 같은 규칙).
function layout(doc, text, mode, attach, hangul) {
  const cells = [];
  const extraRoots = new Set(doc.system.segments.filter(seg => seg.parent == null && seg.extra).map(seg => seg.id));
  const isExtra = id => extraRoots.has(rootOf(doc.system, id).id);
  for (const char of text) {
    const code = char.codePointAt(0);
    if (char === '\n') { cells.push({type: 'break', marks: []}); continue; }
    if (FILLER_CODES.has(code)) continue; // 붙는 규칙에서도 없는 것과 같습니다
    if (BLANK_CODES.has(code)) { cells.push({type: 'blank', marks: []}); continue; }
    if (code >= FIRST_CODE && code <= LAST_CODE) {
      const lit = shownIds(doc, code, mode);
      const ids = (code === 0x2C || code === 0x2E) && lit.some(isExtra) ? lit.filter(isExtra) : lit;
      const prev = cells[cells.length - 1];
      const mark = attach && ids.length > 0 && ids.every(isExtra);
      // 빈 칸 바로 뒤: 그 빈 칸의 자리에 놓입니다.
      if (mark && prev && prev.type === 'blank') { cells[cells.length - 1] = {type: 'ascii', code, ids, marks: [], overBlank: true}; continue; }
      // 붙일 수 있는 경우: 앞 칸이 있고, 아직 붙은 것이 없고, 앞 칸이 같은 세그먼트를 이미 켜고 있지 않을 때.
      // 폰트에 없는 글자의 칸(unknown)에는 붙지 않습니다 — 폰트에서 그 글자는 다른 폰트로 넘어가거나 빈 네모라서 붙을 칸이 아닙니다.
      const free = prev && prev.type !== 'break' && prev.type !== 'unknown' && !prev.marks.length && !(prev.ids || []).some(id => ids.includes(id));
      if (mark && free) prev.marks = ids;
      else cells.push({type: 'ascii', code, ids, marks: []});
      continue;
    }
    const keys = hangul ? hangulKeys(char, hangul.jamo) : null;
    if (keys && keys.every(key => hangul.glyphs[key] !== undefined)) {
      for (const key of keys) cells.push({type: 'hangul', key, mask: hangul.glyphs[key], marks: []});
    } else cells.push({type: 'unknown', char, marks: []});
  }
  return cells;
}
// 지금 모드에서 글리프 표를 훑어 봅니다.
//   groups: 모양이 같은 글자들 · emptyHere: 정의는 있는데 이 모드에서는 아무것도 안 켜지는 글자
//   partial: 이 모드에서 일부만 켜진 세그먼트가 있는 글자 · twins: 한글 자모와 켜진 자리가 같은 글자
//   bare: 추가 묶음을 껐을 때의 모양을 따로 정한 글자
//   comparable: 한글과 비교할 수 있었는지(한글의 세그먼트 이름을 가진 뿌리가 모두 있는지)
function review(doc, mode, hangul) {
  const system = doc.system, bySignature = new Map();
  const result = {defined: 0, missing: [], emptyHere: [], groups: [], partial: [], twins: [], bare: [], comparable: false};
  const visible = frontier(system, mode.level, mode.extra);
  const hangulBySet = new Map();
  const letters = hangul ? Array.from(hangul.bits) : [];
  const roots = letters.map(letter => system.segments.find(seg => seg.id === letter && seg.parent == null));
  const comparable = Boolean(hangul) && roots.every(Boolean); // 한글의 13개 세그먼트가 뿌리로 남아 있어야 비교할 수 있습니다
  result.comparable = comparable;
  if (comparable) {
    for (const key of Object.keys(hangul.glyphs)) {
      hangulBySet.set(letters.filter((_, bit) => Math.floor(hangul.glyphs[key] / 2 ** bit) % 2).join(''), key);
    }
  }
  const rootLeaves = comparable ? new Set(letters.flatMap(letter => leavesOf(system, letter))) : new Set();
  for (const code of allCodes()) {
    if (!doc.glyphs[code]) { result.missing.push(code); continue; }
    result.defined += 1;
    if (hasBare(doc, code)) result.bare.push(code); // 추가 묶음을 껐을 때의 모양을 따로 정한 글자
    const lit = litFor(doc, code, mode);
    const atoms = Array.from(lit);
    const states = visible.map(seg => stateOf(system, lit, seg.id));
    if (states.includes('partial')) result.partial.push(code);
    const signature = visible.filter((_, index) => isShown(states[index], mode.rule)).map(seg => seg.id).join(' ');
    if (!signature) result.emptyHere.push(code);
    else bySignature.set(signature, (bySignature.get(signature) || []).concat(code));
    if (comparable && atoms.every(atom => rootLeaves.has(atom))) {
      const rootStates = letters.map(letter => stateOf(system, lit, letter));
      const key = rootStates.includes('partial') ? undefined : hangulBySet.get(letters.filter((_, index) => rootStates[index] === 'on').join(''));
      if (key !== undefined) result.twins.push({code, key});
    }
  }
  result.groups = Array.from(bySignature.values()).filter(group => group.length > 1);
  return result;
}

// ---------- 내보내기 · 불러오기 ----------

// 밖으로 내보내는 세그먼트. 깎임 순서는 0이어도 적습니다 — rank가 하나도 없는 것은 옛 파일로 읽히기 때문입니다.
function segmentOut(seg) {
  const out = {id: seg.id, kind: seg.kind};
  if (seg.kind === 'bar') out.line = clone(seg.line); else out.at = clone(seg.at);
  if (seg.weight !== undefined) out.weight = seg.weight;
  out.rank = seg.rank || 0;
  if (seg.flat !== undefined) out.flat = seg.flat;
  if (seg.aim !== undefined) out.aim = clone(seg.aim);
  if (seg.slice !== undefined) out.slice = clone(seg.slice);
  if (seg.parent != null) out.parent = seg.parent;
  if (seg.extra !== undefined) out.extra = seg.extra;
  if (seg.from !== undefined) out.from = seg.from;
  if (seg.split !== undefined) out.split = seg.split;
  if (seg.half !== undefined) out.half = seg.half.slice();
  return out;
}
function systemBody(system) {
  return {name: system.name, levels: system.levels, inset: system.inset, segments: system.segments.map(segmentOut)};
}
// 두 체계가 같은가 (세그먼트의 자리 · 나무 · 순서 · 끝 모양 · 단계의 수 · 끝 여백. 이름은 보지 않습니다).
// 불러온 파일의 체계가 지금의 처음 체계와 다른지 알려 주는 데 씁니다.
// 둘 다 작업대가 읽어 들인 체계(normalizeSystem을 거친 것)여야 합니다. 여기서 다시 읽지 않습니다: 작업대 안에서는
// 깎임 순서 0을 적지 않으므로, 순서가 모두 0인 체계를 다시 읽으면 "깎임 순서가 생기기 전의 파일"로 보고 옛 순서를
// 채워 넣습니다 — 그러면 처음 체계와 같다고 잘못 알리게 됩니다. 내보낼 때처럼 순서를 모두 적어 놓고 견줍니다.
function sameSystem(first, second) {
  const body = system => JSON.stringify(Object.assign(systemBody(system), {name: ''}));
  return body(first) === body(second);
}
// 브라우저에 저장해 둘 때의 작업 내용. 내보낼 때와 같이 깎임 순서를 언제나 적습니다.
function storedDoc(doc) { return {system: systemBody(doc.system), glyphs: clone(doc.glyphs), bare: clone(doc.bare || {})}; }
function exportSystem(doc, stamp) {
  return Object.assign({format: SYSTEM_FORMAT, version: FORMAT_VERSION, exportedAt: stamp}, systemBody(doc.system), {
    // 아래는 위에서 계산한 것입니다. 읽는 쪽은 segments를 기준으로 삼습니다.
    modes: modesOf(doc.system).map(mode => Object.assign(mode, {
      segments: frontier(doc.system, mode.level, false).map(seg => seg.id),
      extraSegments: frontier(doc.system, mode.level, true).filter(seg => rootOf(doc.system, seg.id).extra).map(seg => seg.id),
    })),
  });
}
function hexOf(bits) { // bits[0]이 bit 0
  if (!bits.length) return '0x0';
  let out = '';
  for (let start = 0; start < bits.length; start += 4) {
    let nibble = 0;
    for (let bit = 0; bit < 4; bit++) if (bits[start + bit]) nibble += 2 ** bit;
    out = nibble.toString(16).toUpperCase() + out;
  }
  return '0x' + out;
}
// 어떤 모드에서의 글리프 표. bit 번호는 segments 목록에서의 순서입니다.
function tableFor(doc, mode) {
  const segments = frontier(doc.system, mode.level, mode.extra).map(seg => seg.id);
  const glyphs = allCodes().filter(code => doc.glyphs[code]).map(code => {
    const lit = new Set(shownIds(doc, code, mode));
    return {char: String.fromCharCode(code), code, segments: segments.filter(id => lit.has(id)), hex: hexOf(segments.map(id => lit.has(id)))};
  });
  return {level: mode.level, extra: mode.extra, rule: mode.rule, segments, glyphs};
}
function exportGlyphs(doc, rule, stamp) {
  const tables = [];
  for (const mode of modesOf(doc.system)) {
    tables.push(tableFor(doc, {level: mode.level, extra: false, rule}));
    if (mode.extra) tables.push(tableFor(doc, {level: mode.level, extra: true, rule}));
  }
  return {
    format: GLYPH_FORMAT, version: FORMAT_VERSION, exportedAt: stamp,
    system: systemBody(doc.system),
    // 글리프의 정본은 atoms(켜진 맨 끝 조각)입니다.
    // 추가 묶음을 껐을 때의 모양을 따로 정한 글자에는 noExtra가 더 붙습니다.
    glyphs: allCodes().filter(code => doc.glyphs[code]).map(code => Object.assign(
      {char: String.fromCharCode(code), code, atoms: doc.glyphs[code].slice()},
      hasBare(doc, code) ? {noExtra: doc.bare[code].slice()} : {},
    )),
    // tables는 atoms에서 계산한 것입니다: 단계마다, 추가 묶음을 넣었을 때와 뺐을 때.
    rule, tables,
  };
}
// 내보낸 글(JSON)을 받아들입니다. 체계만 든 파일이면 지금의 글리프를 새 체계로 옮기고(없어진 조각은 빠집니다),
// 글리프 파일이면 체계와 글리프를 함께 바꿉니다. 돌려주는 것: {doc, kind, dropped}
function importText(text, current) {
  let data;
  try { data = JSON.parse(text); } catch (error) { fail('JSON으로 읽을 수 없습니다'); }
  if (!data || typeof data !== 'object') fail('작업대에서 내보낸 파일이 아닙니다');
  if (data.format === GLYPH_FORMAT) return {doc: normalizeDoc({system: data.system, glyphs: data.glyphs}), kind: 'glyphs', dropped: 0};
  if (data.format === SYSTEM_FORMAT) {
    const doc = normalizeDoc({system: data, glyphs: current.glyphs, bare: current.bare});
    const count = work => [work.glyphs, work.bare || {}].reduce((sum, shapes) => sum + Object.values(shapes).reduce((part, list) => part + list.length, 0), 0);
    const before = count(current), after = count(doc);
    return {doc, kind: 'system', dropped: before - after};
  }
  return fail('작업대에서 내보낸 파일이 아닙니다 (format이 다릅니다)');
}

// ---------- 화면의 상태 ----------

// 브라우저에 저장해 둔 화면 상태를 다시 읽을 때: 형이 맞고 지금의 체계에서 뜻이 있는 값만 받아들입니다.
function cleanView(saved, system) {
  const view = {
    tab: 'glyph', level: system.levels - 1, extra: true, rule: 'any', code: 0x41, text: 'HELLO, WORLD. 한글 3.14',
    attach: true, ghost: true, labels: false, tool: 'select', selected: null, snap: 1, newExtra: false, cutStyle: 'point',
  };
  if (!saved || typeof saved !== 'object') return view;
  if (['glyph', 'design', 'data'].includes(saved.tab)) view.tab = saved.tab;
  if (isInt(saved.level) && saved.level >= 0 && saved.level < system.levels) view.level = saved.level;
  for (const key of ['extra', 'attach', 'ghost', 'labels', 'newExtra']) if (typeof saved[key] === 'boolean') view[key] = saved[key];
  if (saved.rule === 'any' || saved.rule === 'all') view.rule = saved.rule;
  if (isInt(saved.code) && saved.code >= FIRST_CODE && saved.code <= LAST_CODE) view.code = saved.code;
  if (typeof saved.text === 'string') view.text = saved.text.slice(0, 400);
  if (['select', 'cut', 'carve', 'bar', 'dot'].includes(saved.tool)) view.tool = saved.tool;
  if (typeof saved.selected === 'string' && system.segments.some(seg => seg.id === saved.selected)) view.selected = saved.selected;
  if ([0.5, 1, 2, 5].includes(saved.snap)) view.snap = saved.snap;
  if (saved.cutStyle === 'point' || saved.cutStyle === 'flat') view.cutStyle = saved.cutStyle;
  return view;
}

const CORE = {
  cleanView,
  LIMITS, LEGACY_RANKS, ID_PATTERN, FIRST_CODE, LAST_CODE, SYSTEM_FORMAT, GLYPH_FORMAT, allCodes, r2, clone,
  segmentMap, childrenOf, descendantsOf, leavesOf, rootOf, atomsOf, frontier, modesOf,
  measure, along, nearest, barPolygon, flatEnds, flatValue, FLAT_VALUES, setBack, halfLine, halfIndices, trimOutlines, outlinesOf, wornOut, centerOf,
  litOf, litFor, hasBare, editsBare, bareShape, stateOf, isShown, shownIds, tidy, setGlyph, setBare, toggle,
  checkSystem, normalizeSystem, normalizeDoc, floorLevel,
  cut, carve, toDot, addSegment, removeSegment, unsplit, adopt, updateSegment, renameSegment, setInset, setName, addLevel, removeLevel,
  hangulKeys, layout, review, exportSystem, tableFor, exportGlyphs, importText, storedDoc, sameSystem,
};
if (typeof module !== 'undefined' && module.exports) module.exports = CORE; // Node.js에서 시험할 때. 브라우저에서는 아무 일도 하지 않습니다
