/* 대한민국 인구 점 묘법 지도 — 지도, 점 레이어, 연령 필터, 사이드 패널 */
(function () {
  'use strict';

  const CORE = window.KOREA_CORE;
  const SCALE = Math.pow(10, CORE.meta.precision);
  const AGE_BANDS = CORE.meta.ageBands;
  const fmt = (n) => Math.round(n).toLocaleString('ko-KR');

  // 확대 수준에 따라 단위가 바뀐다. 아래에서 위로 훑어 첫 조건을 쓴다.
  const LEVELS = [
    { key: 'dong', unit: 200, label: '읍면동 단위', minZoom: 12 },
    { key: 'sgg', unit: 1000, label: '시군구 단위', minZoom: 9 },
    { key: 'sido', unit: 5000, label: '시도 단위', minZoom: 0 },
  ];

  // ── 데이터 준비 ────────────────────────────────────────
  function toShape(rings) {
    const decoded = rings.map((r) => Dots.decodeRing(r, SCALE));
    return {
      rings: decoded,
      bbox: Dots.bboxOf(decoded),
      // 링마다 크기를 재 둔다. 화면에서 좁쌀만 한 섬은 경계선을 긋지 않는다.
      ringBoxes: decoded.map((r) => Dots.bboxOf([r])),
    };
  }

  function prepare(raw, kind) {
    return raw.map((it) => ({
      kind,
      code: it.code,
      name: it.name,
      sido: it.sido,
      sgg: it.sgg,
      pop: it.pop,
      age: it.age,
      area: it.area,
      shape: toShape(it.rings),
    }));
  }

  const sidos = prepare(CORE.sidos, 'sido');
  const sggs = prepare(CORE.sggs, 'sgg');
  const sidoByCode = new Map(sidos.map((s) => [s.code, s]));
  const sggByCode = new Map(sggs.map((s) => [s.code, s]));
  const dongsBySido = new Map();  // 시도코드 → 읍면동 배열 (받아온 것만)

  const water = Dots.makeExcluder((window.KOREA_WATER || []).map((r) => Dots.decodeRing(r, SCALE)));

  // ── 상태 ───────────────────────────────────────────────
  let level = 'sido';
  let ageIndex = null;        // null 이면 전 연령
  let selSido = null;
  let selSgg = null;

  const popOf = (it) => (ageIndex === null ? it.pop : it.age[ageIndex]);

  /** 작은 화면에서는 점 하나가 더 많은 사람을 뜻하게 한다.
   *  지도 면적이 좁아 같은 개수를 뿌리면 뭉개지고, 계산도 무거워진다. */
  function densityScale() {
    const w = window.innerWidth;
    return w < 520 ? 3 : w < 860 ? 2 : 1;
  }
  let dotScale = densityScale();

  /** 점 반지름도 화면 크기에 맞춘다. 좁은 화면일수록 작게. */
  function dotRadius(zoom) {
    const w = window.innerWidth;
    const base = w < 520 ? 1.1 : w < 860 ? 1.3 : 1.5;
    return zoom >= 15 ? base + 0.5 : zoom >= 12 ? base + 0.1 : base;
  }
  const unitOf = (key) => LEVELS.find((l) => l.key === key).unit * dotScale;

  // ── 읍면동 데이터 늦게 받기 ────────────────────────────
  const dongLoading = new Map();
  const mapStatus = document.getElementById('mapStatus');

  function loadDongs(sidoCode) {
    if (dongsBySido.has(sidoCode)) return Promise.resolve(dongsBySido.get(sidoCode));
    if (dongLoading.has(sidoCode)) return dongLoading.get(sidoCode);

    mapStatus.hidden = false;
    const p = new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = 'assets/js/dong/' + sidoCode + '.js';
      el.onload = () => {
        const raw = window['KOREA_DONG_' + sidoCode] || [];
        const items = prepare(raw, 'dong');
        for (const d of items) d.sido = sidoCode;
        dongsBySido.set(sidoCode, items);
        resolve(items);
      };
      el.onerror = () => reject(new Error(sidoCode + ' 읍면동 자료를 받지 못했습니다'));
      document.head.appendChild(el);
    });

    const tracked = p.finally(() => {
      dongLoading.delete(sidoCode);
      if (dongLoading.size === 0) mapStatus.hidden = true;
    });
    dongLoading.set(sidoCode, tracked);
    return tracked;
  }

  /** 화면에 걸치는 시도의 읍면동을 확보한다. 새로 받으면 다시 그린다. */
  function ensureDongsInView(bounds) {
    const needed = sidos.filter((s) => intersects(s.shape.bbox, bounds));
    let pending = false;
    for (const s of needed) {
      if (dongsBySido.has(s.code)) continue;
      pending = true;
      loadDongs(s.code).then(() => dotLayer._schedule()).catch((e) => console.warn(e));
    }
    return pending;
  }

  function loadedDongs() {
    const out = [];
    for (const arr of dongsBySido.values()) out.push(...arr);
    return out;
  }

  // ── 점 생성(시드 고정, 캐시) ───────────────────────────
  const dotCache = new Map();

  function childrenOf(item) {
    if (item.kind === 'sgg') return (dongsBySido.get(item.sido) || []).filter((d) => d.sgg === item.code);
    if (item.kind === 'sido') return sggs.filter((s) => s.sido === item.code);
    return [];
  }

  /** 상위 구역의 점은 하위 조각에 면적 비례로 나눠 뿌린다.
   *  하위 조각이 없으면(읍면동 미로딩 등) 자기 폴리곤 안에 바로 뿌린다. */
  function dotsFor(item) {
    const key = item.kind + ':' + item.code + ':' +
      (ageIndex === null ? 'all' : ageIndex) + ':' + dotScale;
    if (dotCache.has(key)) return dotCache.get(key);

    const count = Math.round(popOf(item) / unitOf(level));
    if (count <= 0) {
      dotCache.set(key, new Float32Array(0));
      return dotCache.get(key);
    }

    const rng = Dots.makeRng(Dots.hashSeed(key));
    const parts = childrenOf(item);
    let arr;
    if (parts.length > 1) {
      arr = Dots.scatterOver(
        parts.map((p) => p.shape),
        parts.map((p) => Math.max(p.area, 1e-6)),
        count, rng, water
      );
    } else {
      const out = new Float32Array(count * 2);
      const placed = Dots.scatter(item.shape, count, rng, out, 0, water);
      arr = out.subarray(0, placed * 2);
    }
    dotCache.set(key, arr);
    return arr;
  }

  // ── 지도 ───────────────────────────────────────────────
  const map = L.map('map', {
    center: [36.4, 127.9],
    zoom: 7,
    minZoom: 6,
    maxZoom: 17,
  });

  const TILE_ATTR =
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · &copy; <a href="https://carto.com/attributions">CARTO</a>';
  let tileLayer = null;

  function setBasemap(dark) {
    if (tileLayer) map.removeLayer(tileLayer);
    tileLayer = L.tileLayer(
      'https://{s}.basemaps.cartocdn.com/' + (dark ? 'dark_nolabels' : 'light_nolabels') +
        '/{z}/{x}/{y}{r}.png',
      { attribution: TILE_ATTR, subdomains: 'abcd', maxZoom: 19, detectRetina: true }
    );
    tileLayer.addTo(map);
    tileLayer.bringToBack();
  }

  // ── 캔버스 레이어 ──────────────────────────────────────
  const ink = {
    series: '#eb6834',
    edge: '#8b8981',          // 지금 단계의 경계
    edgeStrong: '#3f3e3b',    // 한 단계 위(더 큰 지자체)의 경계
    mask: 'rgba(249,249,247,0.62)',
  };

  function isDark() {
    const stamped = document.documentElement.getAttribute('data-theme');
    if (stamped) return stamped === 'dark';
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  }

  function readInk() {
    const cs = getComputedStyle(document.documentElement);
    ink.series = cs.getPropertyValue('--series').trim() || ink.series;
    ink.edge = cs.getPropertyValue('--edge').trim() || ink.edge;
    ink.edgeStrong = cs.getPropertyValue('--edge-strong').trim() || ink.edgeStrong;
    ink.mask = isDark() ? 'rgba(13, 13, 13, 0.6)' : 'rgba(249, 249, 247, 0.6)';
    ink.halo = isDark() ? '#1a1a19' : '#fcfcfb';
    ink.label = isDark() ? '#e6e4da' : '#2f2e2b';
  }

  const DotLayer = L.Layer.extend({
    onAdd(m) {
      this._map = m;
      this._canvas = L.DomUtil.create('canvas', 'dot-canvas');
      this._canvas.style.position = 'absolute';
      this._ctx = this._canvas.getContext('2d');
      m.getPanes().overlayPane.appendChild(this._canvas);
      m.on('move zoom resize viewreset moveend zoomend', this._schedule, this);
      m.on('zoomstart', this._hide, this);
      m.on('zoomend', this._show, this);
      this._schedule();
    },
    onRemove(m) {
      m.off('move zoom resize viewreset moveend zoomend', this._schedule, this);
      m.off('zoomstart', this._hide, this);
      m.off('zoomend', this._show, this);
      this._canvas.remove();
    },
    _hide() { this._canvas.style.visibility = 'hidden'; },
    _show() { this._canvas.style.visibility = ''; this._schedule(); },
    _schedule() {
      if (this._raf) return;
      this._raf = requestAnimationFrame(() => { this._raf = null; this._render(); });
    },
    _render() {
      const m = this._map;
      if (!m) return;
      const size = m.getSize();
      const dpr = window.devicePixelRatio || 1;
      const cv = this._canvas;
      const ctx = this._ctx;
      if (cv.width !== Math.round(size.x * dpr) || cv.height !== Math.round(size.y * dpr)) {
        cv.width = Math.round(size.x * dpr);
        cv.height = Math.round(size.y * dpr);
        cv.style.width = size.x + 'px';
        cv.style.height = size.y + 'px';
      }
      L.DomUtil.setPosition(cv, m.containerPointToLayerPoint([0, 0]));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size.x, size.y);
      draw(ctx, m, size);
    },
  });

  const dotLayer = new DotLayer();

  function intersects(b, bounds) {
    return b.maxX >= bounds.getWest() && b.minX <= bounds.getEast() &&
           b.maxY >= bounds.getSouth() && b.minY <= bounds.getNorth();
  }

  /** 1도가 화면에서 몇 픽셀인지. 링 크기를 픽셀로 가늠할 때 쓴다. */
  function pixelsPerDegree(m) {
    const c = m.getCenter();
    const a = m.latLngToContainerPoint([c.lat, c.lng]);
    const bx = m.latLngToContainerPoint([c.lat, c.lng + 0.05]);
    const by = m.latLngToContainerPoint([c.lat + 0.05, c.lng]);
    return { x: Math.abs(bx.x - a.x) / 0.05, y: Math.abs(by.y - a.y) / 0.05 };
  }

  /** minPx 를 주면 그보다 작게 보이는 링은 건너뛴다. */
  function pathOf(ctx, m, shape, minPx, ppd) {
    for (let r = 0; r < shape.rings.length; r++) {
      if (minPx) {
        const b = shape.ringBoxes[r];
        const w = (b.maxX - b.minX) * ppd.x;
        const h = (b.maxY - b.minY) * ppd.y;
        if (w < minPx && h < minPx) continue;
      }
      const ring = shape.rings[r];
      for (let i = 0; i < ring.length; i += 2) {
        const p = m.latLngToContainerPoint([ring[i + 1], ring[i]]);
        if (i === 0) ctx.moveTo(p.x, p.y);
        else ctx.lineTo(p.x, p.y);
      }
      ctx.closePath();
    }
  }

  function paintDots(ctx, m, arr, radius, useRect) {
    if (useRect) {
      // 사각형은 같은 반지름이면 원보다 넓어 보인다. 조금 줄여 균형을 맞춘다.
      radius *= 0.85;
      const d = radius * 2;
      for (let i = 0; i < arr.length; i += 2) {
        const p = m.latLngToContainerPoint([arr[i + 1], arr[i]]);
        ctx.fillRect(p.x - radius, p.y - radius, d, d);
      }
      return;
    }
    ctx.beginPath();
    for (let i = 0; i < arr.length; i += 2) {
      const p = m.latLngToContainerPoint([arr[i + 1], arr[i]]);
      ctx.moveTo(p.x + radius, p.y);
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
    }
    ctx.fill();
  }

  /** 지금 단계에서 화면에 그릴 구역들. */
  function unitsInView(bounds) {
    if (level === 'dong') {
      ensureDongsInView(bounds);
      return loadedDongs().filter((d) => intersects(d.shape.bbox, bounds));
    }
    const pool = level === 'sgg' ? sggs : sidos;
    return pool.filter((it) => intersects(it.shape.bbox, bounds));
  }

  function maskOutside(ctx, m, size) {
    ctx.save();
    ctx.fillStyle = ink.mask;
    ctx.fillRect(0, 0, size.x, size.y);
    ctx.globalCompositeOperation = 'destination-out';
    ctx.beginPath();
    for (const s of sidos) pathOf(ctx, m, s.shape);
    ctx.fill('evenodd');
    ctx.restore();
  }

  /** 여러 구역의 경계를 한 번의 path 로 긋는다. */
  function strokeSet(ctx, m, items, bounds, ppd, opt) {
    ctx.beginPath();
    let any = false;
    for (const it of items) {
      if (!intersects(it.shape.bbox, bounds)) continue;
      pathOf(ctx, m, it.shape, opt.minPx, ppd);
      any = true;
    }
    if (!any) return;
    ctx.globalAlpha = opt.alpha;
    ctx.lineWidth = opt.width;
    ctx.strokeStyle = opt.color;
    ctx.lineJoin = 'round';
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  /** 지자체 경계. 점 위에 그려야 조밀한 곳에서도 묻히지 않는다.
   *  화면에서 minPx 보다 작은 조각(다도해의 작은 섬 등)은 건너뛴다 —
   *  안 그러면 선끼리 겹쳐 시커먼 덩어리가 된다. */
  function drawBoundaries(ctx, m, bounds, units) {
    const ppd = pixelsPerDegree(m);
    if (level === 'dong') {
      strokeSet(ctx, m, units, bounds, ppd, { width: 0.7, color: ink.edge, alpha: 0.7, minPx: 8 });
      strokeSet(ctx, m, sggs, bounds, ppd, { width: 1.2, color: ink.edgeStrong, alpha: 0.8, minPx: 10 });
      strokeSet(ctx, m, sidos, bounds, ppd, { width: 1.8, color: ink.edgeStrong, alpha: 0.95, minPx: 12 });
    } else if (level === 'sgg') {
      strokeSet(ctx, m, units, bounds, ppd, { width: 0.8, color: ink.edge, alpha: 0.8, minPx: 9 });
      strokeSet(ctx, m, sidos, bounds, ppd, { width: 1.5, color: ink.edgeStrong, alpha: 0.95, minPx: 12 });
    } else {
      strokeSet(ctx, m, units, bounds, ppd, { width: 1.1, color: ink.edgeStrong, alpha: 0.95, minPx: 14 });
    }

    // 지금 보고 있는 지자체는 강조색으로 한 번 더 두른다.
    const focus = selSgg || selSido;
    if (focus) {
      strokeSet(ctx, m, [focus], bounds, ppd,
        { width: 2.4, color: ink.series, alpha: 0.85, minPx: 10 });
    }
  }

  /* 아주 작아서 축소하면 사라지는 곳. 경계 데이터에는 들어 있지만
     (독도는 경상북도 울릉군 울릉읍 소속으로 동도·서도 두 조각) 폭이 300m
     남짓이라 표시 규칙에 걸린다. 그래서 따로 표식과 이름을 그려 준다. */
  const LANDMARKS = [{ name: '독도', lat: 37.2429, lng: 131.8664 }];

  function drawLandmarks(ctx, m, bounds, zoom) {
    for (const lm of LANDMARKS) {
      if (!bounds.contains([lm.lat, lm.lng])) continue;
      const p = m.latLngToContainerPoint([lm.lat, lm.lng]);

      // 충분히 확대하면 실제 경계가 그려지므로 표식은 접는다
      if (zoom < 13) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, 4.5, 0, Math.PI * 2);
        ctx.lineWidth = 1.6;
        ctx.strokeStyle = ink.halo;
        ctx.stroke();
        ctx.lineWidth = 1.1;
        ctx.strokeStyle = ink.edgeStrong;
        ctx.stroke();
      }

      ctx.font = '600 11.5px system-ui, -apple-system, "Segoe UI", sans-serif';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.lineWidth = 3;
      ctx.strokeStyle = ink.halo;
      ctx.strokeText(lm.name, p.x + 8, p.y);
      ctx.fillStyle = ink.label;
      ctx.fillText(lm.name, p.x + 8, p.y);
    }
  }

  function draw(ctx, m, size) {
    const bounds = m.getBounds();
    const zoom = m.getZoom();

    maskOutside(ctx, m, size);

    const units = unitsInView(bounds);

    const radius = dotRadius(zoom);
    const estimate = units.reduce((a, it) => a + popOf(it) / unitOf(level), 0);
    ctx.fillStyle = ink.series;
    ctx.globalAlpha = 0.85;
    // 원이 보기 좋지만 개수가 많아지면 사각형이 훨씬 빠르다.
    const useRect = estimate > 60000;
    for (const it of units) paintDots(ctx, m, dotsFor(it), radius, useRect);
    ctx.globalAlpha = 1;

    drawBoundaries(ctx, m, bounds, units);
    drawLandmarks(ctx, m, bounds, zoom);
  }

  // ── 단계 전환 ──────────────────────────────────────────
  const legendUnit = document.getElementById('legendUnit');
  const legendLevel = document.getElementById('legendLevel');
  const legendHint = document.getElementById('legendHint');

  function currentLevel() {
    const z = map.getZoom();
    return LEVELS.find((l) => z >= l.minZoom).key;
  }

  function syncLegend() {
    const L2 = LEVELS.find((l) => l.key === level);
    legendUnit.textContent = '점 1개 = ' + fmt(unitOf(L2.key)) + '명';
    legendLevel.textContent = L2.label +
      (ageIndex === null ? '' : ' · ' + AGE_BANDS[ageIndex]);
    legendHint.textContent =
      level === 'dong' ? '가장 잘게 나뉜 상태입니다'
        : '지도를 확대하면 더 잘게 나뉩니다';
  }

  map.on('zoomend', () => {
    const next = currentLevel();
    if (next !== level) {
      level = next;
      syncLegend();
      dotLayer._schedule();
    }
  });

  // 화면 크기가 바뀌면(회전 등) 점 단위를 다시 정하고 캐시를 버린다.
  window.addEventListener('resize', () => {
    const next = densityScale();
    if (next === dotScale) return;
    dotScale = next;
    dotCache.clear();
    syncLegend();
    dotLayer._schedule();
  });

  // ── 툴팁 ───────────────────────────────────────────────
  const tip = document.getElementById('mapTip');

  function findAt(latlng) {
    const pool = level === 'dong' ? loadedDongs() : level === 'sgg' ? sggs : sidos;
    for (const it of pool) {
      if (Dots.contains(it.shape, latlng.lng, latlng.lat)) return it;
    }
    return null;
  }

  const canHover = window.matchMedia('(hover: hover)').matches;
  let tipTimer = null;

  function showTip(hit, point) {
    const p = popOf(hit);
    tip.innerHTML =
      '<b>' + fullName(hit) + '</b><span>' + fmt(p) + '명 · ' +
      fmt(p / Math.max(hit.area, 0.01)) + '명/km²' +
      (ageIndex === null ? '' : ' · ' + AGE_BANDS[ageIndex]) + '</span>';
    tip.hidden = false;
    tip.style.left = point.x + 'px';
    tip.style.top = point.y + 'px';
  }

  if (canHover) {
    map.on('mousemove', (e) => {
      const hit = findAt(e.latlng);
      if (!hit) { tip.hidden = true; return; }
      showTip(hit, e.containerPoint);
    });
    map.on('mouseout', () => { tip.hidden = true; });
  }

  map.on('click', (e) => {
    const hit = findAt(e.latlng);
    if (!hit) return;
    if (!canHover) {
      // 손가락으로 쓰는 화면에는 마우스오버가 없으니, 누른 자리에 잠깐 띄운다.
      showTip(hit, e.containerPoint);
      clearTimeout(tipTimer);
      tipTimer = setTimeout(() => { tip.hidden = true; }, 2600);
    }
    drillTo(hit);
  });

  function fullName(it) {
    if (it.kind === 'dong') {
      const sgg = sggByCode.get(it.sgg);
      return (sgg ? sgg.name + ' ' : '') + it.name;
    }
    if (it.kind === 'sgg') {
      const sido = sidoByCode.get(it.sido);
      return (sido ? shortSido(sido.name) + ' ' : '') + it.name;
    }
    return it.name;
  }

  function shortSido(name) {
    return name
      .replace('특별자치도', '').replace('특별자치시', '')
      .replace('광역시', '').replace('특별시', '').replace('도', '');
  }

  // ── 사이드 패널 ────────────────────────────────────────
  const rankList = document.getElementById('rankList');
  const rankTitle = document.getElementById('rankTitle');
  const rankCount = document.getElementById('rankCount');
  const backBtn = document.getElementById('backBtn');
  const statPop = document.getElementById('statPop');
  const statPopLabel = document.getElementById('statPopLabel');
  const statDensity = document.getElementById('statDensity');
  const statDensityLabel = document.getElementById('statDensityLabel');

  function boundsOf(shape) {
    const b = shape.bbox;
    return L.latLngBounds([b.minY, b.minX], [b.maxY, b.maxX]);
  }

  const koreaBounds = sidos.reduce(
    (acc, s) => (acc ? acc.extend(boundsOf(s.shape)) : boundsOf(s.shape)), null);

  function renderStats(label, pop, area) {
    statPop.textContent = fmt(pop);
    statDensity.textContent = fmt(pop / area);
    statPopLabel.textContent = label + (ageIndex === null ? ' 인구' : ' ' + AGE_BANDS[ageIndex]);
    statDensityLabel.textContent = '인구밀도 (명/km²)';
  }

  function renderList(items, onPick) {
    const values = items.map(popOf);
    const max = Math.max(1, ...values);
    rankList.innerHTML = '';
    items
      .map((it, i) => ({ it, v: values[i] }))
      .sort((a, b) => b.v - a.v)
      .forEach(({ it, v }) => {
        const li = document.createElement('li');
        li.className = 'rank-item';
        li.tabIndex = 0;
        li.setAttribute('role', 'button');

        const name = document.createElement('span');
        name.className = 'rank-name';
        name.textContent = it.name;

        const value = document.createElement('span');
        value.className = 'rank-value';
        value.textContent = fmt(v) + '명';

        const bar = document.createElement('div');
        bar.className = 'rank-bar';
        bar.style.width = Math.max(2, (v / max) * 100) + '%';

        const meta = document.createElement('div');
        meta.className = 'rank-meta';
        meta.textContent = fmt(v / Math.max(it.area, 0.01)) + '명/km² · ' +
          (it.area >= 100 ? fmt(it.area) : it.area.toFixed(1)) + 'km²';

        li.append(name, value, bar, meta);
        const go = () => onPick(it);
        li.addEventListener('click', go);
        li.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); go(); }
        });
        rankList.appendChild(li);
      });
    rankCount.textContent = items.length + '곳';
  }

  function showNation() {
    selSido = selSgg = null;
    rankTitle.textContent = '시도별 인구';
    backBtn.hidden = true;
    renderStats('전국', sidos.reduce((a, s) => a + popOf(s), 0),
      sidos.reduce((a, s) => a + s.area, 0));
    renderList(sidos, (s) => drillTo(s));
  }

  function showSido(sido) {
    selSido = sido;
    selSgg = null;
    rankTitle.textContent = sido.name + ' 시군구별 인구';
    backBtn.hidden = false;
    backBtn.textContent = '← 전국';
    renderStats(sido.name, popOf(sido), sido.area);
    renderList(sggs.filter((s) => s.sido === sido.code), (s) => drillTo(s));
  }

  function showSgg(sgg) {
    selSgg = sgg;
    selSido = sidoByCode.get(sgg.sido) || selSido;
    rankTitle.textContent = sgg.name + ' 읍면동별 인구';
    backBtn.hidden = false;
    backBtn.textContent = '← ' + (selSido ? selSido.name : '전국');
    renderStats(sgg.name, popOf(sgg), sgg.area);
    loadDongs(sgg.sido).then((items) => {
      if (selSgg !== sgg) return;
      renderList(items.filter((d) => d.sgg === sgg.code),
        (d) => map.fitBounds(boundsOf(d.shape), { padding: [40, 40] }));
    });
  }

  /** 고른 구역이 한 단계 아래 단위로 보이도록 배율을 확보한다.
   *  넓은 시군구는 화면 밖으로 조금 넘칠 수 있지만, 목록의 읍면동별 밀도와
   *  지도의 점이 같은 단위를 가리키는 편이 덜 헷갈린다. */
  const MIN_ZOOM_FOR = { sido: 9, sgg: 12, dong: 12 };

  function drillTo(item) {
    const b = boundsOf(item.shape);
    map.fitBounds(b, { padding: [26, 26] });
    const want = MIN_ZOOM_FOR[item.kind] || 0;
    if (map.getZoom() < want) map.setView(b.getCenter(), want);

    if (item.kind === 'sido') showSido(item);
    else if (item.kind === 'sgg') showSgg(item);
    else {
      const sgg = sggByCode.get(item.sgg);
      if (sgg) showSgg(sgg);
    }
    dotLayer._schedule();
  }

  backBtn.addEventListener('click', () => {
    if (selSgg && selSido) {
      const sido = selSido;
      showSido(sido);
      map.fitBounds(boundsOf(sido.shape), { padding: [26, 26] });
    } else {
      showNation();
      map.fitBounds(koreaBounds, { padding: [20, 20] });
    }
  });

  // ── 연령대 필터 ────────────────────────────────────────
  const ageChips = document.getElementById('ageChips');

  function refreshAfterAgeChange() {
    dotCache.clear();
    syncLegend();
    if (selSgg) showSgg(selSgg);
    else if (selSido) showSido(selSido);
    else showNation();
    dotLayer._schedule();
  }

  function buildAgeChips() {
    const options = [{ label: '전체', idx: null }]
      .concat(AGE_BANDS.map((label, idx) => ({ label, idx })));
    ageChips.innerHTML = '';
    for (const opt of options) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chip' + (opt.idx === ageIndex ? ' is-on' : '');
      btn.textContent = opt.label;
      btn.setAttribute('aria-pressed', String(opt.idx === ageIndex));
      btn.addEventListener('click', () => {
        ageIndex = opt.idx;
        buildAgeChips();
        refreshAfterAgeChange();
      });
      ageChips.appendChild(btn);
    }
  }

  // ── 밝기 전환 ──────────────────────────────────────────
  const themeToggle = document.getElementById('themeToggle');

  function applyTheme() {
    readInk();
    setBasemap(isDark());
    document.querySelector('meta[name="theme-color"]')
      .setAttribute('content', isDark() ? '#1a1a19' : '#fcfcfb');
    dotLayer._schedule();
  }

  themeToggle.addEventListener('click', () => {
    document.documentElement.setAttribute('data-theme', isDark() ? 'light' : 'dark');
    applyTheme();
  });

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (!document.documentElement.getAttribute('data-theme')) applyTheme();
  });

  // ── 시작 ───────────────────────────────────────────────
  document.getElementById('baseMonth').textContent =
    CORE.meta.baseMonth.replace('-', '년 ') + '월';

  readInk();
  setBasemap(isDark());
  map.fitBounds(koreaBounds, { padding: [20, 20] });
  dotLayer.addTo(map);
  level = currentLevel();
  syncLegend();
  buildAgeChips();
  showNation();

  // 서비스 워커 — 두 번째 방문부터 빠르게 뜨고, 홈 화면에 설치할 수 있다.
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('sw.js').catch((err) => {
        console.warn('서비스 워커 등록 실패:', err);
      });
    });
  }
})();
