# -*- coding: utf-8 -*-
"""전국 읍면동별 10세 단위 연령별 인구 수집.

행정안전부 「주민등록 인구통계 · 연령별 인구현황」
(https://jumin.mois.go.kr/ageStatMonth.do) 에서 Playwright 로 CSV 를 받는다.
0~9세부터 100세 이상까지 10세 단위, 남녀 합계(계)만 받는다.

사용법:
    py tools/fetch_age.py              # 최신 가능한 달로 자동 수집
    py tools/fetch_age.py 2026 06      # 연/월 지정
"""
from __future__ import annotations

import sys
import pathlib
from datetime import date
from playwright.sync_api import sync_playwright, Page

URL = "https://jumin.mois.go.kr/ageStatMonth.do"
NATIONWIDE = "A"
RAW = pathlib.Path(__file__).resolve().parent / "raw"


def _months_back(year: int, month: int, count: int):
    for _ in range(count):
        yield f"{year:04d}", f"{month:02d}"
        month -= 1
        if month == 0:
            year, month = year - 1, 12


def _pick_period(page: Page, year: str, month: str) -> None:
    for sel in ("#searchYearStart", "#searchYearEnd"):
        page.select_option(sel, year)
    for sel in ("#searchMonthStart", "#searchMonthEnd"):
        page.select_option(sel, month)


def _search(page: Page) -> int:
    page.click(".btn_search")
    page.wait_for_load_state("networkidle", timeout=180_000)
    page.wait_for_timeout(3000)
    return page.eval_on_selector_all(
        "table tbody tr",
        "els => els.filter(tr => /\\d{1,3}(,\\d{3})+/.test(tr.innerText || '')).length",
    )


def main() -> None:
    year = sys.argv[1] if len(sys.argv) > 1 else None
    month = sys.argv[2].zfill(2) if len(sys.argv) > 2 else None
    RAW.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_context(accept_downloads=True).new_page()
        page.on("dialog", lambda d: (print("  [알림]", d.message.splitlines()[0]), d.dismiss()))

        page.goto(URL, wait_until="networkidle", timeout=120_000)
        page.wait_for_timeout(2000)

        page.select_option("#sltOrgLvl1", NATIONWIDE)
        page.select_option("#sltArgTypes", "10")   # 10세 단위
        page.select_option("#sltArgTypeA", "0")    # 0세부터
        page.select_option("#sltArgTypeB", "100")  # 100세 이상까지
        # '계'만 남기고 남·여 구분은 끈다 — 열 수를 절반으로 줄인다.
        if page.is_checked("#gender"):
            page.uncheck("#gender")
        if not page.is_checked("#sum"):
            page.check("#sum")
        page.wait_for_timeout(1000)

        if year and month:
            candidates = [(year, month)]
        else:
            today = date.today()
            candidates = list(_months_back(today.year, today.month, 4))

        for year, month in candidates:
            _pick_period(page, year, month)
            rows = _search(page)
            print(f"{year}년 {month}월 → 결과 행 {rows}개")
            if rows >= 1:
                break
        else:
            raise SystemExit("공표된 자료를 찾지 못했습니다. 연/월을 직접 지정해 보세요.")

        page.check("input[name='state'][value='3']")  # 전체읍면동현황
        dest = RAW / f"korea_age_{year}{month}.csv"
        with page.expect_download(timeout=300_000) as di:
            page.click("#csvDown")
        di.value.save_as(str(dest))
        print(f"저장: {dest.name}  {dest.stat().st_size:,} bytes")

        browser.close()


if __name__ == "__main__":
    main()
