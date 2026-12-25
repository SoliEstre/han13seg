// 세그먼트 작업대의 계산 구간(tools/segment-lab/core.js)을 Node.js에서 돌립니다.
// 사용: node segment_lab_check.mjs <index.html> <core.js> [cases.json]   → 표준 출력에 JSON {checks: [{name, ok, detail}], facts: {...}}
//   cases.json(없어도 됩니다): {trims: [{shapes, gap}, ...], attach: [{glyphs: [{code, atoms}, ...], texts: [...], level, extra}, ...]}
//     trims — 깎기 계산을 그대로 돌려 facts.trimCases에 담습니다.
//     attach — 묶음마다 그 글리프(지어낸 것)를 처음 체계에 놓고, 그 단계(level. 없으면 가장 세밀한 단계)와 추가 묶음(extra. 없으면 켬)에서
//              문장마다 미리보기의 칸을 풀어 facts.attach에 묶음의 차례대로 담습니다.
//   checks: 여기서 직접 확인한 것들.  facts: 테스트(Python)가 자기 쪽 값과 맞춰 볼 것들.
//   페이지에서는 값(DATA)만 JSON으로 읽고, 계산 구간은 파일을 모듈로 불러옵니다. 페이지에 든 계산 구간이
//   그 파일과 같은지는 테스트(Python)가 따로 봅니다.
// 여기에 적은 글리프는 모두 시험용으로 지어낸 조합입니다. 실제 글자의 모양이 아닙니다.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';

const page = readFileSync(process.argv[2], 'utf8');
const line = page.split(/\r?\n/).find(text => text.startsWith('const DATA = ') && text.endsWith(';'));
if (!line) throw new Error('페이지에서 DATA를 찾을 수 없습니다');
const DATA = JSON.parse(line.slice('const DATA = '.length, -1));
const C = createRequire(import.meta.url)(resolve(process.argv[3]));
const INPUT = process.argv[4] ? JSON.parse(readFileSync(process.argv[4], 'utf8')) : {};
const TRIM_CASES = INPUT.trims || [];

const checks = [];
const same = (a, b) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));
function sorted(value) { // 키 순서와 무관하게 비교합니다
  if (Array.isArray(value)) return value.map(sorted);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(key => [key, sorted(value[key])]));
  return value;
}
function check(name, run) {
  try {
    const detail = run();
    checks.push({name, ok: detail === true, detail: detail === true ? '' : String(detail)});
  } catch (error) {
    checks.push({name, ok: false, detail: 'threw: ' + error.message});
  }
}
function eq(actual, expected) { return same(actual, expected) ? true : `기대 ${JSON.stringify(expected)} 실제 ${JSON.stringify(actual)}`; }
function all(...results) { return results.find(result => result !== true) ?? true; }
function throws(run, part) {
  try { run(); } catch (error) { return error instanceof Error && (!part || error.message.includes(part)) ? true : `다른 오류: ${error && error.message}`; }
  return '오류가 나지 않았습니다';
}

const fresh = () => C.normalizeDoc({system: DATA.system, glyphs: {}});
const ids = list => list.map(seg => seg.id).join(' ');
const mode = (level, extra = false, rule = 'any') => ({level, extra, rule});
const A = 0x41, B = 0x42, DOT = 0x2e;
// 13개의 뿌리만 남긴 체계 (자르기 전)
function rootsOnly() {
  const segments = DATA.system.segments.filter(seg => seg.parent == null && !seg.extra)
    .map(seg => Object.assign({id: seg.id, kind: seg.kind, line: seg.line}, seg.rank ? {rank: seg.rank} : {}, seg.half ? {half: seg.half} : {}));
  return C.normalizeDoc({system: {name: '', levels: 3, inset: DATA.system.inset, segments}, glyphs: {}});
}

