/** Asking a question and reading the answer as it is written (server-sent events). */
import { ApiError, UNREACHABLE, type ApiProblem } from "@/lib/http";
import { getAccessToken, refreshAccessToken } from "@/lib/session";

import type { Event } from "./types";

function send(chatId: string, text: string, signal: AbortSignal): Promise<Response> {
  return fetch(`/api/chats/${chatId}/messages`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${getAccessToken()}`,
    },
    body: JSON.stringify({ text }),
    credentials: "same-origin",
    cache: "no-store",
    signal,
  });
}

async function problemOf(response: Response): Promise<ApiError> {
  const answer = (await response.json().catch(() => null)) as { detail?: ApiProblem } | null;
  return new ApiError(
    response.status,
    answer?.detail ?? { code: "unreachable", message: UNREACHABLE },
  );
}

/** The events in a piece of the stream, and what is left over for the next piece. */
export function parseEvents(buffer: string): { events: Event[]; rest: string } {
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  const events: Event[] = [];
  for (const part of parts) {
    if (!part.startsWith("data: ")) continue;
    try {
      events.push(JSON.parse(part.slice(6)) as Event);
    } catch {
      // A broken piece is skipped; the saved answer is read afterwards.
    }
  }
  return { events, rest };
}

/**
 * Sends the question and calls `onEvent` for everything that comes back. Aborting the
 * signal stops the answer; the server keeps what was written.
 */
export async function askStream(
  chatId: string,
  text: string,
  signal: AbortSignal,
  onEvent: (event: Event) => void,
): Promise<void> {
  if (!getAccessToken()) await refreshAccessToken();
  let response: Response;
  try {
    response = await send(chatId, text, signal);
    if (response.status === 401 && (await refreshAccessToken())) {
      response = await send(chatId, text, signal);
    }
  } catch (error) {
    if (signal.aborted) return;
    throw error instanceof ApiError
      ? error
      : new ApiError(0, { code: "unreachable", message: UNREACHABLE });
  }
  if (!response.ok || !response.body) throw await problemOf(response);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      const parsed = parseEvents(buffer + decoder.decode(value, { stream: true }));
      buffer = parsed.rest;
      parsed.events.forEach(onEvent);
    }
  } catch {
    if (signal.aborted) return;
    throw new ApiError(0, {
      code: "interrupted",
      message: "The answer was cut off. What arrived is kept; you can ask again.",
    });
  }
}
