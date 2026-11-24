// 조정 페이지(tools/segment-style/index.html) 안의 도형 계산을 떼어 내 돌립니다.
// 테스트가 그 결과를 Python의 SegmentStyle과 비교합니다.
// 사용: node segment_style_parity.mjs <index.html> <styles.json>   → 표준 출력에 JSON
import { readFileSync } from 'node:fs';

const [, , pagePath, stylesPath] = process.argv;
const page = readFileSync(pagePath, 'utf8');

function between(start, end) {
  const from = page.indexOf(start);
  const to = page.indexOf(end, from);
  if (from < 0 || to < 0) throw new Error(`표시를 찾을 수 없습니다: ${start}`);
  return page.slice(from, to);
}

// 이 레포가 스스로 만든 페이지의 코드를 그대로 실행합니다.
const data = between('const DATA = ', '\n// --- geometry:start');
const geometry = between('// --- geometry:start', '// --- geometry:end');
const api = new Function(`${data}\n${geometry}\nreturn { DATA, SEGMENTS, outline, problem };`)();

const styles = JSON.parse(readFileSync(stylesPath, 'utf8'));
const results = styles.map(style => {
  const full = Object.assign({}, api.DATA.defaults, style);
  const trouble = api.problem(full);
  const outlines = {};
  if (!trouble) for (const segment of api.SEGMENTS) outlines[segment] = api.outline(full, segment);
  return { valid: trouble === null, outlines };
});
process.stdout.write(JSON.stringify(results));
