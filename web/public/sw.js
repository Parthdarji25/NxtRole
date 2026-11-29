/*
 * NxtRole's service worker: shows phone alerts and opens the right screen when one is
 * tapped (FR-088, FR-093), and shows the offline page when a screen cannot be fetched
 * (FR-214). It keeps only that public page and its stylesheet: never anything personal.
 */

const OFFLINE = "/offline";
const CACHE = "nxtrole-offline-v1";
const STYLES = /href="(\/_next\/static\/[^"]+\.css)"/g;

async function keepOfflinePage() {
  const cache = await caches.open(CACHE);
  const page = await fetch(OFFLINE, { cache: "reload" });
  if (!page.ok) return;
  const styles = [...(await page.clone().text()).matchAll(STYLES)].map((found) => found[1]);
  await cache.put(OFFLINE, page);
  await Promise.all(styles.map((address) => cache.add(address).catch(() => undefined)));
}

// A page of this app only: never an address from elsewhere.
function pageOf(url) {
  return typeof url === "string" && /^\/(?!\/)[^\\\s]*$/.test(url) ? url : "/today";
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
  // Without the page the rest still works, so a failure here is not an install failure.
  event.waitUntil(keepOfflinePage().catch(() => undefined));
});
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const kept = async () => (await caches.match(request)) ?? Response.error();
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => (await caches.match(OFFLINE)) ?? Response.error()),
    );
  } else if (new URL(request.url).pathname.endsWith(".css")) {
    event.respondWith(fetch(request).catch(kept));
  }
});

self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch {
    message = {};
  }
  const title = typeof message.title === "string" ? message.title : "NxtRole";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: typeof message.body === "string" ? message.body : "",
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      data: { url: pageOf(message.url) },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(pageOf(event.notification.data?.url), self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(async (windows) => {
      const open = windows[0];
      if (open) {
        await open.focus();
        return open.navigate(url);
      }
      return self.clients.openWindow(url);
    }),
  );
});
