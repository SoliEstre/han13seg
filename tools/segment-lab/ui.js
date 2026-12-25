// 세그먼트 작업대의 화면 구간입니다. 계산은 core.js에 있고, 페이지의 같은 스크립트 안에 앞서 들어갑니다.
// 고친 뒤에는 python tools/gen_segment_lab_page.py 로 페이지를 다시 만듭니다.

const $ = id => document.getElementById(id);
const STORE_KEY = 'han13seg.segment-lab.v1';
const STYLE = DATA.style, BOX = DATA.box, HANGUL = DATA.hangul;
const CELL_W = STYLE.advance / STYLE.scale; // 칸의 폭 (에디터 좌표)
const CELL_L = BOX.left - (CELL_W - (BOX.right - BOX.left)) / 2; // 칸의 왼쪽 경계
const VIEW_TOP = -8, VIEW_H = 200; // 칸 하나를 그릴 때의 세로 범위 (쉼표의 꼬리까지)
const CANVAS = {x: -36, y: -20, w: 188, h: 232};
const LINE_CELLS = 24; // 미리보기 한 줄의 칸 수
const TOOL_HINT = {
  select: '세그먼트를 눌러 고르고, 끌어서 옮깁니다. 흰 손잡이를 끌면 끝점이 움직입니다. Delete 글쇠로 지웁니다.',
  cut: '막대를 누른 자리에서 둘로 자릅니다. 지금 보고 있는 단계부터 나뉩니다.',
  carve: '막대를 누른 자리를 점 세그먼트로 떼어 냅니다.',
  bar: '빈 곳에서 끌어 새 막대를 놓습니다.',
  dot: '누른 자리에 새 점을 놓습니다.',
};

let doc = normalizeDoc({system: DATA.system, glyphs: {}});
const VARIANT_SYSTEMS = new Map(Object.entries(DATA.variants).map(([name, system]) => [name, normalizeDoc({system, glyphs: {}}).system])); // 대각선 처리의 변형마다의 처음 체계
const VARIANT_NAMES = {jack: 'Jack — 대각선만 깎임', jail: 'Jail — 가운데 세로 · G 조각과 반씩', cage: 'Cage — 바깥 세로와도', crack: 'Crack — 위아래 가로와도', casket: 'Casket — 가운데 세로와만 반씩 (기본)'};
let shownVariant; // 고르개에 마지막으로 맞춘 변형
const variantOf = system => Array.from(VARIANT_SYSTEMS.keys()).find(name => sameSystem(system, VARIANT_SYSTEMS.get(name))); // 어느 변형의 처음 체계와 같은가 (없으면 undefined)
let view = cleanView(null, doc.system);
const undoStack = [], redoStack = [];
let clip = null; // 복사해 둔 모양 (켜진 조각의 목록)
let drag = null; // 디자이너에서 끌고 있는 것

// ---------- 상태 ----------

function save() {
  try { localStorage.setItem(STORE_KEY, JSON.stringify({doc: storedDoc(doc), view})); } catch (error) { /* 저장할 수 없는 환경: 그대로 씁니다 */ }
}
function restore() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY));
    if (saved && typeof saved === 'object') {
      doc = normalizeDoc(saved.doc);
      view = cleanView(saved.view, doc.system);
    }
  } catch (error) { /* 저장된 값이 깨져 있으면 처음 상태로 엽니다 */ }
}
function currentMode() { return {level: view.level, extra: view.extra, rule: view.rule}; }
// 지금 고치는 것이 "추가 묶음을 껐을 때의 모양"인가: 추가 묶음을 끈 채로, 그 모양을 따로 정했거나 추가 묶음을 쓰는 글자를 보고 있을 때.
function editingBare() { return !view.extra && editsBare(doc, view.code); }
// 고치고 나서, 방금 "따로 정하기"가 저절로 시작됐으면 알립니다.
function attemptShape(action) {
  const had = hasBare(doc, view.code);
  if (attempt(action) && !had && hasBare(doc, view.code)) {
    toast('이 글자의 "추가 세그먼트를 껐을 때의 모양"을 따로 정하기 시작했습니다. 추가 세그먼트를 켠 모양은 그대로입니다.');
  }
}
function afterChange() {
  view = cleanView(view, doc.system);
  save();
  render();
}
// 작업 내용을 바꿉니다. 세그먼트 체계가 달라지면 복사해 둔 모양은 버립니다 — 조각의 이름과 나뉜 모양이
// 달라졌을 수 있어서, 그대로 붙이면 세그먼트가 빠진 모양이 됩니다.
function swapDoc(next) {
  if (clip && JSON.stringify(next.system) !== JSON.stringify(doc.system)) clip = null;
  doc = next;
  afterChange();
}
function commit(next) {
  if (next === doc) return;
  undoStack.push(JSON.stringify(doc));
  if (undoStack.length > 200) undoStack.shift();
  redoStack.length = 0;
  swapDoc(next);
}
// 고치는 일을 해 보고, 할 수 없는 일이면 그 까닭을 알립니다.
function attempt(action) {
  try {
    commit(action());
    return true;
  } catch (error) {
    toast(error.message);
    return false;
  }
}
function undo() {
  if (!undoStack.length) return;
  redoStack.push(JSON.stringify(doc));
  swapDoc(JSON.parse(undoStack.pop()));
}
function redo() {
  if (!redoStack.length) return;
  undoStack.push(JSON.stringify(doc));
  swapDoc(JSON.parse(redoStack.pop()));
}
// 숫자 칸의 값. 비어 있거나 수가 아니면 받지 않습니다(빈 칸이 0으로 읽히지 않게).
function numberIn(input) {
  const text = input.value.trim(), value = Number(text);
  if (text === '' || !Number.isFinite(value)) fail('수를 넣어 주세요');
  return value;
}
function setView(patch) {
  Object.assign(view, patch);
  afterChange();
}
function toast(message) {
  const box = $('toast');
  box.textContent = message;
  box.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => box.classList.remove('show'), 2600);
}

