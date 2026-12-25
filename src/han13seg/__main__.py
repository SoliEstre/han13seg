"""명령줄 도구.

    python -m han13seg validate spec/glyphs/hangul-13seg-glyphs.json
    python -m han13seg encode "값이 싸다"     # 첫 줄에 자모 키, 둘째 줄에 셀(16진)을 출력합니다
    python -m han13seg decode <셀 ...>       # encode가 출력한 둘째 줄의 16진 값을 넣습니다
    python -m han13seg font --out build/font # 폰트(.ttf · .woff2)를 만듭니다. fontTools가 필요합니다
    python -m han13seg font --stroke 9 --advance 640   # 세그먼트의 두께와 칸 폭을 바꿔서 만듭니다
    python -m han13seg font --ascii-level 13 # 영문 · 숫자 · 기호를 13세그먼트 단계로 (기본 16)
    python -m han13seg font --no-ascii       # 한글과 공백만

끝낼 때의 코드: 0 = 성공 · 1 = 검증 실패 또는 변환할 수 없는 입력 · 2 = 파일을 열 수 없음 또는 잘못된 사용법.
"""

from __future__ import annotations

import argparse
import os
import sys

from . import cells, glyphfile, segments
from .jamo import Role, tokenize


def _validate(args: argparse.Namespace) -> int:
    try:
        report = glyphfile.validate_file(args.path)
    except OSError as error:
        print(f"파일을 읽을 수 없습니다: {error}", file=sys.stderr)
        return 2

    for finding in report.errors:
        print(f"오류  {finding}")
    for finding in report.proposals:
        print(f"제안  {finding}")

    passed = report.passed(strict=args.strict)
    summary = f"글리프 {report.glyph_count}개, 오류 {len(report.errors)}건, 제안 규칙 어긋남 {len(report.proposals)}건"
    print(f"{'통과' if passed else '실패'}: {summary}")
    return 0 if passed else 1


def _keys_line(text: str, errors: str) -> str:
    """셀 하나에 글자 하나씩 대응하는 줄을 만듭니다. `encode`와 같은 규칙을 따릅니다."""
    line: list[str] = []
    for token in tokenize(text):
        if token.role is not Role.OTHER or token.char == " ":
            line.append(token.char)
        elif errors == "replace":
            line.append(" ")
    return "".join(line)


def _encode(args: argparse.Namespace) -> int:
    try:
        encoded = cells.encode(args.text, errors=args.errors)
    except cells.EncodeError as error:
        print(error, file=sys.stderr)
        return 1
    print(_keys_line(args.text, args.errors))
    print(" ".join(f"{cell:04X}" for cell in encoded))
    return 0


