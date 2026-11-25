# han13seg

한글 13세그먼트 표기 체계 — 규격, 변환 코어, 전용 폰트, 하드웨어 연계.

> **상태: 준비 중.** 글리프 40종은 확정됐고, 폰트는 개발 빌드가 나옵니다. 폰트의 이름과 라이선스, 숫자 · 영문의 처리, 세그먼트의 생김새, 이진 포맷은 아직 정해지지 않았습니다. 공개 API와 파일 형식이 바뀔 수 있습니다.

## 무엇인가

13세그먼트 디스플레이로 한글을 표기하는 방법입니다. 13세그먼트는 14세그먼트 디스플레이에서 가운데 가로 막대를 둘로 나누지 않은 형태입니다.

```
   ──── A ────
  |\    |    /|
  F H   I   J B
  |  \  |  /  |
   ──── G ────
  |  /  |  \  |
  E K   L   M C
  |/    |    \|
   ──── D ────
```

- **풀어쓰기**: 음절을 모아 쓰지 않고, 자모를 한 칸에 하나씩 일렬로 씁니다.
- **글리프 40개**: 자음 19(된소리 포함) + 모음 21(복합 모음 포함). 각각 한 칸입니다.
- **겹받침**(ㄳ ㄵ ㄶ ㄺ ㄻ ㄼ ㄽ ㄾ ㄿ ㅀ ㅄ)은 두 칸으로 나눠 씁니다. 받침 ㄲ · ㅆ은 한 칸입니다.
- 초성과 종성은 같은 글리프를 씁니다. 현대 한글은 초성 자리를 ㅇ이 반드시 채우므로, 별도의 경계 표시 없이도 자모열에서 음절을 되찾을 수 있습니다.

## 구성

| 경로 | 내용 | 상태 |
|---|---|---|
| `spec/glyphs/hangul-13seg-glyphs.json` | 글리프 정의. 모든 파생물의 단일 공급원 | 확정 |
| `src/han13seg/` | 글리프 검증기와 변환 코어 (Python) | 개발 중 |
| `src/han13seg/font.py` | 폰트 빌더 (TrueType · WOFF2) | 개발 빌드 |
| `src/han13seg/segments.py` | 세그먼트의 위치와 생김새 (폰트와 조정 도구가 함께 씁니다) | |
| `tools/segment-style/index.html` | 세그먼트 생김새 조정 도구. 브라우저에서 바로 엽니다 | |
| `tools/gen_glyph_table.py` | 글리프 정의에서 코드가 쓰는 표를 만드는 스크립트 | |
| `tools/glyph-editor/index.html` | 글리프 에디터. 브라우저에서 바로 엽니다 | v0.1 |
| `tests/` | 테스트 | |
| 렌더러 · 펌웨어 · 규격 문서 | — | 예정 |

### 글리프 JSON

셀 하나는 16bit 정수입니다. bit 0–12가 세그먼트 A–M이고 bit 13–15는 예약입니다.

| bit | 세그먼트 | bit | 세그먼트 |
|---|---|---|---|
| 0 | A 위 가로 | 7 | H 왼쪽 위 대각 |
| 1 | B 오른쪽 위 세로 | 8 | I 가운데 위 세로 |
| 2 | C 오른쪽 아래 세로 | 9 | J 오른쪽 위 대각 |
| 3 | D 아래 가로 | 10 | K 왼쪽 아래 대각 |
| 4 | E 왼쪽 아래 세로 | 11 | L 가운데 아래 세로 |
| 5 | F 왼쪽 위 세로 | 12 | M 오른쪽 아래 대각 |
| 6 | G 가운데 가로 | | |

각 글리프의 `mask`가 정본이고 `hex` · `bits` · `segments`는 사람이 읽기 위한 파생값입니다. 글리프의 값은 이 파일에만 있습니다. 코드와 문서에 손으로 옮겨 적지 않고 이 파일에서 생성합니다.

### 글리프 에디터

`tools/glyph-editor/index.html`을 브라우저로 엽니다. 설치할 것이 없습니다. 세그먼트를 눌러 패턴을 만들고 JSON으로 내보내거나 다시 불러올 수 있습니다.

## 변환 코어

Python 3.11 이상에서 돕니다. 실행에 필요한 외부 패키지가 없습니다.

```sh
pip install -e .
```

```python
import han13seg

han13seg.decompose("값이 싸다")            # 'ㄱㅏㅂㅅㅇㅣ ㅆㅏㄷㅏ'  — 텍스트 → 자모 키
han13seg.recompose("ㄱㅏㅂㅅㅇㅣ ㅆㅏㄷㅏ")   # '값이 싸다'             — 자모 키 → 텍스트

cells = han13seg.encode("값이 싸다")       # 셀(16bit 정수) 목록
han13seg.decode(cells)                    # '값이 싸다'
```

