import { vi } from "vitest";

export function mockFetch(routes) {
  global.fetch = vi.fn((url, options = {}) => {
    const key = `${options.method || "GET"} ${new URL(url).pathname}`;
    const route = routes[key];
    if (!route) {
      return Promise.reject(new Error(`Unexpected request: ${key}`));
    }
    const response = typeof route === "function" ? route() : route;
    return Promise.resolve({
      ok: response.status < 400,
      status: response.status,
      json: async () => response.body,
    });
  });
  return global.fetch;
}
