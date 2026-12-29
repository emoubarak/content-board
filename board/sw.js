self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET" || e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    "<!doctype html><meta charset=utf-8><title>Content board</title><body style='font:16px system-ui;padding:40px;background:#09090b;color:#fafafa'>" +
    "The content board is not responding: check that its server is running and reachable.",
    {headers: {"Content-Type": "text/html; charset=utf-8"}})));
});