def _decode(args: argparse.Namespace) -> int:
    values = []
    for word in args.cells:
        try:
            values.append(int(word, 16))
        except ValueError:
            print(f"16진 셀 값이 아닙니다: {word!r} (encode가 출력한 둘째 줄의 값을 넣습니다)", file=sys.stderr)
            return 1
    try:
        print(cells.decode(values, errors=args.errors))
    except cells.DecodeError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _font(args: argparse.Namespace) -> int:
    try:
        from . import font
    except ImportError as error:
        print(f'폰트를 만들려면 fontTools가 필요합니다: pip install "han13seg[font]" ({error})', file=sys.stderr)
        return 2
    values = {name: getattr(args, name) for name in ("stroke", "advance", "gap") if getattr(args, name) is not None}
    try:
        # 변형마다 만들 수 있는 두께 · 틈이 다릅니다. 변형을 골랐으면 아래에서 그 변형으로 따집니다.
        style = font.SegmentStyle(**values) if args.variant is None else None
    except ValueError as error:
        print(f"이 값으로는 폰트를 만들 수 없습니다: {error}", file=sys.stderr)
        return 2
    chosen = [bool(args.ghost or args.ghost_alpha is not None), args.ghost_outline is not None]
    if sum(chosen) > 1:
        print("--ghost(--ghost-alpha)와 --ghost-outline은 하나만 고릅니다 (폰트 하나에 방법 하나)", file=sys.stderr)
        return 2
    try:
        if args.ghost_outline is not None:
            ghost = font.GhostOutline(args.ghost_outline)
        else:
            ghost = font.GhostLayer(alpha=args.ghost_alpha) if args.ghost_alpha is not None else font.GhostLayer() if args.ghost else None
    except ValueError as error:
        print(f"이 값으로는 폰트를 만들 수 없습니다: {error}", file=sys.stderr)
        return 2
    if args.variant is not None:
        if args.ascii is not None or args.no_ascii:
            print("--variant는 --ascii · --no-ascii와 함께 쓸 수 없습니다 (13세그먼트 변형은 한글만 담습니다)", file=sys.stderr)
            return 2
        if args.variant == "all":
            kinds = [kind for kind in font.variant_kinds() if args.ascii_level in (None, kind[0]) and not (args.ascii_no_extra and kind[2])]
        else:
            kinds = [(args.ascii_level if args.ascii_level is not None else 16, args.variant, not args.ascii_no_extra)]
        try:
            if not kinds:
                raise ValueError(f"{args.ascii_level}세그먼트 변형 폰트는 없습니다 (13 · 14 · 16)")
            styles = {variant: font.SegmentStyle(**values, variant=variant) for _, variant, _ in kinds}
            for count, variant, extras in kinds:  # 하나라도 안 되면 아무것도 쓰지 않습니다
                font.check_variant(variant, count, style=styles[variant], ghost=ghost, extras=extras)
            for count, variant, extras in kinds:
                for path in font.write_variant(args.out, variant, count, style=styles[variant], ghost=ghost, extras=extras).values():
                    print(f"{path} ({path.stat().st_size:,} bytes)")
        except ValueError as error:
            print(f"이 값으로는 폰트를 만들 수 없습니다: {error}", file=sys.stderr)
            return 2
        except ImportError as error:
            print(f'WOFF2를 쓰려면 brotli가 필요합니다: pip install "han13seg[font]" ({error})', file=sys.stderr)
            return 2
        except OSError as error:
            print(f"폰트를 쓸 수 없습니다: {error}", file=sys.stderr)
            return 2
        return 0
    if args.no_ascii and (args.ascii is not None or args.ascii_level is not None or args.ascii_no_extra):
        print("--no-ascii는 --ascii · --ascii-level · --ascii-no-extra와 함께 쓸 수 없습니다", file=sys.stderr)
        return 2
    extras = not args.ascii_no_extra
    try:
        if args.no_ascii:
            ascii_set = None
        elif args.ascii is None:
            # 패키지에 든 표. 세그먼트의 수(13 · 14 · 16)로 고르고, 주지 않으면 기본 단계입니다.
            segments_count = args.ascii_level if args.ascii_level is not None else font.asciitable.DEFAULT_SEGMENTS
            ascii_set = font.AsciiGlyphs.builtin(segments_count, extras=extras) if (args.ascii_level is not None or not extras) else font.DEFAULT_ASCII
        else:
            from . import segsystem

            loaded = segsystem.load(args.ascii)
            level = None
            if args.ascii_level is not None:
                # 세그먼트의 수로 단계를 고릅니다. 그 수인 단계가 하나일 때만 고를 수 있습니다.
                counts = loaded.system.counts()
                labels = ", ".join(f"{plain}+{extra}" if extra else str(plain) for plain, extra in counts)
                matches = [level for level, (plain, _) in enumerate(counts) if plain == args.ascii_level]
                if not matches:
                    raise ValueError(f"이 파일에는 {args.ascii_level}세그먼트 단계가 없습니다 (있는 것: {labels})")
                if len(matches) > 1:
                    raise ValueError(
                        f"이 파일에는 {args.ascii_level}세그먼트인 단계가 여럿이라 수로는 고를 수 없습니다 (있는 것: {labels}). "
                        "--ascii-level 없이 만들면 가장 세밀한 단계로 만들어집니다"
                    )
                level = matches[0]
            # 파일을 다시 읽어 출처 표시(세그먼트의 수 · 내용의 해시 앞자리)를 붙입니다 — 버전 문자열에 들어갑니다.
            ascii_set = font.AsciiGlyphs.from_file(args.ascii, level, extras=extras)
    except ValueError as error:
        print(f"ASCII 글리프를 쓸 수 없습니다: {error}", file=sys.stderr)
        return 2
    try:
        paths = font.write_font(args.out, style=style, ghost=ghost, ascii=ascii_set)
    except ValueError as error:  # 글리프의 도형을 만들 수 없는 경우
        print(f"이 값으로는 폰트를 만들 수 없습니다: {error}", file=sys.stderr)
        return 2
    except ImportError as error:  # WOFF2에는 brotli가 필요합니다
        print(f'WOFF2를 쓰려면 brotli가 필요합니다: pip install "han13seg[font]" ({error})', file=sys.stderr)
        return 2
    except OSError as error:
        print(f"폰트를 쓸 수 없습니다: {error}", file=sys.stderr)
        return 2
    for path in paths.values():
        print(f"{path} ({path.stat().st_size:,} bytes)")
    blank = ascii_set.blank_codes() if ascii_set else []
    if blank:  # 추가 묶음 없이 그리는데, 그때의 모양을 따로 정하지 않은 글자
        print(f"알림: 이 구성에서는 아무것도 켜지지 않아 빈 칸으로 들어간 글자가 있습니다: {' '.join(chr(code) for code in blank)}", file=sys.stderr)
    return 0