// ---------- 그리기의 재료 ----------
// 화면은 마크업 문자열을 만들어 innerHTML로 넣습니다. 그 문자열에 들어가는 값은 세 가지뿐입니다:
// 숫자, 검사(checkSystem)를 통과한 세그먼트 이름(영문 · 숫자만), 그리고 esc()를 거친 글자.
// 작업 내용은 저장된 것이든 불러온 것이든 normalizeDoc을 거쳐야만 여기까지 옵니다.

function esc(text) { return String(text).replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char])); }
function num(value) { return String(r2(value)); }
function thicknessOf(seg) { return STYLE.stroke * (seg.weight || 1); }
// outlines: 이름 → 깎은 윤곽(outlinesOf의 결과). 함께 보이는 세그먼트들끼리 겹치는 쪽을 깎은 모양으로 그립니다.
function shape(seg, cls, attrs, outlines) {
  const head = `class="${cls}"${attrs || ''}`;
  if (seg.kind === 'dot') return `<circle ${head} cx="${num(seg.at[0])}" cy="${num(seg.at[1])}" r="${num(thicknessOf(seg) / 2)}"/>`;
  // 깎고 나서 남는 것이 없는 막대(빈 윤곽)는 깎기 전의 모양으로 그립니다. 보이지 않으면 고를 수도 없기 때문입니다.
  const trimmed = outlines && outlines.get(seg.id);
  const polygon = trimmed && trimmed.length ? trimmed : barPolygon(seg.line, thicknessOf(seg), seg.flat);
  return `<polygon ${head} points="${polygon.map(point => num(point[0]) + ',' + num(point[1])).join(' ')}"/>`;
}
// 세그먼트 여럿을 한 번에 그립니다: 막대들은 path 하나로 묶습니다. 따로따로 그리면 맞닿은 조각(통짜를 세로로 나눈 것)의
// 가장자리가 따로 다듬어져 그 사이로 바탕이 비칩니다(이음매). 한 경로로 그리면 폰트에서처럼 한 덩어리로 칠해집니다.
function shapes(segs, cls, outlines) {
  const bars = segs.filter(seg => seg.kind === 'bar').map(seg => {
    const trimmed = outlines && outlines.get(seg.id);
    const polygon = trimmed && trimmed.length ? trimmed : barPolygon(seg.line, thicknessOf(seg), seg.flat);
    return 'M' + polygon.map(point => num(point[0]) + ' ' + num(point[1])).join('L') + 'Z';
  }).join('');
  return (bars ? `<path class="${cls}" d="${bars}"/>` : '') + segs.filter(seg => seg.kind === 'dot').map(seg => shape(seg, cls, '', outlines)).join('');
}
function outlineMap(segments) { return outlinesOf(segments, STYLE.stroke, STYLE.gap, doc.system); }
function hangulRoots() {
  return Array.from(HANGUL.bits).map(letter => doc.system.segments.find(seg => seg.id === letter && seg.parent == null));
}
function charLabel(code) { return esc(String.fromCharCode(code)); }
// 미리보기의 칸 하나.
function cellBody(cell, visible, roots, outlines, hangulOutlines) {
  let body = '';
  if (cell.type === 'hangul') {
    const there = roots.map((root, bit) => [root, Math.floor(cell.mask / 2 ** bit) % 2 === 1]).filter(([root]) => root);
    if (view.ghost) body += shapes(there.filter(([, on]) => !on).map(([root]) => root), 'off', hangulOutlines);
    body += shapes(there.filter(([, on]) => on).map(([root]) => root), 'on', hangulOutlines);
  } else if (cell.type === 'unknown') {
    const cx = (BOX.left + BOX.right) / 2, cy = (BOX.top + BOX.bottom) / 2, r = 14;
    body += `<polygon class="unk" points="${cx},${cy - r} ${cx + r},${cy} ${cx},${cy + r} ${cx - r},${cy}"/>`;
  } else {
    const lit = new Set(cell.ids || []);
    if (view.ghost) body += shapes(visible.filter(seg => !lit.has(seg.id)), 'off', outlines);
    body += shapes(visible.filter(seg => lit.has(seg.id)), 'on', outlines);
  }
  if (cell.marks.length) {
    const marks = new Set(cell.marks);
    body += shapes(visible.filter(seg => marks.has(seg.id)), 'on', outlines);
  }
  return body;
}

// ---------- 머리 ----------

function renderHeader() {
  for (const button of $('tabs').children) button.classList.toggle('cur', button.dataset.tab === view.tab);
  for (const name of ['glyph', 'design', 'data']) $('tab-' + name).hidden = view.tab !== name;
  const modes = modesOf(doc.system);
  $('modeButtons').innerHTML = modes.map(mode => {
    const repeated = modes.filter(other => other.count === mode.count).length > 1;
    return `<button data-level="${mode.level}" class="${mode.level === view.level ? 'cur' : ''}" title="${mode.level + 1}단계">${mode.count}세그${repeated ? ' · ' + (mode.level + 1) + '단계' : ''}</button>`;
  }).join('');
  const extra = modes[view.level].extra;
  $('extra').checked = view.extra && extra > 0;
  $('extra').disabled = extra === 0;
  $('extraLabel').textContent = extra ? `+${extra}세그` : '추가 세그먼트 없음';
  $('undo').disabled = !undoStack.length;
  $('redo').disabled = !redoStack.length;
}

// ---------- 글리프 에디터 ----------

