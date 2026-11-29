import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, ok } from "@/test/fakeApi";

import { download } from "./download";
import { resetSession } from "./session";

const USER = { id: "u1", email: "you@example.com", display_name: null, version: 1 };

afterEach(() => {
  resetSession();
  vi.restoreAllMocks();
});

describe("saving a file from the API", () => {
  it("fetches it signed in and hands it to the browser", async () => {
    const server = fakeApi({
      "POST /api/auth/refresh": [ok({ access_token: "t", user: USER })],
      "GET /api/me": [ok(USER)],
      "POST /api/account/export": [ok({ made: true })],
    });
    URL.createObjectURL = vi.fn(() => "blob:made");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    await download("/api/account/export", "mine.zip", "POST");

    expect(server.count("POST /api/account/export")).toBe(1);
    expect(click).toHaveBeenCalled();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:made");
  });

  it("says why when the server refuses", async () => {
    fakeApi({
      "POST /api/auth/refresh": [ok({ access_token: "t", user: USER })],
      "GET /api/me": [ok(USER)],
      "POST /api/account/export": [
        { status: 429, body: { detail: { code: "rate_limited", message: "Try again later." } } },
      ],
    });

    await expect(download("/api/account/export", "mine.zip", "POST")).rejects.toThrow(
      "Try again later.",
    );
  });
});