check('처음 체계는 13 · 14 · 16세그먼트에 추가 둘', () => eq(C.modesOf(fresh().system), [
  {level: 0, count: 13, extra: 2}, {level: 1, count: 14, extra: 2}, {level: 2, count: 16, extra: 2},
]));
check('단계마다 보이는 세그먼트', () => all(
  eq(ids(C.frontier(fresh().system, 0, false)), 'A B C D E F G H I J K L M'),
  eq(ids(C.frontier(fresh().system, 1, false)), 'A B C D E F G1 G2 H I J K L M'),
  eq(ids(C.frontier(fresh().system, 2, false)), 'A1 A2 B C D1 D2 E F G1 G2 H I J K L M'),
  eq(ids(C.frontier(fresh().system, 2, true)), 'A1 A2 B C D1 D2 E F G1 G2 H I J K L M DP CM'),
  eq(C.atomsOf(fresh().system).join(' '), 'A1 A2 B C D1 D2 E F G1 G2 H I J K L M DP CM'),
));
check('뿌리 13개를 가운데에서 세로로 나누고 조각의 깎임 순서를 주면 처음 체계와 같습니다', () => {
  let doc = rootsOnly();
  doc = C.cut(doc, 'A', 0.5, 2, 'flat'); // 세로로 나눠 맞닿게 (그릴 때 틈의 절반씩 물러납니다)
  doc = C.cut(doc, 'D', 0.5, 2, 'flat');
  doc = C.cut(doc, 'G', 0.5, 1, 'flat');
  const plain = C.childrenOf(doc.system, 'A').map(seg => seg.rank); // 자르면 조각은 어미의 순서(0)를 물려받습니다
  // 조각은 가운데 세로(1)에 자리를 내주고, 대각선(3)은 조각에 자리를 내줍니다
  for (const id of ['A1', 'A2', 'D1', 'D2', 'G1', 'G2']) doc = C.updateSegment(doc, id, {rank: 2});
  return all(eq(plain, [undefined, undefined]), eq(doc.system.segments, DATA.system.segments.filter(seg => !seg.extra)));
});
check('거친 단계에서 켜면 조각이 모두 켜집니다 (올라가도 모양 유지)', () => {
  let doc = fresh();
  doc = C.toggle(doc, A, 'G', 'any');
  doc = C.toggle(doc, A, 'A', 'any');
  doc = C.toggle(doc, A, 'B', 'any');
  return all(
    eq(doc.glyphs[A], ['A1', 'A2', 'B', 'G1', 'G2']),
    eq(C.shownIds(doc, A, mode(0)), ['A', 'B', 'G']),
    eq(C.shownIds(doc, A, mode(1)), ['A', 'B', 'G1', 'G2']),
    eq(C.shownIds(doc, A, mode(2)), ['A1', 'A2', 'B', 'G1', 'G2']),
  );
});
check('세밀한 단계에서 조각 하나만 끄면 거친 단계에서는 규칙대로 보입니다 (내려갈 때의 손실)', () => {
  let doc = fresh();
  doc = C.toggle(doc, A, 'G', 'any');
  doc = C.toggle(doc, A, 'G2', 'any');
  return all(
    eq(doc.glyphs[A], ['G1']),
    eq(C.stateOf(doc.system, C.litOf(doc, A), 'G'), 'partial'),
    eq(C.shownIds(doc, A, mode(0, false, 'any')), ['G']),
    eq(C.shownIds(doc, A, mode(0, false, 'all')), []),
    eq(C.shownIds(doc, A, mode(2, false, 'all')), ['G1']), // 세밀한 단계로 돌아오면 그대로입니다
  );
});
check('일부만 켜진 세그먼트를 누르면 보이던 상태의 반대로 모두 바뀝니다', () => {
  let doc = C.toggle(C.toggle(fresh(), A, 'G', 'any'), A, 'G2', 'any'); // G1만
  return all(
    eq(C.toggle(doc, A, 'G', 'any').glyphs[A], undefined), // 켜진 것으로 보였으니 끕니다
    eq(C.toggle(doc, A, 'G', 'all').glyphs[A], ['G1', 'G2']), // 꺼진 것으로 보였으니 켭니다
  );
});
check('추가 묶음을 끄면 그 세그먼트는 보이지 않지만 지워지지 않습니다', () => {
  const doc = C.toggle(C.toggle(fresh(), DOT, 'DP', 'any'), DOT, 'B', 'any');
  return all(eq(C.shownIds(doc, DOT, mode(2, true)), ['B', 'DP']), eq(C.shownIds(doc, DOT, mode(2, false)), ['B']), eq(doc.glyphs[DOT], ['B', 'DP']));
});
check('자르면 켜져 있던 글리프는 두 조각이 켜진 것으로 옮겨집니다', () => {
  let doc = C.toggle(C.toggle(fresh(), A, 'B', 'any'), B, 'C', 'any');
  doc = C.cut(doc, 'B', 0.5, 2);
  return all(
    eq(doc.glyphs[A], ['B1', 'B2']), eq(doc.glyphs[B], ['C']),
    eq(C.shownIds(doc, A, mode(0)), ['B']),
    eq(C.modesOf(doc.system).map(item => item.count), [13, 14, 17]),
    eq(C.segmentMap(doc.system).get('B').split, 2),
  );
});
check('자른 조각은 자른 자리에서 끝 여백만큼 물러납니다', () => {
  const doc = C.cut(fresh(), 'I', 0.5, 2); // I: (50,22)–(50,75)
  const map = C.segmentMap(doc.system);
  return all(eq(map.get('I1').line, [[50, 22], [50, 38.5]]), eq(map.get('I2').line, [[50, 58.5], [50, 75]]), eq(map.get('I1').parent, 'I'));
});
check('자를 수 없는 경우는 오류로 알립니다', () => all(
  throws(() => C.cut(fresh(), 'A', 0.5, 2), '이미 나뉜'),
  throws(() => C.cut(fresh(), 'DP', 0.5, 2), '점 세그먼트'),
  throws(() => C.cut(fresh(), 'B', 0.02, 2), '너무 가깝습니다'),
  throws(() => C.cut(C.setInset(fresh(), 13), 'G1', 0.5, 2), '너무 가깝습니다'), // 끝 여백이 조각의 절반에 가까우면 더 못 자릅니다
  throws(() => C.cut(fresh(), 'B', 0.5, 2, 'round'), '자른 끝의 모양'),
  throws(() => C.cut(fresh(), 'G1', 0.5, 0), '이 단계에서는'), // G1은 2단계부터 보입니다
  throws(() => C.cut(fresh(), 'B', 0.5, 3), '이 단계에서는'),
  throws(() => C.cut(fresh(), 'ZZ', 0.5, 2), '그런 세그먼트'),
));
check('점으로 떼어 내기', () => {
  let doc = C.toggle(fresh(), A, 'I', 'any');
  doc = C.carve(doc, 'I', 0.5, 2, 18); // 길이 53, 가운데 26.5, 점의 반지름 9 + 여백 10
  const map = C.segmentMap(doc.system);
  return all(
    eq(C.childrenOf(doc.system, 'I').map(seg => seg.id + ':' + seg.kind), ['I1:bar', 'I2:dot', 'I3:bar']),
    eq(map.get('I2').at, [50, 48.5]), eq(map.get('I1').line, [[50, 22], [50, 29.5]]), eq(map.get('I3').line, [[50, 67.5], [50, 75]]),
    eq(doc.glyphs[A], ['I1', 'I2', 'I3']),
    throws(() => C.carve(fresh(), 'CM', 0.5, 2, 18), '점만 남습니다'),
  );
});
check('점으로 바꾸기', () => {
  const doc = C.toDot(C.toggle(fresh(), A, 'L', 'any'), 'L'); // L: (50,97)–(50,150)
  const seg = C.segmentMap(doc.system).get('L');
  return all(eq(seg.kind, 'dot'), eq(seg.at, [50, 123.5]), eq(seg.line, undefined), eq(doc.glyphs[A], ['L']), throws(() => C.toDot(doc, 'L'), '점 세그먼트'));
});
check('절단을 되돌리면 일부만 켜진 글리프는 규칙에 따라 정해집니다', () => {
  let doc = C.toggle(fresh(), A, 'G1', 'any'); // G1만
  doc = C.toggle(doc, B, 'G', 'any'); // G1 · G2
  const any = C.unsplit(doc, 'G', 'any'), every = C.unsplit(doc, 'G', 'all');
  return all(
    eq(any.glyphs[A], ['G']), eq(any.glyphs[B], ['G']), eq(every.glyphs[A], undefined), eq(every.glyphs[B], ['G']),
    eq(C.modesOf(any.system).map(item => item.count), [13, 13, 15]),
    eq(C.segmentMap(any.system).get('G').split, undefined),
    throws(() => C.unsplit(doc, 'B', 'any'), '나뉘지 않은'),
  );
});
check('세그먼트를 더하고 지웁니다', () => {
  let doc = C.addSegment(fresh(), {kind: 'dot', at: [50.004, 86], from: 2});
  doc = C.addSegment(doc, {kind: 'bar', line: [[0, 0], [10, 0]], extra: true, weight: 0.5});
  const map = C.segmentMap(doc.system);
  const result = all(
    eq(map.get('P1'), {id: 'P1', kind: 'dot', at: [50, 86], from: 2}),
    eq(map.get('S1'), {id: 'S1', kind: 'bar', line: [[0, 0], [10, 0]], extra: true, weight: 0.5}),
    eq(C.modesOf(doc.system), [{level: 0, count: 13, extra: 3}, {level: 1, count: 14, extra: 3}, {level: 2, count: 17, extra: 3}]),
    throws(() => C.removeSegment(doc, 'A1'), '조각은 따로'),
    throws(() => C.addSegment(doc, {kind: 'bar', line: [[0, 0], [1, 0]]}), '너무 짧습니다'),
    throws(() => C.addSegment(doc, {kind: 'dot', at: [9999, 0]}), '좌표'),
  );
  const lit = C.toggle(C.toggle(doc, A, 'A', 'any'), A, 'B', 'any');
  const removed = C.removeSegment(lit, 'A');
  return all(result, eq(removed.glyphs[A], ['B']), eq(ids(C.frontier(removed.system, 2, false)), 'B C D1 D2 E F G1 G2 H I J K L M P1'));
});
check('따로 놓은 세그먼트를 다른 세그먼트의 조각으로 넣습니다', () => {
  let doc = C.addSegment(fresh(), {kind: 'dot', at: [88, 40]});
  doc = C.addSegment(doc, {kind: 'dot', at: [88, 60]});
  doc = C.toggle(doc, A, 'B', 'any'); // B가 켜진 글리프
  doc = C.toggle(doc, B, 'P1', 'any'); // 점만 켜진 글리프
  doc = C.adopt(doc, 'P1', 'B', 2);
  doc = C.adopt(doc, 'P2', 'B', 0); // 이미 나뉜 어미: 단계는 그대로
  const map = C.segmentMap(doc.system);
  return all(
    eq(doc.system.segments.map(seg => seg.id).slice(3, 7), ['B', 'P1', 'P2', 'C']),
    eq([map.get('B').split, map.get('P1').parent, map.get('P2').parent], [2, 'B', 'B']),
    eq(doc.glyphs[A], ['P1', 'P2']), // 어미가 켜져 있었으니 들어온 조각이 켜집니다
    eq(C.shownIds(doc, A, mode(0, false, 'all')), ['B']), // 거친 단계에서는 여전히 온전히 켜져 보입니다
    eq(doc.glyphs[B], ['P1', 'P2']), // 조각이 모두 켜져 있던(어미가 켜져 보이던) 글리프도 마찬가지입니다
    throws(() => C.adopt(doc, 'P1', 'C', 2), '이미 다른'),
    throws(() => C.adopt(doc, 'C', 'DP', 2), '점 세그먼트는'),
    throws(() => C.adopt(doc, 'B', 'B', 2), '자기 자신'),
    throws(() => C.adopt(doc, 'G', 'C', 2), '절단 단계'), // G는 2단계에서 나뉘는데, C의 조각이 되면 3단계에야 나타납니다
    eq(C.segmentMap(C.adopt(doc, 'A', 'C', 0).system).get('A').parent, 'C'), // 나뉜 세그먼트도 통째로 들어갑니다
  );
});
check('값을 바꿉니다', () => {
  let doc = C.updateSegment(fresh(), 'A', {moveBy: [2, -1]});
  const map = C.segmentMap(doc.system);
  const moved = all(eq(map.get('A').line, [[24, 11], [80, 11]]), eq(map.get('A1').line, [[24, 11], [52, 11]]), eq(map.get('A2').line, [[52, 11], [80, 11]]));
  doc = C.updateSegment(doc, 'DP', {at: [100, 150], weight: 1, extra: false, from: 1});
  doc = C.updateSegment(doc, 'G', {split: 2});
  return all(
    moved,
    eq(C.segmentMap(doc.system).get('DP'), {id: 'DP', kind: 'dot', at: [100, 150], from: 1}),
    eq(C.modesOf(doc.system), [{level: 0, count: 13, extra: 1}, {level: 1, count: 14, extra: 1}, {level: 2, count: 17, extra: 1}]),
    throws(() => C.updateSegment(doc, 'G', {split: 3}), '절단 단계'),
    throws(() => C.updateSegment(doc, 'G1', {extra: true}), '조각에는'),
    throws(() => C.updateSegment(doc, 'B', {split: 1}), '나뉘지 않은'),
    throws(() => C.updateSegment(doc, 'B', {line: [[0, 0], [0, 1]]}), '너무 짧습니다'),
    throws(() => C.updateSegment(doc, 'B', {weight: 9}), '굵기 배율'),
    throws(() => C.updateSegment(doc, 'A', {from: 2, split: 1}), '절단 단계'),
  );
});
check('이름을 바꾸면 조각과 글리프가 따라옵니다', () => {
  let doc = C.toggle(fresh(), A, 'G1', 'any');
  doc = C.renameSegment(C.renameSegment(doc, 'G', 'Mid'), 'G1', 'MidL');
  return all(
    eq(C.childrenOf(doc.system, 'Mid').map(seg => seg.id), ['MidL', 'G2']), eq(doc.glyphs[A], ['MidL']),
    throws(() => C.renameSegment(doc, 'B', 'C'), '이미 있는'),
    throws(() => C.renameSegment(doc, 'B', '1B'), '세그먼트 이름'),
    throws(() => C.renameSegment(doc, 'B', '__proto__'), '세그먼트 이름'),
    eq(C.renameSegment(doc, 'B', 'B'), doc),
  );
});
check('단계를 더하고 지웁니다', () => {
  let doc = C.toggle(fresh(), A, 'A1', 'any');
  doc = C.toggle(doc, A, 'G1', 'any');
  const counts = value => C.modesOf(value.system).map(item => item.count);
  const noMiddle = C.removeLevel(doc, 1, 'any'), noFirst = C.removeLevel(doc, 0, 'any');
  const noLastAny = C.removeLevel(doc, 2, 'any'), noLastAll = C.removeLevel(doc, 2, 'all');
  return all(
    eq(counts(C.addLevel(doc)), [13, 14, 16, 16]),
    eq(counts(noMiddle), [13, 16]), eq(noMiddle.glyphs[A], ['A1', 'G1']), // 가운데 단계를 지워도 잃는 것이 없습니다
    eq(counts(noFirst), [14, 16]), eq(noFirst.glyphs[A], ['A1', 'G1']),
    eq(counts(noLastAny), [13, 14]), eq(noLastAny.glyphs[A], ['A', 'G1']), // 가장 세밀한 단계: 규칙에 따라
    eq(counts(noLastAll), [13, 14]), eq(noLastAll.glyphs[A], ['G1']),
    eq(ids(C.frontier(noLastAny.system, 1, false)), 'A B C D E F G1 G2 H I J K L M'),
    throws(() => C.removeLevel(C.removeLevel(C.removeLevel(doc, 0, 'any'), 0, 'any'), 0, 'any'), '하나뿐'),
    throws(() => C.removeLevel(doc, 5, 'any'), '그런 단계'),
  );
});
check('가장 세밀한 단계에서 시작하는 세그먼트는 그 단계와 함께 사라집니다', () => {
  let doc = C.addSegment(fresh(), {kind: 'dot', at: [50, 86], from: 2});
  doc = C.toggle(doc, A, 'P1', 'any');
  const next = C.removeLevel(doc, 2, 'any');
  return all(eq(C.segmentMap(next.system).has('P1'), false), eq(next.glyphs[A], undefined), eq(next.system.levels, 2));
});
check('고쳐도 받은 것은 그대로입니다', () => {
  const doc = C.toggle(fresh(), A, 'G1', 'any');
  const before = JSON.stringify(doc);
  C.cut(doc, 'B', 0.5, 2); C.unsplit(doc, 'G', 'any'); C.removeLevel(doc, 2, 'all'); C.toggle(doc, A, 'B', 'any');
  C.renameSegment(doc, 'G1', 'X'); C.updateSegment(doc, 'A', {moveBy: [1, 1]}); C.addSegment(doc, {kind: 'dot', at: [1, 1]}); C.adopt(C.addSegment(doc, {kind: 'dot', at: [1, 1]}), 'P1', 'B', 2);
  return eq(JSON.stringify(doc), before);
});
check('말이 안 되는 체계는 받지 않습니다 (오류로만 알립니다)', () => {
  const base = () => JSON.parse(JSON.stringify(DATA.system));
  const broken = [
    null, 5, 'x', [], {}, {segments: 5}, {levels: 3, inset: 10, segments: []},
    Object.assign(base(), {levels: 0}), Object.assign(base(), {levels: 99}), Object.assign(base(), {levels: 2.5}), Object.assign(base(), {inset: -1}),
    Object.assign(base(), {inset: '10'}), Object.assign(base(), {segments: [null]}), Object.assign(base(), {segments: [{id: 'A', kind: 'bar'}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'bar', line: [[0, 0], [NaN, 1]]}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'bar', line: [[0, 0], [1e9, 1]]}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'bar', line: [[0, 0], [9, 0], [3, 3]]}]}),
    Object.assign(base(), {segments: [{id: '__proto__', kind: 'dot', at: [0, 0]}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'dot', at: [0, 0]}, {id: 'A', kind: 'dot', at: [1, 1]}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'blob', at: [0, 0]}]}),
    Object.assign(base(), {segments: [{id: 'A1', kind: 'dot', at: [0, 0], parent: 'A'}, {id: 'A', kind: 'bar', line: [[0, 0], [9, 0]], split: 1}]}), // 조각이 어미보다 앞
    Object.assign(base(), {segments: [{id: 'A', kind: 'bar', line: [[0, 0], [9, 0]], split: 1}]}), // 조각이 없는데 절단 단계
    Object.assign(base(), {segments: [{id: 'A', kind: 'bar', line: [[0, 0], [9, 0]]}, {id: 'B', kind: 'dot', at: [0, 0], parent: 'A'}]}), // 조각이 있는데 절단 단계가 없음
    Object.assign(base(), {segments: [{id: 'A', kind: 'dot', at: [0, 0], split: 1}, {id: 'B', kind: 'dot', at: [0, 0], parent: 'A'}]}), // 점의 조각
    Object.assign(base(), {segments: [{id: 'A', kind: 'dot', at: [0, 0], weight: 0}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'dot', at: [0, 0], extra: 'yes'}]}),
    Object.assign(base(), {segments: [{id: 'A', kind: 'dot', at: [0, 0], from: 7}]}),
    Object.assign(base(), {segments: Array.from({length: 200}, (_, n) => ({id: 'S' + n, kind: 'dot', at: [0, 0]}))}),
  ];
  const bad = broken.map((raw, index) => throws(() => C.normalizeSystem(raw)) === true ? null : index).filter(index => index !== null);
  return bad.length ? `받아들여진 항목: ${bad.join(', ')}` : true;
});
check('글리프에 섞여 든 이상한 값은 버립니다', () => {
  const doc = C.normalizeDoc({system: DATA.system, glyphs: {65: ['G1', 'G', 'nope', 7, 'G1'], 66: 'B', 31: ['B'], 9999: ['B'], __proto__: ['B'], 67: []}});
  const list = C.normalizeDoc({system: DATA.system, glyphs: [{char: 'A', atoms: ['B']}, {code: 66, atoms: ['C', 'zz']}, null, {char: 'AB', atoms: ['B']}, {code: 67}]});
  return all(eq(doc.glyphs, {65: ['G1']}), eq(list.glyphs, {65: ['B'], 66: ['C']}), throws(() => C.normalizeDoc({glyphs: {}})), throws(() => C.normalizeDoc(null)));
});
check('내보낸 것을 다시 읽으면 같은 작업 내용입니다', () => {
  let doc = C.cut(fresh(), 'B', 0.4, 2);
  doc = C.addSegment(doc, {kind: 'dot', at: [50, 86], from: 1});
  for (const [code, id] of [[A, 'A'], [A, 'B1'], [B, 'G2'], [DOT, 'DP'], [0x22, 'P1'], [0x5c, 'CM']]) doc = C.toggle(doc, code, id, 'any');
  const text = JSON.stringify(C.exportGlyphs(doc, 'all', '2026-01-02T03:04:05.000Z'));
  const back = C.importText(text, fresh());
  const systemOnly = C.importText(JSON.stringify(C.exportSystem(fresh(), '2026-01-02T03:04:05.000Z')), doc);
  return all(
    eq(back.doc, doc), eq(back.kind, 'glyphs'),
    eq(systemOnly.kind, 'system'), eq(systemOnly.dropped, 2), // B1과 P1이 없는 체계로 옮기면 그 둘이 빠집니다
    eq(systemOnly.doc.glyphs, {[A]: ['A1', 'A2'], [B]: ['G2'], [DOT]: ['DP'], 0x5c: ['CM']}),
    throws(() => C.importText('{', doc), 'JSON'), throws(() => C.importText('{"format":"other"}', doc), 'format'), throws(() => C.importText('7', doc), '작업대'),
  );
});
check('내보낸 표: 단계마다, 추가 묶음을 넣은 것과 뺀 것', () => {
  let doc = fresh();
  for (const id of ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M']) doc = C.toggle(doc, A, id, 'any');
  doc = C.toggle(C.toggle(doc, B, 'G1', 'any'), DOT, 'DP', 'any');
  const out = C.exportGlyphs(doc, 'all', 'now');
  const table = (level, extra) => out.tables.find(item => item.level === level && item.extra === extra);
  const row = (level, extra, code) => table(level, extra).glyphs.find(item => item.code === code);
  return all(
    eq([out.format, out.version, out.rule], ['han13seg-segment-glyphs', 1, 'all']),
    eq(out.tables.map(item => `${item.level}${item.extra ? '+' : ''}:${item.segments.length}`), ['0:13', '0+:15', '1:14', '1+:16', '2:16', '2+:18']),
    eq(row(0, false, A).hex, '0x1FFF'), eq(row(2, false, A).hex, '0xFFFF'), eq(row(2, true, A).hex, '0x0FFFF'),
    eq(row(0, false, B), {char: 'B', code: B, segments: [], hex: '0x0000'}), // 규칙 all: G1만으로는 G가 켜지지 않습니다
    eq(row(1, false, B).segments, ['G1']), eq(row(1, false, B).hex, '0x0040'),
    eq(row(2, true, DOT).segments, ['DP']), eq(row(2, true, DOT).hex, '0x10000'),
    eq(out.glyphs.map(item => item.char).join(''), '.AB'),
    eq(C.exportSystem(doc, 'now').modes[2].extraSegments, ['DP', 'CM']),
  );
});
check('미리보기: 추가 묶음만 켜진 글자는 앞 칸에 붙습니다', () => {
  let doc = C.toggle(C.toggle(fresh(), A, 'B', 'any'), DOT, 'DP', 'any');
  doc = C.toggle(C.toggle(doc, 0x2c, 'DP', 'any'), 0x2c, 'CM', 'any');
  const shape = cells => cells.map(cell => cell.type[0] + (cell.ids ? cell.ids.join('') : '') + (cell.marks.length ? '+' + cell.marks.join('') : '')).join(' ');
  return all(
    eq(shape(C.layout(doc, 'A.A,', mode(2, true), true, DATA.hangul)), 'aB+DP aB+DPCM'),
    eq(shape(C.layout(doc, 'A.A,', mode(2, true), false, DATA.hangul)), 'aB aDP aB aDPCM'),
    eq(shape(C.layout(doc, 'A.A', mode(2, false), true, DATA.hangul)), 'aB a aB'), // 추가 묶음을 끄면 빈 칸입니다
    eq(shape(C.layout(doc, '.A..', mode(2, true), true, DATA.hangul)), 'aDP aB+DP aDP'), // 붙을 칸이 없으면 제 칸을 씁니다
    // 빈 칸 바로 뒤에서는 그 빈 칸의 자리에 놓입니다(빈 칸은 없어지고 글자가 칸을 가집니다). 줄의 처음에서는 제 칸입니다
    eq(shape(C.layout(doc, ' .\n.', mode(2, true), true, DATA.hangul)), 'aDP b aDP'),
    eq(C.layout(doc, ' .', mode(2, true), true, DATA.hangul).map(cell => [cell.type, cell.overBlank === true, cell.marks.length]), [['ascii', true, 0]]),
    eq(shape(C.layout(doc, '  .', mode(2, true), true, DATA.hangul)), 'b aDP'), // 바로 앞의 빈 칸 하나만
    eq(shape(C.layout(doc, 'A\n .', mode(2, true), true, DATA.hangul)), 'aB b aDP'), // 줄바꿈 뒤, 줄의 처음에 놓인 빈 칸도 자리를 내줍니다
    eq(C.layout(doc, 'A\n .', mode(2, true), true, DATA.hangul).map(cell => cell.type), ['ascii', 'break', 'ascii']),
    // 거친 단계에서도 같은 규칙입니다 (쉼표는 추가 묶음 둘을 켭니다)
    eq(shape(C.layout(doc, ' ,A', mode(0, true), true, DATA.hangul)), 'aDPCM aB'),
    eq(shape(C.layout(doc, ' ,A', mode(1, true), true, DATA.hangul)), 'aDPCM aB'),
    eq(shape(C.layout(doc, 'A,', mode(0, true), true, DATA.hangul)), 'aB+DPCM'),
    eq(shape(C.layout(doc, ' .', mode(2, true), false, DATA.hangul)), 'b aDP'), // "앞 칸에 붙이기"를 끄면 빈 칸도 그대로입니다
    eq(shape(C.layout(doc, ' .', mode(2, false), true, DATA.hangul)), 'b a'), // 추가 묶음을 끄면 보통의 칸입니다(따로 정한 모양이 없으면 빈 칸)
    eq(shape(C.layout(doc, '가.', mode(2, true), true, DATA.hangul)).split(' ').pop().endsWith('+DP'), true), // 한글의 칸에는 붙습니다
    // 폰트에 없는 글자의 칸에는 붙지 않습니다(폰트에서 그 글자는 붙을 칸이 아닙니다). 그 뒤의 빈 칸은 보통의 빈 칸입니다
    eq(shape(C.layout(doc, String.fromCharCode(0xE9) + '.', mode(2, true), true, DATA.hangul)), 'u aDP'),
    eq(shape(C.layout(doc, 'A' + String.fromCharCode(0xAD) + '.', mode(2, true), true, DATA.hangul)), 'aB u aDP'),
    eq(shape(C.layout(doc, String.fromCharCode(0x4E2D) + ' .', mode(2, true), true, DATA.hangul)), 'u aDP'),
    eq(shape(C.layout(doc, ' ' + String.fromCharCode(0xE9) + '.', mode(2, true), true, DATA.hangul)), 'b u aDP'),
  );
});
check('미리보기: 한글은 자모 칸으로 풀리고, 모르는 글자는 표시로 남습니다', () => {
  const text = String.fromCodePoint(0xAC12, 0x3133, 0x1100, 0x1161, 0x11AA, 0x4E00, 0x1F600); // 값 ㄳ 초성ㄱ 중성ㅏ 종성ㄳ 一 이모지
  const cells = C.layout(fresh(), text, mode(2, true), true, DATA.hangul);
  const keys = cells.filter(cell => cell.type === 'hangul').map(cell => cell.key).join('');
  return all(
    eq(keys.length, 4 + 2 + 1 + 1 + 2), eq(cells.filter(cell => cell.type === 'unknown').length, 2),
    eq(cells.every(cell => cell.type !== 'hangul' || cell.mask === DATA.hangul.glyphs[cell.key]), true),
  );
});
check('점검: 같은 모양 · 빈 글자 · 일부만 켜진 글자', () => {
  let doc = fresh();
  for (const [code, id] of [[A, 'G1'], [B, 'G'], [0x43, 'G2'], [DOT, 'DP'], [0x44, 'B'], [0x45, 'B']]) doc = C.toggle(doc, code, id, 'any');
  const at = (level, extra, rule) => C.review(doc, mode(level, extra, rule), DATA.hangul);
  const groups = result => result.groups.map(group => group.map(code => String.fromCharCode(code)).join('')).sort();
  return all(
    eq(at(2, true, 'any').defined, 6), eq(at(2, true, 'any').missing.length, 94 - 6),
    eq(groups(at(2, true, 'any')), ['DE']), eq(groups(at(0, true, 'any')), ['ABC', 'DE']), eq(groups(at(0, true, 'all')), ['DE']),
    eq(at(0, true, 'all').emptyHere, [A, 0x43]), eq(at(0, true, 'any').partial, [A, 0x43]), eq(at(1, true, 'any').partial, []),
    eq(at(2, false, 'any').emptyHere, [DOT]),
  );
});
check('점검: 한글 자모와 켜진 자리가 같은 글자를 찾습니다', () => {
  // 한글 글리프 하나의 켜진 자리를 그대로 옮겨 봅니다(시험용). 값은 페이지에 든 표에서 읽습니다.
  const key = Object.keys(DATA.hangul.glyphs)[0];
  const letters = Array.from(DATA.hangul.bits).filter((_, bit) => Math.floor(DATA.hangul.glyphs[key] / 2 ** bit) % 2);
  let doc = fresh();
  for (const letter of letters) doc = C.toggle(doc, A, letter, 'any');
  const plain = C.review(doc, mode(2, true), DATA.hangul).twins;
  const withDot = C.review(C.toggle(doc, A, 'DP', 'any'), mode(2, true), DATA.hangul).twins;
  const partial = C.review(C.toggle(doc, A, C.leavesOf(doc.system, letters[0])[0], 'any'), mode(2, true), DATA.hangul).twins;
  return all(eq(plain, [{code: A, key}]), eq(withDot, []), eq(partial.filter(item => item.key === key), []));
});
check('저장해 둔 화면 상태는 뜻이 있는 값만 받아들입니다', () => {
  const system = fresh().system, base = C.cleanView(null, system);
  const hostile = C.cleanView({tab: 'x', level: 9, extra: 'yes', rule: 'none', code: 7, text: 5, tool: 'hammer', selected: 'ZZ', snap: 3, labels: 1, cutStyle: 'round'}, system);
  const good = C.cleanView({tab: 'design', level: 1, extra: false, rule: 'all', code: 0x7e, text: 'x'.repeat(999), tool: 'cut', selected: 'G1', snap: 0.5, labels: true, ghost: false, cutStyle: 'flat'}, system);
  return all(
    eq(hostile, base), eq(base.level, 2), eq(base.cutStyle, 'point'),
    eq(good.cutStyle, 'flat'), // 고른 "자른 끝의 모양"은 다시 열어도 그대로입니다
    eq([good.tab, good.level, good.extra, good.rule, good.code, good.text.length, good.tool, good.selected, good.snap, good.labels, good.ghost], ['design', 1, false, 'all', 0x7e, 400, 'cut', 'G1', 0.5, true, false]),
    eq(C.cleanView('junk', system), base), eq(C.cleanView([1, 2], system).tab, 'glyph'),
  );
});
check('무작위로 고쳐도 체계와 글리프가 늘 정돈된 상태입니다', () => {
  let seed = 20261125;
  const random = n => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % n; };
  const pick = list => list[random(list.length)];
  let doc = fresh(), done = 0;
  for (let step = 0; step < 600; step++) {
    const system = doc.system, level = random(system.levels), rule = pick(['any', 'all']);
    const anyId = pick(system.segments).id, code = 0x21 + random(94);
    const steps = [
      () => C.toggle(doc, code, pick(C.frontier(system, level, true)).id, rule),
      () => C.cut(doc, anyId, (1 + random(9)) / 10, level),
      () => C.carve(doc, anyId, (1 + random(9)) / 10, level, 18),
      () => C.unsplit(doc, anyId, rule),
      () => C.toDot(doc, anyId),
      () => C.addSegment(doc, {kind: 'dot', at: [random(100), random(170)], extra: random(2) === 0, from: level}),
      () => C.addSegment(doc, {kind: 'bar', line: [[random(100), random(170)], [random(100), random(170)]], from: level}),
      () => C.removeSegment(doc, anyId),
      () => C.adopt(doc, anyId, pick(system.segments).id, level),
      () => C.updateSegment(doc, anyId, pick([{moveBy: [1, -1]}, {weight: 0.5}, {split: level}, {from: level}, {extra: random(2) === 0}])),
      () => C.renameSegment(doc, anyId, 'N' + step),
      () => C.setInset(doc, random(12)),
      () => C.addLevel(doc),
      () => C.removeLevel(doc, level, rule),
    ];
    try { doc = pick(steps)(); done += 1; } catch (error) { if (!(error instanceof Error) || error instanceof TypeError || error instanceof RangeError) return `걸음 ${step}: ${error}`; continue; }
    if (!same(C.normalizeDoc(JSON.parse(JSON.stringify(doc))), doc)) return `걸음 ${step}: 정돈되지 않은 상태`;
    const counts = C.modesOf(doc.system).map(item => item.count);
    if (counts.some((count, index) => index && count < counts[index - 1])) return `걸음 ${step}: 세밀한 단계의 세그먼트가 더 적습니다 ${counts}`;
    for (const key of Object.keys(doc.glyphs)) {
      const lit = C.litOf(doc, key);
      for (let l = 0; l < doc.system.levels; l++) {
        const shown = new Set(C.shownIds(doc, key, mode(l, true, 'all')));
        if (![...shown].every(id => C.leavesOf(doc.system, id).every(leaf => lit.has(leaf)))) return `걸음 ${step}: 켜진 세그먼트의 조각이 꺼져 있습니다`;
      }
    }
  }
  return done > 150 ? true : `받아들여진 걸음이 너무 적습니다: ${done}`;
});