function renderGlyphTab() {
  const mode = currentMode();
  const visible = frontier(doc.system, mode.level, mode.extra);
  const outlines = outlineMap(visible);
  const result = review(doc, mode, HANGUL);
  const inGroup = new Map();
  for (const group of result.groups) for (const code of group) inGroup.set(code, group);
  const twins = new Map(result.twins.map(item => [item.code, item.key]));

  // 글자 목록
  $('tiles').innerHTML = allCodes().map(code => {
    const lit = new Set(shownIds(doc, code, mode));
    const classes = ['tile', code === view.code ? 'sel' : '', doc.glyphs[code] ? '' : 'undef', inGroup.has(code) ? 'dup' : '', twins.has(code) ? 'twin' : ''];
    const svg = `<svg viewBox="${CELL_L - 2} ${VIEW_TOP} ${CELL_W + 10} ${VIEW_H}">${shapes(visible.filter(seg => !lit.has(seg.id)), 'off', outlines)}${shapes(visible.filter(seg => lit.has(seg.id)), 'on', outlines)}</svg>`;
    return `<button class="${classes.filter(Boolean).join(' ')}" data-code="${code}">${svg}<span class="lb">${charLabel(code)}</span></button>`;
  }).join('');

  // 큰 칸
  const lit = litFor(doc, view.code, mode);
  let body = `<rect class="cellbox" x="${CELL_L}" y="${BOX.top}" width="${CELL_W}" height="${BOX.bottom - BOX.top}"/>`;
  let labels = '', chips = '', partial = 0;
  const shownNow = new Set(visible.filter(seg => isShown(stateOf(doc.system, lit, seg.id), mode.rule)).map(seg => seg.id));
  // 보이는 모습은 한 번에 그리고(맞닿은 조각 사이에 이음매가 없게), 누르는 자리는 세그먼트마다 투명한 도형으로 그 위에 놓습니다.
  body += shapes(visible.filter(seg => !shownNow.has(seg.id)), 'off', outlines) + shapes(visible.filter(seg => shownNow.has(seg.id)), 'on', outlines);
  for (const seg of visible) {
    const state = stateOf(doc.system, lit, seg.id), shown = isShown(state, mode.rule);
    if (state === 'partial') partial += 1;
    const cls = 'seg ' + (shown ? 'lit' : 'unlit') + (state === 'partial' ? ' part' : '');
    body += shape(seg, cls, ` data-seg="${seg.id}"`, outlines);
    if (seg.kind === 'dot') body += `<circle class="hit" data-seg="${seg.id}" cx="${num(seg.at[0])}" cy="${num(seg.at[1])}" r="${num(thicknessOf(seg) / 2 + 4)}"/>`;
    const center = centerOf(seg);
    labels += `<text class="lbl" x="${num(center[0])}" y="${num(center[1])}">${seg.id}</text>`;
    chips += `<button class="chip${shown ? ' on' : ''}${state === 'partial' ? ' part' : ''}" data-seg="${seg.id}">${seg.id}</button>`;
  }
  $('big').innerHTML = `<svg viewBox="${CELL_L - 4} ${VIEW_TOP} ${CELL_W + 16} ${VIEW_H}">${body}${view.labels ? labels : ''}</svg>`;
  $('chips').innerHTML = chips;
  $('curChar').textContent = String.fromCharCode(view.code);
  const hidden = lit.size - visible.reduce((sum, seg) => sum + leavesOf(doc.system, seg.id).filter(leaf => lit.has(leaf)).length, 0);
  $('curMeta').textContent = `U+${view.code.toString(16).toUpperCase().padStart(4, '0')} · 켜진 조각 ${lit.size}개`;
  // 추가 묶음을 껐을 때의 모양을 따로 정하는 단추: 추가 묶음이 있는 단계에서, 그것을 끈 채로, 모양을 정한 글자에서만 누를 수 있습니다.
  const own = hasBare(doc, view.code), canOwn = !view.extra && modesOf(doc.system)[view.level].extra > 0 && Boolean(doc.glyphs[view.code]);
  $('bareToggle').setAttribute('aria-pressed', String(own));
  $('bareToggle').disabled = !canOwn;
  const notes = [];
  if (own) notes.push(view.extra
    ? '이 글자는 추가 세그먼트를 껐을 때의 모양을 따로 정해 두었습니다(추가 세그먼트를 끄면 보입니다).'
    : '지금 보이는 것은 추가 세그먼트를 껐을 때의 모양입니다. 여기서 고치는 것은 이 모양에만 들어갑니다.');
  else if (canOwn && editsBare(doc, view.code)) notes.push('이 글자는 추가 세그먼트를 씁니다. 지금(추가 세그먼트를 끈 채로) 고치면 "껐을 때의 모양"으로 따로 들어가고, 추가 세그먼트를 켠 모양은 그대로 남습니다.');
  if (partial) notes.push(`이 단계에서는 조각이 일부만 켜진 세그먼트가 ${partial}개 있습니다(점선).`);
  if (hidden > 0) notes.push(`지금은 보이지 않는 세그먼트에 켜진 조각이 ${hidden}개 있습니다.`);
  if (inGroup.has(view.code)) notes.push('모양이 같은 글자: ' + inGroup.get(view.code).filter(code => code !== view.code).map(code => String.fromCharCode(code)).join(' '));
  if (twins.has(view.code)) notes.push(`한글 ${twins.get(view.code)}와 켜진 자리가 같습니다.`);
  $('curWarn').textContent = notes.join(' ');
  $('labels').checked = view.labels;
  $('attach').checked = view.attach;
  $('ghost').checked = view.ghost;
  $('pasteShape').disabled = !clip;
  for (const radio of document.querySelectorAll('input[name=rule]')) radio.checked = radio.value === view.rule;
  if (document.activeElement !== $('text')) $('text').value = view.text;
  renderPreview();
  renderReview(result);
}
function renderPreview() {
  const mode = currentMode();
  const visible = frontier(doc.system, mode.level, mode.extra), roots = hangulRoots();
  const outlines = outlineMap(visible), hangulOutlines = outlineMap(roots.filter(Boolean));
  const lines = [[]];
  for (const cell of layout(doc, view.text, mode, view.attach, HANGUL)) {
    if (cell.type === 'break' || lines[lines.length - 1].length >= LINE_CELLS) lines.push([]);
    if (cell.type !== 'break') lines[lines.length - 1].push(cell);
  }
  $('preview').innerHTML = lines.filter(line => line.length).map(line => {
    const cells = line.map((cell, index) => `<g transform="translate(${num(index * CELL_W)},0)">${cellBody(cell, visible, roots, outlines, hangulOutlines)}</g>`).join('');
    return `<svg viewBox="${CELL_L} ${VIEW_TOP} ${num(LINE_CELLS * CELL_W + 8)} ${VIEW_H}" preserveAspectRatio="xMinYMid meet">${cells}</svg>`;
  }).join('');
  const missing = Array.from(HANGUL.bits).filter((letter, index) => !roots[index]);
  $('previewNote').textContent = missing.length
    ? `세그먼트 ${missing.join(' · ')}가 없어서(이름을 바꿨거나 지웠습니다) 한글이 온전히 그려지지 않고, 한글 자모와의 비교도 하지 않습니다.`
    : '';
}
function renderReview(result) {
  const key = code => `<button class="k" data-code="${code}">${charLabel(code)}</button>`;
  const rows = [`<li><b>정의한 글자</b> ${result.defined} / ${allCodes().length}</li>`];
  if (result.groups.length) rows.push('<li><b>모양이 같은 글자</b> ' + result.groups.map(group => `<span class="grp">${group.map(key).join('=')}</span>`).join('') + '</li>');
  if (result.emptyHere.length) rows.push('<li><b>이 단계에서 아무것도 켜지지 않는 글자</b> ' + result.emptyHere.map(key).join(' ') + '</li>');
  if (result.partial.length) rows.push('<li><b>조각이 일부만 켜진 세그먼트가 있는 글자</b> (이 단계에서는 모양을 다 담지 못합니다) ' + result.partial.map(key).join(' ') + '</li>');
  if (result.twins.length) rows.push('<li><b>한글 자모와 켜진 자리가 같은 글자</b> ' + result.twins.map(item => `<span class="grp">${key(item.code)}=${esc(item.key)}</span>`).join('') + '</li>');
  if (result.bare.length) rows.push('<li><b>추가 세그먼트를 껐을 때의 모양을 따로 정한 글자</b> ' + result.bare.map(key).join(' ') + '</li>');
  if (result.missing.length) rows.push('<li><b>아직 정의하지 않은 글자</b> ' + result.missing.map(key).join(' ') + '</li>');
  $('review').innerHTML = rows.join('');
}
function selectCode(code) { setView({code}); }
function stepCode(delta) {
  const span = LAST_CODE - FIRST_CODE + 1;
  selectCode(FIRST_CODE + (view.code - FIRST_CODE + delta + span) % span);
}

