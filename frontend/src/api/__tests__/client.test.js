import { describe, expect, it, vi } from "vitest";

import { sendFeedback } from "../client";

describe("api client", () => {
  it("sendFeedback succeeds on an empty 204 response", async () => {
    global.fetch = vi.fn(() =>
      Promise.resolve({ ok: true, status: 204, json: () => Promise.reject(new SyntaxError("Unexpected end of JSON")) }),
    );

    await expect(sendFeedback({ id: "t1", artists: [{ name: "X" }] }, "rejected")).resolves.toBeNull();
    expect(JSON.parse(global.fetch.mock.calls[0][1].body)).toEqual({
      track_id: "t1",
      action: "rejected",
      playlist_id: null,
      artist_name: "X",
    });
  });
});
