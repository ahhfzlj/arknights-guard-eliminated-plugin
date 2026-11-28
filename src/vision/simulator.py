from __future__ import annotations

import time

from src.config.manager import TriggerConfig
from src.vision.state_machine import EliminationStateMachine, StateEvent


class EliminationSimulator:
    """Offline test driver that routes simulated events through EliminationStateMachine."""

    def __init__(self, trigger_cfg: TriggerConfig | None = None) -> None:
        cfg = trigger_cfg or TriggerConfig()
        self._machine = EliminationStateMachine(
            mode=cfg.mode,
            debounce_frames=cfg.debounce_frames,
            auto_reset_sec=cfg.auto_reset_sec,
        )
        self._current_count: int = 0

    @property
    def current_count(self) -> int:
        return self._current_count

    @property
    def machine(self) -> EliminationStateMachine:
        return self._machine

    def configure(self, trigger_cfg: TriggerConfig) -> None:
        self._machine.configure(
            mode=trigger_cfg.mode,
            debounce_frames=trigger_cfg.debounce_frames,
            auto_reset_sec=trigger_cfg.auto_reset_sec,
        )

    def reset(self) -> None:
        self._current_count = 0
        self._machine.reset()

    def simulate_delta(self, delta: int, now: float | None = None) -> StateEvent:
        """Increment simulated elimination count by delta and confirm via debounce frames."""
        self._current_count = max(0, self._current_count + int(delta))
        return self.feed_static_count(self._current_count, now=now)

    def feed_static_count(self, count: int, now: float | None = None) -> StateEvent:
        """Feed a detected static-image count through debounce_frames updates."""
        self._current_count = max(0, int(count))
        ts = time.monotonic() if now is None else float(now)
        last_event: StateEvent | None = None
        for idx in range(self._machine.debounce_frames):
            last_event = self._machine.update(self._current_count, now=ts + idx * 0.01)
        assert last_event is not None
        return last_event

    def tick_zero(self, now: float | None = None) -> StateEvent:
        """Feed a zero-count frame to exercise continuous-zero auto reset."""
        self._current_count = 0
        return self._machine.update(0, now=now)
