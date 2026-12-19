from collections import defaultdict, deque
from time import monotonic


class AntiFlood:
    """In-memory sliding-window detector with bounded state growth."""

    def __init__(self, limit: int = 5, window: float = 6, max_tracked: int = 20_000):
        self.limit = max(2, int(limit))
        self.window = max(1.0, float(window))
        self.max_tracked = max(100, int(max_tracked))
        self.events = defaultdict(deque)
        self._checks = 0

    def check(self, peer_id: int, user_id: int) -> bool:
        now = monotonic()
        key = (int(peer_id), int(user_id))
        queue = self.events[key]
        while queue and now - queue[0] > self.window:
            queue.popleft()
        queue.append(now)
        triggered = len(queue) == self.limit + 1

        # Periodically discard idle users so a long-running bot does not retain
        # one deque forever for every account that has ever sent a message.
        self._checks += 1
        if self._checks % 256 == 0 or len(self.events) > self.max_tracked:
            cutoff = now - self.window
            stale = [item for item, timestamps in self.events.items()
                     if not timestamps or timestamps[-1] < cutoff]
            for item in stale:
                self.events.pop(item, None)
            if len(self.events) > self.max_tracked:
                oldest = sorted(self.events.items(), key=lambda pair: pair[1][-1] if pair[1] else 0)
                for item, _ in oldest[:len(self.events) - self.max_tracked]:
                    self.events.pop(item, None)
        return triggered
