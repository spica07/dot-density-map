# -*- coding: utf-8 -*-
"""지도 앱 7종에 독도 표시를 넣는다.

배경 지도(OpenStreetMap 등)의 표기는 축척·언어 설정에 따라 달라지거나 빠질 수
있다. 그래서 우리 지도에서는 독도를 항상 같은 자리에 직접 그린다.

같은 스크립트를 여러 번 돌려도 안전하다(이미 들어간 앱은 건너뛴다).

사용법:
    py tools/add_dokdo.py
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(r"C:\blog_writing")
APPS = [
    "museum_map", "library_map", "hospital_map", "kindergarten_map",
    "voucher_map", "summer_water", "elementary_school_map",
]

MARKER = "독도 표시"

JS_SNIPPET = """
  /* ---------- 독도 ---------- */
  // 배경 지도 표기는 축척·언어에 따라 달라지거나 빠질 수 있다.
  // 우리 지도에서는 독도를 항상 같은 자리에 직접 그린다. (독도 표시)
  // 행정구역: 경상북도 울릉군 울릉읍 독도리
  (function markDokdo() {
    var dokdo = L.circleMarker([37.2429, 131.8664], {
      radius: 5,
      color: '#2f2e2b',
      weight: 1.6,
      fillColor: '#ffffff',
      fillOpacity: 1
    }).addTo(map);
    dokdo.bindTooltip('독도', {
      permanent: true,
      direction: 'right',
      offset: [6, 0],
      className: 'dokdo-label'
    });
    dokdo.bindPopup('<b>독도</b><br>경상북도 울릉군 울릉읍 독도리');
  })();
"""

CSS_SNIPPET = """
/* 독도 표시 — 배경 지도 표기에 기대지 않고 늘 같은 자리에 이름을 둔다 */
.dokdo-label {
  background: transparent;
  border: none;
  box-shadow: none;
  padding: 0;
  color: #2f2e2b;
  font-size: 11.5px;
  font-weight: 700;
  white-space: nowrap;
  text-shadow: 0 0 3px #fff, 0 0 3px #fff, 0 0 3px #fff;
}
.dokdo-label.leaflet-tooltip-right::before,
.dokdo-label.leaflet-tooltip-left::before { display: none; }
"""

README_SNIPPET = """
## 독도 표시

배경 지도(OpenStreetMap 등)의 표기는 축척과 언어 설정에 따라 달라지거나 빠질 수
있습니다. 그래서 이 지도는 배경 지도의 표기에 기대지 않고, **독도를 항상 같은
자리에 직접 표시합니다**(경상북도 울릉군 울릉읍 독도리, 위도 37.2429 / 경도
131.8664). 표식을 누르면 행정구역이 함께 나옵니다.
"""


def patch_js(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return "이미 적용됨"
    # 타일 레이어를 지도에 붙인 바로 다음 줄에 끼워 넣는다
    m = re.search(r"L\.tileLayer\(.*?\}\)\.addTo\(map\);\n", text, re.S)
    if not m:
        return "타일 레이어를 찾지 못함"
    text = text[:m.end()] + JS_SNIPPET + text[m.end():]
    path.write_text(text, encoding="utf-8")
    return "app.js 수정"


def patch_css(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8")
    if "dokdo-label" in text:
        return "이미 적용됨"
    path.write_text(text.rstrip() + "\n" + CSS_SNIPPET, encoding="utf-8")
    return "style.css 수정"


def patch_readme(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8")
    if "## 독도 표시" in text:
        return "이미 적용됨"
    path.write_text(text.rstrip() + "\n" + README_SNIPPET, encoding="utf-8")
    return "README.md 수정"


def main() -> None:
    for app in APPS:
        base = ROOT / app
        print(f"\n== {app}")
        print("  ", patch_js(base / "assets" / "js" / "app.js"))
        print("  ", patch_css(base / "assets" / "css" / "style.css"))
        print("  ", patch_readme(base / "README.md"))


if __name__ == "__main__":
    main()
