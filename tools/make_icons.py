# -*- coding: utf-8 -*-
"""앱 아이콘 생성.

그림책 라이브러리(C:\\picture_book_library)의 삽화 한 장을 정사각형으로 잘라
PWA 아이콘 4종을 만든다. 원본은 이 저장소에 두지 않고, 생성된 PNG 만 커밋한다.

사용법:
    py tools/make_icons.py
    py tools/make_icons.py "다른/그림.png" 0.47
        두 번째 인자는 가로 방향에서 주제가 놓인 위치(0~1). 기본 0.466.
"""
from __future__ import annotations

import pathlib
import sys

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icons"

DEFAULT_SRC = pathlib.Path(
    r"C:\picture_book_library\16_korea\illustrations_16x9"
    r"\vol04_cover_manual_taekwondo_tiger_bow.png"
)
DEFAULT_FOCUS_X = 0.466  # 호랑이와 태극이 놓인 가로 위치


def square_crop(img: Image.Image, focus_x: float) -> Image.Image:
    """세로 길이에 맞춰 정사각형으로 자른다. 주제가 가운데 오도록."""
    w, h = img.size
    side = min(w, h)
    left = int(w * focus_x) - side // 2
    left = max(0, min(left, w - side))
    top = max(0, (h - side) // 2)
    return img.crop((left, top, left + side, top + side))


def maskable(base: Image.Image, size: int) -> Image.Image:
    """가장자리가 잘려도 주제가 살아남도록 안전 영역(72%) 안에 넣는다."""
    # 모서리 색을 배경으로 써서 잘린 티가 나지 않게 한다.
    bg = base.resize((3, 3), Image.LANCZOS).getpixel((0, 0))[:3]
    canvas = Image.new("RGB", (size, size), bg)
    inner = int(size * 0.72)
    canvas.paste(base.resize((inner, inner), Image.LANCZOS),
                 ((size - inner) // 2, (size - inner) // 2))
    return canvas


def main() -> None:
    src = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    focus_x = float(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_FOCUS_X
    if not src.exists():
        raise SystemExit(f"원본 그림을 찾을 수 없습니다: {src}")

    img = Image.open(src).convert("RGB")
    print(f"원본: {src.name}  {img.size[0]}x{img.size[1]}")
    base = square_crop(img, focus_x)
    print(f"정사각형 자르기: {base.size[0]}x{base.size[1]}")

    OUT.mkdir(parents=True, exist_ok=True)
    for name, size in (("app-icon-192.png", 192),
                       ("app-icon-512.png", 512),
                       ("app-icon-apple-180.png", 180)):
        base.resize((size, size), Image.LANCZOS).save(OUT / name, optimize=True)
        print(f"저장: {name}  {(OUT / name).stat().st_size:,} bytes")

    maskable(base, 512).save(OUT / "app-icon-maskable-512.png", optimize=True)
    print(f"저장: app-icon-maskable-512.png  "
          f"{(OUT / 'app-icon-maskable-512.png').stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
