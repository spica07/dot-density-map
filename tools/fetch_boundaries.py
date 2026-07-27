# -*- coding: utf-8 -*-
"""전국 읍면동 경계 GeoJSON 수집.

vuski/admdongkor 저장소를 쓴다. 통계청 통계지리정보서비스의 행정동 경계를
WGS84(EPSG:4326)로 변환해 분기마다 갱신하는 저장소로, `adm_cd2` 가 행정안전부
10자리 행정동코드라 인구 CSV와 코드로 바로 붙는다.

주의: 최신 버전이 항상 맞는 건 아니다. 경계 파일은 행정구역 개편을 인구 통계보다
먼저 반영하기도 한다(2026-07 기준 최신본은 광주·전남을 '전남광주통합특별시'로
합쳐 시도코드 12를 쓰는데, 행안부 인구 통계는 아직 광주 29 / 전남 46 이다).
그래서 인구 CSV 의 시도코드 집합과 일치하는 가장 최신 버전을 골라 받는다.

사용법:
    py tools/fetch_boundaries.py            # 인구 CSV 와 맞는 최신 버전 자동 선택
    py tools/fetch_boundaries.py 20260401   # 버전 지정
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import urllib.request

RAW = pathlib.Path(__file__).resolve().parent / "raw"
API = "https://api.github.com/repos/vuski/admdongkor/contents/"
RAW_BASE = "https://raw.githubusercontent.com/vuski/admdongkor/master/"
MAX_TRIES = 5


def versions() -> list[str]:
    with urllib.request.urlopen(API, timeout=60) as r:
        items = json.load(r)
    vers = sorted((i["name"][3:] for i in items
                   if i["type"] == "dir" and i["name"].startswith("ver")), reverse=True)
    if not vers:
        raise SystemExit("버전 폴더를 찾지 못했습니다.")
    return vers


def csv_sido_codes() -> set[str] | None:
    """인구 CSV 에서 시도 2자리 코드 집합을 뽑는다. CSV 가 없으면 None."""
    files = sorted(RAW.glob("korea_dong_*.csv")) or sorted(RAW.glob("seoul_dong_*.csv"))
    if not files:
        return None
    text = files[-1].read_text(encoding="cp949", errors="replace")
    return {m[:2] for m in re.findall(r"\((\d{10})\)", text)}


def download(ver: str) -> list[dict]:
    url = f"{RAW_BASE}ver{ver}/HangJeongDong_ver{ver}.geojson"
    print(f"  내려받는 중: ver{ver}")
    with urllib.request.urlopen(url, timeout=900) as r:
        return json.loads(r.read().decode("utf-8"))["features"]


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)

    if len(sys.argv) > 1:
        ver = sys.argv[1]
        feats = download(ver)
    else:
        want = csv_sido_codes()
        if want:
            print(f"인구 CSV 의 시도코드 {len(want)}개: {' '.join(sorted(want))}")
        feats = None
        for ver in versions()[:MAX_TRIES]:
            feats = download(ver)
            have = {f["properties"]["sido"] for f in feats}
            if not want or have == want:
                print(f"  → ver{ver} 채택 (시도 {len(have)}개)")
                break
            print(f"  ver{ver} 는 시도코드가 다름 ({len(have)}개) — 이전 버전 확인")
        else:
            raise SystemExit("인구 통계와 코드 체계가 맞는 경계 버전을 찾지 못했습니다.")

    sidos = sorted({f["properties"]["sidonm"] for f in feats})
    print(f"읍면동 {len(feats)}개 · 시도 {len(sidos)}개")

    out = RAW / f"korea_dong_boundary_{ver}.geojson"
    out.write_text(
        json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"저장: {out.name}  {out.stat().st_size:,} bytes")

    # 다른 버전이 남아 있으면 빌드가 엉뚱한 파일을 집는다. 채택본만 남긴다.
    for old in RAW.glob("korea_dong_boundary_*.geojson"):
        if old != out:
            old.unlink()
            print(f"정리: {old.name} 삭제")


if __name__ == "__main__":
    main()
