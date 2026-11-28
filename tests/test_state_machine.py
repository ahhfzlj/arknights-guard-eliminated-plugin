from __future__ import annotations

from src.vision.state_machine import EliminationStateMachine


def test_debounce_requires_consecutive_frames():
    sm = EliminationStateMachine(mode="incremental", debounce_frames=3, auto_reset_sec=5.0)
    seq = [1, 1, 0, 1, 1, 1]
    events = [sm.update(c, now=float(i) * 0.3) for i, c in enumerate(seq)]

    assert [e.confirmed_count for e in events] == [0, 0, 0, 0, 0, 1]
    assert [e.should_play for e in events] == [False, False, False, False, False, True]


def test_incremental_mode_merges_multi_death_and_ignores_occlusion_dip():
    sm = EliminationStateMachine(mode="incremental", debounce_frames=3, auto_reset_sec=5.0)
    t = 0.0
    # Simultaneous 0 -> 3 triggers strictly ONCE
    for _ in range(3):
        t += 0.3
        ev = sm.update(3, now=t)
    assert ev.should_play is True
    assert ev.confirmed_count == 3
    assert ev.session_max_count == 3

    # Brief occlusion 3 -> 1 -> 2 -> 3 must NOT retrigger because session_max_count == 3
    for count in [1, 1, 1, 2, 2, 2, 3, 3, 3]:
        t += 0.3
        ev = sm.update(count, now=t)
        assert ev.should_play is False

    # New death 3 -> 4 triggers once
    results = []
    for _ in range(3):
        t += 0.3
        results.append(sm.update(4, now=t).should_play)
    assert results == [False, False, True]


def test_once_per_match_mode_locks_after_first_trigger():
    sm = EliminationStateMachine(mode="once_per_match", debounce_frames=2, auto_reset_sec=5.0)
    ev1 = sm.update(1, now=1.0)
    ev2 = sm.update(1, now=1.3)
    assert ev1.should_play is False
    assert ev2.should_play is True

    # Further increases do not trigger
    assert sm.update(2, now=1.6).should_play is False
    assert sm.update(2, now=1.9).should_play is False
    assert sm.update(3, now=2.2).should_play is False
    assert sm.update(3, now=2.5).should_play is False


def test_auto_reset_after_5_seconds_of_zero():
    sm = EliminationStateMachine(mode="incremental", debounce_frames=2, auto_reset_sec=5.0)
    sm.update(1, now=0.0)
    assert sm.update(1, now=0.5).should_play is True
    assert sm.session_max_count == 1

    # Zero starts at t=1.0
    assert sm.update(0, now=1.0).auto_reset_triggered is False
    # 4.9 seconds of zero -> not yet reset
    assert sm.update(0, now=5.9).auto_reset_triggered is False
    assert sm.session_max_count == 1

    # At t=6.0 (>= 5.0s elapsed since first zero at 1.0) -> auto reset
    ev = sm.update(0, now=6.0)
    assert ev.auto_reset_triggered is True
    assert sm.session_max_count == 0

    # New match elimination triggers again
    assert sm.update(1, now=6.5).should_play is False
    assert sm.update(1, now=7.0).should_play is True


def test_manual_reset_clears_session_state():
    sm = EliminationStateMachine(mode="once_per_match", debounce_frames=2, auto_reset_sec=5.0)
    sm.update(2, now=1.0)
    assert sm.update(2, now=1.3).should_play is True

    sm.reset()
    assert sm.session_max_count == 0
    assert sm.confirmed_count == 0

    assert sm.update(2, now=2.0).should_play is False
    assert sm.update(2, now=2.3).should_play is True
