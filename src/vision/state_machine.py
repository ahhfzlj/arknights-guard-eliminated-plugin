from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class StateEvent:
    raw_count: int
    confirmed_count: int
    session_max_count: int
    should_play: bool
    auto_reset_triggered: bool
    locked: bool


class EliminationStateMachine:
    """Debounced state machine with incremental / once-per-match trigger and auto-reset."""

    def __init__(
        self,
        mode: str = "incremental",
        debounce_frames: int = 3,
        auto_reset_sec: float = 5.0,
    ) -> None:
        self.mode = mode if mode in ("incremental", "once_per_match") else "incremental"
        self.debounce_frames = max(1, int(debounce_frames))
        self.auto_reset_sec = max(0.5, float(auto_reset_sec))

        self.confirmed_count: int = 0
        self.session_max_count: int = 0
        self.triggered_this_match: bool = False

        self._candidate_count: int | None = None
        self._candidate_streak: int = 0
        self._zero_since: float | None = None

    def configure(
        self,
        mode: str | None = None,
        debounce_frames: int | None = None,
        auto_reset_sec: float | None = None,
    ) -> None:
        if mode in ("incremental", "once_per_match"):
            self.mode = mode
        if debounce_frames is not None:
            self.debounce_frames = max(1, int(debounce_frames))
        if auto_reset_sec is not None:
            self.auto_reset_sec = max(0.5, float(auto_reset_sec))

    def reset(self) -> None:
        self.confirmed_count = 0
        self.session_max_count = 0
        self.triggered_this_match = False
        self._candidate_count = None
        self._candidate_streak = 0
        self._zero_since = None

    def update(self, raw_count: int, now: float | None = None) -> StateEvent:
        ts = time.monotonic() if now is None else float(now)
        count = max(0, int(raw_count))

        # Auto-reset when raw_count stays at 0 continuously for auto_reset_sec
        auto_reset_triggered = False
        if count == 0:
            if self._zero_since is None:
                self._zero_since = ts
            elif (ts - self._zero_since) >= self.auto_reset_sec and (
                self.session_max_count > 0 or self.triggered_this_match or self.confirmed_count > 0
            ):
                self.reset()
                auto_reset_triggered = True
                return StateEvent(
                    raw_count=count,
                    confirmed_count=0,
                    session_max_count=0,
                    should_play=False,
                    auto_reset_triggered=True,
                    locked=False,
                )
        else:
            self._zero_since = None

        # Debounce tracking
        if count == self._candidate_count:
            self._candidate_streak += 1
        else:
            self._candidate_count = count
            self._candidate_streak = 1

        should_play = False
        if self._candidate_streak >= self.debounce_frames and count != self.confirmed_count:
            self.confirmed_count = count
            if self.mode == "once_per_match":
                if not self.triggered_this_match and self.confirmed_count >= 1:
                    should_play = True
                    self.triggered_this_match = True
                    self.session_max_count = max(self.session_max_count, self.confirmed_count)
            else:
                if self.confirmed_count > self.session_max_count:
                    should_play = True
                    self.session_max_count = self.confirmed_count
                    self.triggered_this_match = True

        locked = self.mode == "once_per_match" and self.triggered_this_match
        return StateEvent(
            raw_count=count,
            confirmed_count=self.confirmed_count,
            session_max_count=self.session_max_count,
            should_play=should_play,
            auto_reset_triggered=auto_reset_triggered,
            locked=locked,
        )
