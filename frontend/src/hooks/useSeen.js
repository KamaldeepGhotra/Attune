import { useCallback, useEffect, useRef } from "react";

import { sendSeen } from "../api/client";

const SEND_AFTER_MS = 1000;

// Tells the server which songs were really on screen, so only those are never suggested again.
// Rows inside listRef carry their song's ID in data-track-id.
export default function useSeen(listRef, tracks) {
  const reported = useRef(new Set());
  const waiting = useRef([]);
  const timer = useRef(null);

  const send = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = null;
    if (waiting.current.length) sendSeen(waiting.current).catch(() => {});
    waiting.current = [];
  }, []);

  useEffect(() => {
    if (!listRef.current || typeof IntersectionObserver === "undefined") return undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const id = entry.target.dataset.trackId;
          if (!entry.isIntersecting || reported.current.has(id)) continue;
          reported.current.add(id);
          waiting.current.push(id);
          timer.current ??= setTimeout(send, SEND_AFTER_MS);
        }
      },
      { threshold: 0.5 },
    );
    for (const row of listRef.current.children) observer.observe(row);
    return () => observer.disconnect();
  }, [listRef, tracks, send]);

  useEffect(() => {
    window.addEventListener("pagehide", send);
    return () => {
      window.removeEventListener("pagehide", send);
      send();
    };
  }, [send]);
}