const cellsText = cells => cells.map(cell => cell.type[0] + (cell.ids ? cell.ids.join('') : '') + (cell.marks.length ? '+' + cell.marks.join('') : '')).join(' ');
check('연달아 오는 마침표 · 쉼표는 서로 겹쳐 붙지 않습니다', () => {
  let doc = C.toggle(C.toggle(fresh(), A, 'B', 'any'), DOT, 'DP', 'any');
  doc = C.toggle(C.toggle(doc, 0x2c, 'DP', 'any'), 0x2c, 'CM', 'any');
  doc = C.toggle(C.toggle(doc, 0x58, 'C', 'any'), 0x58, 'DP', 'any'); // 보통 세그먼트와 추가 세그먼트가 섞인 글자
  const at = text => cellsText(C.layout(doc, text, mode(2, true), true, DATA.hangul));
  return all(
    eq(at('A...'), 'aB+DP aDP aDP'), eq(at('...'), 'aDP aDP aDP'), eq(at('.,'), 'aDP aDPCM'), eq(at('A.,'), 'aB+DP aDPCM'),
    eq(at('AX'), 'aB aCDP'), // 섞인 글자는 붙지 않습니다
    eq(at('X.'), 'aCDP aDP'), // 앞 칸이 그 점을 이미 켜고 있으면 붙지 않습니다
    eq(at('A' + String.fromCharCode(0xA0) + '.'), 'aB aDP'), eq(at('A .'), 'aB aDP'), // 빈 칸(공백 · 줄바꿈 없는 공백) 바로 뒤: 그 빈 칸의 자리에
    eq(at('A ..'), 'aB aDP aDP'), eq(at('A .,'), 'aB aDP aDPCM'), // 그 칸은 이미 그 점을 켜고 있습니다
  );
});
check('나뉜 막대의 끝점을 옮기면 조각이 같은 비율로 따라옵니다', () => {
  const lines = (doc, ...ids) => ids.map(id => C.segmentMap(doc.system).get(id).line);
  const stepped = C.cut(fresh(), 'B', 0.5, 2); // 끝 여백을 두고 나눈 막대: (88,22)–(88,39) · (88,59)–(88,76)
  return all(
    eq(lines(C.updateSegment(fresh(), 'A', {line: [[22, 40], [78, 40]]}), 'A1', 'A2'), [[[22, 40], [50, 40]], [[50, 40], [78, 40]]]), // 아래로 (맞닿은 조각은 맞닿은 채로)
    eq(lines(C.updateSegment(fresh(), 'A', {line: [[22, 12], [134, 12]]}), 'A1', 'A2'), [[[22, 12], [78, 12]], [[78, 12], [134, 12]]]), // 두 배로
    eq(lines(C.updateSegment(fresh(), 'G', {line: [[50, 58], [50, 114]]}), 'G1', 'G2'), [[[50, 58], [50, 86]], [[50, 86], [50, 114]]]), // 가로를 세로로
    eq(lines(C.updateSegment(stepped, 'B', {line: [[20, 50], [74, 50]]}), 'B1', 'B2'), [[[20, 50], [37, 50]], [[57, 50], [74, 50]]]), // 물러난 조각은 물러난 채로
    eq(lines(C.updateSegment(fresh(), 'A', {line: [[22, 12], [26, 12]]}), 'A1', 'A2'), [[[22, 12], [24, 12]], [[24, 12], [26, 12]]]), // 조각이 가장 짧은 길이로 남는 데까지는 받습니다
    throws(() => C.updateSegment(fresh(), 'A', {line: [[22, 12], [25, 12]]}), '너무 짧습니다'), // 조각이 남지 못할 만큼 줄이면 받지 않습니다
    throws(() => C.updateSegment(stepped, 'B', {line: [[88, 22], [88, 26]]}), '너무 짧습니다'), // 끝 여백을 두고 나뉜 막대는 같은 길이에서 이미 그렇게 됩니다
    throws(() => C.updateSegment(fresh(), 'A', {line: [[22, 12], [22, 12]]}), '너무 짧습니다'),
  );
});
check('이미 나뉜 세그먼트의 조각으로 넣어도 거친 단계의 모양이 남습니다', () => {
  let doc = C.addSegment(fresh(), {kind: 'dot', at: [50, 5], from: 2});
  doc = C.toggle(doc, A, 'A', 'any'); // A1 · A2가 켜진 글리프
  doc = C.toggle(doc, B, 'A1', 'any'); // 반쪽만 켜진 글리프
  const next = C.adopt(doc, 'P1', 'A', 2);
  return all(
    eq(next.glyphs[A], ['A1', 'A2', 'P1']), eq(C.shownIds(next, A, mode(0, false, 'all')), ['A']),
    eq(next.glyphs[B], ['A1']),
    eq(C.segmentMap(next.system).get('P1'), {id: 'P1', kind: 'dot', at: [50, 5], parent: 'A'}), // "나타나는 단계"는 지워집니다
  );
});
check('굵기 배율이 있는 막대를 자르거나 떼면 조각이 그 배율을 물려받습니다', () => {
  const doc = C.updateSegment(fresh(), 'B', {weight: 0.5});
  const carved = C.carve(doc, 'B', 0.5, 2, 18), map = C.segmentMap(carved.system);
  return all(
    eq(C.childrenOf(C.cut(doc, 'B', 0.5, 2).system, 'B').map(seg => seg.weight), [0.5, 0.5]),
    eq(C.childrenOf(carved.system, 'B').map(seg => seg.weight), [0.5, 0.5, 0.5]),
    // B: (88,22)–(88,76), 가운데는 27. 점의 반지름 18 × 0.5 / 2 = 4.5, 끝 여백 10
    eq(map.get('B1').line, [[88, 22], [88, 34.5]]), eq(map.get('B2').at, [88, 49]), eq(map.get('B3').line, [[88, 63.5], [88, 76]]),
  );
});
check('선 위에서 가장 가까운 자리', () => {
  const line = [[10, 10], [50, 40]]; // 길이 50
  const near = (x, y) => { const hit = C.nearest(line, [x, y]); return [Math.round(hit.t * 1000) / 1000, Math.round(hit.distance * 1000) / 1000]; };
  return all(
    eq(near(30, 25), [0.5, 0]), eq(near(10, 10), [0, 0]), eq(near(50, 40), [1, 0]), eq(near(18, 16), [0.2, 0]),
    eq(near(27, 29), [0.5, 5]), // 선에서 5만큼 벗어난 자리
    eq(near(-30, -20), [0, 50]), eq(near(90, 70), [1, 50]), // 끝을 지나친 자리는 끝점으로
  );
});
check('세 조각으로 나뉜 세그먼트도 거친 단계에서 누르면 모두 함께 바뀝니다', () => {
  const doc = C.toggle(C.carve(fresh(), 'I', 0.5, 2, 18), A, 'I', 'any');
  return all(eq(doc.glyphs[A], ['I1', 'I2', 'I3']), eq(C.toggle(doc, A, 'I', 'any').glyphs[A], undefined));
});
check('가운데 단계를 지울 때, 그 단계와 그 뒤에서 시작하는 세그먼트', () => {
  let doc = C.addLevel(fresh()); // 단계 넷
  doc = C.addSegment(doc, {kind: 'dot', at: [1, 1], from: 1});
  doc = C.addSegment(doc, {kind: 'dot', at: [2, 2], from: 2});
  doc = C.addSegment(doc, {kind: 'dot', at: [3, 3], from: 3});
  const next = C.removeLevel(doc, 1, 'any'); // 둘째 단계를 지웁니다
  const from = id => C.segmentMap(next.system).get(id).from;
  return all(eq([from('P1'), from('P2'), from('P3')], [1, 1, 2]), eq(next.system.levels, 3), eq(C.modesOf(next.system).map(item => item.count), [13, 18, 19]));
});
check('내보낸 표는 추가 묶음을 넣은 것도 고른 규칙으로 계산합니다', () => {
  const doc = C.toggle(fresh(), A, 'G1', 'any'); // 반쪽만 켜진 글리프
  const lowest = rule => C.exportGlyphs(doc, rule, 'now').tables.filter(table => table.level === 0).map(table => table.glyphs[0].segments.join(''));
  return all(eq(lowest('all'), ['', '']), eq(lowest('any'), ['G', 'G']));
});
check('조각이 일부만 켜진 글자는 한글 자모와 같다고 하지 않습니다', () => {
  // 나뉘는 뿌리(A · D · G) 가운데 하나를 쓰지 않는 한글 글리프를 골라, 그 뿌리의 반쪽만 더 켭니다. 값은 페이지에 든 표에서 읽습니다.
  const split = ['A', 'D', 'G'], bits = Array.from(DATA.hangul.bits);
  const lettersOf = key => bits.filter((_, bit) => Math.floor(DATA.hangul.glyphs[key] / 2 ** bit) % 2);
  const key = Object.keys(DATA.hangul.glyphs).find(name => split.some(letter => !lettersOf(name).includes(letter)));
  const spare = split.find(letter => !lettersOf(key).includes(letter));
  let doc = fresh();
  for (const letter of lettersOf(key)) doc = C.toggle(doc, A, letter, 'any');
  const whole = C.review(doc, mode(2, true), DATA.hangul);
  const half = C.review(C.toggle(doc, A, spare + '1', 'any'), mode(2, true), DATA.hangul);
  const renamed = C.review(C.renameSegment(doc, 'B', 'Bx'), mode(2, true), DATA.hangul);
  return all(eq(whole.twins, [{code: A, key}]), eq(whole.comparable, true), eq(half.twins, []), eq([renamed.comparable, renamed.twins], [false, []]));
});
check('추가 묶음 안의 세그먼트를 잘라도 추가 묶음으로 남습니다', () => {
  let doc = C.cut(C.setInset(fresh(), 1), 'CM', 0.5, 2);
  doc = C.toggle(C.toggle(C.toggle(doc, 0x2c, 'DP', 'any'), 0x2c, 'CM', 'any'), A, 'B', 'any');
  const cells = C.layout(doc, 'A,', mode(2, true), true, DATA.hangul);
  return all(
    eq(C.exportSystem(doc, 'now').modes.map(item => item.extraSegments.join(' ')), ['DP CM', 'DP CM', 'DP CM1 CM2']),
    eq(cellsText(cells), 'aB+DPCM1CM2'),
    eq(C.normalizeSystem({levels: 1, segments: [{id: 'A', kind: 'dot', at: [0, 0]}]}).inset, 10), // 끝 여백이 적혀 있지 않으면 10
  );
});
check('세그먼트가 하나도 없는 단계의 표', () => {
  const doc = C.normalizeDoc({system: {levels: 2, segments: [{id: 'A', kind: 'bar', line: [[0, 0], [10, 0]], from: 1}]}, glyphs: {65: ['A']}});
  const table = C.exportGlyphs(doc, 'any', 'now').tables[0];
  return all(eq(table.segments, []), eq(table.glyphs[0].hex, '0x0'));
});
check('막대 밖의 자리에서는 자르지 않습니다', () => all(
  throws(() => C.cut(fresh(), 'B', 1.5, 2), '막대 밖'), throws(() => C.carve(fresh(), 'B', -0.3, 2, 18), '막대 밖'), throws(() => C.carve(fresh(), 'B', NaN, 2, 18), '막대 밖'),
));

