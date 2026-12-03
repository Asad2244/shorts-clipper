// Tiny service worker. Its only job: receive a video that the user shares to the installed app
// (Android: Share > Shorts Clipper), keep it in a cache for one page load, then open the page.
// It does not cache the site and never sends the video anywhere.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', event => {
  const req = event.request, url = new URL(req.url);
  if (req.method !== 'POST' || !url.pathname.endsWith('/share-target')) return;
  event.respondWith((async () => {
    const base = new URL('./', self.registration.scope).href;
    try {
      const form = await req.formData();
      const f = form.get('video');
      if (f && f.size) {
        const cache = await caches.open('shared-video');
        await cache.put('shared', new Response(f, { headers: { 'Content-Type': f.type || 'video/mp4', 'X-Name': encodeURIComponent(f.name || 'video.mp4') } }));
        return Response.redirect(base + '?shared=1', 303);
      }
      const text = [form.get('url'), form.get('text')].filter(Boolean).join(' ');
      return Response.redirect(base + '?sharedlink=' + encodeURIComponent(text), 303);
    } catch (e) {
      return Response.redirect(base, 303);
    }
  })());
});
