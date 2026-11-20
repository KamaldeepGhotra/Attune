import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// Newer Node versions ship their own (disabled) localStorage that hides jsdom's, so tests get a simple
// in-memory one. Replaced without reading the old one first, since reading it prints a Node warning.
const store = new Map();
const memoryStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: (key) => store.delete(key),
  clear: () => store.clear(),
};
Object.defineProperty(window, "localStorage", { value: memoryStorage, configurable: true });
Object.defineProperty(globalThis, "localStorage", { value: memoryStorage, configurable: true });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
