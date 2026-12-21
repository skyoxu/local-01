"""Coverage-guided exploration. Priorities never change a state's identity or its rules."""
from collections import OrderedDict, defaultdict, deque


class Frontier:
    """Interleave FIFO with new control locations, guard outcomes and numeric extremes."""

    def __init__(self, root, steps):
        self._fifo = OrderedDict()
        self._preferred = deque()
        self._expanded = 0
        self._seen = set()
        self._bounds = {}
        self._locations = set()
        self._phases = defaultdict(set)
        self._thresholds = defaultdict(set)
        for branches in steps.values():
            for _, _, _, guards, *_ in branches:
                for key, op, value in guards:
                    if op in ("=", "==") and isinstance(value, (int, str)):
                        self._phases[key].add(value)
                    if isinstance(value, (int, str)):
                        self._thresholds[key].add(value)
        self.append(root)

    def __bool__(self):
        return bool(self._fifo)

    def append(self, node):
        self._fifo[node] = None
        location, entries = node
        # Equality guards distinguish phases even when they share control locations.
        location = location, tuple((k, v) for k, v in entries if v in self._phases.get(k, ()))
        novel = location not in self._locations
        self._locations.add(location)
        for key, value in entries:
            if key not in self._thresholds:
                continue
            if value in self._thresholds[key]:
                token = location, key, value
                if token not in self._seen:
                    novel = True
                    self._seen.add(token)
            if type(value) is int:
                slot = location, key
                low, high = self._bounds.get(slot, (value, value))
                if value < low or value > high:
                    novel = True
                self._bounds[slot] = min(low, value), max(high, value)
        if novel:
            self._preferred.append(node)

    def popleft(self):
        self._expanded += 1
        # Preserve shallow breadth and reserve one in eight slots for older states.
        if self._expanded > 64 and self._expanded % 8:
            while self._preferred:
                node = self._preferred.popleft()
                if node in self._fifo:
                    del self._fifo[node]
                    return node
        return self._fifo.popitem(last=False)[0]