// ---------- 세그먼트 디자이너 ----------

function renderDesign() {
  renderCanvas();
  for (const button of $('tools').children) button.classList.toggle('cur', button.dataset.tool === view.tool);
  $('canvas').setAttribute('class', 'tool-' + view.tool);
  $('toolHint').textContent = TOOL_HINT[view.tool];
  if (document.activeElement !== $('inset')) $('inset').value = doc.system.inset;
  $('snap').value = String(view.snap);
  $('cutStyle').value = view.cutStyle;
  $('newExtra').checked = view.newExtra;
  $('levelList').innerHTML = modesOf(doc.system).map(mode =>
    `<div class="levelrow"><button data-level="${mode.level}" class="${mode.level === view.level ? 'cur' : ''}">${mode.level + 1}단계</button><span>${mode.count}세그먼트${mode.extra ? ' + ' + mode.extra : ''}</span></div>`).join('');
  $('addLevel').disabled = doc.system.levels >= LIMITS.levels;
  $('delLevel').disabled = doc.system.levels < 2;
  renderProps();
  renderTree();
}
function renderCanvas() {
  const visible = frontier(doc.system, view.level, view.extra);
  const outlines = outlineMap(visible);
  const worn = wornOut(frontier(doc.system, view.level, true), STYLE.stroke, STYLE.gap, STYLE.minKept, doc.system); // 폰트처럼 추가 묶음을 넣고 봅니다
  $('designNote').textContent = worn.length
    ? `겹치는 쪽을 깎고 나면 거의 남지 않는 세그먼트: ${worn.join(' · ')} — 이 단계는 폰트로 만들 수 없습니다. 자리나 깎임 순서를 고쳐 주세요.`
    : '';
  let minor = '', major = '', ticks = '';
  for (let x = Math.ceil(CANVAS.x / 10) * 10; x <= CANVAS.x + CANVAS.w; x += 10) {
    const path = `M${x} ${CANVAS.y}V${CANVAS.y + CANVAS.h}`;
    if (x % 50 === 0) { major += path; ticks += `<text class="tick" x="${x + 1}" y="${CANVAS.y + 6}">${x}</text>`; } else minor += path;
  }
  for (let y = Math.ceil(CANVAS.y / 10) * 10; y <= CANVAS.y + CANVAS.h; y += 10) {
    const path = `M${CANVAS.x} ${y}H${CANVAS.x + CANVAS.w}`;
    if (y % 50 === 0) { major += path; ticks += `<text class="tick" x="${CANVAS.x + 1}" y="${y - 1}">${y}</text>`; } else minor += path;
  }
  let body = `<path class="grid1" d="${minor}"/><path class="grid5" d="${major}"/>${ticks}`;
  body += `<rect class="cellbox" x="${CELL_L}" y="${BOX.top}" width="${CELL_W}" height="${BOX.bottom - BOX.top}"/>`;
  body += `<rect class="cellbox" x="${BOX.left}" y="${BOX.top}" width="${BOX.right - BOX.left}" height="${BOX.bottom - BOX.top}"/>`;
  let axes = '', labels = '', handles = '';
  for (const seg of visible) {
    const extra = rootOf(doc.system, seg.id).extra, selected = seg.id === view.selected;
    body += shape(seg, 'dseg' + (extra ? ' extra' : '') + (selected ? ' sel' : ''), ` data-seg="${seg.id}"`, outlines);
    if (seg.kind === 'bar') axes += `<line class="axis" x1="${num(seg.line[0][0])}" y1="${num(seg.line[0][1])}" x2="${num(seg.line[1][0])}" y2="${num(seg.line[1][1])}"/>`;
    const center = centerOf(seg);
    labels += `<text class="lbl" x="${num(center[0])}" y="${num(center[1])}">${seg.id}</text>`;
    if (selected && view.tool === 'select') {
      const points = seg.kind === 'bar' ? seg.line : [seg.at];
      handles += points.map((point, index) => `<circle class="handle" data-handle="${index}" cx="${num(point[0])}" cy="${num(point[1])}" r="3"/>`).join('');
    }
  }
  if (drag && drag.kind === 'bar') body += `<line class="rubber" x1="${drag.start[0]}" y1="${drag.start[1]}" x2="${drag.end[0]}" y2="${drag.end[1]}"/>`;
  const canvas = $('canvas');
  canvas.setAttribute('viewBox', `${CANVAS.x} ${CANVAS.y} ${CANVAS.w} ${CANVAS.h}`);
  canvas.innerHTML = body + axes + labels + handles;
}
// 고른 세그먼트의 입력 칸들을 만듭니다(값은 renderProps가 채웁니다).
function propsMarkup(seg, hosts) {
  const levels = from => {
    let out = '';
    for (let level = from; level < doc.system.levels; level++) out += `<option value="${level}">${level + 1}단계</option>`;
    return out;
  };
  const field = (label, prop, attrs) => `<label>${label} <input data-prop="${prop}" ${attrs || ''}></label>`;
  const number = `type="number" step="${view.snap}"`;
  let html = field('이름', 'name', 'maxlength="6" size="7" spellcheck="false"');
  html += `<p class="hint">${seg.kind === 'dot' ? '점' : '막대'}${seg.parent != null ? ' · ' + seg.parent + '의 조각' : ''}</p><div class="row">`;
  if (seg.kind === 'bar') html += field('x1', 'x1', number) + field('y1', 'y1', number) + field('x2', 'x2', number) + field('y2', 'y2', number);
  else html += field('x', 'x', number) + field('y', 'y', number);
  html += '</div>' + field('굵기 배율', 'weight', 'type="number" min="0.1" max="3" step="0.05"');
  if (seg.kind === 'bar') {
    html += '<label title="뾰족한 끝은 그쪽에 다른 세그먼트가 이어질 때, 평평한 끝은 이어질 세그먼트가 없을 때(통짜를 세로로 나눈 자리) 씁니다">끝 모양 <select data-prop="flat">'
      + '<option value="none">양 끝 뾰족</option><option value="start">첫 끝(x1 · y1)만 평평</option><option value="end">둘째 끝(x2 · y2)만 평평</option><option value="both">양 끝 평평</option></select></label>';
  }
  // 점은 깎이지 않지만 순서는 가집니다: 점은 자기보다 순서가 큰 막대를 깎습니다.
  html += field('깎임 순서', 'rank', seg.kind === 'bar'
    ? 'type="number" min="0" max="9" step="1" title="겹치는 세그먼트끼리는 이 숫자가 큰 쪽이 깎입니다. 0은 깎이지 않습니다"'
    : 'type="number" min="0" max="9" step="1" title="점은 깎이지 않습니다. 이 숫자보다 큰 막대가 이 점에 겹치면 그 막대가 깎입니다"');
  if (seg.kind === 'bar') {
    html += field('반씩 나누는 상대', 'half', 'size="14" spellcheck="false" placeholder="없음" title="겹치는 자리를 한쪽만 깎지 않고 둘 사이에서 가를 막대의 이름들(띄어 적습니다). 깎임 순서와 무관합니다. 이 세그먼트의 조각에도 걸리고, 적은 세그먼트의 조각에도 걸립니다"');
  }
  if (seg.parent == null) {
    html += '<label><input type="checkbox" data-prop="extra"> 추가(+) 묶음</label>';
    html += `<label>나타나는 단계 <select data-prop="from">${levels(0)}</select></label>`;
  }
  if (seg.split !== undefined) {
    html += `<label>나뉘는 단계 <select data-prop="split">${levels(floorLevel(doc.system, seg))}</select></label>`;
    html += '<div class="btns"><button data-act="unsplit">절단 되돌리기</button></div>';
  } else if (seg.kind === 'bar') {
    html += '<div class="btns"><button data-act="cutmid">가운데에서 자르기</button><button data-act="carvemid">가운데를 점으로 떼기</button><button data-act="todot">점으로 바꾸기</button></div>';
  }
  if (seg.parent == null) {
    html += `<label>다른 세그먼트의 조각으로 <select id="host">${hosts.map(id => `<option>${id}</option>`).join('')}</select></label>`;
    html += '<div class="btns"><button data-act="adopt">조각으로 넣기</button><button data-act="remove" class="danger">세그먼트 지우기</button></div>';
  }
  return html;
}
// 고른 세그먼트의 값. 같은 세그먼트를 계속 보고 있는 동안에는 입력 칸을 새로 만들지 않고 값만 맞춥니다.
// 칸을 새로 만들면, 값을 넣고 Tab으로 옮겨 가던 초점이 사라집니다.
function renderProps() {
  const box = $('props');
  const seg = view.selected ? segmentMap(doc.system).get(view.selected) : null;
  if (!seg) {
    box.dataset.shape = '';
    box.innerHTML = '<p class="hint">세그먼트를 누르면 여기에서 값을 고칩니다.</p>';
    return;
  }
  const family = new Set([seg.id, ...descendantsOf(doc.system, seg.id).map(item => item.id)]);
  const hosts = seg.parent == null ? doc.system.segments.filter(item => item.kind === 'bar' && !family.has(item.id)).map(item => item.id) : [];
  // 칸의 구성을 정하는 것들. 이것이 같으면 칸을 그대로 둡니다.
  const shape = [seg.id, seg.kind, seg.parent == null ? '' : seg.parent, seg.split !== undefined, doc.system.levels, floorLevel(doc.system, seg), view.snap, hosts.join(',')].join('|');
  if (box.dataset.shape !== shape) {
    const focused = box.contains(document.activeElement) ? document.activeElement.dataset.prop : null;
    box.innerHTML = propsMarkup(seg, hosts);
    box.dataset.shape = shape;
    const again = focused ? box.querySelector(`[data-prop="${focused}"]`) : null; // focused는 위에서 만든 칸의 이름입니다
    if (again) again.focus();
  }
  const values = {name: seg.id, weight: seg.weight || 1, rank: seg.rank || 0, flat: seg.flat || 'none', from: seg.from || 0, split: seg.split, half: (seg.half || []).join(' ')};
  if (seg.kind === 'bar') Object.assign(values, {x1: seg.line[0][0], y1: seg.line[0][1], x2: seg.line[1][0], y2: seg.line[1][1]});
  else Object.assign(values, {x: seg.at[0], y: seg.at[1]});
  for (const input of box.querySelectorAll('[data-prop]')) {
    if (input.type === 'checkbox') input.checked = Boolean(seg.extra);
    else input.value = String(values[input.dataset.prop]);
  }
}
function renderTree() {
  const map = segmentMap(doc.system);
  const depth = seg => { let count = 0; for (let item = seg; item.parent != null; item = map.get(item.parent)) count += 1; return count; };
  $('tree').innerHTML = doc.system.segments.map(seg => {
    const notes = [seg.kind === 'dot' ? '점' : '', seg.extra ? '추가(+)' : '', seg.from ? `${seg.from + 1}단계부터` : '', seg.split !== undefined ? `${seg.split + 1}단계에서 나뉨` : ''].filter(Boolean).join(' · ');
    return `<button class="node${seg.id === view.selected ? ' cur' : ''}" data-node="${seg.id}" style="margin-left:${depth(seg) * 14}px">${seg.id} <small>${notes}</small></button>`;
  }).join('');
}
// 목록에서 고른 세그먼트가 지금 단계에서 보이지 않으면, 보이는 단계로 옮깁니다.
function selectSegment(id) {
  const patch = {selected: id, tool: 'select'};
  const seen = (level, extra) => frontier(doc.system, level, extra).some(seg => seg.id === id);
  if (!seen(view.level, view.extra)) {
    if (rootOf(doc.system, id).extra) patch.extra = true;
    for (let level = 0; level < doc.system.levels; level++) if (seen(level, true)) { patch.level = level; break; }
  }
  setView(patch);
}
function canvasPoint(event) {
  const canvas = $('canvas'), point = canvas.createSVGPoint();
  point.x = event.clientX;
  point.y = event.clientY;
  const at = point.matrixTransform(canvas.getScreenCTM().inverse());
  return [Math.round(at.x / view.snap) * view.snap, Math.round(at.y / view.snap) * view.snap];
}
function lastSegmentId(value) { return value.system.segments[value.system.segments.length - 1].id; }
function addAndSelect(spec) {
  return attempt(() => {
    const next = addSegment(doc, Object.assign({extra: view.newExtra, from: view.level}, spec));
    view.selected = lastSegmentId(next);
    if (view.newExtra) view.extra = true;
    return next;
  });
}

