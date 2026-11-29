/** A file from the API, fetched with the sign-in and handed to the browser to save. */
import { api } from "./api";
import { ApiError, SLOW_TIMEOUT_MILLISECONDS, UNREACHABLE } from "./http";
import { getAccessToken } from "./session";

export async function download(
  path: string,
  name: string,
  method: "GET" | "POST" = "GET",
): Promise<void> {
  // A normal call first: it renews the sign-in if it has run out, because the plain
  // request below (a file, not JSON) cannot renew it itself.
  await api<unknown>("/api/me");
  const response = await fetch(path, {
    method,
    headers: { Authorization: `Bearer ${getAccessToken()}` },
    cache: "no-store",
    signal: AbortSignal.timeout(SLOW_TIMEOUT_MILLISECONDS),
  }).catch(() => null);
  if (!response?.ok) {
    const answer = (await response?.json().catch(() => null)) as {
      detail?: { code: string; message: string };
    } | null;
    throw new ApiError(
      response?.status ?? 0,
      answer?.detail ?? { code: "unreachable", message: UNREACHABLE },
    );
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