// 두 볼록한 윤곽이 겹치는지를 깎는 계산과 다른 방법으로 봅니다: 변끼리 가로지르거나, 한쪽의 꼭짓점이 다른 쪽 안에 있으면 겹친 것.
function overlapByEdges(p, q) {
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const edges = poly => poly.map((point, i) => [point, poly[(i + 1) % poly.length]]);
  const crosses = edges(p).some(([a, b]) => edges(q).some(([c, d]) => cross(a, b, c) * cross(a, b, d) < -1e-9 && cross(c, d, a) * cross(c, d, b) < -1e-9));
  const inside = (point, poly) => { const turns = edges(poly).map(([a, b]) => cross(a, b, point)); return turns.every(t => t > 1e-9) || turns.every(t => t < -1e-9); };
  return crosses || p.some(v => inside(v, q)) || q.some(v => inside(v, p));
}
// 깎기 전의 도형: 평평한 끝이 틈의 절반만큼 물러난 막대
const drawn = (seg, thickness, gap) => C.barPolygon(C.setBack(seg.line, C.flatEnds(seg.flat), gap), thickness, seg.flat);
check('겹치는 세그먼트는 깎임 순서가 큰 쪽이 깎여, 어느 단계에서도 겹치지 않습니다', () => {
  const system = fresh().system, stroke = DATA.style.stroke, gap = DATA.style.gap;
  for (let level = 0; level < system.levels; level++) {
    const visible = C.frontier(system, level, true), outlines = C.outlinesOf(visible, stroke, gap, system);
    const bars = visible.filter(seg => seg.kind === 'bar');
    for (let i = 0; i < bars.length; i++) for (let j = i + 1; j < bars.length; j++) {
      if (overlapByEdges(outlines.get(bars[i].id), outlines.get(bars[j].id))) return `${level + 1}단계에서 ${bars[i].id}와 ${bars[j].id}가 겹칩니다`;
    }
    for (const seg of bars) {
      const whole = same(outlines.get(seg.id), drawn(seg, stroke * (seg.weight || 1), gap));
      if (!seg.rank && !whole) return `${seg.id}: 깎이지 않아야 하는 세그먼트가 깎였습니다`;
    }
    if (same(outlines.get('H'), C.barPolygon(C.segmentMap(system).get('H').line, stroke))) return '대각선이 깎이지 않았습니다';
    if (outlines.get('DP') !== null) return '점의 윤곽은 null이어야 합니다';
  }
  // 가는 굵기에서는 아무것도 깎이지 않습니다. 평평한 끝이 틈의 절반만큼 물러날 뿐입니다.
  const thin = C.outlinesOf(C.frontier(system, 2, true), 8, gap, system);
  return all(...C.frontier(system, 2, false).map(seg => eq(thin.get(seg.id), drawn(seg, 8, gap))));
});
check('가로가 통짜이면 가운데 세로가 깎이고, 둘로 나뉘면 그 조각이 가운데 세로의 뾰족한 끝에 파입니다', () => {
  const system = fresh().system, stroke = DATA.style.stroke, gap = DATA.style.gap, half = stroke / 2;
  const at = level => C.outlinesOf(C.frontier(system, level, true), stroke, gap, system);
  const ys = (level, id) => at(level).get(id).map(point => point[1]);
  const span = (level, id) => [Math.min(...ys(level, id)), Math.max(...ys(level, id))];
  const map = C.segmentMap(system), a = map.get('A').line[0][1], d = map.get('D').line[0][1], g = map.get('G').line[0][1];
  const whole = id => C.barPolygon(map.get(id).line, stroke);
  const tips = id => { const all = whole(id).map(point => point[1]); return [Math.min(...all), Math.max(...all)]; };
  const middle = map.get('I').line[0][0]; // 가운데 세로의 x
  const round = points => points.map(point => point.map(value => Math.round(value * 1e9) / 1e9));
  const mirrorX = points => round(points.map(([x, y]) => [2 * middle - x, y])), mirrorY = points => round(points.map(([x, y]) => [x, a + d - y]));
  const sameShape = (first, second) => eq(round(first).map(String).sort(), round(second).map(String).sort());
  // 점에서 직선(두 점을 지나는)까지의 거리
  const away = (point, from, to) => Math.abs((to[0] - from[0]) * (point[1] - from[1]) - (to[1] - from[1]) * (point[0] - from[0])) / Math.hypot(to[0] - from[0], to[1] - from[1]);
  const fine = at(2), a1 = fine.get('A1'), g1 = fine.get('G1');
  const before = drawn(map.get('A1'), stroke, gap); // 깎기 전의 A1: 평평한 끝이 틈의 절반만큼 물러난 오각형
  const carved = a1.filter(point => !before.some(old => old[0] === point[0] && old[1] === point[1])); // 깎여서 생긴 두 점
  const tip = whole('I')[0], shoulder = whole('I')[1]; // 가운데 세로의 위쪽 뾰족한 끝과 왼쪽 어깨: 그 사이가 비스듬한 변입니다
  const wall = a1.filter(point => point[0] === middle - gap / 2).map(point => point[1]).sort((p, q) => p - q); // 세로로 나뉜 채 남은 변
  const nose = g1.filter(point => point[0] === middle - gap / 2).map(point => point[1]).sort((p, q) => p - q);
  return all(
    // 13세그먼트: 가로 셋이 모두 통짜 → 가운데 세로의 위아래가 모두 깎입니다(가로의 가장자리에서 틈만큼).
    eq(span(0, 'I'), [a + half + gap, g - half - gap]), eq(span(0, 'L'), [g + half + gap, d - half - gap]),
    // 14세그먼트: 가운데 가로만 나뉨 → 가운데 쪽 끝은 뾰족한 그대로, 바깥쪽 끝은 깎입니다.
    eq(span(1, 'I'), [a + half + gap, tips('I')[1]]), eq(span(1, 'L'), [tips('L')[0], d - half - gap]),
    // 16세그먼트: 셋 다 나뉨 → 가운데 세로의 뾰족한 끝이 둘 다 그대로입니다. 위에서 아래까지 이어져 보입니다.
    eq(span(2, 'I'), tips('I')), eq(span(2, 'L'), tips('L')),
    // (옆은 대각선과 반씩 나눕니다: 가로 없이 대각선 둘과만 놓고 깎은 것과 같은 윤곽입니다.)
    eq(fine.get('I'), C.outlinesOf(['H', 'I', 'J'].map(id => map.get(id)), stroke, gap, system).get('I')),
    eq(fine.get('L'), C.outlinesOf(['K', 'L', 'M'].map(id => map.get(id)), stroke, gap, system).get('L')),
    // 조각 사이에는 틈이 있습니다(다른 세그먼트 사이와 같은 틈). 체계의 좌표는 맞닿은 채입니다.
    eq(map.get('A1').line[1], map.get('A2').line[0]),
    eq(Math.max(...a1.map(point => point[0])), middle - gap / 2), eq(Math.min(...fine.get('A2').map(point => point[0])), middle + gap / 2),
    // A1: 가운데 세로의 뾰족한 끝이 들어오는 아래쪽 모서리만 비스듬히 파입니다. 그 위는 세로로 나뉜 채입니다.
    eq([before.length, a1.length, carved.length], [5, 6, 2]),
    eq(carved.map(point => Math.round(away(point, tip, shoulder) * 1e9) / 1e9), [gap, gap]), // 비스듬한 변에서 틈만큼
    eq([wall.length, wall[0]], [2, a - half]), eq(wall[1] > a - half + 1 && wall[1] < a, true),
    eq(Math.max(...a1.map(point => point[1])), a + half), // 아래 변은 그대로 남습니다(모서리만 빠집니다)
    // 좌우 · 위아래가 같은 모양입니다.
    sameShape(fine.get('A2'), mirrorX(a1)), sameShape(fine.get('D1'), mirrorY(a1)), sameShape(fine.get('D2'), mirrorX(mirrorY(a1))),
    // 가운데 가로의 조각: 위에서 I, 아래에서 L의 뾰족한 끝에 파여 안쪽 끝이 뾰족해집니다(끝에 틈의 절반만큼의 평평한 자리가 남습니다).
    eq(g1.length, 7), eq(Math.max(...g1.map(point => point[0])), middle - gap / 2),
    eq(nose.length, 2), eq(Math.round((nose[0] + nose[1]) / 2 * 1e9) / 1e9, g), eq(nose[1] - nose[0] < gap, true),
    sameShape(fine.get('G2'), mirrorX(g1)), sameShape(at(1).get('G1'), g1),
    // 대각선은 조각에도 깎입니다: 가로가 통짜일 때와 같은 윤곽입니다.
    ...['H', 'J', 'K', 'M'].map(id => eq(fine.get(id), at(0).get(id))),
  );
});
check('자른 끝의 모양: 뾰족하게(끝 여백을 두고) 또는 평평하게(맞닿게)', () => {
  const base = C.setInset(rootsOnly(), 10);
  const pointed = C.cut(base, 'B', 0.5, 2), blunt = C.cut(base, 'B', 0.5, 2, 'flat');
  const pieces = doc => C.childrenOf(doc.system, 'B').map(seg => [seg.line, seg.flat]);
  const again = C.cut(blunt, 'B1', 0.5, 2, 'flat'), mixed = C.cut(blunt, 'B2', 0.5, 2); // 조각을 다시 자르면 바깥쪽 끝의 모양을 물려받습니다
  const kids = (doc, id) => C.childrenOf(doc.system, id).map(seg => seg.flat);
  const whole = C.barPolygon([[88, 22], [88, 76]], 18);
  const [first, second] = C.childrenOf(blunt.system, 'B').map(seg => C.barPolygon(seg.line, 18, seg.flat));
  const area = polygon => Math.abs(polygon.reduce((sum, p, i) => sum + p[0] * polygon[(i + 1) % polygon.length][1] - polygon[(i + 1) % polygon.length][0] * p[1], 0));
  return all(
    eq(pieces(pointed), [[[[88, 22], [88, 39]], undefined], [[[88, 59], [88, 76]], undefined]]),
    eq(pieces(blunt), [[[[88, 22], [88, 49]], 'end'], [[[88, 49], [88, 76]], 'start']]),
    eq([first.length, second.length], [5, 5]), // 평평한 끝에는 뾰족한 점이 없습니다
    eq(area(first) + area(second), area(whole)), // 두 조각을 합치면 통짜와 같습니다 (세로로 나눴을 뿐)
    eq(kids(again, 'B1'), ['end', 'both']), eq(kids(mixed, 'B2'), ['start', undefined]),
    eq(C.barPolygon([[0, 0], [10, 0]], 4, 'both'), [[0, 2], [10, 2], [10, -2], [0, -2]]),
    eq(C.barPolygon([[0, 0], [10, 0]], 4, [false, true]), C.barPolygon([[0, 0], [10, 0]], 4, 'end')),
    // 끝 모양은 고칠 수 있고, 막대에만 있습니다
    eq(C.segmentMap(C.updateSegment(base, 'B', {flat: 'both'}).system).get('B').flat, 'both'),
    eq(C.segmentMap(C.updateSegment(blunt, 'B1', {flat: 'none'}).system).get('B1').flat, undefined),
    eq(C.segmentMap(C.toDot(blunt, 'B1').system).get('B1').flat, undefined),
    throws(() => C.updateSegment(base, 'B', {flat: 'round'}), '평평한 끝'),
    throws(() => C.updateSegment(fresh(), 'DP', {flat: 'end'}), '막대가 아닙니다'),
    throws(() => C.normalizeSystem(Object.assign(C.exportSystem(fresh(), 'now'), {segments: [{id: 'P', kind: 'dot', at: [5, 5], flat: 'end'}]})), '평평한 끝'),
    // 점으로 떼면 바깥쪽 끝의 모양만 남습니다
    eq(C.childrenOf(C.carve(C.updateSegment(base, 'B', {flat: 'both'}), 'B', 0.5, 2, 18).system, 'B').map(seg => [seg.kind, seg.flat]), [['bar', 'start'], ['dot', undefined], ['bar', 'end']]),
    // 끝 가까이에서 떼면 그쪽에는 점만 남습니다: 점은 끝 모양을 물려받지 않습니다
    eq(C.childrenOf(C.carve(C.updateSegment(base, 'B', {flat: 'both'}), 'B', 0.05, 2, 18).system, 'B').map(seg => [seg.kind, seg.flat]), [['dot', undefined], ['bar', 'end']]),
    eq(C.childrenOf(C.carve(C.updateSegment(base, 'B', {flat: 'both'}), 'B', 0.95, 2, 18).system, 'B').map(seg => [seg.kind, seg.flat]), [['bar', 'start'], ['dot', undefined]]),
    // 불러올 때: "flat": null은 "없음"으로 다듬어 받습니다 (작업대는 다듬고, Python의 판독 모듈은 거절합니다)
    eq(C.segmentMap(C.normalizeSystem(Object.assign(C.exportSystem(fresh(), 'now'), {segments: [{id: 'P', kind: 'bar', line: [[0, 0], [20, 0]], flat: null}]}))).get('P').flat, undefined),
    // 내보내고 다시 읽어도 그대로입니다
    eq(C.importText(JSON.stringify(C.exportSystem(blunt, 'now')), blunt).doc.system, blunt.system),
    eq(C.exportSystem(blunt, 'now').segments.find(seg => seg.id === 'B1').flat, 'end'),
  );
});
check('깎임 순서는 조각이 물려받고, 값의 범위를 지킵니다', () => {
  let doc = C.setInset(fresh(), 4);
  doc = C.cut(doc, 'H', 0.5, 2);
  const kids = C.childrenOf(doc.system, 'H');
  const changed = C.updateSegment(doc, 'B', {rank: 3});
  return all(
    eq(kids.map(seg => seg.rank), [3, 3]),
    eq(C.segmentMap(changed.system).get('B').rank, 3),
    eq(C.segmentMap(C.updateSegment(changed, 'B', {rank: 0}).system).get('B').rank, undefined),
    throws(() => C.updateSegment(doc, 'B', {rank: 12}), '깎임 순서'), throws(() => C.updateSegment(doc, 'B', {rank: 1.5}), '깎임 순서'),
    throws(() => C.updateSegment(doc, 'B', {rank: -1}), '깎임 순서'),
    eq(C.segmentMap(C.addSegment(doc, {kind: 'bar', line: [[0, 0], [20, 0]], rank: 4}).system).get('S1').rank, 4),
    eq(C.segmentMap(C.importText(JSON.stringify(C.exportSystem(changed, 'now')), changed).doc.system).get('B').rank, 3),
  );
});
check('점에 닿는 막대는 점에서 물러나고, 가로질러 놓인 막대는 깎지 않습니다', () => {
  const bar = {kind: 'bar', line: [[0, 0], [40, 0]], thickness: 18, rank: 1};
  const dot = {kind: 'dot', at: [44, 0], thickness: 18, rank: 0};
  const [trimmed, none] = C.trimOutlines([bar, dot], 1.5);
  const crossing = {kind: 'bar', line: [[20, -30], [20, 30]], thickness: 6, rank: 2};
  const flat = {kind: 'bar', line: [[0, 0], [40, 0]], thickness: 18, rank: 0};
  return all(
    eq(none, null), eq(Math.max(...trimmed.map(point => point[0])), 44 - 9 - 1.5),
    eq(C.trimOutlines([crossing, flat], 1.5)[0], C.barPolygon(crossing.line, 6)),
    eq(C.trimOutlines([Object.assign({}, crossing, {line: [[38, -20], [38, 20]], rank: 0}), flat], 1.5)[0], C.barPolygon([[38, -20], [38, 20]], 6)),
  );
});
check('끝과 끝이 마주 보는 막대는 가로로 잘리고, 남는 것이 없으면 빈 윤곽입니다', () => {
  const flat = {kind: 'bar', line: [[0, 0], [40, 0]], thickness: 18, rank: 0};
  const follower = {kind: 'bar', line: [[44, 0], [80, 0]], thickness: 18, rank: 1};
  const small = {kind: 'bar', line: [[10, 12], [30, 12]], thickness: 8, rank: 1};
  const second = {kind: 'bar', line: [[20, 5], [60, 25]], thickness: 18, rank: 2};
  const insideTip = {kind: 'bar', line: [[-10, -8], [2, 8]], thickness: 6, rank: 1};
  return all(
    eq(Math.min(...C.trimOutlines([flat, follower], 1.5)[1].map(point => point[0])), 40 + 9 + 1.5),
    eq(C.trimOutlines([flat, insideTip], 1.5)[1], C.barPolygon(insideTip.line, 6)),
    eq(C.trimOutlines([flat, small], 8)[1], []),
    eq(C.trimOutlines([flat, small, Object.assign({}, flat, {line: [[0, 24], [40, 24]]})], 8)[1], []),
    eq(C.trimOutlines([Object.assign({}, flat, {rank: 2}), second], 1.5)[1], C.barPolygon(second.line, 18)), // 순서가 같으면 그대로
  );
});
check('깎고 나면 거의 남지 않는 세그먼트를 알려 줍니다', () => {
  const style = DATA.style, visible = C.frontier(fresh().system, 0, true);
  const moved = C.updateSegment(fresh(), 'G', {rank: 2}); // 가운데 가로가 가운데 세로에 자리를 내주면 가는 조각만 남습니다
  return all(
    eq(typeof style.minKept, 'number'),
    eq(C.wornOut(visible, style.stroke, style.gap, style.minKept, fresh().system), []),
    eq(C.wornOut(visible, style.stroke, 12, style.minKept, fresh().system), ['H', 'J', 'K', 'M']),
    eq(C.wornOut(visible, style.stroke, 20, style.minKept, fresh().system), ['H', 'I', 'J', 'K', 'L', 'M', 'CM']), // 틈이 더 크면 쉼표의 꼬리도 점에 깎여 남지 않습니다
    eq(C.wornOut(C.frontier(fresh().system, 0, false), style.stroke, 12, style.minKept, fresh().system), ['H', 'J', 'K', 'M']),
    eq(C.wornOut(C.frontier(fresh().system, 0, false), style.stroke, 11, style.minKept, fresh().system), []), // 대각선은 가운데 세로와 반씩 나누므로 틈 11까지는 남습니다
    eq(C.wornOut(C.frontier(moved.system, 0, true), style.stroke, style.gap, style.minKept, moved.system), ['G']),
  );
});
check('체계의 이름은 글자 단위로 60자까지입니다', () => {
  const face = String.fromCodePoint(0x1F600);
  return all(
    eq(Array.from(C.setName(fresh(), face.repeat(59) + 'ab').system.name).length, 60),
    eq(C.setName(fresh(), face.repeat(59) + 'ab').system.name, face.repeat(59) + 'a'), // 한 글자가 반으로 잘리지 않습니다
    eq(C.setName(fresh(), 'x'.repeat(61)).system.name.length, 60),
  );
});
check('깎고 남은 넓이는 그 막대의 굵기 배율로 따지고, 점의 순서도 깎기에 쓰입니다', () => {
  const system = segments => C.normalizeSystem({name: '', levels: 1, inset: 10, segments});
  // 굵기 배율 0.5인 막대가 굵은 막대 옆에서 깎입니다: 자기 넓이의 얼마가 남았는지로 따집니다.
  const thin = gapShift => system([
    {id: 'A', kind: 'bar', line: [[10, 80], [90, 80]]},
    {id: 'B', kind: 'bar', line: [[10, 80 + gapShift], [90, 80 + gapShift]], weight: 0.5, rank: 1},
  ]);
  const worn = shift => C.wornOut(C.frontier(thin(shift), 0, true), 18, 5, 0.1);
  // 순서가 2인 점은 순서가 1인 막대를 깎지 않고, 순서가 0인 점은 깎습니다.
  const dotted = rank => system([
    {id: 'X', kind: 'bar', line: [[0, 0], [40, 0]], rank: 1},
    Object.assign({id: 'P', kind: 'dot', at: [44, 0]}, rank ? {rank} : {}),
  ]);
  const cutBy = rank => C.outlinesOf(C.frontier(dotted(rank), 0, true), 18, 1.5).get('X').length;
  // 끝이 평평한 막대는 뾰족한 막대보다 넓이가 작습니다. 남은 넓이는 그 평평한 도형(체계에 적힌 그대로)의 넓이에 견줍니다:
  // y = 90.48에 놓인 평평한 막대는 제 넓이(720)의 10.2%가 남아 닳지 않은 것입니다 — 뾰족한 도형의 넓이(760.5)로 따지면 9.7%입니다.
  const blunt = (flat, y) => system([
    {id: 'A', kind: 'bar', line: [[10, 80], [90, 80]]},
    Object.assign({id: 'B', kind: 'bar', line: [[10, y], [90, y]], weight: 0.5, rank: 1}, flat ? {flat} : {}),
  ]);
  const wornFlat = (flat, y, gap = 5) => C.wornOut(C.frontier(blunt(flat, y), 0, true), 18, gap, 0.1);
  const area = polygon => Math.abs(polygon.reduce((sum, p, i) => sum + p[0] * polygon[(i + 1) % polygon.length][1] - polygon[(i + 1) % polygon.length][0] * p[1], 0)) / 2;
  const left = area(C.outlinesOf(C.frontier(blunt('both', 90.48), 0, true), 18, 5).get('B')); // 평평한 끝이 2.5씩 물러나고, 긴 변 쪽이 깎인 나머지
  // 물러나는 것만으로 남지 않는 막대(양 끝이 평평하고 길이가 틈 이하): 깎이지 않아도 "남지 않음"입니다.
  const stub = length => system([{id: 'S', kind: 'bar', line: [[10, 10], [10 + length, 10]], flat: 'both'}]);
  return all(
    eq(wornFlat('both', 90.48), []), eq(left / 720 >= 0.1 && left / 760.5 < 0.1, true),
    eq(Math.round(left * 1e6) / 1e6, 73.5), // 높이 0.98 × 길이 75(= 80 − 틈)
    eq(wornFlat(undefined, 90.42), ['B']), // 뾰족한 막대: 제 넓이의 9.8%
    eq(wornFlat('both', 90.48, 5.2), ['B']), // 틈이 커지면 더 깎이고, 물러나는 몫도 커집니다
    eq(C.wornOut(C.frontier(stub(4), 0, true), 18, 4, 0.1), ['S']), eq(C.outlinesOf(C.frontier(stub(4), 0, true), 18, 4).get('S'), []),
    eq(C.wornOut(C.frontier(stub(4), 0, true), 18, 1.5, 0.1), []),
    // 얇은 막대(두께 9)는 굵은 막대의 중심선에서 14(= 9 + 틈 5)보다 가까운 부분이 깎입니다.
    eq(worn(18), []), // 겹치지 않습니다
    eq(worn(11), []), // 제 넓이의 16%쯤이 남습니다 (굵은 막대의 넓이로 따지면 10%에 못 미치는 자리)
    eq(worn(10), ['B']), // 5%쯤만 남습니다
    eq([cutBy(0), cutBy(2)], [5, 6]),
  );
});
check('지금의 체계가 처음 체계와 같은지 알 수 있습니다', () => {
  const start = fresh();
  const old = C.normalizeDoc({system: Object.assign({}, DATA.system, {segments: DATA.system.segments.map(seg => {
    if (!['A1', 'A2', 'D1', 'D2'].includes(seg.id)) return seg;
    const made = Object.assign({}, seg); // 앞의 처음 체계: 위 · 아래 가로의 조각이 뾰족하고 떨어져 있었습니다
    delete made.flat;
    made.line = seg.id.endsWith('1') ? [seg.line[0], [seg.line[1][0] - 10, seg.line[1][1]]] : [[seg.line[0][0] + 10, seg.line[0][1]], seg.line[1]];
    return made;
  })}), glyphs: {}});
  const first = fresh().system; // 처음 체계 (읽어 들인 것)
  const same = made => C.sameSystem(made.system, first);
  // 깎임 순서를 모두 0으로: 작업대 안에서는 순서 0을 적지 않으므로, 순서가 하나도 적히지 않은 체계가 됩니다
  const zeroed = start.system.segments.filter(seg => seg.rank).reduce((made, seg) => C.updateSegment(made, seg.id, {rank: 0}), start);
  const ranks = system => Object.fromEntries(system.segments.map(seg => [seg.id, seg.rank || 0]));
  // 옛 순서만 가진 체계: 깎임 순서가 생기기 전의 파일을 읽으면 나오는 순서입니다 (가운데 세로 1 · 대각선 2, 나머지 0)
  const olden = start.system.segments.reduce((made, seg) => C.updateSegment(made, seg.id, {rank: C.LEGACY_RANKS[seg.id] || 0}), start);
  const moved = DATA.system.segments.slice(); // 나뉘지 않은 뿌리 둘(B · C)의 차례만 바꾼 체계
  const [b, c] = ['B', 'C'].map(id => moved.findIndex(seg => seg.id === id));
  [moved[b], moved[c]] = [moved[c], moved[b]];
  const swapped = C.normalizeDoc({system: Object.assign({}, DATA.system, {segments: moved}), glyphs: {}});
  const again = (made, onto) => C.importText(JSON.stringify(C.exportSystem(made, 'now')), onto).doc; // 내보냈다가 다시 불러오기
  return all(
    eq(same(start), true),
    eq(same(C.setName(start, '다른 이름')), true), // 이름은 보지 않습니다
    eq(same(old), false),
    eq(same(C.cut(start, 'B', 0.5, 2)), false),
    eq(same(C.updateSegment(start, 'I', {rank: 2})), false),
    eq(same(C.updateSegment(start, 'B', {flat: 'end'})), false),
    eq(same(C.setInset(start, 8)), false),
    // 하나씩만 다른 체계도 다르다고 합니다
    eq(same(C.updateSegment(start, 'B', {moveBy: [1, 0]})), false), // 막대의 자리
    eq(same(C.updateSegment(start, 'DP', {moveBy: [0, 1]})), false), // 점의 자리
    eq(same(swapped), false), // 적힌 차례 (표의 비트 자리가 달라집니다)
    eq(swapped.system.segments.map(seg => seg.id).sort(), first.segments.map(seg => seg.id).sort()),
    eq(same(C.addLevel(start)), false), // 단계의 수
    eq(same(C.updateSegment(start, 'B', {weight: 1.5})), false),
    eq(same(C.updateSegment(start, 'B', {extra: true})), false),
    eq(same(C.updateSegment(start, 'CM', {extra: false})), false),
    eq(same(C.updateSegment(start, 'A', {split: 1})), false), // 나뉘는 단계
    eq(same(C.updateSegment(start, 'H', {from: 1})), false), // 보이기 시작하는 단계
    // 순서가 모두 0인 체계를 "순서가 생기기 전의 파일"로 다시 읽으면 안 됩니다 (그러면 처음 체계의 순서가 채워져 같다고 나옵니다)
    eq(zeroed.system.segments.some(seg => seg.rank !== undefined), false),
    eq(C.exportSystem(zeroed, 'now').segments.every(seg => seg.rank === 0), true),
    eq(same(zeroed), false),
    // 옛 순서(가운데 세로 1 · 대각선 2)만 가진 체계와 견주면 바로 드러납니다: 다시 읽어 옛 순서를 채우면 둘이 같아져 버립니다.
    eq(ranks(olden.system), Object.assign(ranks(zeroed.system), C.LEGACY_RANKS)),
    eq(C.sameSystem(zeroed.system, olden.system), false),
    eq(C.sameSystem(again(zeroed, start).system, olden.system), false),
    eq(same(again(zeroed, start)), false), // 내보냈다가 다시 불러와도 다릅니다
    eq(same(again(start, zeroed)), true),
    // 처음 체계로 되돌리면 글리프는 남고 체계는 같아집니다
    eq(same(C.normalizeDoc({system: DATA.system, glyphs: C.toggle(old, A, 'A1', 'any').glyphs, bare: {}})), true),
  );
});
check('반씩 나누는 상대: 깎임 순서와 무관하게, 겹치는 자리를 둘 사이에서 가릅니다', () => {
  const start = fresh(), stroke = DATA.style.stroke, gap = DATA.style.gap;
  const halfOf = (doc, id) => C.segmentMap(doc.system).get(id).half;
  const drawn = (doc, level, id) => C.outlinesOf(C.frontier(doc.system, level, true), stroke, gap, doc.system).get(id);
  const area = polygon => Math.abs(polygon.reduce((sum, p, i) => sum + p[0] * polygon[(i + 1) % polygon.length][1] - polygon[(i + 1) % polygon.length][0] * p[1], 0)) / 2;
  const plain = ['H', 'J', 'K', 'M'].reduce((made, id) => C.updateSegment(made, id, {half: []}), start); // 반씩 나누지 않는 체계(깎임 순서대로만)
  const pairs = (doc, level, withSystem) => {
    const visible = C.frontier(doc.system, level, false);
    return Object.fromEntries(C.halfIndices(visible, withSystem ? doc.system : undefined).map((list, index) => [visible[index].id, list.map(other => visible[other].id)]).filter(([, list]) => list.length));
  };
  const cutH = C.cut(C.setInset(start, 4), 'H', 0.5, 2), cutI = C.cut(C.setInset(start, 4), 'I', 0.5, 2);
  const raw = change => Object.assign(C.exportSystem(start, 'now'), {segments: C.exportSystem(start, 'now').segments.map(seg => (seg.id === 'H' ? Object.assign({}, seg, change) : seg))});
  return all(
    // 처음 체계: 대각선마다 가운데 세로를 상대로 적어 두었습니다. 쌍은 한쪽에만 적어도 양쪽에서 찾아집니다.
    eq(['H', 'J', 'K', 'M'].map(id => halfOf(start, id)), [['I'], ['I'], ['L'], ['L']]), eq([halfOf(start, 'I'), halfOf(start, 'A')], [undefined, undefined]),
    eq(pairs(start, 0, true), {H: ['I'], I: ['H', 'J'], J: ['I'], K: ['L'], L: ['K', 'M'], M: ['L']}),
    // 반씩 나누면 대각선은 덜 깎이고, 가운데 세로가 그만큼 내줍니다. 적지 않으면 깎임 순서대로(가운데 세로는 그대로)입니다.
    eq(halfOf(plain, 'H'), undefined), // 빈 목록을 주면 항목이 없어집니다
    eq(area(drawn(start, 0, 'H')) > area(drawn(plain, 0, 'H')) * 1.1, true), eq(area(drawn(start, 0, 'I')) < area(drawn(plain, 0, 'I')), true),
    eq([drawn(plain, 2, 'I').length, drawn(start, 2, 'I').length], [6, 8]), // 16세그먼트 단계: 육각형 그대로 / 양옆이 비스듬히 빠진 팔각형
    eq(C.sameSystem(plain.system, start.system), false),
    // 내보낼 때는 적은 세그먼트에만 적고, 다시 읽으면 그대로입니다.
    eq(C.exportSystem(start, 'now').segments.filter(seg => seg.half !== undefined).map(seg => [seg.id, seg.half]), [['H', ['I']], ['J', ['I']], ['K', ['L']], ['M', ['L']]]),
    eq(C.importText(JSON.stringify(C.exportSystem(start, 'now')), plain).doc.system, start.system),
    eq(C.storedDoc(start).system.segments.find(seg => seg.id === 'K').half, ['L']),
    // 조각에도 걸립니다: 대각선을 자르면 그 조각들이, 가운데 세로를 자르면 그 조각들이 상대가 됩니다(어미까지 따라가 찾습니다).
    eq(pairs(cutH, 2, true).I, ['H1', 'H2', 'J']), eq([pairs(cutH, 2, true).H1, pairs(cutH, 2, true).H2], [['I'], ['I']]),
    eq(pairs(cutI, 2, true).H, ['I1', 'I2']), eq(pairs(cutI, 2, true).I2, ['H', 'J']),
    eq(pairs(cutI, 2, false).H, undefined), // 체계를 주지 않으면 이름 그대로만 봅니다(조각 I1 · I2는 "I"가 아닙니다)
    eq(pairs(cutI, 0, true), pairs(start, 0, true)), // 자르기 전의 단계에서는 그대로
    // 닳은 세그먼트를 따질 때도 어미까지 따라가 쌍을 찾습니다: 가운데 세로를 자른 체계에서, 틈이 10이어도 대각선은 그 조각과 반씩 나눠 남습니다.
    eq(C.wornOut(C.frontier(cutI.system, 2, false), stroke, 10, DATA.style.minKept, cutI.system), []),
    eq(C.wornOut(C.frontier(cutI.system, 2, false), stroke, 10, DATA.style.minKept), ['H', 'J']), // (체계를 주지 않으면 조각을 상대로 보지 못합니다)
    // 쌍은 막대끼리만입니다. (검사를 거치지 않은 세그먼트를 직접 넣어 봅니다 — 검사는 점을 가리키는 이름과 점에 적은 이름을 받지 않습니다.)
    eq(C.halfIndices([
      {id: 'X', kind: 'bar', line: [[0, 0], [40, 0]], half: ['P', 'Y']}, {id: 'P', kind: 'dot', at: [20, 0], half: ['Y']}, {id: 'Y', kind: 'bar', line: [[0, 9], [40, 30]]},
    ]), [[2], [], [0]]),
    eq(area(drawn(cutH, 2, 'H2')) < area(C.barPolygon(C.segmentMap(cutH.system).get('H2').line, stroke)), true),
    // 가운데 세로는 대각선을 자르기 전과 같은 모양입니다(조각의 끝점을 소수 둘째 자리로 맞추므로 0.05 안에서).
    eq(drawn(cutH, 2, 'I').length, drawn(start, 2, 'I').length),
    eq(drawn(cutH, 2, 'I').every((point, index) => Math.hypot(point[0] - drawn(start, 2, 'I')[index][0], point[1] - drawn(start, 2, 'I')[index][1]) < 0.05), true),
    // 이름을 바꾸면 따라오고, 지우거나 점으로 바꾸면 그 세그먼트를 가리키던 것이 없어집니다.
    eq(halfOf(C.renameSegment(start, 'I', 'IX'), 'H'), ['IX']), eq(halfOf(C.renameSegment(start, 'H', 'HX'), 'HX'), ['I']),
    eq(['K', 'M'].map(id => halfOf(C.removeSegment(start, 'L'), id)), [undefined, undefined]),
    eq(['H', 'J'].map(id => halfOf(C.toDot(start, 'I'), id)), [undefined, undefined]), eq(halfOf(C.toDot(start, 'H'), 'H'), undefined),
    eq(halfOf(C.unsplit(C.updateSegment(cutI, 'H', {half: ['I1']}), 'I', 'any'), 'H'), undefined), // 조각을 없애면 그 조각을 가리키던 것도
    eq(halfOf(C.updateSegment(start, 'B', {half: ['J', 'H']}), 'B'), ['J', 'H']),
    // 고칠 때는 잘못 적은 이름을 조용히 버리지 않고 알려 줍니다.
    throws(() => C.updateSegment(start, 'H', {half: ['ZZ']}), '이 체계의 막대가 아닙니다'),
    throws(() => C.updateSegment(start, 'H', {half: ['DP']}), '이 체계의 막대가 아닙니다'),
    throws(() => C.updateSegment(start, 'H', {half: ['H']}), '자기 자신'),
    throws(() => C.updateSegment(start, 'A', {half: ['A1']}), '자기 자신'), throws(() => C.updateSegment(start, 'A1', {half: ['A']}), '자기 자신'),
    throws(() => C.updateSegment(start, 'H', {half: ['I', 'I']}), '겹쳐 적었습니다'),
    throws(() => C.updateSegment(start, 'H', {half: ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'I', 'J']}), '개까지입니다'),
    throws(() => C.updateSegment(start, 'H', {half: 'I'}), '이름의 목록'),
    throws(() => C.updateSegment(start, 'DP', {half: ['I']}), '막대가 아닙니다'),
    // 불러올 때는 다듬어 받습니다: 없는 이름 · 점 · 자기 자신 · 겹쳐 적은 이름을 빼고, 남는 것이 없으면 항목을 지웁니다.
    eq(C.segmentMap(C.normalizeSystem(raw({half: ['I', 'ZZ', 'DP', 'H', 'I', 'F']}))).get('H').half, ['I', 'F']),
    eq(C.segmentMap(C.normalizeSystem(raw({half: ['ZZ']}))).get('H').half, undefined),
    eq(C.segmentMap(C.normalizeSystem(raw({half: null}))).get('H').half, undefined),
    throws(() => C.normalizeSystem(raw({half: 'I'})), '반씩 나누는 상대'), // 목록의 꼴이 아니면 받지 않습니다
    throws(() => C.checkSystem(Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === 'H' ? Object.assign({}, seg, {half: []}) : seg))})), '반씩 나누는 상대'),
    throws(() => C.checkSystem(Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === 'DP' ? Object.assign({}, seg, {half: ['I']}) : seg))})), '반씩 나누는 상대'),
    throws(() => C.checkSystem(Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === 'A1' ? Object.assign({}, seg, {half: ['A']}) : seg))})), '자기 자신'),
    // 검사는 다듬지 않습니다: 없는 세그먼트나 점을 가리키면 받지 않습니다(불러올 때와 고칠 때는 그 전에 다듬거나 알려 줍니다).
    throws(() => C.checkSystem(Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === 'H' ? Object.assign({}, seg, {half: ['ZZ']}) : seg))})), '이 체계의 막대가 아닙니다'),
    throws(() => C.checkSystem(Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === 'H' ? Object.assign({}, seg, {half: ['I', 'DP']}) : seg))})), '이 체계의 막대가 아닙니다'),
    throws(() => C.checkSystem(Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === 'H' ? Object.assign({}, seg, {half: ['I', 'I']}) : seg))})), '반씩 나누는 상대'),
  );
});
check('반씩 나누는 상대의 경계: 여덟까지 · 제 조각은 안 됨 · 긴 목록은 다듬기 전에 거절', () => {
  const start = fresh();
  const withHalf = (id, half) => Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === id ? Object.assign({}, seg, {half}) : seg))});
  const eight = ['I', 'A', 'B', 'C', 'D', 'E', 'F', 'G'];
  const raw = (id, half) => ({name: 'x', levels: start.system.levels, segments: start.system.segments.map(seg => (seg.id === id ? Object.assign({}, seg, {half}) : seg))});
  // 다듬기는 목록을 한 번만 훑습니다: 긴 목록이어도 곧 끝납니다(예전에는 겹친 이름을 찾느라 목록 길이의 제곱만큼 걸렸습니다).
  const many = Array.from({length: 47}, (_, n) => 'N' + n); // 둘씩 적어도 세그먼트의 수(96)를 넘지 않게
  const began = Date.now();
  const tidied = C.segmentMap(C.normalizeSystem(raw('H', [...many, ...many, 'I']))).get('H').half;
  const spent = Date.now() - began;
  return all(
    eq((C.checkSystem(withHalf('H', eight)), 'ok'), 'ok'), // 여덟은 받습니다(오류가 나면 이 검사가 실패합니다)
    eq(C.segmentMap(C.updateSegment(start, 'H', {half: eight}).system).get('H').half, eight),
    throws(() => C.checkSystem(withHalf('H', [...eight, 'J'])), '8개까지'),
    throws(() => C.checkSystem(withHalf('A', ['A1'])), '자기 자신'), // 어미가 제 조각을 적음
    eq(C.segmentMap(C.normalizeSystem(raw('A', ['A2']))).get('A').half, undefined), // 불러올 때는 다듬어 뺍니다
    eq(C.segmentMap(C.normalizeSystem(raw('A1', ['A2']))).get('A1').half, ['A2']), // 형제 조각은 됩니다
    eq(tidied, ['I']), eq(spent < 1000, true),
    throws(() => C.normalizeSystem(raw('H', Array.from({length: 97}, (_, n) => 'N' + n))), '너무 깁니다'),
    throws(() => C.importText(JSON.stringify(Object.assign({format: C.SYSTEM_FORMAT}, raw('H', Array.from({length: 60000}, (_, n) => 'N' + n)))), start), '너무 깁니다'),
  );
});
check('자르는 선과 겨누는 점: 내보내기 · 불러오기 · 옮기기 · 검사', () => {
  const start = C.normalizeDoc({system: DATA.variants.jail, glyphs: {}}), get = (doc, id) => C.segmentMap(doc.system).get(id);
  const again = C.importText(JSON.stringify(C.exportSystem(start, 'now')), fresh()).doc;
  const wrong = (id, patch) => Object.assign({}, start.system, {segments: start.system.segments.map(seg => (seg.id === id ? Object.assign({}, seg, patch) : seg))});
  const moved = C.updateSegment(C.updateSegment(start, 'CM', {moveBy: [1, 2]}), 'G', {moveBy: [0, 1]});
  return all(
    eq(C.sameSystem(again.system, start.system), true), eq(C.sameSystem(start.system, fresh().system), false),
    eq([get(again, 'G1').aim, get(again, 'G2').aim, get(again, 'CM').slice], [[48, 86], [52, 86], [[106.06, 169.24], [101.36, 199.01]]]),
    eq(C.storedDoc(start).system.segments.find(seg => seg.id === 'CM').slice, get(start, 'CM').slice),
    eq([get(moved, 'CM').slice, get(moved, 'G1').aim], [[[107.06, 171.24], [102.36, 201.01]], [48, 87]]),
    eq([get(C.toDot(start, 'CM'), 'CM').slice, get(C.toDot(start, 'G1'), 'G1').aim], [undefined, undefined]),
    eq(get(C.cut(C.setInset(start, 1), 'CM', 0.5, 2), 'CM1').slice, get(start, 'CM').slice),
    // 자르거나 점을 떼어 내도 조각이 자르는 선과 겨누는 점을 물려받습니다(점은 갖지 않습니다).
    eq(C.childrenOf(C.cut(start, 'G1', 0.3, 2, 'flat').system, 'G1').map(seg => seg.aim), [[48, 86], [48, 86]]),
    eq(C.childrenOf(C.carve(C.setInset(start, 0), 'CM', 0.3, 2, 8).system, 'CM').map(seg => [seg.kind, seg.slice]),
      [['bar', get(start, 'CM').slice], ['dot', undefined], ['bar', get(start, 'CM').slice]]),
    // 끝점을 고쳐 옮긴 것은 통째로 옮긴 것과 같습니다: 조각의 겨누는 점도, 자기의 자르는 선도 따라옵니다.
    eq(C.updateSegment(start, 'G', {line: get(start, 'G').line.map(p => [p[0], p[1] + 10])}).system, C.updateSegment(start, 'G', {moveBy: [0, 10]}).system),
    // 90도 돌리면 겨누는 점도 막대를 따라 돕니다: 조각이 있는 막대, 조각이 없는 막대.
    eq(['G1', 'G2'].map(id => get(C.updateSegment(start, 'G', {line: [[50, 58], [50, 114]]}), id).aim), [[50, 84], [50, 88]]),
    eq(get(C.updateSegment(start, 'G1', {line: [[22, 86], [22, 114]]}), 'G1').aim, [22, 112]),
    (() => { // 자르는 선: 자른 꼬리를 돌리면 어미와 조각의 자르는 선이 함께 돕니다
      const parts = C.cut(C.setInset(start, 1), 'CM', 0.5, 2), [s, e] = get(parts, 'CM').line;
      const turn = p => [s[0] - (p[1] - s[1]), s[1] + (p[0] - s[0])];
      const turned = C.updateSegment(parts, 'CM', {line: [s, turn(e)]}), want = get(parts, 'CM').slice.map(turn).flat();
      return ['CM', 'CM1', 'CM2'].every(id => get(turned, id).slice.flat().every((value, index) => Math.abs(value - want[index]) < 0.02)) || '자르는 선이 돌지 않았습니다';
    })(),
    eq(C.updateSegment(start, 'CM', {line: get(start, 'CM').line.map(p => [p[0] + 3, p[1]])}).system, C.updateSegment(start, 'CM', {moveBy: [3, 0]}).system),
    throws(() => C.checkSystem(wrong('DP', {slice: [[0, 0], [0, 9]]})), '자르는 선'), throws(() => C.checkSystem(wrong('A', {slice: [[0, 0], [0, 1]]})), '자르는 선'),
    throws(() => C.normalizeSystem(wrong('A', {slice: 'x'})), '자르는 선'), throws(() => C.checkSystem(wrong('A', {slice: [[0, 0], [0, 9], [5, 5]]})), '자르는 선'), throws(() => C.checkSystem(wrong('DP', {aim: [1, 1]})), '겨누는 점'),
    throws(() => C.normalizeSystem(wrong('A', {aim: [1]})), '겨누는 점'),
  );
});
check('남는 것은 적힌 그대로의 도형에 대어 잽니다(물러난 도형이 아니라)', () => {
  // 평평한 두 끝이 물러나면 물러난 도형의 거의 다가 남지만, 적힌 도형에 대면 7.5%만 남습니다 — 남지 않은 것입니다.
  const stub = [{id: 'S', kind: 'bar', line: [[0, 0], [2, 0]], flat: 'both'}];
  return all(eq(C.wornOut(stub, 18, 1.85, 0.1), ['S']), eq(C.wornOut(stub, 18, 0, 0.1), []));
});
check('점도 깎임 순서를 가지고, 고칠 수 있습니다', () => {
  let doc = C.toDot(fresh(), 'H'); // 대각선(순서 3)을 점으로 바꾸면 순서를 그대로 가집니다
  const kept = C.segmentMap(doc.system).get('H').rank;
  doc = C.updateSegment(doc, 'H', {rank: 0});
  return all(
    eq(kept, 3), eq(C.segmentMap(doc.system).get('H').rank, undefined),
    eq(C.segmentMap(C.updateSegment(doc, 'DP', {rank: 3}).system).get('DP').rank, 3),
  );
});
check('추가 묶음을 껐을 때의 모양을 글자마다 따로 정할 수 있습니다', () => {
  let doc = C.setGlyph(fresh(), DOT, ['DP']);
  doc = C.setGlyph(doc, A, ['A1', 'A2', 'B', 'DP']);
  const off = mode(2, false), on = mode(2, true);
  let own = C.setBare(doc, DOT, ['F', 'C']); // 지어낸 모양
  own = C.setBare(own, A, []); // 빈 모양: 아무것도 켜지 않음
  return all(
    eq(C.shownIds(doc, DOT, off), []), eq(C.shownIds(doc, A, off), ['A1', 'A2', 'B']), // 따로 정하지 않으면 추가 묶음만 빠집니다
    eq(C.hasBare(doc, DOT), false), eq(C.hasBare(own, DOT), true),
    eq(C.shownIds(own, DOT, off), ['C', 'F']), eq(C.shownIds(own, DOT, mode(0, false)), ['C', 'F']),
    eq(C.shownIds(own, DOT, on), ['DP']), // 추가 묶음을 켜면 보통의 모양입니다
    eq(C.shownIds(own, A, off), []), eq(C.shownIds(own, A, on), ['A1', 'A2', 'B', 'DP']),
    eq(Array.from(C.litFor(own, DOT, off)), ['C', 'F']), eq(Array.from(C.litFor(own, DOT, on)), ['DP']),
    eq(C.setBare(doc, DOT, ['F', 'DP', 'CM']).bare[DOT], ['F']), // 추가 묶음의 조각은 이 모양에 들어가지 않습니다
    // 고치기: 따로 정한 모양을 고칠 때는 그 모양만 바뀝니다
    eq(C.toggle(own, DOT, 'G', 'any', true).bare[DOT], ['C', 'F', 'G1', 'G2']),
    eq(C.toggle(own, DOT, 'G', 'any', true).glyphs[DOT], ['DP']),
    eq(C.toggle(own, DOT, 'C', 'any', true).bare[DOT], ['F']),
    eq(C.toggle(own, DOT, 'G', 'any', false).glyphs[DOT], ['G1', 'G2', 'DP']),
    eq(C.toggle(own, DOT, 'G', 'any', false).bare[DOT], ['C', 'F']),
    // 추가 묶음을 쓰는 글자를 추가 묶음을 끈 채로 고치면, 저절로 따로 정하기 시작합니다(보통의 모양은 그대로).
    eq(C.editsBare(doc, DOT), true), eq(C.editsBare(doc, A), true),
    eq(C.toggle(doc, DOT, 'G', 'any', true).bare[DOT], ['G1', 'G2']), eq(C.toggle(doc, DOT, 'G', 'any', true).glyphs[DOT], ['DP']),
    eq(C.toggle(doc, A, 'B', 'any', true).bare[A], ['A1', 'A2']), eq(C.toggle(doc, A, 'B', 'any', true).glyphs[A], ['A1', 'A2', 'B', 'DP']),
    eq(C.bareShape(doc, A), ['A1', 'A2', 'B']), eq(C.bareShape(own, DOT), ['C', 'F']),
    // 추가 묶음을 켠 채로 고치면 보통의 모양이 바뀌고, 따로 정하기는 시작되지 않습니다.
    eq(C.toggle(doc, DOT, 'G', 'any', false).glyphs[DOT], ['G1', 'G2', 'DP']), eq(C.hasBare(C.toggle(doc, DOT, 'G', 'any', false), DOT), false),
    // 추가 묶음을 쓰지 않는 글자는 두 모양이 같으므로, 어느 쪽에서 고치든 보통의 모양이 바뀝니다.
    eq(C.editsBare(C.setGlyph(doc, B, ['B', 'C']), B), false),
    eq(C.toggle(C.setGlyph(doc, B, ['B', 'C']), B, 'G', 'any', true).glyphs[B], ['B', 'C', 'G1', 'G2']),
    eq(C.hasBare(C.toggle(C.setGlyph(doc, B, ['B', 'C']), B, 'G', 'any', true), B), false),
    // 없애기 · 모양을 정하지 않은 글자 · 보통의 모양을 지운 글자
    eq(C.hasBare(C.setBare(own, DOT, null), DOT), false),
    throws(() => C.setBare(doc, B, ['F']), '먼저'),
    eq(C.hasBare(C.setGlyph(own, DOT, []), DOT), false),
  );
});
check('세그먼트 체계를 고치면 따로 정한 모양도 따라옵니다', () => {
  const doc = C.setBare(C.setGlyph(C.setInset(fresh(), 4), DOT, ['DP']), DOT, ['F', 'H', 'C']);
  const cut = C.cut(doc, 'F', 0.5, 2);
  const half = C.toggle(cut, DOT, 'F1', 'any', true); // 조각 하나를 꺼서 일부만 켜진 상태
  const adopted = C.adopt(C.addSegment(doc, {kind: 'dot', at: [12, 49]}), 'P1', 'F', 2);
  return all(
    eq(cut.bare[DOT], ['C', 'F1', 'F2', 'H']), // 자르면 두 조각이 켜집니다
    eq(half.bare[DOT], ['C', 'F2', 'H']),
    eq(C.unsplit(half, 'F', 'any').bare[DOT], ['C', 'F', 'H']), eq(C.unsplit(half, 'F', 'all').bare[DOT], ['C', 'H']),
    eq(C.unsplit(half, 'F', 'all').glyphs[DOT], ['DP']),
    eq(C.renameSegment(doc, 'H', 'HX').bare[DOT], ['C', 'F', 'HX']),
    eq(C.removeSegment(doc, 'C').bare[DOT], ['F', 'H']),
    eq(C.updateSegment(doc, 'C', {extra: true}).bare[DOT], ['F', 'H']), // 추가 묶음으로 옮긴 세그먼트는 이 모양에서 빠집니다
    eq(adopted.bare[DOT], ['C', 'P1', 'H']), // 온전히 켜져 있던 세그먼트에 넣은 조각은 켜집니다
    eq(C.addLevel(doc).bare[DOT], ['C', 'F', 'H']),
    eq(C.removeLevel(cut, 2, 'any').bare[DOT], ['C', 'F', 'H']),
  );
});
check('따로 정한 모양은 내보내기 · 불러오기 · 저장 · 점검 · 미리보기에 들어갑니다', () => {
  let doc = C.setBare(C.setGlyph(fresh(), DOT, ['DP']), DOT, ['F', 'C']);
  doc = C.setBare(C.setGlyph(doc, A, ['A1', 'DP']), A, []);
  const file = C.exportGlyphs(doc, 'any', 'now');
  const item = code => file.glyphs.find(glyph => glyph.code === code);
  const row = (level, extra, code) => file.tables.find(table => table.level === level && table.extra === extra).glyphs.find(glyph => glyph.code === code).segments;
  return all(
    eq(item(DOT).noExtra, ['C', 'F']), eq(item(A).noExtra, []), eq(item(DOT).atoms, ['DP']),
    eq('noExtra' in C.exportGlyphs(C.setGlyph(fresh(), DOT, ['DP']), 'any', 'now').glyphs[0], false), // 따로 정하지 않은 글자에는 적지 않습니다
    eq(row(2, false, DOT), ['C', 'F']), eq(row(2, true, DOT), ['DP']), eq(row(0, false, DOT), ['C', 'F']), eq(row(2, false, A), []),
    eq(C.importText(JSON.stringify(file), fresh()).doc, doc),
    eq(C.normalizeDoc(JSON.parse(JSON.stringify(C.storedDoc(doc)))), doc),
    eq(C.importText(JSON.stringify(C.exportSystem(doc, 'now')), doc).doc, doc), // 체계만 든 파일을 불러와도 그대로입니다
    eq(C.review(doc, mode(2, false), null).bare, [DOT, A]),
    eq(C.review(doc, mode(2, false), null).emptyHere, [A]), eq(C.review(doc, mode(2, true), null).emptyHere, []),
    // 추가 묶음을 끈 미리보기: 마침표는 따로 정한 모양으로 제 칸을 가집니다
    eq(C.layout(doc, 'A.', mode(2, false), true, null).map(cell => [cell.type, cell.ids]), [['ascii', []], ['ascii', ['C', 'F']]]),
    eq(C.layout(C.setGlyph(doc, B, ['B']), 'B.', mode(2, true), true, null).map(cell => [cell.type, cell.marks]), [['ascii', ['DP']]]),
    // 모르는 조각 · 모양을 정하지 않은 글자의 것은 받아들일 때 버립니다
    eq(C.normalizeDoc({system: DATA.system, glyphs: [{code: DOT, atoms: ['DP'], noExtra: ['F', 'ZZ', 7]}, {code: B, noExtra: ['F']}]}).bare, {[DOT]: ['F']}),
  );
});
// 깎임 순서가 생기기 전의 파일처럼: 세그먼트 어디에도 rank가 없는 체계
function withoutRanks(system) {
  const raw = C.clone(system);
  for (const seg of raw.segments) delete seg.rank;
  return raw;
}
const ranksOf = system => Object.fromEntries(system.segments.map(seg => [seg.id, seg.rank || 0]));
check('깎임 순서가 없던 때의 파일은 처음 체계의 순서로 읽고, 내보낼 때는 순서를 언제나 적습니다', () => {
  const body = C.exportSystem(fresh(), 'now');
  const zeroed = fresh().system.segments.reduce((doc, seg) => (seg.rank ? C.updateSegment(doc, seg.id, {rank: 0}) : doc), fresh());
  const again = C.importText(JSON.stringify(C.exportSystem(zeroed, 'now')), zeroed).doc; // 모두 0으로 고친 체계: 0이 적혀 있으므로 그대로
  const cutH = C.cut(C.setInset(fresh(), 4), 'H', 0.5, 2);
  const old = C.normalizeSystem(withoutRanks(C.exportSystem(cutH, 'now')));
  const stored = JSON.parse(JSON.stringify(C.storedDoc(zeroed)));
  return all(
    eq(body.segments.every(seg => Number.isInteger(seg.rank)), true),
    // 옛 파일의 순서는 그때의 처음 체계의 것입니다: 가운데 세로 1 · 대각선 2, 막대에만, 조각은 뿌리를 따릅니다.
    // (지금의 처음 체계와 꼭 같지는 않습니다 — 쉼표의 꼬리는 그때 순서가 없었습니다.)
    eq(ranksOf(C.normalizeSystem(withoutRanks(body))), Object.fromEntries(fresh().system.segments.map(seg =>
      [seg.id, seg.kind === 'bar' ? (C.LEGACY_RANKS[C.rootOf(fresh().system, seg.id).id] || 0) : 0]))),
    eq(withoutRanks(C.exportSystem({system: C.normalizeSystem(withoutRanks(body)), glyphs: {}}, 'now')), withoutRanks(body)), // 순서 말고는 그대로입니다
    eq(ranksOf(C.normalizeSystem(withoutRanks(body))).CM, 0), eq(ranksOf(fresh().system).CM, 1),
    eq(Object.values(ranksOf(again.system)).every(rank => rank === 0), true),
    eq(Object.values(ranksOf(C.normalizeDoc(stored).system)).every(rank => rank === 0), true), // 저장해 둔 상태도 같습니다
    eq(C.normalizeDoc(JSON.parse(JSON.stringify(C.storedDoc(cutH)))), cutH),
    eq([old.segments.find(seg => seg.id === 'H1').rank, old.segments.find(seg => seg.id === 'H2').rank], [2, 2]), // 조각은 뿌리를 따릅니다
    eq(C.normalizeSystem(Object.assign(withoutRanks(body), {segments: withoutRanks(body).segments.map((seg, index) => (index ? seg : Object.assign({rank: 0}, seg)))})).segments.some(seg => seg.rank), false),
  );
});