// ---------- 내보내기 · 불러오기 ----------

function stamp() { return new Date().toISOString(); }
function fileStamp() {
  const now = new Date(), two = value => String(value).padStart(2, '0');
  return `${now.getFullYear()}${two(now.getMonth() + 1)}${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}`;
}
function renderData() {
  const when = stamp();
  $('glyphOut').value = JSON.stringify(exportGlyphs(doc, view.rule, when), null, 1);
  $('systemOut').value = JSON.stringify(exportSystem(doc, when), null, 1);
  const modes = modesOf(doc.system);
  $('glyphSummary').textContent = `글자 ${Object.keys(doc.glyphs).length}개${Object.keys(doc.bare || {}).length ? ' (추가 세그먼트를 껐을 때의 모양을 따로 정한 글자 ' + Object.keys(doc.bare).length + '개)' : ''} · 낮은 단계의 표는 "${view.rule === 'any' ? '하나라도 켜졌으면 켜짐' : '모두 켜져야 켜짐'}" 규칙으로 계산`;
  $('systemSummary').textContent = modes.map(mode => `${mode.count}${mode.extra ? '+' + mode.extra : ''}`).join(' → ') + '세그먼트';
  // 내보내는 파일에는 지금의 체계가 그대로 들어갑니다. 처음 체계와 다르면 알려 줍니다(불러온 파일의 체계이거나 디자이너에서 고친 것).
  const variant = variantOf(doc.system);
  if (variant && variant !== shownVariant) $('variant').value = variant; // 체계가 바뀌었을 때만 고르개를 맞춥니다(고르는 중인 값을 덮지 않게)
  shownVariant = variant;
  $('systemNote').textContent = variant
    ? `지금의 세그먼트 체계는 처음 체계와 같습니다 (대각선 처리: ${VARIANT_NAMES[variant]}).`
    : '지금의 세그먼트 체계는 처음 체계와 다릅니다 — 불러온 파일에 든 체계이거나 디자이너에서 고친 것입니다. 내보내는 파일에는 이 체계가 그대로 들어갑니다. 처음 체계로 바꾸려면 아래에서 대각선 처리를 고르고 "세그먼트 체계를 처음 상태로"를 두 번 누르세요(글리프는 남습니다).';
  $('source').textContent = `${DATA.source.sha256} (${DATA.source.exportedAt})`;
}
async function copyText(text, done) {
  try {
    await navigator.clipboard.writeText(text);
    toast(done);
  } catch (error) {
    toast('복사하지 못했습니다. 아래 글상자에서 직접 복사하세요');
  }
}
function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function importFrom(text) {
  attempt(() => {
    const result = importText(text, doc);
    const differs = variantOf(result.doc.system) ? '' : ' — 이 체계는 처음 체계와 다릅니다';
    toast((result.kind === 'glyphs' ? '글리프와 세그먼트 체계를 불러왔습니다' : `세그먼트 체계를 불러왔습니다${result.dropped ? ` (새 체계에 없는 조각 ${result.dropped}개가 글리프에서 빠졌습니다)` : ''}`) + differs);
    return result.doc;
  });
}
// 되돌릴 수 없게 될 수 있는 일(처음으로)은 두 번 눌러야 합니다.
function twice(button, action) {
  if (button.dataset.armed) {
    delete button.dataset.armed;
    button.textContent = button.dataset.label;
    action();
    return;
  }
  button.dataset.label = button.textContent;
  button.dataset.armed = '1';
  button.textContent = '한 번 더 누르면 실행합니다';
  setTimeout(() => {
    if (!button.dataset.armed) return;
    delete button.dataset.armed;
    button.textContent = button.dataset.label;
  }, 3000);
}

