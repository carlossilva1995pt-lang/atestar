"""Small in-memory cache and per-visitor rate limit."""
import threading
import time
from collections import OrderedDict, deque


class TTLCache:
    def __init__(self, ttl, size=2000, clock=time.monotonic):
        self.ttl, self.size, self.clock = ttl, size, clock
        self._items, self._lock = OrderedDict(), threading.Lock()

    def get(self, key):
        with self._lock:
            item = self._items.get(key)
            if item and item[0] > self.clock():
                return item[1]
            self._items.pop(key, None)

    def set(self, key, value):
        with self._lock:
            self._items[key] = (self.clock() + self.ttl, value)
            self._items.move_to_end(key)
            while len(self._items) > self.size:
                self._items.popitem(last=False)


class RateLimit:
    """At most `count` calls per `seconds` for each visitor."""

    def __init__(self, count, seconds, clock=time.monotonic):
        self.count, self.seconds, self.clock = count, seconds, clock
        self._calls, self._lock = OrderedDict(), threading.Lock()

    def allow(self, who):
        now = self.clock()
        with self._lock:
            calls = self._calls.setdefault(who, deque())
            self._calls.move_to_end(who)
            while len(self._calls) > 10_000:
                self._calls.popitem(last=False)
            while calls and calls[0] <= now - self.seconds:
                calls.popleft()
            if len(calls) >= self.count:
                return False
            calls.append(now)
            return True
