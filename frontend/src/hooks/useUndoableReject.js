import { useCallback, useEffect, useRef, useState } from "react";

import { sendFeedback } from "../api/client";

const UNDO_MS = 6000;

// "Not for me" with a few seconds to change your mind: the feedback is only sent once Undo is gone.
export default function useUndoableReject() {
  const [rejected, setRejected] = useState(null); // { track, position }
  const pending = useRef(null);
  const timer = useRef(null);

  const clear = useCallback(() => {
    clearTimeout(timer.current);
    pending.current = null;
    setRejected(null);
  }, []);

  const commit = useCallback(() => {
    if (pending.current) sendFeedback(pending.current.track, "rejected").catch(() => {});
    clear();
  }, [clear]);

  const reject = useCallback(
    (track, position) => {
      commit(); // only the latest song can be undone
      pending.current = { track, position };
      setRejected(pending.current);
      timer.current = setTimeout(commit, UNDO_MS);
    },
    [commit],
  );

  useEffect(() => {
    window.addEventListener("pagehide", commit);
    return () => {
      window.removeEventListener("pagehide", commit);
      commit();
    };
  }, [commit]);

  return { rejected, reject, commit, clear };
}
