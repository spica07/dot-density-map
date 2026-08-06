# -*- coding: utf-8 -*-
"""수집한 원본을 앱이 쓰는 데이터 파일로 가공한다.

입력 (tools/raw/)
  korea_dong_YYYYMM.csv            행정안전부 읍면동 주민등록인구
  korea_age_YYYYMM.csv             행정안전부 읍면동 연령별(10세 단위) 인구
  korea_dong_boundary_VER.geojson  vuski/admdongkor 전국 읍면동 경계
  korea_water.json                 강·호수 폴리곤 (없으면 건너뜀)

출력
  assets/js/data-core.js   시도 17개 + 시군구 경계·인구·연령, 수역 (먼저 로드)
  assets/js/data-dong.js   읍면동 3,558개 경계·인구·연령 (나중에 로드)

인구는 읍면동을 합쳐 시군구·시도를 만든다. 경계도 마찬가지로 읍면동 경계의
공유변을 지워(dissolve) 상위 경계를 만들기 때문에, 점을 뿌리는 영역과 외곽선이
언제나 같은 원본에서 나온다.
"""
from __future__ import annotations

import csv
import json
import math
import pathlib
import re
import sys
from collections import defaultdict

# 진행 로그에 —(em dash)·… 같은 문자가 섞여 있어, 윈도우에서 출력을 파이프로 넘기면
# 콘솔 기본 인코딩(cp949)으로 떨어지며 UnicodeEncodeError 로 빌드가 죽는다.
sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "tools" / "raw"
OUT_CORE = ROOT / "assets" / "js" / "data-core.js"
OUT_WATER = ROOT / "assets" / "js" / "data-water.js"
OUT_DONG_DIR = ROOT / "assets" / "js" / "dong"

PRECISION = 5
SCALE = 10 ** PRECISION

# 단계마다 다른 단순화 허용 오차(도). 축소해서 보는 경계일수록 거칠어도 된다.
TOL_DONG = 1e-4   # 약 10m — 배율 13 이상에서 보는 경계
TOL_SGG = 5e-4    # 약 50m — 배율 11~12
TOL_SIDO = 1e-3   # 약 100m — 배율 10 이하
TOL_WATER = 3e-4
# 이보다 작은 물은 싣지 않는다. 작은 연못은 점 몇 개 차이라 값어치가 없다.
MIN_WATER_KM2 = 0.3

# 화면에 내보내는 연령대. 원본의 80~89·90~99·100+ 는 '80세 이상'으로 합친다.
AGE_BANDS = ["0~9세", "10대", "20대", "30대", "40대", "50대", "60대", "70대", "80세 이상"]


# --------------------------------------------------------------------------
# 원본 읽기
# --------------------------------------------------------------------------
def _latest(pattern: str) -> pathlib.Path:
    files = sorted(RAW.glob(pattern))
    if not files:
        raise SystemExit(f"원본이 없습니다: tools/raw/{pattern}")
    return files[-1]


def _num(s: str) -> int:
    s = s.strip().replace(",", "")
    return int(s) if s and s not in "-" else 0


def read_population() -> tuple[dict[str, int], dict[str, str], str]:
    """행정동코드 → 총인구, 행정동코드 → 이름, 그리고 기준월(YYYYMM)."""
    path = _latest("korea_dong_*.csv")
    ym = re.search(r"(\d{6})\.csv$", path.name).group(1)
    pop: dict[str, int] = {}
    names: dict[str, str] = {}
    with path.open(encoding="cp949", errors="replace") as f:
        for row in csv.reader(f):
            if len(row) < 2:
                continue
            label = row[0].strip()
            m = re.search(r"\((\d{10})\)$", label)
            if not m or m.group(1).endswith("00000"):
                continue  # 시도·시군구 합계 행은 건너뛴다
            pop[m.group(1)] = _num(row[1])
            names[m.group(1)] = label[: m.start()].strip().split(" ")[-1]
    return pop, names, ym


