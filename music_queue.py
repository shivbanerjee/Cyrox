"""Pure queue state machine for the music cog."""
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional

MAX_QUEUE = 100
LOOP_MODES = ("off", "track", "queue")


@dataclass
class Track:
    title: str
    url: str  # page URL; the stream URL is re-resolved right before playing because it expires
    duration: Optional[int]
    requester_id: int


def fmt_length(seconds: Optional[int]) -> str:
    if seconds is None:
        return "?"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class MusicQueue:
    def __init__(self) -> None:
        self.items: Deque[Track] = deque()
        self.current: Optional[Track] = None
        self.loop = "off"
        self.history: Deque[Track] = deque(maxlen=20)

    def __len__(self) -> int:
        return len(self.items)

    def add(self, track: Track) -> int:
        """Returns the 1-based position in the queue, or raises ValueError when full."""
        if len(self.items) >= MAX_QUEUE:
            raise ValueError("The queue is full.")
        self.items.append(track)
        return len(self.items)

    def advance(self, force: bool = False) -> Optional[Track]:
        """Move to the next track. `force` (skip) ignores 'loop track'."""
        if self.current is not None:
            if self.loop == "track" and not force:
                return self.current
            self.history.append(self.current)
            if self.loop in ("queue", "track"):
                self.items.append(self.current)
        self.current = self.items.popleft() if self.items else None
        return self.current

    def add_front(self, track: Track) -> None:
        if len(self.items) >= MAX_QUEUE:
            raise ValueError("The queue is full.")
        self.items.appendleft(track)

    def skip_to(self, position: int) -> Track:
        """Drop everything before the 1-based position so that track plays next."""
        if not 1 <= position <= len(self.items):
            raise IndexError("No track at that position.")
        for _ in range(position - 1):
            self.items.popleft()
        return self.items[0]

    def move(self, source: int, target: int) -> Track:
        if not (1 <= source <= len(self.items) and 1 <= target <= len(self.items)):
            raise IndexError("Both positions must be inside the queue.")
        track = self.items[source - 1]
        del self.items[source - 1]
        self.items.insert(target - 1, track)
        return track

    def previous(self) -> Optional[Track]:
        """Put the last played track in front of the queue (the current one goes right after it)."""
        if not self.history:
            return None
        prev = self.history.pop()
        if self.current is not None:
            self.items.appendleft(self.current)
        self.items.appendleft(prev)
        self.current = None
        return prev

    def restart_current(self) -> bool:
        if self.current is None:
            return False
        self.items.appendleft(self.current)
        self.current = None
        return True

    def clear(self) -> None:
        self.items.clear()

    def stop(self) -> None:
        self.items.clear()
        self.current = None

    def shuffle(self, rng: Optional[random.Random] = None) -> None:
        pool = list(self.items)
        (rng or random).shuffle(pool)
        self.items = deque(pool)

    def remove(self, position: int) -> Track:
        """Remove by 1-based position."""
        if not 1 <= position <= len(self.items):
            raise IndexError("No track at that position.")
        track = self.items[position - 1]
        del self.items[position - 1]
        return track
