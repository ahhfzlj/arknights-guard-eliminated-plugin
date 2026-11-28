from __future__ import annotations

from src.config.manager import TriggerConfig
from src.vision.simulator import EliminationSimulator


def test_simulator_delta_plus_1_and_plus_2_go_through_state_machine():
    sim = EliminationSimulator(TriggerConfig(mode="incremental", debounce_frames=3, auto_reset_sec=5.0))

    ev1 = sim.simulate_delta(1, now=1.0)
    assert ev1.confirmed_count == 1
    assert ev1.session_max_count == 1
    assert ev1.should_play is True

    # Simultaneous +2 (1 -> 3) triggers strictly once
    ev2 = sim.simulate_delta(2, now=2.0)
    assert ev2.confirmed_count == 3
    assert ev2.session_max_count == 3
    assert ev2.should_play is True

    # In once_per_match mode, after reset only the first trigger fires
    sim.configure(TriggerConfig(mode="once_per_match", debounce_frames=3, auto_reset_sec=5.0))
    sim.reset()
    first = sim.simulate_delta(1, now=3.0)
    second = sim.simulate_delta(2, now=4.0)
    assert first.should_play is True
    assert second.should_play is False
    assert second.locked is True


def test_simulator_zero_ticks_trigger_auto_reset():
    sim = EliminationSimulator(TriggerConfig(mode="incremental", debounce_frames=3, auto_reset_sec=5.0))
    assert sim.simulate_delta(1, now=0.0).should_play is True

    assert sim.tick_zero(now=1.0).auto_reset_triggered is False
    assert sim.tick_zero(now=5.5).auto_reset_triggered is False
    ev_reset = sim.tick_zero(now=6.1)
    assert ev_reset.auto_reset_triggered is True
    assert ev_reset.session_max_count == 0

    # Can trigger again after auto reset
    assert sim.simulate_delta(1, now=7.0).should_play is True
