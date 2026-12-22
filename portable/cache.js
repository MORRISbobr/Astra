// An update waits until all windows of the previous revision have closed.
const prefix = 'astra:' + self.registration.scope + ':'
const key = prefix + REV
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(key).then((cache) => cache.addAll(ASSETS)))
})
self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const entry of await caches.keys())
        if (entry.startsWith(prefix) && entry !== key) await caches.delete(entry)
      await self.clients.claim()
    })(),
  )
})
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url)
  if (event.request.method !== 'GET' || !url.href.startsWith(self.registration.scope)) return
  const path =
    event.request.mode === 'navigate' ? new URL('./index.html', self.registration.scope).href : url.href
  event.respondWith(
    caches.open(key).then(async (cache) => (await cache.match(path)) || fetch(event.request)),
  )
})
