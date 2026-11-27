// 조정 페이지(tools/segment-style/index.html)의 계산 구간(core)을 떼어 내 돌립니다.
// 테스트가 그 결과를 Python 쪽(han13seg.segments · han13seg.jamo)과 비교합니다.
// 사용: node segment_style_parity.mjs <index.html> <input.json>   → 표준 출력에 JSON
//   input.json: { styles: [...], texts: [...], values: [[두께, 폭], ...], saved: [...], trims: [{shapes, gap}, ...], tidies: [[[x, y], ...], ...], pathStrokes: [두께, ...] }
import { readFileSync } from 'node:fs';

const [, , pagePath, inputPath] = process.argv;
const page = readFileSync(pagePath, 'utf8');

function between(start, end) {
  const from = page.indexOf(start);
  const to = page.indexOf(end, from);
  if (from < 0 || to < 0) throw new Error(`표시를 찾을 수 없습니다: ${start}`);
  return page.slice(from, to);
}

// 이 레포가 스스로 만든 페이지의 코드를 그대로 실행합니다. 밖에서 온 문자열을 실행하지 않습니다.
const data = between('const DATA = ', '\n\n// --- core:start');
const core = between('// --- core:start', '// --- core:end');
const api = new Function(`${data}\n${core}\nreturn { DATA, SEGMENTS, outline, problem, trimOutlines, tidy, litSegments, decompose, cleanStroke, cleanAdvance, valueSnippet, commandSnippet, restoreState, drawable, cellPaths };`)();

const input = JSON.parse(readFileSync(inputPath, 'utf8'));
const withDefaults = style => Object.assign({}, api.DATA.defaults, style);

const output = {
  styles: input.styles.map(style => {
    const full = withDefaults(style);
    const trouble = api.problem(full);
    const outlines = {};
    if (!trouble) for (const segment of api.SEGMENTS) outlines[segment] = api.outline(full, segment);
    return { valid: trouble === null, drawable: api.drawable(full), outlines };
  }),
  lit: Object.fromEntries(Object.entries(api.DATA.glyphs).map(([key, mask]) => [key, api.litSegments(mask)])),
  texts: input.texts.map(text => api.decompose(text)),
  values: input.values.map(([stroke, advance]) => {
    const cleanStroke = api.cleanStroke(stroke), cleanAdvance = api.cleanAdvance(advance);
    return {
      stroke: cleanStroke,
      advance: cleanAdvance,
      valid: api.problem(withDefaults({ stroke: cleanStroke, advance: cleanAdvance })) === null,
      value: api.valueSnippet(cleanStroke, cleanAdvance),
      command: api.commandSnippet(cleanStroke, cleanAdvance),
    };
  }),
  restored: input.saved.map(saved => {
    return { state: api.restoreState(saved, input.fallback) };
  }),
  // 깎기 계산을 그대로 돌린 결과 (Python 쪽과 맞춰 봅니다)
  trims: (input.trims || []).map(item => api.trimOutlines(item.shapes, item.gap)),
  // 반올림한 윤곽의 정리 (Python의 segments._tidy와 맞춰 봅니다)
  tidies: (input.tidies || []).map(points => api.tidy(points)),
  // 미리보기가 그리는 경로: 깎여서 남지 않는 세그먼트가 생기는 두께에서도 온전해야 합니다 (글리프 40개 전부, 꺼진 세그먼트 포함)
  paths: (input.pathStrokes || []).map(stroke => {
    const full = withDefaults({ stroke, advance: 1000 });
    const outlines = {};
    for (const segment of api.SEGMENTS) outlines[segment] = api.outline(full, segment);
    return {
      stroke,
      empty: api.SEGMENTS.filter(segment => outlines[segment].length < 3),
      paths: api.cellPaths(Object.keys(api.DATA.glyphs), full, outlines, true),
    };
  }),
};
process.stdout.write(JSON.stringify(output));