def fold_outposts(pop: dict, age: dict, names: dict, geo_names: dict[str, str]) -> None:
    """경계가 따로 없는 출장소 인구를 상위 읍·면에 합친다.

    행안부 통계는 '다사읍서재출장소' 같은 출장소를 별도 행으로 내고, 상위 읍·면
    행에는 그 인구가 빠져 있다. 경계 파일에는 출장소가 없으므로 그냥 두면
    전국 합계가 그만큼 모자란다.
    """
    by_sgg: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for code, nm in geo_names.items():
        by_sgg[code[:5]].append((code, nm))

    orphans = [c for c in pop if c not in geo_names]
    folded = far = 0
    for code in orphans:
        nm = names.get(code, "")
        cands = []
        for pcode, pnm in by_sgg.get(code[:5], []):
            stem = pnm.rstrip("읍면동")
            if nm.startswith(pnm) or (stem and nm.startswith(stem)):
                cands.append((pcode, pnm))
        if cands:
            target = max(cands, key=lambda x: len(x[1]))[0]
            folded += 1
        elif pop[code] == 0:
            continue  # 인구 0인 미수복 지역 등 — 버려도 총계가 그대로다
        else:
            # 이름으로 못 찾으면 같은 시군구에서 가장 큰 읍면동에 붙인다.
            same = by_sgg.get(code[:5], [])
            if not same:
                print(f"  경고: {nm}({code}) 를 붙일 곳이 없어 {pop[code]:,}명이 빠집니다")
                continue
            target = max(same, key=lambda x: pop.get(x[0], 0))[0]
            far += 1
            print(f"  참고: {nm}({code}, {pop[code]:,}명) → 같은 시군구의 "
                  f"{geo_names[target]} 에 합산")
        pop[target] = pop.get(target, 0) + pop[code]
        if code in age:
            base = age.setdefault(target, [0] * len(AGE_BANDS))
            for i, v in enumerate(age[code]):
                base[i] += v

    print(f"출장소 {len(orphans)}개 처리 — 이름으로 {folded}개, 시군구 대표에 {far}개")


def read_age() -> dict[str, list[int]]:
    """행정동코드 → 연령대별 인구 9칸."""
    path = _latest("korea_age_*.csv")
    out: dict[str, list[int]] = {}
    with path.open(encoding="cp949", errors="replace") as f:
        rows = list(csv.reader(f))
    header = rows[0]
    # '..._계_0~9세' 부터 '..._계_100세 이상' 까지 11칸을 찾는다.
    idx = [i for i, h in enumerate(header) if re.search(r"(\d+~\d+세|100세)", h)]
    if len(idx) != 11:
        raise SystemExit(f"연령 열을 11개 찾지 못했습니다: {len(idx)}개")
    for row in rows[1:]:
        m = re.search(r"\((\d{10})\)$", row[0].strip())
        if not m or m.group(1).endswith("00000"):
            continue
        vals = [_num(row[i]) for i in idx]
        out[m.group(1)] = vals[:8] + [sum(vals[8:])]  # 80대·90대·100+ 합치기
    return out


def read_boundaries() -> list[dict]:
    return json.loads(_latest("korea_dong_boundary_*.geojson").read_text(encoding="utf-8"))["features"]


def read_water() -> list[list]:
    for name in ("korea_water.json", "seoul_water.json"):
        path = RAW / name
        if path.exists():
            print(f"수역 원본: {name}")
            return json.loads(path.read_text(encoding="utf-8"))
    print("주의: 수역 원본이 없어 물 위에도 점이 찍힙니다 (py tools/fetch_water.py)")
    return []