// ---------- 전체 ----------

function render() {
  renderHeader();
  if (view.tab === 'glyph') renderGlyphTab();
  else if (view.tab === 'design') renderDesign();
  else renderData();
}

// ---------- 이벤트 ----------

$('tabs').addEventListener('click', event => { const button = event.target.closest('[data-tab]'); if (button) setView({tab: button.dataset.tab}); });
function onLevelClick(event) { const button = event.target.closest('[data-level]'); if (button) setView({level: Number(button.dataset.level)}); }
$('modeButtons').addEventListener('click', onLevelClick);
$('levelList').addEventListener('click', onLevelClick);
$('extra').addEventListener('change', event => setView({extra: event.target.checked}));
$('undo').addEventListener('click', undo);
$('redo').addEventListener('click', redo);

$('tiles').addEventListener('click', event => { const tile = event.target.closest('[data-code]'); if (tile) selectCode(Number(tile.dataset.code)); });
$('review').addEventListener('click', event => { const key = event.target.closest('[data-code]'); if (key) selectCode(Number(key.dataset.code)); });
function onSegmentClick(event) {
  const target = event.target.closest('[data-seg]');
  if (target) attemptShape(() => toggle(doc, view.code, target.dataset.seg, view.rule, !view.extra));
}
$('big').addEventListener('click', onSegmentClick);
$('chips').addEventListener('click', onSegmentClick);
$('prev').addEventListener('click', () => stepCode(-1));
$('next').addEventListener('click', () => stepCode(1));
// 지우기 · 복사 · 붙여넣기는 지금 고치고 있는 모양(보통의 모양, 또는 추가 묶음을 껐을 때의 모양)에 합니다.
$('clear').addEventListener('click', () => attemptShape(() => (editingBare() ? setBare(doc, view.code, []) : setGlyph(doc, view.code, []))));
$('copyShape').addEventListener('click', () => { clip = Array.from(litFor(doc, view.code, currentMode())); toast(`${String.fromCharCode(view.code)}의 모양을 복사했습니다`); render(); });
$('pasteShape').addEventListener('click', () => { if (clip) attemptShape(() => (editingBare() ? setBare(doc, view.code, clip) : setGlyph(doc, view.code, clip))); });
// 추가 묶음을 껐을 때의 모양을 따로 정하기 시작하거나(지금 보이는 모양에서 시작합니다), 그만둡니다.
$('bareToggle').addEventListener('click', () => attempt(() => (hasBare(doc, view.code)
  ? setBare(doc, view.code, null)
  : setBare(doc, view.code, bareShape(doc, view.code)))));
