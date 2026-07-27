# -*- coding: utf-8 -*-
"""지도 앱들에 '링크 복사' 버튼을 넣는다.

clock-buddy 에 있던 공유 버튼과 같은 동작을 다른 앱에도 맞춘다.
공유 시트를 쓸 수 있으면 그것을, 아니면 클립보드 복사를 쓴다.

같은 스크립트를 여러 번 돌려도 안전하다(이미 들어간 앱은 건너뛴다).

사용법:
    py tools/add_share_link.py
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(r"C:\blog_writing")

MAP_APPS = [
    "museum_map", "library_map", "hospital_map", "kindergarten_map",
    "voucher_map", "summer_water", "elementary_school_map",
]

SHARE_JS = """/* 링크 복사 — 앱 공통.
 * 공유 시트를 쓸 수 있으면 그것을, 아니면 클립보드에 복사한다.
 * 버튼과 안내 말풍선은 여기서 만들어 붙이므로 index.html 은 건드리지 않는다.
 */
(function () {
  'use strict';

  var host = document.querySelector('.header-inner')
    || document.querySelector('.app-header')
    || document.querySelector('header')
    || document.body;

  var btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'share-link-btn';
  btn.title = '링크 복사';
  btn.setAttribute('aria-label', '이 페이지 링크 복사');
  btn.textContent = '\\uD83D\\uDD17';

  var toast = document.createElement('p');
  toast.className = 'share-link-toast';
  toast.setAttribute('role', 'status');
  toast.hidden = true;
  toast.textContent = '링크가 복사됐어요!';

  host.appendChild(btn);
  host.appendChild(toast);

  var timer;
  function flash(msg) {
    toast.textContent = msg;
    toast.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(function () { toast.hidden = true; }, 2000);
  }

  btn.addEventListener('click', function () {
    var url = location.href;
    if (navigator.share) {
      navigator.share({ title: document.title, url: url })['catch'](function () {});
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(function () {
        flash('링크가 복사됐어요!');
      }, function () {
        window.prompt('아래 링크를 복사하세요', url);
      });
      return;
    }
    window.prompt('아래 링크를 복사하세요', url);
  });
})();
"""

MAP_CSS = """
/* 링크 복사 버튼 — 헤더 오른쪽 끝 */
.app-header { position: relative; }
.header-inner { position: relative; padding-right: 46px; }
.share-link-btn {
  position: absolute;
  right: 0;
  top: 0;
  width: 34px;
  height: 34px;
  border: 1px solid rgba(0, 0, 0, 0.12);
  border-radius: 999px;
  background: #fff;
  font-size: 1rem;
  line-height: 1;
  cursor: pointer;
}
.share-link-btn:active { transform: scale(0.92); }
.share-link-toast {
  position: absolute;
  right: 0;
  top: 40px;
  z-index: 5;
  margin: 0;
  padding: 5px 11px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.78);
  color: #fff;
  font-size: 0.75rem;
  font-weight: 600;
  white-space: nowrap;
}
"""

DAITMAP_CSS = """
/* 링크 복사 버튼 — 간판 오른쪽 위 */
header.hero{ position:relative; }
.share-link-btn{
  position:absolute;
  right:1.5rem; top:1.5rem;
  width:2.4rem; height:2.4rem;
  border:2px solid var(--ink);
  border-radius:999px;
  background:var(--surface);
  font-size:1rem; line-height:1;
  cursor:pointer;
}
.share-link-btn:active{ transform:scale(.92); }
.share-link-toast{
  position:absolute;
  right:1.5rem; top:4.4rem;
  z-index:5;
  margin:0;
  padding:.35rem .8rem;
  border-radius:999px;
  background:var(--ink);
  color:var(--cream);
  font-size:.78rem; font-weight:600;
  white-space:nowrap;
}
"""

SCRIPT_TAG = '<script src="assets/js/share-link.js"></script>\n'


def ensure_js(base: pathlib.Path, rel: str) -> str:
    path = base / rel
    if path.exists() and "share-link-btn" in path.read_text(encoding="utf-8"):
        return "이미 있음"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SHARE_JS, encoding="utf-8")
    return f"{rel} 생성"


def ensure_tag(base: pathlib.Path, tag: str) -> str:
    path = base / "index.html"
    text = path.read_text(encoding="utf-8")
    if "share-link.js" in text:
        return "이미 있음"
    if "</body>" not in text:
        return "body 종료 태그를 찾지 못함"
    text = text.replace("</body>", tag + "</body>", 1)
    path.write_text(text, encoding="utf-8")
    return "index.html 수정"


def ensure_css(path: pathlib.Path, css: str) -> str:
    if not path.exists():
        return "style.css 없음"
    text = path.read_text(encoding="utf-8")
    if "share-link-btn" in text:
        return "이미 있음"
    path.write_text(text.rstrip() + "\n" + css, encoding="utf-8")
    return "style.css 수정"


def patch_inline_css(path: pathlib.Path, css: str) -> str:
    """daitmap 처럼 <style> 안에 스타일이 들어 있는 경우."""
    text = path.read_text(encoding="utf-8")
    if "share-link-btn" in text:
        return "이미 있음"
    m = re.search(r"\n</style>", text)
    if not m:
        return "style 블록을 찾지 못함"
    text = text[:m.start()] + "\n" + css + text[m.start():]
    path.write_text(text, encoding="utf-8")
    return "index.html <style> 수정"


def main() -> None:
    for app in MAP_APPS:
        base = ROOT / app
        print(f"\n== {app}")
        print("  ", ensure_js(base, "assets/js/share-link.js"))
        print("  ", ensure_css(base / "assets" / "css" / "style.css", MAP_CSS))
        print("  ", ensure_tag(base, SCRIPT_TAG))

    base = ROOT / "daitmap"
    print("\n== daitmap")
    print("  ", ensure_js(base, "assets/js/share-link.js"))
    print("  ", patch_inline_css(base / "index.html", DAITMAP_CSS))
    print("  ", ensure_tag(base, SCRIPT_TAG))


if __name__ == "__main__":
    main()
