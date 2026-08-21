# -*- coding: utf-8 -*-
"""전국의 큰 강·호수·저수지 폴리곤 수집 (OpenStreetMap Overpass).

읍면동 경계는 강과 호수를 포함하므로, 그대로 점을 뿌리면 물 위에도 사람이 찍힌다.
여기서 받은 폴리곤을 점 배치에서 제외해 물 위를 비운다.

전국을 한 번에 물으면 Overpass 가 시간 초과를 내므로 타일로 나눠 받고,
작은 연못은 면적으로 걸러낸다. 바다는 읍면동 경계가 이미 해안선을 따르므로
따로 다룰 필요가 없다.

사용법:
    py tools/fetch_water.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

# 진행 로그에 —(em dash) 같은 문자가 섞여 있어, 윈도우에서 출력을 파이프로 넘기면
# 콘솔 기본 인코딩(cp949)으로 떨어지며 UnicodeEncodeError 로 재시도 루프가 죽는다.
sys.stdout.reconfigure(encoding="utf-8")

RAW = pathlib.Path(__file__).resolve().parent / "raw"
ENDPOINT = "https://overpass-api.de/api/interpreter"

# 남한을 덮는 타일 (남위, 서경, 북위, 동경). 겹치게 잡아 경계에서 빠지지 않게 한다.
TILES = [
    (33.0, 125.0, 35.0, 127.0),   # 제주·전남 서부
    (33.0, 127.0, 35.0, 129.5),   # 전남 동부·경남 남부
    (35.0, 125.5, 36.5, 127.5),   # 전북·충남 서부
    (35.0, 127.5, 36.5, 129.6),   # 경북 남부·경남 북부
    (36.5, 125.5, 38.0, 127.6),   # 수도권·충청
    (36.5, 127.6, 38.0, 129.6),   # 강원·경북 북부
    (38.0, 126.0, 38.7, 129.0),   # 접경 지역
]

QUERY = """
[out:json][timeout:240];
(
  way["natural"="water"]({s},{w},{n},{e});
  relation["natural"="water"]({s},{w},{n},{e});
  way["waterway"="riverbank"]({s},{w},{n},{e});
);
out geom;
"""

MIN_AREA = 4e-6  # 도². 서울 기준 약 0.04 km² — 이보다 작은 연못은 버린다.


def ring_area(ring: list) -> float:
    s = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def close(ring: list) -> list | None:
    if len(ring) < 3:
        return None
    if ring[0] != ring[-1]:
        ring = ring + [ring[0]]
    return ring if len(ring) >= 4 and ring_area(ring) >= MIN_AREA else None


def fetch(tile: tuple) -> list[list]:
    s, w, n, e = tile
    body = ("data=" + QUERY.format(s=s, w=w, n=n, e=e)).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=body, headers={"User-Agent": "korea-dot-density-map/1.0"}
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        data = json.loads(r.read().decode("utf-8"))

    rings: list[list] = []
    for el in data.get("elements", []):
        if el["type"] == "way" and el.get("geometry"):
            ring = close([[p["lon"], p["lat"]] for p in el["geometry"]])
            if ring:
                rings.append(ring)
        elif el["type"] == "relation":
            for mem in el.get("members", []):
                if mem.get("role") == "outer" and mem.get("geometry"):
                    ring = close([[p["lon"], p["lat"]] for p in mem["geometry"]])
                    if ring:
                        rings.append(ring)
    return rings


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    all_rings: list[list] = []
    seen: set = set()

    for i, tile in enumerate(TILES, 1):
        print(f"[{i}/{len(TILES)}] {tile} 조회 중…", flush=True)
        for attempt in range(3):
            try:
                rings = fetch(tile)
                break
            except (urllib.error.URLError, TimeoutError) as exc:
                print(f"    재시도 {attempt + 1}/3 — {exc}")
                time.sleep(20)
        else:
            print("    실패, 이 타일은 건너뜁니다")
            continue

        added = 0
        for ring in rings:
            key = (round(ring[0][0], 6), round(ring[0][1], 6), len(ring))
            if key in seen:
                continue
            seen.add(key)
            all_rings.append(ring)
            added += 1
        print(f"    링 {len(rings)}개 중 새로 {added}개")
        time.sleep(5)  # 공개 서버 예의

    print(f"\n합계 수역 링 {len(all_rings)}개")
    out = RAW / "korea_water.json"
    out.write_text(json.dumps(all_rings), encoding="utf-8")
    print(f"저장: {out.name}  {out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
