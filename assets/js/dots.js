/* 점 묘법 지도의 계산 부분 — 경계 디코딩, 시드 난수, 폴리곤 안에 점 뿌리기.
   지도나 DOM 을 건드리지 않는다(app.js 가 쓴다). */
(function (global) {
  'use strict';

  /** 시드 고정 난수. 같은 시드면 언제나 같은 점 배치가 나온다. */
  function makeRng(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /** 문자열 → 32비트 정수 시드. 구·동 이름으로 시드를 만들 때 쓴다. */
  function hashSeed(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  /** 델타 인코딩된 정수 배열 → Float32Array [lng, lat, lng, lat, ...] */
  function decodeRing(arr, scale) {
    const out = new Float32Array(arr.length);
    let x = 0, y = 0;
    for (let i = 0; i < arr.length; i += 2) {
      x += arr[i];
      y += arr[i + 1];
      out[i] = x / scale;
      out[i + 1] = y / scale;
    }
    return out;
  }

  /** 링 묶음의 경계상자. */
  function bboxOf(rings) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const r of rings) {
      for (let i = 0; i < r.length; i += 2) {
        if (r[i] < minX) minX = r[i];
        if (r[i] > maxX) maxX = r[i];
        if (r[i + 1] < minY) minY = r[i + 1];
        if (r[i + 1] > maxY) maxY = r[i + 1];
      }
    }
    return { minX, minY, maxX, maxY };
  }

  /** 링 하나에 대한 교차 판정(ray casting). */
  function inRing(ring, x, y) {
    let inside = false;
    for (let i = 0, j = ring.length - 2; i < ring.length; j = i, i += 2) {
      const xi = ring[i], yi = ring[i + 1];
      const xj = ring[j], yj = ring[j + 1];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) {
        inside = !inside;
      }
    }
    return inside;
  }

  /** 구멍까지 고려한 포함 판정 — 홀수 번 겹치면 안쪽. */
  function contains(shape, x, y) {
    const b = shape.bbox;
    if (x < b.minX || x > b.maxX || y < b.minY || y > b.maxY) return false;
    let n = 0;
    for (const r of shape.rings) if (inRing(r, x, y)) n++;
    return (n & 1) === 1;
  }

  /** 강·호수처럼 점을 두면 안 되는 영역.
   *  전국 수역은 링이 1,000개 가까이 되므로 격자로 나눠 후보를 좁힌다. */
  const CELL = 0.02; // 도 (약 2km)

  function makeExcluder(ringList) {
    const grid = new Map();
    const items = ringList.map((r) => ({ ring: r, bbox: bboxOf([r]) }));

    items.forEach((it, idx) => {
      const b = it.bbox;
      for (let gx = Math.floor(b.minX / CELL); gx <= Math.floor(b.maxX / CELL); gx++) {
        for (let gy = Math.floor(b.minY / CELL); gy <= Math.floor(b.maxY / CELL); gy++) {
          const key = gx + ':' + gy;
          let bucket = grid.get(key);
          if (!bucket) grid.set(key, (bucket = []));
          bucket.push(idx);
        }
      }
    });

    return {
      count: items.length,
      blocked(x, y) {
        const bucket = grid.get(Math.floor(x / CELL) + ':' + Math.floor(y / CELL));
        if (!bucket) return false;
        for (const idx of bucket) {
          const it = items[idx];
          const b = it.bbox;
          if (x < b.minX || x > b.maxX || y < b.minY || y > b.maxY) continue;
          if (inRing(it.ring, x, y)) return true;
        }
        return false;
      },
    };
  }

  /** 경계 상자 안에 무작위 점을 던져 폴리곤 안에 들어간 것만 모은다. */
  function scatter(shape, count, rng, out, offset, exclude) {
    const b = shape.bbox;
    const w = b.maxX - b.minX;
    const h = b.maxY - b.minY;
    let placed = 0;
    let guard = count * 200 + 1000; // 실패가 이어져도 무한 루프에 빠지지 않게
    while (placed < count && guard-- > 0) {
      const x = b.minX + rng() * w;
      const y = b.minY + rng() * h;
      if (!contains(shape, x, y)) continue;
      if (exclude && exclude.blocked(x, y)) continue;
      out[offset + placed * 2] = x;
      out[offset + placed * 2 + 1] = y;
      placed++;
    }
    return placed;
  }

  /** 여러 조각(동)에 걸쳐 면적 비례로 점을 뿌린다 — 자치구 단위에 쓴다. */
  function scatterOver(shapes, weights, count, rng, exclude) {
    const total = weights.reduce((a, b) => a + b, 0);
    const out = new Float32Array(count * 2);
    let placed = 0;
    // 조각별 배정량을 면적 비율로 나누되, 반올림 오차는 마지막 조각이 흡수한다.
    let assigned = 0;
    for (let i = 0; i < shapes.length && placed < count; i++) {
      const n = i === shapes.length - 1
        ? count - assigned
        : Math.round((weights[i] / total) * count);
      assigned += n;
      if (n > 0) placed += scatter(shapes[i], n, rng, out, placed * 2, exclude);
    }
    return out.subarray(0, placed * 2);
  }

  global.Dots = {
    makeRng, hashSeed, decodeRing, bboxOf, contains,
    makeExcluder, scatter, scatterOver,
  };
})(window);