$('pasteShape').title = '세그먼트 체계를 고치면 복사해 둔 모양은 지워집니다';
$('labels').addEventListener('change', event => setView({labels: event.target.checked}));
$('attach').addEventListener('change', event => setView({attach: event.target.checked}));
$('ghost').addEventListener('change', event => setView({ghost: event.target.checked}));
for (const radio of document.querySelectorAll('input[name=rule]')) radio.addEventListener('change', event => setView({rule: event.target.value}));
$('text').addEventListener('input', event => { view.text = event.target.value.slice(0, 400); save(); renderPreview(); });

$('tools').addEventListener('click', event => { const button = event.target.closest('[data-tool]'); if (button) setView({tool: button.dataset.tool}); });
$('inset').addEventListener('change', event => {
  if (!attempt(() => setInset(doc, numberIn(event.target)))) event.target.value = doc.system.inset; // 받아들이지 못한 값은 원래 값으로
});
$('snap').addEventListener('change', event => setView({snap: Number(event.target.value)}));
$('cutStyle').addEventListener('change', event => setView({cutStyle: event.target.value}));
$('newExtra').addEventListener('change', event => setView({newExtra: event.target.checked}));
$('addLevel').addEventListener('click', () => attempt(() => { const next = addLevel(doc); view.level = next.system.levels - 1; return next; }));
$('delLevel').addEventListener('click', () => attempt(() => removeLevel(doc, view.level, view.rule)));
$('tree').addEventListener('click', event => { const node = event.target.closest('[data-node]'); if (node) selectSegment(node.dataset.node); });

$('props').addEventListener('change', event => {
  const id = view.selected, target = event.target, prop = target.dataset.prop;
  const seg = id ? segmentMap(doc.system).get(id) : null;
  if (!seg || !prop) return;
  const action = {
    name: () => { const name = target.value.trim(); const next = renameSegment(doc, id, name); view.selected = name; return next; },
    x1: () => updateSegment(doc, id, {line: [[numberIn(target), seg.line[0][1]], seg.line[1]]}),
    y1: () => updateSegment(doc, id, {line: [[seg.line[0][0], numberIn(target)], seg.line[1]]}),
    x2: () => updateSegment(doc, id, {line: [seg.line[0], [numberIn(target), seg.line[1][1]]]}),
    y2: () => updateSegment(doc, id, {line: [seg.line[0], [seg.line[1][0], numberIn(target)]]}),
    x: () => updateSegment(doc, id, {at: [numberIn(target), seg.at[1]]}),
    y: () => updateSegment(doc, id, {at: [seg.at[0], numberIn(target)]}),
    weight: () => updateSegment(doc, id, {weight: numberIn(target)}),
    rank: () => updateSegment(doc, id, {rank: numberIn(target)}),
    flat: () => updateSegment(doc, id, {flat: target.value}),
    half: () => updateSegment(doc, id, {half: target.value.split(/[\s,·]+/).filter(Boolean)}),
    extra: () => { if (target.checked) view.extra = true; return updateSegment(doc, id, {extra: target.checked}); },
    from: () => updateSegment(doc, id, {from: numberIn(target)}),
    split: () => updateSegment(doc, id, {split: numberIn(target)}),
  }[prop];
  if (!action || !attempt(action)) renderProps(); // 받아들이지 못한 값은 원래 값으로 되돌려 보여 줍니다
});
$('props').addEventListener('click', event => {
  const button = event.target.closest('[data-act]'), id = view.selected;
  if (!button || !id) return;
  const actions = {
    unsplit: () => unsplit(doc, id, view.rule),
    cutmid: () => cut(doc, id, 0.5, view.level, view.cutStyle),
    carvemid: () => carve(doc, id, 0.5, view.level, STYLE.stroke),
    todot: () => toDot(doc, id),
    remove: () => removeSegment(doc, id),
    adopt: () => adopt(doc, id, $('host').value, view.level),
  };
  attempt(actions[button.dataset.act]);
});

