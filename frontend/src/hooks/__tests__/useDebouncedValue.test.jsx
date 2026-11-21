import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import useDebouncedValue from "../useDebouncedValue";

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

describe("useDebouncedValue", () => {
  it("applies the latest value after the delay", async () => {
    const { result, rerender } = renderHook(({ value }) => useDebouncedValue(value, 30), { initialProps: { value: "a" } });

    rerender({ value: "b" });
    expect(result.current).toBe("a");

    await waitFor(() => expect(result.current).toBe("b"));
  });

  it("re-renders with an equal object don't restart the wait", async () => {
    const { result, rerender } = renderHook(({ value }) => useDebouncedValue(value, 60), {
      initialProps: { value: { vibe: "" } },
    });

    rerender({ value: { vibe: "rainy day" } });
    for (let i = 0; i < 5; i += 1) {
      await pause(20);
      rerender({ value: { vibe: "rainy day" } });
    }

    expect(result.current).toEqual({ vibe: "rainy day" });
  });
});
