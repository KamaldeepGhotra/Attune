import { useCallback, useState } from "react";

// useState that's remembered in this browser. Storage can be unavailable (private mode), so it's best-effort.
export default function useStoredState(key, initialValue, isValid = () => true) {
  const [value, setValue] = useState(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored !== null && isValid(stored) ? stored : initialValue;
    } catch {
      return initialValue;
    }
  });

  const setAndStore = useCallback(
    (next) => {
      setValue(next);
      try {
        localStorage.setItem(key, next);
      } catch {
        // Not remembered, but the app keeps working.
      }
    },
    [key],
  );

  return [value, setAndStore];
}
