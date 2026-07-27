# -*- coding: utf-8 -*-
"""전국 시군구별·읍면동별 주민등록인구 수집.

행정안전부 「주민등록 인구통계」(https://jumin.mois.go.kr/statMonth.do)에서
Playwright로 CSV를 내려받는다.

서울 열린데이터광장의 주민등록인구 통계(OA-874/876/877)는 시트 서비스에
컬럼 메타데이터가 비어 있어 그리드가 0건으로 뜨고 CSV 내려받기도
"잘못된 접근입니다(003)" 로 실패한다(2026-07 확인). 그래서 같은 통계의
원 출처인 행정안전부 자료를 쓴다.

사용법:
    py tools/fetch_population.py              # 최신 가능한 달로 자동 수집
    py tools/fetch_population.py 2026 06      # 연/월 지정
"""
from __future__ import annotations

import sys
import pathlib
from datetime import date
from playwright.sync_api import sync_playwright, Page

URL = "https://jumin.mois.go.kr/statMonth.do"
NATIONWIDE = "A"
RAW = pathlib.Path(__file__).resolve().parent / "raw"

# 다운로드 범위 라디오: 1=현재화면, 2=전체시군구현황, 3=전체읍면동현황
# 화면에서 어느 시도를 골랐든 2·3은 전국 자료를 내려준다.
SCOPES = {"sgg": "2", "dong": "3"}


def _months_back(year: int, month: int, count: int):
    """(year, month)부터 과거로 count 개월치를 차례로 내놓는다."""
    for _ in range(count):
        yield f"{year:04d}", f"{month:02d}"
        month -= 1
        if month == 0:
            year, month = year - 1, 12


def _pick_period(page: Page, year: str, month: str) -> None:
    """조회 기간을 지정한 한 달로 맞춘다."""
    for sel in ("#searchYearStart", "#searchYearEnd"):
        page.select_option(sel, year)
    for sel in ("#searchMonthStart", "#searchMonthEnd"):
        page.select_option(sel, month)


def _search(page: Page) -> int:
    """검색을 실행하고 결과 행 수를 돌려준다. 0이면 아직 공표 전인 달이다."""
    page.click(".btn_search")
    page.wait_for_load_state("networkidle", timeout=120_000)
    page.wait_for_timeout(2500)
    return page.eval_on_selector_all(
        "table tbody tr",
        "els => els.filter(tr => /\\d{1,3}(,\\d{3})+/.test(tr.innerText || '')).length",
    )


def _download(page: Page, scope: str, dest: pathlib.Path) -> pathlib.Path:
    """지정한 범위(gu/dong)로 CSV를 내려받아 dest 에 저장한다."""
    page.check(f"input[name='state'][value='{SCOPES[scope]}']")
    with page.expect_download(timeout=180_000) as di:
        page.click("#csvDown")
    di.value.save_as(str(dest))
    return dest


def main() -> None:
    year = sys.argv[1] if len(sys.argv) > 1 else None
    month = sys.argv[2].zfill(2) if len(sys.argv) > 2 else None
    RAW.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_context(accept_downloads=True).new_page()
        page.on("dialog", lambda d: (print("  [알림]", d.message), d.dismiss()))

        page.goto(URL, wait_until="networkidle", timeout=120_000)
        page.wait_for_timeout(2000)

        page.select_option("#sltOrgLvl1", NATIONWIDE)
        page.wait_for_timeout(1500)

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

        for scope in ("sgg", "dong"):
            dest = RAW / f"korea_{scope}_{year}{month}.csv"
            _download(page, scope, dest)
            print(f"저장: {dest.name}  {dest.stat().st_size:,} bytes")

        browser.close()


if __name__ == "__main__":
    main()
