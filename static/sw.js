// Service worker: et skript nettleseren kjører i bakgrunnen.
// Den gjør at appen kan installeres, og at selve appen (HTML, JS, CSS, ikoner) åpnes med en gang selv om
// serveren sover: vi prøver nettet først, men svarer fra lageret på telefonen hvis nettet bruker mer enn
// et øyeblikk (serveren på Fly stopper når den ikke brukes, og trenger et par sekunder på å våkne).
// Dataene (/api/…) hentes alltid fra serveren – appen viser plassholdere mens de lastes.

const CACHE = "app-v1";
// Når serveren svarer med en ny versjon, sendes «app-updated» til siden (se app.js).
const SHELL = ["/", "/app.js", "/style.css", "/manifest.json", "/icon.svg", "/icon-192.png", "/apple-touch-icon.png"];
const WAIT_MS = 800; // så lenge vi venter på nettet før vi bruker kopien

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const key = url.pathname === "/index.html" ? "/" : url.pathname;
    // Nettet hentes uansett, og en fersk versjon lagres til neste gang
    const cachedNow = await cache.match(key);
    const network = fetch(e.request).then((res) => {
      if (res.ok) {
        cache.put(key, res.clone());
        // Ny versjon av appen (annen ETag enn kopien): si fra, så siden kan laste seg på nytt
        const was = cachedNow?.headers.get("etag"), now = res.headers.get("etag");
        if (was && now && was !== now) {
          self.clients.matchAll().then((list) => list.forEach((c) => c.postMessage("app-updated")));
        }
      }
      return res;
    });
    network.catch(() => {}); // feil håndteres under; unngår «uhåndtert feil» når kopien allerede er brukt
    const cached = cachedNow;
    if (!cached) return network;
    const timeout = new Promise((resolve) => setTimeout(() => resolve(null), WAIT_MS));
    try {
      return (await Promise.race([network, timeout])) || cached;
    } catch {
      return cached; // ingen nett: bruk kopien
    }
  })());
});
