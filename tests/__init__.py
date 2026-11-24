"""테스트 묶음.

레포 루트에서 `python -m unittest`로 돌립니다. 패키지를 설치하지 않고도 돌 수 있게
`src/`를 가져오기 경로의 맨 앞에 넣습니다.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GLYPH_FILE = ROOT / "spec" / "glyphs" / "hangul-13seg-glyphs.json"

_SRC = str(ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
