/*
 * 대한민국 인구 점 묘법 지도 — 서비스 워커
 *
 * 전략: stale-while-revalidate
 *   - 캐시에 있으면 즉시 내주고(빠름), 배경에서 네트워크로 갱신
 *   - 캐시에 없으면 네트워크로 받아 캐시에 담음
 *   - 오프라인이면 캐시로 응답, 페이지 이동이면 index.html 로 폴백
 *
 * 읍면동 데이터(assets/js/dong/*.js)는 미리 받지 않는다. 17개 시도치를 다
 * 담으면 3MB가 넘어 첫 설치가 느려진다. 한 번 본 시도는 자동으로 캐시에 남는다.
 *
 * 콘텐츠를 크게 바꾸면 CACHE 버전 숫자를 올려서 캐시를 비운다.
 */
const CACHE = 'dot-density-map-cache-v1';

// 첫 진입에 필요한 핵심 자원 — 여기까지만 있으면 지도가 뜬다
const CORE_ASSETS = [
  'index.html',
  'manifest.json',
  'assets/css/style.css',
  'assets/js/data-core.js',
  'assets/js/data-water.js',
  'assets/js/dots.js',
  'assets/js/app.js',
  'assets/js/share-link.js',
  'assets/icons/app-icon-192.png',
  'assets/icons/app-icon-512.png',
  'assets/icons/app-icon-apple-180.png',
  'assets/icons/app-icon-maskable-512.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(CORE_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  // 같은 출처만 캐싱 (Leaflet CDN, 타일 서버 같은 바깥 자원은 네트워크에 맡긴다)
  if (url.origin !== self.location.origin) return;

  event.respondWith(staleWhileRevalidate(event));
});

async function staleWhileRevalidate(event) {
  const req = event.request;
  const cache = await caches.open(CACHE);
  const cached = await cache.match(req);

  const fetchPromise = fetch(req)
    .then((res) => {
      if (res && res.status === 200 && res.type === 'basic') {
        cache.put(req, res.clone());
      }
      return res;
    })
    .catch(() => null);

  if (cached) {
    // 캐시를 즉시 반환하고, 갱신은 백그라운드에서 이어 간다
    event.waitUntil(fetchPromise);
    return cached;
  }

  const res = await fetchPromise;
  if (res) return res;

  // 오프라인이고 캐시에도 없을 때, 페이지 이동이면 메인으로 폴백
  if (req.mode === 'navigate') {
    const fallback = await cache.match('index.html');
    if (fallback) return fallback;
  }
  return new Response('오프라인 상태예요. 인터넷에 연결한 뒤 다시 시도해 주세요.', {
    status: 503,
    headers: { 'Content-Type': 'text/plain; charset=utf-8' }
  });
}
