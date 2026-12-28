"""Simple in-memory limits for people who use Attune without logging in, so a few visitors can't use up its free quotas."""

import threading
import time
from collections import defaultdict, deque


class Limit:
    """At most `count` uses per key in any `seconds` window."""

    def __init__(self, count: int, seconds: float):
        self.count, self.seconds = count, seconds
        self._uses: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str = "") -> bool:
        now = time.monotonic()
        with self._lock:
            for old in [k for k, uses in self._uses.items() if not uses or uses[-1] <= now - self.seconds]:
                del self._uses[old]
            uses = self._uses[key]
            while uses and uses[0] <= now - self.seconds:
                uses.popleft()
            if len(uses) >= self.count:
                return False
            uses.append(now)
            return True

    def clear(self) -> None:
        with self._lock:
            self._uses.clear()


HOUR = 3600
DAY = 24 * HOUR

NEW_GUESTS_PER_ADDRESS = Limit(10, HOUR)
NEW_GUESTS = Limit(60, HOUR)  # everyone together: an address can be faked
VIBES_PER_GUEST = Limit(20, DAY)
GUEST_VIBES = Limit(200, DAY)