# --------------------------------------------------------------------------
# 기하 처리
# --------------------------------------------------------------------------
def _perp_dist(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify(ring: list, tol: float) -> list:
    """Douglas-Peucker. 닫힌 링으로 보고 최소 4점을 남긴다."""
    if len(ring) <= 4:
        return ring
    keep = [False] * len(ring)
    keep[0] = keep[-1] = True
    stack = [(0, len(ring) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        worst, wi = -1.0, i
        for k in range(i + 1, j):
            d = _perp_dist(ring[k], ring[i], ring[j])
            if d > worst:
                worst, wi = d, k
        if worst > tol:
            keep[wi] = True
            stack.append((i, wi))
            stack.append((wi, j))
    out = [p for p, k in zip(ring, keep) if k]
    return out if len(out) >= 4 else ring


def dissolve(rings: list[list]) -> list[list]:
    """여러 폴리곤의 바깥 링을 합쳐 공유변을 지운 경계만 남긴다.

    같은 원본에서 나온 인접 폴리곤은 공유변을 정확히 두 번 갖는다.
    두 번 나온 변을 지우면 바깥 경계만 남고, 그것을 이어 붙인다.
    """
    count: dict[tuple, int] = defaultdict(int)
    for ring in rings:
        for a, b in zip(ring, ring[1:]):
            if a != b:
                count[(a, b) if a <= b else (b, a)] += 1

    adj: dict[tuple, list[tuple]] = defaultdict(list)
    for ring in rings:
        for a, b in zip(ring, ring[1:]):
            if a != b and count[(a, b) if a <= b else (b, a)] == 1:
                adj[a].append(b)
                adj[b].append(a)

    out: list[list] = []
    visited: set = set()
    for start in list(adj):
        if start in visited:
            continue
        ring, cur, prev = [start], start, None
        visited.add(start)
        while True:
            nxt = None
            for cand in adj[cur]:
                if cand != prev and cand not in visited:
                    nxt = cand
                    break
            if nxt is None:
                if start in adj[cur] and len(ring) >= 3:
                    ring.append(start)
                break
            ring.append(nxt)
            visited.add(nxt)
            prev, cur = cur, nxt
        if len(ring) >= 4 and ring[0] == ring[-1]:
            out.append(ring)
    return out


def ring_area_km2(ring: list) -> float:
    if len(ring) < 4:
        return 0.0
    lat0 = sum(p[1] for p in ring) / len(ring)
    kx = 111.320 * math.cos(math.radians(lat0))
    ky = 110.574
    s = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        s += (x1 * kx) * (y2 * ky) - (x2 * kx) * (y1 * ky)
    return abs(s) / 2.0


def encode_ring(ring: list) -> list[int]:
    """[[lng,lat],...] → 델타 인코딩된 정수 1차원 배열."""
    out: list[int] = []
    px = py = 0
    for lng, lat in ring:
        x, y = round(lng * SCALE), round(lat * SCALE)
        out.append(x - px)
        out.append(y - py)
        px, py = x, y
    return out


def encode_many(rings: list[list], tol: float) -> tuple[list[list[int]], float]:
    simplified = [simplify(r, tol) for r in rings]
    area = sum(ring_area_km2(r) for r in simplified)
    return [encode_ring(r) for r in simplified], area


def write_js(path: pathlib.Path, var: str, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "// 자동 생성 파일 — tools/build_data.py 로 다시 만드세요.\n"
        f"window.{var} = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    print(f"저장: {path.relative_to(ROOT)}  {path.stat().st_size:,} bytes")


# --------------------------------------------------------------------------
def main() -> None:
    pop, names, ym = read_population()
    age = read_age()
    feats = read_boundaries()
    print(f"기준월 {ym[:4]}년 {ym[4:]}월 · 경계 읍면동 {len(feats)}개 · "
          f"인구 {len(pop)}개 · 연령 {len(age)}개")

    geo_names = {f["properties"]["adm_cd2"]: f["properties"]["adm_nm"].split(" ")[-1]
                 for f in feats}
    fold_outposts(pop, age, names, geo_names)

    missing = [f["properties"]["adm_cd2"] for f in feats
               if f["properties"]["adm_cd2"] not in pop]
    if missing:
        raise SystemExit(f"인구를 못 찾은 읍면동 {len(missing)}개: {missing[:8]}")
    no_age = [c for c in (f["properties"]["adm_cd2"] for f in feats) if c not in age]
    if no_age:
        print(f"주의: 연령 자료가 없는 읍면동 {len(no_age)}개 — 0으로 채웁니다")

    # ── 읍면동 ──────────────────────────────────────────
    dongs = []
    sgg_rings: dict[str, list[list]] = defaultdict(list)
    sido_rings: dict[str, list[list]] = defaultdict(list)
    sgg_meta: dict[str, tuple[str, str]] = {}   # code → (시도코드, 이름)
    sido_meta: dict[str, str] = {}
    pts_before = pts_after = 0

    for f in feats:
        p = f["properties"]
        code, sgg, sido = p["adm_cd2"], p["sgg"], p["sido"]
        sgg_meta[sgg] = (sido, p["sggnm"])
        sido_meta[sido] = p["sidonm"]

        geom = f["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]

        raw_rings, area = [], 0.0
        for poly in polys:
            for i, ring in enumerate(poly):
                pts = [(round(x, 7), round(y, 7)) for x, y in ring]
                pts_before += len(pts)
                raw_rings.append(pts)
                if i == 0:
                    sgg_rings[sgg].append(pts)
                    sido_rings[sido].append(pts)

        encoded, area = encode_many(raw_rings, TOL_DONG)
        pts_after += sum(len(e) // 2 for e in encoded)

        dongs.append({
            "code": code,
            "sgg": sgg,
            "name": p["adm_nm"].split(" ")[-1],
            "pop": pop[code],
            "age": age.get(code, [0] * len(AGE_BANDS)),
            "area": round(area, 4),
            "rings": encoded,
        })

    print(f"읍면동 경계 점 {pts_before:,} → {pts_after:,} ({pts_after / pts_before:.0%})")

    # ── 시군구·시도 ────────────────────────────────────
    def rollup(group_rings, meta, tol, label, key_of):
        items = []
        fallback = 0
        for code in sorted(group_rings):
            members = [d for d in dongs if key_of(d) == code]
            outer = dissolve(group_rings[code])
            if not outer:
                outer = group_rings[code]  # 경계 잇기 실패 시 조각 경계를 그대로 쓴다
                fallback += 1
            encoded, area = encode_many(outer, tol)
            ages = [sum(d["age"][i] for d in members) for i in range(len(AGE_BANDS))]
            items.append({
                "code": code,
                "name": meta[code] if isinstance(meta[code], str) else meta[code][1],
                "sido": meta[code][0] if not isinstance(meta[code], str) else code,
                "pop": sum(d["pop"] for d in members),
                "age": ages,
                "area": round(sum(d["area"] for d in members), 4),
                "rings": encoded,
            })
        print(f"{label} {len(items)}개" + (f" (경계 잇기 실패 {fallback}개)" if fallback else ""))
        return items

    sggs = rollup(sgg_rings, sgg_meta, TOL_SGG, "시군구", lambda d: d["sgg"])
    sidos = rollup(sido_rings, sido_meta, TOL_SIDO, "시도", lambda d: d["sgg"][:2])

    total = sum(s["pop"] for s in sidos)
    print(f"전국 인구 {total:,}명")

    # ── 수역 ───────────────────────────────────────────
    water, skipped = [], 0
    for ring in read_water():
        pts = [(round(x, 7), round(y, 7)) for x, y in ring]
        if ring_area_km2(pts) < MIN_WATER_KM2:
            skipped += 1
            continue
        water.append(encode_ring(simplify(pts, TOL_WATER)))
    print(f"수역 링 {len(water)}개 (작은 것 {skipped}개 제외)")

    # ── 내보내기 ───────────────────────────────────────
    # 읍면동은 시도별로 쪼개 필요한 것만 뒤늦게 받게 한다.
    by_sido: dict[str, list] = defaultdict(list)
    for d in dongs:
        by_sido[d["sgg"][:2]].append(d)

    write_js(OUT_CORE, "KOREA_CORE", {
        "meta": {
            "baseMonth": f"{ym[:4]}-{ym[4:]}",
            "totalPop": total,
            "precision": PRECISION,
            "ageBands": AGE_BANDS,
            "popSource": "행정안전부 주민등록 인구통계",
            "geoSource": "vuski/admdongkor (통계청 행정동 경계, WGS84)",
            "waterSource": "OpenStreetMap",
        },
        "sidos": sidos,
        "sggs": sggs,
    })
    write_js(OUT_WATER, "KOREA_WATER", water)

    OUT_DONG_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DONG_DIR.glob("*.js"):
        old.unlink()
    for sido_code, items in sorted(by_sido.items()):
        write_js(OUT_DONG_DIR / f"{sido_code}.js", f"KOREA_DONG_{sido_code}", items)


if __name__ == "__main__":
    main()