// ---------- 테스트(Python)가 맞춰 볼 것들 ----------
const system = fresh().system;
const syllables = [];
for (let code = 0xAC00; code <= 0xD7A3; code++) syllables.push(C.hangulKeys(String.fromCharCode(code), DATA.hangul.jamo).join(''));
const facts = {
  data: DATA,
  // 한글의 13개 세그먼트를 함께 그릴 때의 윤곽 (겹치는 쪽을 깎은 것)
  polygons: Object.fromEntries(C.outlinesOf(Array.from(DATA.hangul.bits).map(letter => C.segmentMap(system).get(letter)), DATA.style.stroke, DATA.style.gap, system)),
  // 체계를 고치고 글리프를 몇 개 정한 뒤 내보낸 것 (Python의 segsystem이 읽어 표를 다시 계산해 봅니다)
  export: (() => {
    let doc = C.cut(C.setInset(fresh(), 3), 'B', 0.4, 2);
    doc = C.carve(doc, 'L', 0.5, 1, DATA.style.stroke);
    doc = C.addSegment(doc, {kind: 'dot', at: [50, 5], from: 1});
    doc = C.adopt(doc, 'P1', 'A', 2);
    doc = C.addSegment(doc, {kind: 'bar', line: [[100, 20], [110, 40]], extra: true, weight: 0.5, rank: 3});
    let seed = 7;
    const next = n => { seed = (seed * 1103515245 + 12345) % 2147483648; return Math.floor(seed / 65536) % n; }; // 윗자리를 씁니다
    for (let step = 0; step < 160; step++) {
      const level = next(doc.system.levels), visible = C.frontier(doc.system, level, true);
      doc = C.toggle(doc, 0x21 + next(40), visible[next(visible.length)].id, 'any');
    }
    // 추가 묶음을 껐을 때의 모양을 따로 정한 글자 셋 (지어낸 모양: 조각 하나 · 빈 모양 · 조각 여럿)
    const plain = C.atomsOf(doc.system).filter(id => !C.rootOf(doc.system, id).extra);
    const defined = Object.keys(doc.glyphs).map(Number);
    doc = C.setBare(doc, defined[0], [plain[0]]);
    doc = C.setBare(doc, defined[1], []);
    doc = C.setBare(doc, defined[2], plain.slice(3, 8));
    return C.exportGlyphs(doc, 'all', '2026-01-02T03:04:05.000Z');
  })(),
  trim: (() => {
    const shapes = [
      ...C.frontier(system, 2, true).map(seg => Object.assign(
        {kind: seg.kind, line: seg.line, at: seg.at, thickness: DATA.style.stroke * (seg.weight || 1), rank: seg.rank || 0},
        seg.flat ? {flat: C.flatEnds(seg.flat)} : {})), // 평평한 끝은 [첫 끝, 둘째 끝]으로 넘깁니다 (Python이 읽는 꼴)
      {kind: 'bar', line: [[30, 40], [70, 130]], thickness: 7.5, rank: 3},
      {kind: 'dot', at: [50, 86], thickness: 12, rank: 0},
      {kind: 'bar', line: [[10, 86], [90, 86.5]], thickness: 5, rank: 4},
    ];
    return {shapes, gap: 2.25, outlines: C.trimOutlines(shapes, 2.25)};
  })(),
  // 미리보기가 문장을 칸으로 푸는 규칙 — 마침표 · 쉼표가 앞 칸에 붙는지 (폰트가 같은 규칙으로 풀어야 합니다)
  attach: (() => {
    return (INPUT.attach || []).map(set => {
      const doc = set.glyphs.reduce((made, item) => C.setGlyph(made, item.code, item.atoms), fresh());
      const mode = {level: set.level === undefined || set.level === null ? doc.system.levels - 1 : set.level, extra: set.extra !== false, rule: 'any'};
      return set.texts.map(text => C.layout(doc, text, mode, true, DATA.hangul)
        .map(cell => [cell.type, cell.type === 'hangul' ? cell.key : (cell.code === undefined ? null : cell.code), cell.marks]));
    });
  })(),
  // 체계의 이름을 자르는 자리 (Python과 같아야 합니다: 글자 단위로 60자)
  names: ['x'.repeat(61), String.fromCodePoint(0x1F600).repeat(59) + 'ab', 'a' + String.fromCodePoint(0x1F600).repeat(30), '짧은 이름']
    .map(name => ({name, kept: C.normalizeSystem(Object.assign(C.exportSystem(fresh(), 'now'), {name})).name})),
  // 깎임 순서가 없던 때의 파일을 읽으면 (Python의 판독 모듈이 같은 순서를 줘야 합니다)
  legacyRanks: C.LEGACY_RANKS,
  legacy: (() => {
    const cases = [];
    const add = (label, raw) => cases.push({label, raw, ranks: ranksOf(C.normalizeSystem(raw))});
    add('처음 체계', withoutRanks(C.exportSystem(fresh(), 'now')));
    let doc = C.cut(C.setInset(fresh(), 4), 'H', 0.5, 2);
    doc = C.carve(doc, 'L', 0.5, 1, DATA.style.stroke);
    doc = C.toDot(doc, 'K');
    doc = C.addSegment(doc, {kind: 'bar', line: [[100, 20], [110, 40]]});
    add('자르고 · 점으로 떼고 · 점으로 바꾸고 · 새로 놓은 체계', withoutRanks(C.exportSystem(doc, 'now')));
    const some = withoutRanks(C.exportSystem(fresh(), 'now'));
    some.segments[2].rank = 0;
    add('한 군데에 0이 적힌 체계', some);
    const marked = withoutRanks(C.exportSystem(fresh(), 'now'));
    marked.segments[0].rank = 3;
    add('한 군데에만 순서가 적힌 체계', marked);
    return cases;
  })(),
  // 깎기 계산의 갈림길마다 (테스트가 넘겨준 경우들)
  trimCases: TRIM_CASES.map(item => C.trimOutlines(item.shapes, item.gap)),
  // 처음 체계의 단계마다(추가 묶음 포함), 보이는 세그먼트의 이름과 깎은 윤곽 — 폰트가 같은 파일을 읽어 같은 도형을 내야 합니다
  levels: [0, 1, 2].map(level => Array.from(C.outlinesOf(C.frontier(system, level, true), DATA.style.stroke, DATA.style.gap, system))),
  // 미리보기가 빈 칸으로 보는 글자들과, 칸을 만들지 않는 글자들
  blanks: Array.from({length: 0x10000}, (_, code) => code).filter(code => code !== 0x0A && (code < 0xD800 || code > 0xDFFF))
    .map(code => [code, C.layout(fresh(), String.fromCharCode(code), {level: 2, extra: true, rule: 'any'}, true, DATA.hangul)])
    .filter(([, cells]) => !cells.length || cells[0].type === 'blank').map(([code, cells]) => [code, cells.length]),
  // 변형마다의 처음 체계에서도 같은 것
  variants: Object.fromEntries(Object.entries(DATA.variants).map(([name, raw]) => {
    const own = C.normalizeSystem(raw);
    return [name, [0, 1, 2].map(level => Array.from(C.outlinesOf(C.frontier(own, level, true), DATA.style.stroke, DATA.style.gap, own)))];
  })),
  // 반씩 나누는 쌍을 어미까지 따라가 찾는 일: 대각선과 가운데 세로를 자르고, 바깥 세로 하나에도 상대를 적은 체계에서
  // (Python의 판독 모듈이 같은 쌍을 찾고, 같은 윤곽을 내야 합니다)
  halves: (() => {
    let doc = C.cut(C.setInset(fresh(), 4), 'H', 0.5, 2);
    doc = C.cut(doc, 'I', 0.5, 2);
    doc = C.updateSegment(doc, 'B', {half: ['J', 'A']});
    return {
      system: C.exportSystem(doc, 'now'),
      levels: [0, 1, 2].map(level => {
        const visible = C.frontier(doc.system, level, true);
        return C.halfIndices(visible, doc.system).map((list, index) => [visible[index].id, list.map(other => visible[other].id)]);
      }),
      outlines: [0, 1, 2].map(level => Array.from(C.outlinesOf(C.frontier(doc.system, level, true), DATA.style.stroke, DATA.style.gap, doc.system))),
    };
  })(),
  // 틈을 키워 가며: 처음 13개 세그먼트 가운데 깎고 나면 거의 남지 않는 것
  worn: Object.fromEntries([0, 1.5, 6, 8, 11, 11.5, 12, 20].map(gap => [gap, C.wornOut(C.frontier(system, 0, false), DATA.style.stroke, gap, DATA.style.minKept, system)])),
  syllables: syllables.join('|'),
  loose: Array.from({length: 0x3164 - 0x3131}, (_, n) => C.hangulKeys(String.fromCharCode(0x3131 + n), DATA.hangul.jamo).join('')).join('|'),
  formats: [C.SYSTEM_FORMAT, C.GLYPH_FORMAT],
  codes: C.allCodes().length,
};
process.stdout.write(JSON.stringify({checks, facts}));
