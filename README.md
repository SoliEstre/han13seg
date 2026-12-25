# han13seg

![불이 들어온 세그먼트 표시판에 풀어쓴 "한글 13세그먼트"와 HAN13SEG](docs/images/banner.svg)

한글 13세그먼트 표기 체계 — 규격, 변환 코어, 전용 폰트, 하드웨어 연계.

[English summary](#english-summary)

> **상태: 0.1.0.** 글리프 40종과 폰트(영문 · 숫자 · 기호 포함)를 쓸 수 있습니다. 규격 문서와 이진 포맷, 하드웨어 연계는 아직 없습니다. 공개 API와 파일 형식이 바뀔 수 있습니다.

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

## 견본

대각선이 이웃한 세그먼트와 만나는 모양에 따라 다섯 가지가 있습니다. 보기의 글은 `쉬운 K&X*8 3.14,`입니다.

| 16.2 | |
|---|---|
| Jack | <img src="docs/images/16.2-jack.svg" alt="Han13Seg 16.2 Jack" height="48"> |
| Jail | <img src="docs/images/16.2-jail.svg" alt="Han13Seg 16.2 Jail" height="48"> |
| Cage | <img src="docs/images/16.2-cage.svg" alt="Han13Seg 16.2 Cage" height="48"> |
| Crack | <img src="docs/images/16.2-crack.svg" alt="Han13Seg 16.2 Crack" height="48"> |
| Casket | <img src="docs/images/16.2-casket.svg" alt="Han13Seg 16.2 Casket" height="48"> |

꺼진 세그먼트를 보이는 방법도 고를 수 있습니다.

| 방법 | |
|---|---|
| 켜진 것만 | <img src="docs/images/show-plain.svg" alt="Han13Seg" height="48"> |
| 옅은 층 (`Ghost`, 색 폰트) | <img src="docs/images/show-ghost.svg" alt="Han13Seg Ghost" height="48"> |
| 가는 테두리 (`Outline2`) | <img src="docs/images/show-outline2.svg" alt="Han13Seg Outline2" height="48"> |
| 가는 테두리 (`Outline3`) | <img src="docs/images/show-outline3.svg" alt="Han13Seg Outline3" height="48"> |

<details>
<summary>나머지 변형 모두 보기 (13 · 14 · 14.2 · 16)</summary>

수는 영문 · 숫자를 그리는 세그먼트의 수이고, `.2`는 마침표와 쉼표가 칸 사이에 놓이는 폰트입니다. 13은 한글만 담습니다(보기의 글은 `쉬운 훼손 외투`).

| 13 | |
|---|---|
| Jack | <img src="docs/images/13-jack.svg" alt="Han13Seg 13 Jack" height="48"> |
| Jail | <img src="docs/images/13-jail.svg" alt="Han13Seg 13 Jail" height="48"> |
| Cage | <img src="docs/images/13-cage.svg" alt="Han13Seg 13 Cage" height="48"> |
| Crack | <img src="docs/images/13-crack.svg" alt="Han13Seg 13 Crack" height="48"> |

| 14 | |
|---|---|
| Jack | <img src="docs/images/14-jack.svg" alt="Han13Seg 14 Jack" height="48"> |
| Jail | <img src="docs/images/14-jail.svg" alt="Han13Seg 14 Jail" height="48"> |
| Cage | <img src="docs/images/14-cage.svg" alt="Han13Seg 14 Cage" height="48"> |
| Crack | <img src="docs/images/14-crack.svg" alt="Han13Seg 14 Crack" height="48"> |
| Casket | <img src="docs/images/14-casket.svg" alt="Han13Seg 14 Casket" height="48"> |

| 14.2 | |
|---|---|
| Jack | <img src="docs/images/14.2-jack.svg" alt="Han13Seg 14.2 Jack" height="48"> |
| Jail | <img src="docs/images/14.2-jail.svg" alt="Han13Seg 14.2 Jail" height="48"> |
| Cage | <img src="docs/images/14.2-cage.svg" alt="Han13Seg 14.2 Cage" height="48"> |
| Crack | <img src="docs/images/14.2-crack.svg" alt="Han13Seg 14.2 Crack" height="48"> |
| Casket | <img src="docs/images/14.2-casket.svg" alt="Han13Seg 14.2 Casket" height="48"> |

| 16 | |
|---|---|
| Jack | <img src="docs/images/16-jack.svg" alt="Han13Seg 16 Jack" height="48"> |
| Jail | <img src="docs/images/16-jail.svg" alt="Han13Seg 16 Jail" height="48"> |
| Cage | <img src="docs/images/16-cage.svg" alt="Han13Seg 16 Cage" height="48"> |
| Crack | <img src="docs/images/16-crack.svg" alt="Han13Seg 16 Crack" height="48"> |
| Casket | <img src="docs/images/16-casket.svg" alt="Han13Seg 16 Casket" height="48"> |

</details>

## 구성

| 경로 | 내용 | 상태 |
|---|---|---|
| `spec/glyphs/hangul-13seg-glyphs.json` | 글리프 정의. 모든 파생물의 단일 공급원 | 확정 |
| `spec/glyphs/ascii-13seg-glyphs.json` · `ascii-14seg-glyphs.json` · `ascii-16seg-glyphs.json` | 영문 · 숫자 · 기호(인쇄되는 ASCII 94자)의 글리프 정의. 세그먼트의 수마다 파일 하나 | |
| `src/han13seg/` | 글리프 검증기와 변환 코어 (Python) | 개발 중 |
| `src/han13seg/font.py` | 폰트 빌더 (TrueType · WOFF2) | 0.1.0 |
| `src/han13seg/segments.py` | 세그먼트의 위치와 생김새 (폰트와 조정 도구가 함께 씁니다) | |
| `src/han13seg/segsystem.py` | 세그먼트 작업대가 내보낸 파일(세그먼트 체계 · 글리프)을 읽고 검사합니다 | 시험판 |
| `src/han13seg/asciitable.py` | 패키지에 든 ASCII 글리프 표 (세그먼트의 수 13 · 14 · 16마다) | 시험판 |
| `tools/segment-style/index.html` | 세그먼트 생김새 조정 도구. 브라우저에서 바로 엽니다 | |
| `tools/segment-lab/index.html` | 세그먼트 작업대: 영문 · 숫자 · 기호의 글리프 에디터와 세그먼트 디자이너. 브라우저에서 바로 엽니다 | 시험판 |
| `tools/gen_glyph_table.py` | 글리프 정의에서 코드가 쓰는 표를 만드는 스크립트 | |
| `tools/gen_ascii_table.py` | ASCII 글리프 정의에서 코드가 쓰는 표를 만드는 스크립트 | |
| `tools/glyph-editor/index.html` | 글리프 에디터. 브라우저에서 바로 엽니다 | v0.1 |
| `docs/images/` | 이 문서의 그림. `tools/gen_readme_images.py`가 폰트에서 만듭니다 | |
| `tools/build_release.py` | 배포용 폰트 묶음(zip)을 만드는 스크립트 | |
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

폰트만 지정하면 일반 한글 텍스트가 13세그 칸으로 보입니다. 영문 · 숫자 · 기호는 16세그먼트 칸으로 보입니다. 텍스트 자체는 바뀌지 않으므로 복사와 검색은 원문 그대로입니다.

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
| 공백 (전각 공백과 폭이 다른 공백, "빈 글자"로 쓰이는 U+3164 · U+FFA0도) | 빈 칸 하나 |
| 결합형 채움 문자 (초성만 적을 때의 U+1160 · 중성만 적을 때의 U+115F) | 폭 없이 넘어갑니다 |
| 영문 · 숫자 · 기호 (인쇄되는 ASCII) | 칸 글리프에 바로 대응합니다. 마침표 · 쉼표는 앞 칸에 붙을 수 있으면 붙습니다 (아래 "영문 · 숫자 · 기호") |
| 그 밖의 글자 | 폰트에 없습니다. 다른 폰트로 넘어갑니다 |

- 칸 폭을 550보다 좁히면(`--advance`) 앞 칸에 붙은 점이 다음 칸의 세그먼트에 닿을 수 있습니다. 점의 자리는 기본 칸 폭에 맞춰져 있습니다.
- 모든 칸의 폭이 같습니다(0.58em). 앞 칸에 붙은 마침표 · 쉼표만 폭이 없습니다.
- 완성형 음절에서 나온 칸들은 한 덩어리로 다뤄집니다. `letter-spacing`을 주면 간격이 칸마다가 아니라 음절마다 들어갑니다. 이미 분해된 텍스트에서는 브라우저마다 다릅니다(Chrome · Firefox는 음절마다, Safari는 칸마다).
- `font-feature-settings`로 `ccmp`를 끄면 음절이 풀리지 않고, 음절마다 작은 마름모가 보입니다.
- 같은 글리프 정의와 같은 설정으로 만들면 같은 파일이 나옵니다. 버전 문자열에 글리프 정의(한글 · ASCII)의 해시 앞자리가 들어갑니다(ASCII는 세그먼트의 수와, 패키지에 든 표이면 변형의 이름과 함께 — `ascii16+2 1a2b3c4d casket`. `+2`는 추가 묶음의 수이고, 추가 묶음 없이 만들면 `-noextra`입니다).
- 세그먼트의 생김새(두께 · 끝 모양 · 칸 폭)는 `han13seg.segments.SegmentStyle`, 폰트의 이름은 `han13seg.font.FontNames`로 바꿉니다. 세그먼트의 두께와 칸 폭은 정해진 값이고(두께 18 · 칸 폭 580), 끝 모양 · 틈은 잠정값입니다.
- 이 두께에서는 안쪽 세그먼트(가운데 세로 · 대각선)가 8자 테두리와 겹칩니다. **겹치는 쪽을 깎아** 그립니다: 8자 테두리(A–G)는 그대로 두고, 가운데 세로(I · L)와 대각선(H · J · K · M)은 테두리에 닿는 쪽을 깎습니다(`han13seg.segments.SEGMENT_RANK`). **대각선과 가운데 세로는 겹치는 자리를 반씩 나눕니다**(`SEGMENT_HALF`): 두 세그먼트의 마주 보는 변 사이를 가르는 직선에서 양쪽이 틈의 절반씩 물러납니다. 한쪽만 깎으면 대각선이 가운데에서 가늘어지거나 가운데 세로가 뾰족해지기 때문입니다. 깎은 자리에는 틈(`SegmentStyle.gap`, 기본 1.5)을 둡니다. 깎는 직선은 상대의 긴 변에 나란하거나(옆에서 겹칠 때), 상대의 끝에서 수직이거나(끝과 끝이 마주 볼 때), 상대의 뾰족한 끝의 비스듬한 변에 나란합니다(그 끝의 옆 모서리에 걸쳤을 때 — 모서리만 비스듬히 빠집니다). 여럿이 되는 자리에서는 가장 덜 깎이는 쪽입니다(거의 같게 남으면 앞에 적은 쪽). 겹치지 않는 굵기에서는 아무것도 깎이지 않습니다. 아주 굵어서 8자 테두리끼리 겹칠 때는 깎지 않고(순서가 같은 세그먼트끼리는 깎지 않습니다), 그런 글리프에 윤곽이 겹친다는 표시(OVERLAP_SIMPLE)를 답니다. 틈이나 두께가 커서 **깎고 나면 원래 넓이의 10분의 1도 남지 않는 세그먼트**가 생기는 값은 받지 않습니다(기본 두께에서는 틈 11.5쯤부터, 기본 틈에서는 한글은 두께 34.75쯤부터, 14 · 16세그먼트의 ASCII까지 넣는 기본 폰트는 28.75쯤부터) — 켜진 것과 꺼진 것을 가려 볼 수 없게 되기 때문입니다. 그보다 굵은 값도 모두 받지 않습니다: 더 굵어지면(두께 37쯤부터) 대각선의 가운데가 가운데 세로의 도형 안에 들어가, 깎아도 겹침이 남고 대각선이 가려집니다.
- 공백 문자는 본디의 폭과 관계없이 모두 칸 하나입니다. Firefox는 "빈 글자"(U+3164 · U+FFA0)를 폰트와 관계없이 폭 없이 숨기므로, 거기서는 빈 칸이 보이지 않습니다. 변환 코어(`encode`)는 아직 보통의 공백(U+0020)만 빈 셀로 받습니다.
- 폰트 파일의 라이선스는 SIL OFL 1.1입니다([라이선스](#라이선스)). 설치와 문서 내장에 제한을 두지 않습니다.

확인한 환경은 Windows의 Chrome · Edge · Firefox와 텍스트 엔진(DirectWrite · GDI · WPF), 그리고 macOS의 Safari입니다. iOS · iPadOS는 아직 확인하지 못했습니다.

### 꺼진 세그먼트가 옅게 보이는 폰트

```sh
python -m han13seg font --ghost --out build/font     # build/font/Han13SegGhost-Regular.ttf · .woff2
python -m han13seg font --ghost-alpha 0.15 --out build/font   # 옅은 정도를 바꿔서
```

글자마다 꺼진 세그먼트가 옅게 깔리고, 빈 칸(공백)에는 세그먼트 13개가 모두 옅게 보입니다. 글자의 대응 · 풀림 · 폭은 보통 폰트와 같습니다.

- 칸 글리프마다 그 앞에 "옅은 13개"만 그리는 폭 없는 글리프를 하나 놓는 방식입니다(글자 하나가 칸 수의 두 배만큼의 글리프로 풀립니다). 옅은 층은 색 폰트 테이블(COLR 버전 0 · CPAL)로 넣고, 켜진 세그먼트는 보통의 글리프라서 어디서나 글자색으로 그려집니다.
- 옅은 층의 색은 폰트에 고정됩니다(기본은 반투명한 회색 — 밝은 바탕과 어두운 바탕 모두에서 보입니다). 글자색을 따라가지는 못합니다. 웹에서는 CSS로 바꿀 수 있습니다:

```css
@font-palette-values --lamp { font-family: "Han13Seg Ghost"; override-colors: 0 rgb(255 138 61 / 0.16); }
.display {
  font-family: "Han13Seg Ghost";
  font-palette: --lamp;                       /* 옅은 층의 색 바꾸기 (없어도 됩니다) */
  white-space: pre;                           /* 공백을 없애거나 합치지 않게 */
  text-decoration: underline transparent;     /* Firefox가 공백만 든 글도 그리게 */
}
```

- 색 폰트를 그리지 않는 환경에서는 보통 폰트와 똑같이 보입니다(옅은 층만 빠집니다). 예외: GDI로 글을 그리는 옛 방식의 Windows 앱에서는 이 폰트로 완성형 한글이 칸으로 풀리지 않습니다 — 그런 곳에서는 보통 폰트를 쓰세요.
- 브라우저는 보통 줄의 처음과 끝에 있는 공백을 없애고, 이어진 공백을 하나로 합칩니다. 빈 칸을 적은 대로 보이려면 `white-space: pre`(또는 `break-spaces`)를 쓰거나 줄바꿈 없는 공백(U+00A0)을 씁니다.
- **Firefox는 공백만 든 글 조각을 그리지 않습니다**(빈 칸만 있는 줄, 공백만 든 `<span>` — `white-space: pre`나 U+00A0이어도 마찬가지입니다). 글자와 한 조각에 든 공백은 그립니다. 보이지 않는 장식선을 주면 공백만 든 글도 그립니다: `text-decoration: underline transparent`. Chrome · Edge에는 이것이 없어도 됩니다.
- 확인한 환경: Windows의 Chrome · Edge · Firefox(옅은 층이 켜진 세그먼트 아래에 그려지는지 · 켜진 세그먼트가 글자색인지 · 빈 칸을 화면의 색으로 확인. Firefox의 빈 칸은 위의 장식선을 준 경우와 글자에 붙은 공백에서), DirectWrite · WPF(폭). **Safari 27(Mac · iPhone)의 캔버스**에서는, 같은 글을 다른 색으로 다시 그리면 켜진 세그먼트가 처음에 그린 색으로 나옵니다(같은 폰트 · 같은 글 · 같은 크기를 다시 그릴 때입니다. 글이나 크기가 다르면 제 색입니다). **문서의 글(HTML)에서는 색을 바꿔도 제 색으로 나옵니다**(Safari 27.0.1에서 눈으로 확인).
- 기본 진하기는 0.25입니다(`--ghost-alpha`로 바꿉니다). Python에서는 `han13seg.font.write_font(out, ghost=GhostLayer(alpha=0.15))`.

#### 색 층 말고: 가는 테두리

꺼진 세그먼트를 가는 테두리로 그리는 폰트도 있습니다. 색 테이블이 없는 보통의 폰트이고, 글자의 대응 · 풀림 · 폭 · 글리프의 순서가 보통 폰트와 같습니다.

```sh
python -m han13seg font --ghost-outline 2 --out build/font   # Han13SegOutline2-Regular — 꺼진 세그먼트를 굵기 2의 테두리로
python -m han13seg font --ghost-outline 3 --out build/font   # Han13SegOutline3-Regular — 좀 더 눈에 띄게
```

| 폰트 | 꺼진 세그먼트 | 색 |
|---|---|---|
| `Han13Seg` | 보이지 않음 | 글자색 |
| `Han13Seg Ghost` | 옅은 색 층 | 켜진 것은 글자색, 옅은 층은 폰트에 든 색(CSS로 바꿀 수 있음) |
| `Han13Seg Outline2` · `Han13Seg Outline3` | 가는 테두리 | 테두리도 글자색 |

- 폰트 하나로 되고, 어느 엔진에서나 글자색을 따릅니다. 테두리의 굵기는 글자 크기를 1000으로 본 단위입니다(굵기 2는 글자 크기 100px에서 0.2px). 글자가 작을수록 테두리가 옅어집니다.
- **macOS에서는 테두리가 더 굵고 진하게 보입니다.** macOS는 보통의 글리프를 조금 부풀려 그리기 때문입니다. 폰트 쪽에서는 끌 수 없고, CSS로 끕니다:

```css
.display { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
```

- ASCII의 칸에는 그 단계의 세그먼트(추가 묶음 포함)가 테두리로 그려집니다. 앞 칸에 붙은 마침표 · 쉼표는 켜진 것만 그립니다(그 칸의 꺼진 세그먼트는 앞 칸이 그립니다).
- 테두리가 세그먼트보다 굵어 들일 자리가 없는 값은 받지 않습니다.
- 색 폰트와 달리 **Firefox에서도 공백만 든 글 조각이 그려집니다** — 빈 칸만 있는 줄에도 꺼진 세그먼트가 보이고, 보이지 않는 장식선이 필요 없습니다.
- 확인한 환경: Windows의 Chrome · Edge · Firefox(같은 글의 폭이 보통 폰트와 같은지 · 테두리가 속이 빈 테두리로 그려지는지 · 빈 칸만 든 글)와 텍스트 엔진(DirectWrite · WPF · GDI — 폭이 보통 폰트와 같습니다. 색 폰트와 달리 GDI에서도 완성형 한글이 풀립니다).
- Python에서는 `write_font(out, ghost=GhostOutline(2))`.

### 대각선 처리의 변형

대각선이 이웃한 세그먼트와 겹치는 자리를 어떻게 나누는지에 따라 다섯 가지 모양이 있습니다.

| 변형 | 대각선이 겹치는 자리를 반씩 나누는 상대 | 13 (한글만) | 14 · 16 |
|---|---|---|---|
| Jack | 없음 — 대각선만 깎입니다 | ○ | ○ |
| Jail | 가운데 세로, 나뉜 가운데 가로의 조각 | ○ | ○ |
| Cage | Jail + 바깥 세로 | ○ | ○ |
| Crack | Cage + 위아래 가로 | ○ | ○ |
| Casket | 가운데 세로만 | | ○ |

14 · 16은 다섯 변형마다 추가(+) 묶음이 있는 것(세그먼트의 수 뒤에 `.2` — 마침표의 점과 쉼표의 꼬리가 칸 사이에 놓입니다)과 없는 것(마침표 · 쉼표가 제 칸에 그려집니다)으로 나뉘어 열씩입니다. 모두 24종입니다.

```sh
python -m han13seg font --variant jail --out build/font                    # Han13Seg16.2Jail-Regular
python -m han13seg font --variant jail --ascii-no-extra --out build/font   # Han13Seg16Jail-Regular — 추가 묶음 없이
python -m han13seg font --variant jail --ascii-level 13 --out build/font   # Han13Seg13Jail-Regular — 한글과 공백만
python -m han13seg font --variant all --out build/font                     # 24종 모두
python -m han13seg font --variant all --ghost --out build/font             # 꺼진 세그먼트가 보이는 24종 (--ghost-outline N도 됩니다)
```

- 14 · 16은 ASCII를 그리는 세그먼트의 수입니다. 한글은 언제나 13세그먼트이고, 14 · 16 폰트에도 들어 있습니다.
- 13 폰트에는 ASCII가 없어서 글꼴 목록의 다음 폰트가 그립니다: `font-family: "Han13Seg 13 Jail", "Han13Seg 16.2 Jail";`. 두 폰트로 나뉘면 한글 바로 뒤의 마침표 · 쉼표가 앞 칸에 붙지 않고 제 칸을 가집니다. 붙게 하려면 `14.2` · `16.2` 폰트 하나만 씁니다.
- Jail · Cage · Crack에서는 나뉜 가운데 가로의 조각과 대각선이 칸의 가운데를 향해 고르게 모입니다. 13세그먼트의 통짜 가운데 가로는 파이지 않습니다. Casket은 13세그먼트에서 Jail과 거의 같아 내지 않습니다.
- 어느 세그먼트를 켜는지는 변형과 무관합니다. 변형은 패키지에 든 글리프를 처음 체계(`han13seg.basesystem`)의 도형으로 그립니다. `--variant` 없이 만든 기본 폰트(`Han13Seg`)는 한글도 ASCII도 Casket의 모양입니다.
- Python에서는 `han13seg.font.write_variant(out, "jail", 16)`.

### 영문 · 숫자 · 기호

인쇄되는 ASCII(U+0021–U+007E) 94자가 폰트에 함께 듭니다. 한글(13세그먼트)과 구분되도록, 더 잘게 나눈 **16세그먼트**로 그립니다(위 · 아래 · 가운데 가로가 둘로 나뉜 모습).

```sh
python -m han13seg font --out build/font                          # 기본: ASCII는 16세그먼트
python -m han13seg font --ascii-level 13 --out build/font         # 13세그먼트 단계로 (14도 있습니다)
python -m han13seg font --no-ascii --out build/font               # 한글과 공백만
python -m han13seg font --ascii my-glyphs.json --out build/font   # 세그먼트 작업대에서 내보낸 다른 파일의 글리프로
python -m han13seg font --ascii-no-extra --out build/font         # 추가(+) 묶음 없이
```

- 글리프는 `spec/glyphs/ascii-13seg-glyphs.json` · `ascii-14seg-glyphs.json` · `ascii-16seg-glyphs.json`이 정합니다(세그먼트의 수마다 파일 하나). 코드가 쓰는 표(`src/han13seg/_ascii_table.py`)는 거기서 만든 생성물이고, 손으로 고치지 않습니다: `python tools/gen_ascii_table.py`로 다시 만들고 `--check`로 대조합니다.
- 그 단계에서 보이는 세그먼트로 그립니다. 겹치는 세그먼트를 깎는 것은 한글과 같습니다.
- **마침표 · 쉼표**(켜진 자리가 모두 추가(+) 묶음인 글자)는 앞 칸에 붙을 수 있으면 **폭 없이** 앞 칸과 다음 칸 사이에 그려집니다. 하드웨어에서 "16 + 2"가 한 자리인 것을 따른 잠정 동작입니다. 붙을 수 없으면 제 칸을 가집니다:
  - 줄이나 글 조각의 맨 앞에 있을 때
  - 앞 칸에 이미 하나가 붙었을 때 (`...`은 점 셋으로 보입니다)
  - 앞 칸이 같은 세그먼트를 이미 켜고 있을 때
  - `ccmp`가 꺼졌거나, 앞 글자와 다른 폰트 · 다른 글 조각으로 나뉘었을 때
  - 앞이 폰트에 없는 글자일 때. 보이지 않는 서식 문자(폭 없는 공백 U+200B · 폭 없는 결합자 등)가 사이에 있을 때도 그렇습니다
- **빈 칸(공백 · 줄바꿈 없는 공백) 바로 뒤에서는 그 빈 칸의 자리에 놓입니다.** 빈 칸의 점이 켜진 모습이라, ` .5`는 두 칸(점만 켜진 칸과 5)이고 점이 두 칸 사이에 있습니다. 폰트 안에서는 빈 칸의 폭을 없애고 마침표가 제 칸을 갖는 방식입니다 — 브라우저가 줄의 처음과 끝에 있는 공백을 없애도 점이 줄 밖으로 나가지 않습니다.
- 이 규칙은 세그먼트 작업대의 미리보기와 같습니다. 한글의 칸 뒤에도 붙습니다.
- 확인한 환경: Windows의 Chrome · Edge · Firefox와 DirectWrite · WPF에서는 위의 규칙대로 붙습니다. GDI로 글을 그리는 옛 방식의 Windows 앱에서는 한글 바로 뒤의 마침표 · 쉼표가 붙지 않고 제 칸을 가지며, GDI+에서는 어디서도 붙지 않습니다(모두 제 칸). 붙지 않는 환경에서도 겹쳐 그려지지는 않습니다(빈 칸 뒤의 마침표도 그런 환경에서는 빈 칸과 따로 제 칸을 가집니다). Chrome · Edge의 **캔버스**(`fillText` · `measureText`)는 글을 공백에서 나눠 풀기 때문에 빈 칸 뒤의 마침표가 빈 칸과 따로 놓입니다(` .5`가 세 칸). 글자 뒤에 붙는 것은 캔버스에서도 같고, Firefox의 캔버스는 문서의 글과 같습니다. **Firefox와 줄바꿈 없는 공백**: Firefox는 글에 보통의 공백(U+0020)이 하나도 없으면 줄바꿈 없는 공백(U+00A0)을 따로 떼어 풉니다. 그때는 그 뒤의 마침표 · 쉼표가 빈 칸의 자리에 놓이지 않고, 빈 칸과 마침표가 각각 제 칸을 가집니다(`A` · 줄바꿈 없는 공백 · `.5`가 네 칸). 같은 글에 보통의 공백이 하나라도 있으면 규칙대로입니다. 어느 쪽이든 겹쳐 그려지는 것은 없습니다. **Firefox와 소프트 하이픈**: Firefox는 소프트 하이픈(U+00AD)을 글을 풀기 전에 빼 버립니다. 글자 · 소프트 하이픈 · 마침표가 이어져 있고 바로 그 자리에서 줄이 바뀌면, 마침표가 폭 없는 모양인 채로 다음 줄의 처음에 놓입니다(점의 절반이 줄 밖에 그려집니다). Safari 27(Mac · iPhone)에서도 붙습니다(문서에 놓인 글의 폭으로 확인).
- `--ascii-no-extra`로 만들면 추가(+) 묶음 없이 그립니다(점과 꼬리를 낼 수 없는 디스플레이처럼). 마침표 · 쉼표는 글리프 파일에 따로 정해 둔 "추가 묶음을 껐을 때의 모양"으로 제 칸에 그려집니다(보통의 글자가 되므로 ` .5`는 세 칸입니다). 그 모양을 정해 두지 않아 아무것도 켜지지 않는 글자는 빈 칸으로 들어가고, 만들 때 알려 줍니다.
- 꺼진 세그먼트 폰트(`--ghost`)에도 함께 듭니다. ASCII 칸에는 그 단계의 세그먼트 전부(추가 묶음 포함)가 옅게 깔립니다.
- Python에서는 `han13seg.asciitable.table(16)`으로 표를 읽습니다. 폰트 빌더에는 `write_font(out)`(기본) · `write_font(out, ascii=AsciiGlyphs.builtin(13))` · `write_font(out, ascii=AsciiGlyphs.builtin(16, extras=False))`(추가 묶음 없이) · `write_font(out, ascii=None)`(넣지 않기)처럼 넘기고, 파일에서 읽은 글리프는 `AsciiGlyphs.from_file(path, level)`로 넘깁니다(버전 문자열에 그 단계의 세그먼트 수와 파일의 해시 앞자리가 적힙니다. 경로는 적히지 않습니다).
- 변환 코어(`encode` · `decode`)는 아직 ASCII를 다루지 않습니다.

### 세그먼트의 생김새 조정

`tools/segment-style/index.html`을 브라우저로 엽니다. 설치할 것이 없습니다. 두께(`stroke`)와 칸 폭(`advance`)을 움직이면 문장, 크기별 미리보기, 글리프 40개가 바로 다시 그려집니다. 미리보기는 폰트 빌더와 같은 식으로 그리므로, 보이는 대로 폰트가 나옵니다.

- "값 복사"는 `SegmentStyle(stroke=…, advance=…)`를 복사합니다.
- "만드는 명령 복사"는 그 값으로 폰트를 만드는 명령을 복사합니다.

```sh
python -m han13seg font --stroke 9 --advance 640 --out build/font
python -m han13seg font --gap 3 --out build/font     # 깎은 자리의 틈을 바꿔서
```

폰트 빌더가 받지 않는 값(칸보다 좁은 폭, 깎고 나면 거의 남지 않는 세그먼트가 생기는 두께 등)은 페이지가 바로 알려 줍니다. 다만 한글의 세그먼트만 보므로, ASCII까지 넣을 때 더 일찍 걸리는 두께(기본 틈에서 28.75쯤부터)는 만들 때 알려 줍니다 — 그럴 때는 `--no-ascii`나 `--ascii-level 13`을 씁니다. 이 페이지는 생성물입니다. 틀(`tools/segment-style/template.html`)이나 `SegmentStyle`의 기본값을 바꾸면 `python tools/gen_segment_style_page.py`로 다시 만듭니다. 글리프 JSON을 바꿨다면 `python tools/gen_glyph_table.py`를 먼저 돌립니다.

### 세그먼트 작업대 — 영문 · 숫자 · 기호의 글리프 에디터와 세그먼트 디자이너

`tools/segment-lab/index.html`을 브라우저로 엽니다. 설치할 것이 없습니다. 한글이 아닌 글자(인쇄되는 ASCII 94자)를 세그먼트로 어떻게 보일지 정하는 도구입니다. **글리프는 들어 있지 않습니다** — 빈 표에서 시작해, 정한 것을 파일로 내보냅니다.

세그먼트는 나무를 이룹니다. 세그먼트를 자르면 그 아래에 조각이 달리고, "단계"는 그 나무를 얼마나 깊이 펼쳐 쓰는가입니다. 처음 들어 있는 체계는 세 단계입니다.

| 단계 | 세그먼트 | 앞 단계에서 달라지는 것 |
|---|---|---|
| 1 | 13 | 한글과 같은 13개 |
| 2 | 14 | 가운데 가로(G)를 둘로 |
| 3 | 16 | 위 가로(A)와 아래 가로(D)를 둘로 |
| 추가(+) | +2 | 마침표의 점(DP)과 쉼표의 꼬리(CM). 칸과 칸 사이에 놓입니다. 켜고 끌 수 있습니다. 점의 지름은 세그먼트 두께의 1.1배입니다. 쉼표의 꼬리는 점 쪽이 넓고 끝으로 갈수록 가늡니다: 점 안에서 시작하는 막대를 점이 깎아 틈 하나만 남기고, 왼쪽을 비스듬한 선(`slice`)으로 잘라 냅니다. 굵기 25부터는 꼬리가 점에 깎이지 않고 이어집니다 |

- **글리프 에디터** — 글자를 고르고 세그먼트를 눌러 켜고 끕니다. 글리프는 가장 잘게 나눈 조각으로 기억하므로, 단계를 바꿔 보기만 해서는 아무것도 잃지 않습니다. 낮은 단계에서 켠 세그먼트는 높은 단계에서도 같은 모양입니다(조각이 모두 켜집니다). 높은 단계에서 조각 일부만 켠 세그먼트는 낮은 단계에서 켜진 것으로 볼지 꺼진 것으로 볼지를 고릅니다 — 낮은 단계로 내려갈 때 모양을 잃는 자리는 이것 하나입니다. 추가 세그먼트를 끄면 보통은 그 조각만 빠진 모양이 됩니다. 마침표 · 쉼표처럼 그러면 아무것도 남지 않는 글자는, 추가 세그먼트를 끈 채로 "추가 세그먼트를 껐을 때의 모양 따로 정하기"를 눌러 그때의 모양을 그 글자에만 따로 정합니다.
- 통짜를 평평하게 나눈 조각은 그릴 때 틈의 절반씩 물러납니다. 조각 사이에 다른 세그먼트 사이와 같은 틈이 보입니다(미리보기 · 에디터 · 폰트가 같습니다).
- **세그먼트 디자이너** — 세그먼트를 옮기고, 누른 자리에서 자르고, 한 부분을 점으로 떼어 내고, 새 막대나 점을 놓고, 따로 놓은 세그먼트를 다른 세그먼트의 조각으로 넣습니다. 자를 때는 자른 끝의 모양을 고릅니다: **뾰족하게**(두 조각이 자른 자리에서 끝 여백만큼 물러납니다 — 그 자리에 다른 세그먼트가 이어질 때) 또는 **평평하게**(통짜를 그 자리에서 수직으로 나눈 모양으로, 두 조각의 끝점이 같은 자리입니다. 그릴 때는 틈의 절반씩 물러납니다). 막대의 끝 모양은 나중에 따로 고칠 수도 있습니다. 평평하게 나눈 조각 사이로 다른 막대의 뾰족한 끝이 들어올 때, 조각의 깎임 순서를 그 막대보다 크게 주면 조각의 모서리만 비스듬히 빠지고 그 막대는 깎이지 않습니다(처음 체계의 가로 조각이 그렇습니다). 굵어서 겹치는 세그먼트는 "깎임 순서"가 큰 쪽이 깎여 그려집니다(같은 단계에서 함께 보이는 것끼리 따집니다. 폰트와 같은 계산입니다). 한쪽만 깎지 않고 **반씩 나누게** 하려면 막대의 "반씩 나누는 상대"에 상대 막대의 이름을 적습니다(깎임 순서와 무관합니다. 한쪽에만 적어도 되고, 그 막대의 조각에도 걸리며, 적은 막대의 조각도 가리킵니다) — 처음 체계의 대각선과 가운데 세로가 그렇습니다. 점은 깎이지 않지만 순서는 가집니다 — 자기보다 순서가 큰 막대를 깎습니다. 깎고 나면 거의 남지 않는 세그먼트가 생기면 디자이너가 알려 줍니다(그 단계는 폰트로 만들 수 없습니다). 체계를 고치면 이미 정한 글리프가 따라옵니다(자른 세그먼트가 켜져 있었으면 두 조각이 켜집니다).
- **점검** — 고른 단계에서 모양이 같아지는 글자, 아무것도 켜지지 않는 글자, 한글 자모와 켜진 자리가 같은 글자를 알려 줍니다.
- **내보내기 · 불러오기** — JSON으로 복사하거나 파일로 저장합니다. 작업 내용은 그 브라우저에만 저장되므로, 남겨 두려면 파일로 저장합니다. 글리프 파일에는 세그먼트 체계가 함께 들어 있어서, 불러오면 그 파일의 체계로 바뀝니다. 지금의 체계가 처음 체계와 다르면 이 탭이 알려 줍니다 — 처음 체계로 바꾸려면 대각선 처리(아래 "대각선 처리의 변형")를 고르고 "세그먼트 체계를 처음 상태로"를 누릅니다(글리프는 남습니다).

내보내는 파일은 둘입니다. 형식은 아직 잠정입니다.

| `format` | 내용 |
|---|---|
| `han13seg-segment-system` | 세그먼트 체계: 세그먼트의 위치(`line` · `at`)와 나무(`parent` · `split`), 겹칠 때 깎이는 순서(`rank`)와 반씩 나누는 상대(`half`), 막대의 평평한 끝(`flat`), 반씩 가르는 선이 향하는 점(`aim`), 막대를 비스듬히 자르는 선(`slice` — 첫 점에서 둘째 점으로 갈 때 왼쪽이 남습니다. 위에서 아래로 그은 선이면 화면의 오른쪽), 단계의 수 |
| `han13seg-segment-glyphs` | 세그먼트 체계와 글리프. 글리프의 정본은 `atoms`(켜진 맨 끝 조각)와, 따로 정한 글자에만 있는 `noExtra`(추가 묶음을 껐을 때 켜지는 조각)입니다. `tables`는 단계마다의 표를 거기서 계산한 것입니다 |

깎임 순서는 세그먼트마다 언제나 적습니다(0도). **세그먼트 어디에도 `rank`가 없는 파일**은 그 항목이 생기기 전에 내보낸 것으로 보고, 그때의 처음 체계의 순서(가운데 세로 1 · 대각선 2, 조각은 뿌리를 따름)로 읽습니다 — 작업대와 `han13seg.segsystem`이 같은 규칙입니다. 작업대는 불러온 파일을 다듬어 받고(모르는 조각을 빼고, 좌표를 소수 둘째 자리로 맞추는 등), `han13seg.segsystem`은 다듬지 않고 말이 되지 않는 파일을 거절합니다.

세그먼트의 좌표는 글리프 에디터와 같은 칸(가로 4–96, 세로 4–168)을 씁니다. 막대의 뾰족한 끝은 중심선의 끝점보다 두께의 절반만큼 더 나갑니다. 평평한 끝(`flat`: `start` · `end` · `both` — 중심선의 첫 점 쪽 · 둘째 점 쪽 · 양쪽. 적지 않으면 두 끝이 모두 뾰족합니다)은 끝점에서 수직으로 끝나고, **그릴 때 틈(`gap`)의 절반만큼 물러납니다** — 끝점을 같은 자리로 적은 두 조각 사이에 틈이 생기고, 폰트를 만들 때 준 틈을 따라갑니다. 뾰족하게 자른 조각은 자른 자리에서 "끝 여백"만큼 물러나는데(좌표에 적힙니다), 처음 값 10은 기존 세그먼트가 모서리에서 물러난 만큼과 같습니다.

처음 체계에서 가로 셋(위 A · 가운데 G · 아래 D)의 조각은 모두 평평하게 잘려 있고, 깎임 순서가 가운데 세로(1)와 대각선(3) 사이인 2입니다. **가로가 통짜이면 가운데 세로가 그 가로에 깎이고, 가로가 둘로 나뉘면 그 조각이 가운데 세로의 뾰족한 끝에 자리를 내줍니다** — 조각 사이에는 틈이 있고, 가운데 세로가 들어오는 모서리만 비스듬히 빠집니다. 그래서 가운데 세로선이 이어져 보입니다: 13세그먼트 단계에서는 가운데 세로의 위아래가 모두 깎이고, 14세그먼트 단계에서는 가운데 가로의 조각이 파이며(가운데 세로의 가운데 쪽 끝은 뾰족한 그대로), 16세그먼트 단계에서는 가운데 세로가 깎이지 않습니다. 대각선은 조각에도 자리를 내주므로 어느 단계에서나 같은 모양입니다. 대각선과 가운데 세로는 어느 단계에서나 겹치는 자리를 반씩 나눕니다(`half`).

이 페이지는 생성물입니다. `tools/segment-lab/`의 `template.html`(틀) · `core.js`(계산) · `ui.js`(화면)를 고쳤거나, `SegmentStyle`의 기본값 · 글리프 JSON을 바꿨으면 `python tools/gen_segment_lab_page.py`로 다시 만듭니다(글리프 JSON을 바꿨을 때는 `python tools/gen_glyph_table.py`를 먼저). 작업대에서 내보낸 글리프 파일은 폰트 빌더가 읽습니다(위의 "영문 · 숫자 · 기호").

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
python tools/gen_segment_lab_page.py     # 세그먼트 작업대 페이지를 다시 만듭니다 (--check로 확인만)
python tools/gen_readme_images.py        # 이 문서의 그림을 폰트에서 다시 만듭니다 (--check로 확인만)
python tools/build_release.py            # 배포 묶음: 기본 폰트와 변형 24종 × (보통 · 옅은 층 · 테두리 2 · 3)을 zip 하나로 (build/release/)
```

글리프 JSON을 바꾸고 표와 두 페이지(조정 도구 · 세그먼트 작업대)를 다시 만들지 않으면 테스트가 실패합니다. `SegmentStyle`의 기본값을 바꿨을 때도 두 페이지를 다시 만듭니다. Node.js가 있으면, 조정 도구의 JavaScript가 폰트 빌더와 같은 도형을 내는지도 테스트가 직접 돌려 봅니다.

재조합 규칙은 글리프 에디터에서 먼저 검증됐습니다. `tests/data/editor_parity.json`은 에디터의 변환 코드가 낸 결과를 적어 둔 표이고, 테스트가 Python 코어의 결과를 이 표와 맞춰 봅니다.

## 라이선스

- **코드와 그 밖의 파일**: [Apache License 2.0](LICENSE). 저작권 표기는 [NOTICE](NOTICE)에 있습니다.
- **만들어진 폰트 파일**(`.ttf` · `.woff2`): [SIL Open Font License 1.1](OFL.txt). 예약한 폰트 이름(Reserved Font Name)은 없습니다. 폰트를 다시 배포할 때는 `OFL.txt`를 함께 넣어 주세요. 폰트로 만든 문서나 그림에는 이 라이선스가 걸리지 않습니다.

## English summary

**han13seg** is a way to write Korean on 13-segment displays, with a font that does it for ordinary text. (A 13-segment cell is a 14-segment cell whose middle bar is not split.)

- **One letter per cell.** Hangul syllables are written out as a row of letters (*jamo*) instead of being stacked into blocks. There are 40 glyphs: 19 consonants and 21 vowels. The 11 consonant clusters that can end a syllable take two cells.
- **The font** (TrueType, WOFF2) breaks syllables into cells by itself, using OpenType substitution. The text stays normal Unicode, so copying and searching still work. Latin letters, digits and symbols (printable ASCII) are drawn with 14 or 16 segments. There are five styles of diagonal strokes, and versions that also show the unlit segments (see the [samples](#견본)).
- **The Python package** converts Hangul text and spaces to 16-bit cell values and back. It does not handle Latin letters, digits or symbols yet: `encode` raises an error for them unless you pass `errors="replace"` or `errors="ignore"`. It needs Python 3.11 or later and has no required dependencies.

Build the font:

```sh
pip install -e ".[font]"
python -m han13seg font --out build/font     # Han13Seg-Regular.ttf, .woff2
python tools/build_release.py                # every variant, in one zip
```

Convert text:

```python
import han13seg
cells = han13seg.encode("값이 싸다")
han13seg.decode(cells)                       # '값이 싸다'
```

The rest of the documentation is in Korean. Code and other files are licensed under the [Apache License 2.0](LICENSE); the built font files are licensed under the [SIL Open Font License 1.1](OFL.txt).
