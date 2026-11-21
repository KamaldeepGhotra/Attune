import { useEffect, useState } from "react";

// The value, updated only once it has stopped changing for `delay` ms. Values are compared by content,
// so re-renders that pass an equal (but new) object don't restart the wait.
export default function useDebouncedValue(value, delay) {
  const key = JSON.stringify(value);
  const [debouncedKey, setDebouncedKey] = useState(key);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedKey(key), delay);
    return () => clearTimeout(timer);
  }, [key, delay]);

  return JSON.parse(debouncedKey);
}
