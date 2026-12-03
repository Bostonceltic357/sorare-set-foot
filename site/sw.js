// Réseau d'abord, copie locale en secours : la page reste lisible hors connexion avec le dernier calcul chargé.
// Les fichiers de données (en clair en local, chiffrés en ligne) sont mis en cache au premier chargement réussi.
const CACHE = "set-nba-v44";
const FICHIERS = ["./", "index.html", "comment.html", "manifest.webmanifest", "icone-192.png", "icone-512.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE)
    .then(c => Promise.all(FICHIERS.map(f => c.add(f).catch(() => null))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(cles => Promise.all(cles.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(
    fetch(e.request).then(rep => {
      if (rep.ok) {
        const copie = rep.clone();
        caches.open(CACHE).then(c => c.put(e.request, copie));
      }
      return rep;
    }).catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