- **자모 키**는 칸 하나에 들어가는 자모이고, 한글 호환 자모(U+3131–U+3163) 가운데 글리프가 있는 40자로 나타냅니다.
- 입력은 완성형 음절, 이미 분해된 결합형 자모(NFD), 호환 자모를 모두 받습니다.
- `tokenize`는 자모 키마다 역할(초성 · 중성 · 종성 · 낱자모)과 원문 위치를 함께 돌려줍니다.

명령줄에서도 쓸 수 있습니다.

```sh
python -m han13seg encode "값이 싸다"        # 첫 줄에 자모 키, 둘째 줄에 셀(16진)
python -m han13seg decode <셀 ...>          # encode가 출력한 둘째 줄의 16진 값을 넣습니다
python -m han13seg validate spec/glyphs/hangul-13seg-glyphs.json
```

`decode`에는 정수 값의 열을 넘깁니다(`list` · `array.array("H")` · numpy 정수 배열 등). 바이트열을 그대로 넘기면 바이트 하나하나가 셀로 읽히므로 16bit 값으로 풀어서 넘깁니다.

### 아직 정해지지 않은 동작

아래는 잠정 동작이고, 규격이 정해지면 바뀔 수 있습니다.

| 경우 | 지금의 동작 |
|---|---|
| 공백(U+0020) | 빈 셀 `0x0000` |
| 숫자 · 영문 · 문장부호 · 탭 · 줄바꿈 · 옛한글 | 셀이 없습니다. `encode(text, errors=...)`로 고릅니다: `"strict"`(기본, 오류) · `"replace"`(빈 셀) · `"ignore"`(건너뜀) |
| 탭 · 줄바꿈 등 U+0020이 아닌 공백 문자 | 셀이 없습니다 (위와 같이 `errors`로 고릅니다) |
| 예약 비트(bit 13–15)가 켜진 셀 | 뜻이 정해지지 않아 알 수 없는 셀로 다룹니다. `decode(cells, errors=...)`로 고릅니다: `"strict"`(기본, 오류) · `"replace"`(U+FFFD) · `"ignore"`(건너뜀) |
| 낱자모가 음절 뒤에 공백 없이 붙음 (`가ㅋ` · `각ㅏ`) | 앞 음절에 묶입니다: `갘` · `가가`. 낱자모가 앞에 오면(`ㅋㅋ가`) 그대로 돌아옵니다 |
| 홀로 쓰인 겹자음 (`ㄳ`) | 두 칸으로 나뉘고, 되돌리면 `ㄱㅅ`입니다 |

완성형 한글 11,172자와 공백으로 이루어진 글은 텍스트 → 셀 → 텍스트 왕복이 항상 일치합니다.

## 폰트

폰트만 지정하면 일반 한글 텍스트가 13세그 칸으로 보입니다. 텍스트 자체는 바뀌지 않으므로 복사와 검색은 원문 그대로입니다.

```sh
pip install -e ".[font]"
python -m han13seg font --out build/font
```

`build/font/`에 `Han13Seg-Regular.ttf`와 `Han13Seg-Regular.woff2`가 생깁니다. 웹에서는 다음과 같이 씁니다.

```css
@font-face {
  font-family: "Han13Seg";
  src: url("Han13Seg-Regular.woff2") format("woff2");
  font-display: block;
}
.seg { font-family: "Han13Seg"; }
```

| 입력 | 폰트 안에서의 처리 |
|---|---|
| 완성형 음절 (값) | OpenType의 `ccmp` 기능이 2–4칸으로 풉니다 |
| 이미 분해된 결합형 자모 (NFD) | 칸 글리프에 바로 대응합니다. 겹받침은 두 칸으로 풉니다 |
| 호환 자모 (ㅋㅋ · ㄳ) | 칸 글리프에 바로 대응합니다. 겹자음은 두 칸으로 풉니다 |
| 공백 | 빈 칸 |
| 그 밖의 글자 (숫자 · 영문 · 문장부호) | 폰트에 없습니다. 다른 폰트로 넘어갑니다 |