const canvas = $('canvas');
canvas.addEventListener('pointerdown', event => {
  if (event.button !== 0) return;
  canvas.focus({preventScroll: true}); // Delete 글쇠는 캔버스에 초점이 있을 때만 받습니다
  const point = canvasPoint(event);
  const handle = event.target.closest('[data-handle]'), hit = event.target.closest('[data-seg]');
  if (view.tool === 'select') {
    if (handle && view.selected) drag = {kind: 'handle', index: Number(handle.dataset.handle), id: view.selected, base: doc, start: point};
    else if (hit) { view.selected = hit.dataset.seg; drag = {kind: 'move', id: view.selected, base: doc, start: point}; }
    else view.selected = null;
    save();
    renderDesign();
  } else if (view.tool === 'cut' || view.tool === 'carve') {
    if (!hit) { toast('자를 막대를 누르세요'); return; }
    const seg = segmentMap(doc.system).get(hit.dataset.seg);
    const t = seg.kind === 'bar' ? nearest(seg.line, point).t : 0.5;
    attempt(() => (view.tool === 'cut' ? cut(doc, seg.id, t, view.level, view.cutStyle) : carve(doc, seg.id, t, view.level, STYLE.stroke)));
  } else if (view.tool === 'dot') addAndSelect({kind: 'dot', at: point});
  else if (view.tool === 'bar') drag = {kind: 'bar', start: point, end: point};
  if (drag) canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener('pointermove', event => {
  if (!drag) return;
  const point = canvasPoint(event);
  if (drag.kind === 'bar') { drag.end = point; renderCanvas(); return; }
  try {
    const seg = segmentMap(drag.base.system).get(drag.id);
    if (drag.kind === 'move') {
      const dx = point[0] - drag.start[0], dy = point[1] - drag.start[1];
      doc = dx || dy ? updateSegment(drag.base, drag.id, {moveBy: [dx, dy]}) : drag.base;
    } else if (seg.kind === 'dot') doc = updateSegment(drag.base, drag.id, {at: point});
    else {
      const line = clone(seg.line);
      line[drag.index] = point;
      doc = updateSegment(drag.base, drag.id, {line});
    }
  } catch (error) { /* 받아들일 수 없는 자리: 마지막으로 받아들인 자리에 둡니다 */ }
  renderCanvas();
  renderProps();
});
function endDrag(cancelled) {
  if (!drag) return;
  const ended = drag;
  drag = null;
  if (ended.kind === 'bar') {
    const long = Math.hypot(ended.end[0] - ended.start[0], ended.end[1] - ended.start[1]) >= LIMITS.minLength;
    // 놓지 못했으면(취소 · 너무 짧음 · 받아들일 수 없는 자리) 끌던 선을 지웁니다.
    if (cancelled || !long || !addAndSelect({kind: 'bar', line: [ended.start, ended.end]})) renderCanvas();
    return;
  }
  const moved = doc;
  doc = ended.base;
  if (!cancelled && JSON.stringify(moved) !== JSON.stringify(ended.base)) commit(moved);
  else render();
}
canvas.addEventListener('pointerup', () => endDrag(false));
canvas.addEventListener('pointercancel', () => endDrag(true));

$('copyGlyphs').addEventListener('click', () => copyText($('glyphOut').value, '글리프 JSON을 복사했습니다'));
$('copySystem').addEventListener('click', () => copyText($('systemOut').value, '세그먼트 체계 JSON을 복사했습니다'));
$('saveGlyphs').addEventListener('click', () => download(`han13seg-segment-glyphs-${fileStamp()}.json`, $('glyphOut').value));
$('saveSystem').addEventListener('click', () => download(`han13seg-segment-system-${fileStamp()}.json`, $('systemOut').value));
$('importPaste').addEventListener('click', () => importFrom($('importText').value));
$('importFile').addEventListener('change', async event => {
  const file = event.target.files[0];
  event.target.value = '';
  if (!file) return;
  if (file.size > 2e6) { toast('파일이 너무 큽니다'); return; }
  importFrom(await file.text());
});
$('resetGlyphs').addEventListener('click', event => twice(event.currentTarget, () => attempt(() => ({system: doc.system, glyphs: {}, bare: {}}))));
for (const name of VARIANT_SYSTEMS.keys()) $('variant').append(new Option(VARIANT_NAMES[name], name));
$('variant').value = variantOf(normalizeDoc({system: DATA.system, glyphs: {}}).system);
$('resetSystem').addEventListener('click', event => twice(event.currentTarget, () => attempt(() => normalizeDoc({system: DATA.variants[$('variant').value], glyphs: doc.glyphs, bare: doc.bare}))));

document.addEventListener('keydown', event => {
  const target = event.target;
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) && target.type !== 'checkbox' && target.type !== 'radio';
  const mod = event.ctrlKey || event.metaKey;
  if (typing) return;
  if (mod && !event.altKey && event.key.toLowerCase() === 'z') { event.preventDefault(); if (event.shiftKey) redo(); else undo(); return; }
  if (mod && !event.altKey && event.key.toLowerCase() === 'y') { event.preventDefault(); redo(); return; }
  if (mod || event.altKey) return;
  if (target.type === 'radio' && event.key.startsWith('Arrow')) return; // 고르기 단추 묶음 안에서는 화살표가 선택을 옮깁니다
  if (view.tab === 'glyph') {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); stepCode(event.key === 'ArrowLeft' ? -1 : 1); }
    else if (event.key.length === 1 && event.key.charCodeAt(0) >= FIRST_CODE && event.key.charCodeAt(0) <= LAST_CODE) { event.preventDefault(); selectCode(event.key.charCodeAt(0)); }
  } else if (view.tab === 'design') {
    if (event.key === 'Escape') setView({tool: 'select'});
    // 지우기는 캔버스에 초점이 있을 때의 Delete만 받습니다. 값을 고치던 칸에서 초점이 빠져나온 뒤에
    // 누른 Backspace가 세그먼트를 통째로 지우는 일이 없게 합니다.
    else if (event.key === 'Delete' && target === canvas && view.selected) { event.preventDefault(); attempt(() => removeSegment(doc, view.selected)); }
  }
});

restore();
render();
