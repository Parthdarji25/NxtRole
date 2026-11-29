/** This device's phone alerts: asking, subscribing and stopping (FR-088, FR-095). */
import { api } from "./api";

export type Support = "ready" | "needs-install" | "unsupported";

export function pushSupport(): Support {
  if (typeof window === "undefined") return "unsupported";
  const apple = /iphone|ipad|ipod/i.test(navigator.userAgent);
  // iPhones give alerts only to apps added to the home screen.
  if (apple && !window.matchMedia("(display-mode: standalone)").matches) return "needs-install";
  const has = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  return has ? "ready" : "unsupported";
}

/** The server's key, from base64 without padding to the bytes the browser wants. */
export function keyBytes(key: string): Uint8Array<ArrayBuffer> {
  const base64 = key.replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64 + "=".repeat((4 - (base64.length % 4)) % 4));
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let index = 0; index < raw.length; index += 1) bytes[index] = raw.charCodeAt(index);
  return bytes;
}

export class Refused extends Error {}

/** The subscription of this browser, if alerts are on here. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (pushSupport() !== "ready") return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  return (await registration?.pushManager.getSubscription()) ?? null;
}

/** Asks for permission (only ever after a tap) and tells the server about this device. */
export async function turnOnAlerts(publicKey: string): Promise<void> {
  if ((await Notification.requestPermission()) !== "granted") {
    throw new Refused("Alerts are blocked. Allow notifications for this site in your browser.");
  }
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  const registration = await navigator.serviceWorker.ready;
  const subscription =
    (await registration.pushManager.getSubscription()) ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes(publicKey),
    }));
  await api("/api/push/subscribe", { method: "POST", body: subscription.toJSON() });
}

export async function turnOffAlerts(): Promise<void> {
  const subscription = await currentSubscription();
  if (!subscription) return;
  await api("/api/push/subscribe", { method: "DELETE", body: { endpoint: subscription.endpoint } });
  await subscription.unsubscribe();
}