def _prepare_stream(stream: object) -> None:
    """한글을 내보낼 수 있게 출력 스트림을 손봅니다.

    스트림의 인코딩이 한글을 담을 수 있으면 그대로 둡니다(사용자가 정한 인코딩과
    `PYTHONIOENCODING`을 존중합니다). 담을 수 없고 사용자가 따로 정하지 않았을 때만
    UTF-8로 바꿉니다. 어느 경우든 내보낼 수 없는 글자는 오류 대신 `\\uXXXX`로 적습니다.
    """
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        "가ㄱㅏ".encode(encoding)
        can_encode_hangul = True
    except (UnicodeEncodeError, LookupError):
        can_encode_hangul = False
    if can_encode_hangul or os.environ.get("PYTHONIOENCODING"):
        reconfigure(errors="backslashreplace")
    else:
        reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="han13seg", description="한글 13세그먼트 표기 도구")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="글리프 JSON을 검증합니다")
    validate.add_argument("path", help="글리프 JSON 파일")
    validate.add_argument("--strict", action="store_true", help="제안 규칙의 어긋남도 실패로 칩니다")
    validate.set_defaults(run=_validate)

    encode = commands.add_parser("encode", help="텍스트를 자모 키와 셀(16진)로 바꿉니다")
    encode.add_argument("text")
    encode.add_argument("--errors", choices=("strict", "replace", "ignore"), default="strict")
    encode.set_defaults(run=_encode)

    decode = commands.add_parser("decode", help="셀(16진) 목록을 텍스트로 되돌립니다")
    decode.add_argument("cells", nargs="+", help="16진 셀 값 (encode가 출력한 둘째 줄)")
    decode.add_argument("--errors", choices=("strict", "replace", "ignore"), default="strict")
    decode.set_defaults(run=_decode)

    font = commands.add_parser("font", help="폰트(.ttf · .woff2)를 만듭니다")
    font.add_argument("--out", default="build/font", help="결과를 둘 폴더 (기본: build/font)")
    font.add_argument("--stroke", type=float, help="세그먼트의 두께 (기본값은 SegmentStyle에 있습니다)")
    font.add_argument("--advance", type=int, help="칸 하나의 폭, 폰트 단위 (1000 = 글자 크기)")
    font.add_argument("--gap", type=float, help="겹치는 세그먼트를 깎아 낼 때 두는 틈 (기본값은 SegmentStyle에 있습니다)")
    font.add_argument("--ghost", action="store_true", help="꺼진 세그먼트가 옅게 보이는 폰트를 만듭니다 (Han13Seg Ghost)")
    font.add_argument("--ghost-alpha", type=float, metavar="0-1", help="옅은 층의 진하기. 주면 --ghost도 켜집니다 (기본 0.25)")
    font.add_argument("--ghost-outline", type=int, metavar="N", help="꺼진 세그먼트를 굵기 N의 가는 테두리로 그린 폰트를 만듭니다 (폰트 단위. 2나 3. Han13Seg OutlineN)")
    font.add_argument("--variant", choices=(*segments.VARIANTS, "all"), help="대각선 처리의 변형 폰트를 만듭니다 (Han13Seg 16.2 Jail). --ascii-no-extra이면 추가 묶음이 없는 것(Han13Seg 16 Jail). 세그먼트의 수는 --ascii-level(기본 16, 13은 한글만). all이면 내는 변형 전부")
    font.add_argument("--ascii", metavar="FILE", help="한글이 아닌 글자(ASCII)의 글리프를 이 파일에서 읽습니다 (세그먼트 작업대가 내보낸 파일). 기본은 패키지에 든 표")
    font.add_argument("--ascii-level", type=int, metavar="N", help="ASCII를 몇 세그먼트로 그릴지 (13 · 14 · 16). 기본은 16. 파일을 줬을 때의 기본은 그 파일의 가장 세밀한 단계")
    font.add_argument("--ascii-no-extra", action="store_true", help="ASCII를 추가(+) 묶음 없이 그립니다. 마침표 · 쉼표는 그때의 모양을 따로 정해 둔 것으로 그려집니다")
    font.add_argument("--no-ascii", action="store_true", help="ASCII를 넣지 않습니다 (한글과 공백만)")
    font.set_defaults(run=_font)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _prepare_stream(_stream)
    sys.exit(main())