- 모든 칸의 폭이 같습니다(0.58em).
- 완성형 음절에서 나온 칸들은 한 덩어리로 다뤄집니다. `letter-spacing`을 주면 간격이 칸마다가 아니라 음절마다 들어갑니다. 이미 분해된 텍스트에서는 브라우저마다 다릅니다(Chrome · Firefox는 음절마다, Safari는 칸마다).
- `font-feature-settings`로 `ccmp`를 끄면 음절이 풀리지 않고, 음절마다 작은 마름모가 보입니다.
- 같은 글리프 정의와 같은 설정으로 만들면 같은 파일이 나옵니다. 버전 문자열에 글리프 정의의 해시 앞자리가 들어갑니다.
- 세그먼트의 생김새(두께 · 끝 모양 · 칸 폭)는 `han13seg.segments.SegmentStyle`, 폰트의 이름은 `han13seg.font.FontNames`로 바꿉니다. 세그먼트의 두께와 칸 폭은 정해진 값이고(두께 18 · 칸 폭 580), 끝 모양과 폰트의 이름은 잠정값입니다. 이 두께에서는 이웃한 세그먼트의 도형이 겹치므로, 그런 글리프에는 윤곽이 겹친다는 표시(OVERLAP_SIMPLE)를 답니다.
- 전각 공백(U+3000) 같은 다른 공백 문자와 한글 채움 문자(U+115F · U+1160 · U+3164)는 아직 폰트에 없습니다. 텍스트 엔진에 따라 칸과 다른 폭으로 그려지거나 다른 폰트로 넘어갑니다.
- 설치와 문서 내장에 제한을 두지 않습니다.

확인한 환경은 Windows의 Chrome · Edge · Firefox와 텍스트 엔진(DirectWrite · GDI · WPF), 그리고 macOS의 Safari입니다. iOS · iPadOS는 아직 확인하지 못했습니다.

### 세그먼트의 생김새 조정

`tools/segment-style/index.html`을 브라우저로 엽니다. 설치할 것이 없습니다. 두께(`stroke`)와 칸 폭(`advance`)을 움직이면 문장, 크기별 미리보기, 글리프 40개가 바로 다시 그려집니다. 미리보기는 폰트 빌더와 같은 식으로 그리므로, 보이는 대로 폰트가 나옵니다.

- "값 복사"는 `SegmentStyle(stroke=…, advance=…)`를 복사합니다.
- "만드는 명령 복사"는 그 값으로 폰트를 만드는 명령을 복사합니다.

```sh
python -m han13seg font --stroke 9 --advance 640 --out build/font
```

폰트 빌더가 받지 않는 값(칸보다 좁은 폭 등)은 페이지가 바로 알려 줍니다. 이 페이지는 생성물입니다. 틀(`tools/segment-style/template.html`)이나 `SegmentStyle`의 기본값을 바꾸면 `python tools/gen_segment_style_page.py`로 다시 만듭니다. 글리프 JSON을 바꿨다면 `python tools/gen_glyph_table.py`를 먼저 돌립니다.

## 글리프 검증

```sh
python -m han13seg validate spec/glyphs/hangul-13seg-glyphs.json
```

| 규칙 | 내용 |
|---|---|
| format | 파일의 구조와 형식 이름 · 버전이 맞습니다 |
| R1 | 글리프 40개가 모두 있고 모두 정의되어 있습니다 |
| R2 | 마스크가 서로 겹치지 않습니다 |
| R3 | 마스크가 13bit 안에 있습니다 (bit 13–15 = 0) |
| R4 | 파생 필드(`hex` · `bits` · `segments`)가 `mask`와 일치합니다 |
| R5 | (제안) 각 글리프의 분류가 인벤토리와 같습니다 |
| R6 | (제안) 마스크가 0인 글리프가 없습니다 |

제안 규칙은 `--strict`를 줄 때만 실패로 칩니다. 검증기는 파일을 읽기만 하고 고치지 않습니다. Python에서는 `han13seg.glyphfile.validate_file(path)`로 부릅니다.

## 개발

```sh
python -m unittest                       # 테스트 (설치하지 않아도 돕니다. 폰트 테스트는 건너뜁니다)
pip install -e ".[dev]"                  # 폰트 테스트까지 돌리려면: fontTools · brotli · uharfbuzz
python tools/gen_glyph_table.py          # 글리프 JSON이 바뀌면 코드용 표를 다시 만듭니다 (이것을 먼저)
python tools/gen_glyph_table.py --check  # 표가 글리프 JSON과 같은지 확인합니다
python tools/gen_segment_style_page.py   # 조정 도구 페이지를 다시 만듭니다 (--check로 확인만)
```

글리프 JSON을 바꾸고 표와 조정 도구 페이지를 다시 만들지 않으면 테스트가 실패합니다. Node.js가 있으면, 조정 도구의 JavaScript가 폰트 빌더와 같은 도형을 내는지도 테스트가 직접 돌려 봅니다.

재조합 규칙은 글리프 에디터에서 먼저 검증됐습니다. `tests/data/editor_parity.json`은 에디터의 변환 코드가 낸 결과를 적어 둔 표이고, 테스트가 Python 코어의 결과를 이 표와 맞춰 봅니다.

## 라이선스

[Apache License 2.0](LICENSE). 저작권 표기는 [NOTICE](NOTICE)에 있습니다.
