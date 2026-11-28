from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np

from src.audio.player import AudioPlayer, compute_fadeout_delay_sec, slice_wav_bytes


def _write_test_wav(path: Path, duration_sec: float = 3.0, sample_rate: int = 22050) -> None:
    n_samples = int(duration_sec * sample_rate)
    t = np.linspace(0, duration_sec, n_samples, endpoint=False)
    samples = (np.sin(2 * np.pi * 440.0 * t) * 12000).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())


def test_slice_wav_bytes_respects_start_offset(tmp_path):
    wav_path = tmp_path / "tone.wav"
    _write_test_wav(wav_path, duration_sec=3.0, sample_rate=22050)

    sliced = slice_wav_bytes(wav_path, start_sec=1.5)
    with wave.open(io.BytesIO(sliced), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
    assert abs((frames / rate) - 1.5) < 0.02

    # Beyond EOF clamps safely to empty frames without raising
    eof_sliced = slice_wav_bytes(wav_path, start_sec=10.0)
    with wave.open(io.BytesIO(eof_sliced), "rb") as wf:
        assert wf.getnframes() == 0


def test_compute_fadeout_delay_sec():
    assert compute_fadeout_delay_sec(10.0, 2.0) == 8.0
    assert compute_fadeout_delay_sec(1.0, 2.0) == 0.0
    assert compute_fadeout_delay_sec(5.0, 0.0) == 5.0


def test_audio_player_retrigger_policies_and_generation_guard(monkeypatch, tmp_path):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    wav_path = tmp_path / "clip.wav"
    _write_test_wav(wav_path, duration_sec=2.0)

    player = AudioPlayer()
    try:
        ok, err = player.play_clip(
            file_path=str(wav_path),
            start_sec=0.5,
            duration_sec=1.5,
            fadeout_sec=0.3,
            volume=1.5,  # clamped to 1.0
            retrigger_policy="ignore",
            is_trigger=True,
        )
        assert ok is True and err == ""
        gen1 = player.generation_id
        assert player.volume == 1.0

        # While playing, ignore policy skips retrigger
        ok2, _ = player.play_clip(
            file_path=str(wav_path),
            start_sec=0.0,
            duration_sec=1.5,
            fadeout_sec=0.3,
            volume=0.6,
            retrigger_policy="ignore",
            is_trigger=True,
        )
        assert ok2 is False
        assert player.generation_id == gen1

        # Interrupt policy starts a new generation
        ok3, _ = player.play_clip(
            file_path=str(wav_path),
            start_sec=0.2,
            duration_sec=1.5,
            fadeout_sec=0.3,
            volume=0.6,
            retrigger_policy="interrupt",
            is_trigger=True,
        )
        assert ok3 is True
        gen2 = player.generation_id
        assert gen2 > gen1

        # Stale fadeout callback for gen1 must NOT stop gen2
        player._on_fadeout_timer(gen1, 300)
        assert player.generation_id == gen2
        assert player.is_playing() is True

        player.stop()
        assert player.is_playing() is False
    finally:
        player.shutdown()


def test_audio_player_missing_file_returns_error(monkeypatch, tmp_path):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    player = AudioPlayer()
    try:
        ok, err = player.play_clip(
            file_path=str(tmp_path / "does_not_exist.mp3"),
            start_sec=0.0,
            duration_sec=3.0,
            fadeout_sec=0.5,
            volume=0.8,
        )
        assert ok is False
        assert err != ""
    finally:
        player.shutdown()


def test_audio_player_plays_builtin_relative_mp3_at_15s(monkeypatch):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    player = AudioPlayer()
    try:
        ok, err = player.play_clip(
            file_path="assets/audio/yuai_sifeng.mp3",
            start_sec=15.0,
            duration_sec=10.0,
            fadeout_sec=1.5,
            volume=0.8,
            retrigger_policy="interrupt",
            is_trigger=True,
        )
        assert ok is True, f"Failed playing builtin mp3: {err}"
        assert err == ""
        assert player.is_playing() is True
    finally:
        player.shutdown()


def test_audio_player_play_to_end_when_duration_zero(monkeypatch):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    player = AudioPlayer()
    try:
        ok, err = player.play_clip(
            file_path="assets/audio/yuai_sifeng.mp3",
            start_sec=15.0,
            duration_sec=0.0,
            fadeout_sec=1.5,
            volume=0.8,
            retrigger_policy="interrupt",
            is_trigger=True,
        )
        assert ok is True, f"Failed playing builtin mp3 to end: {err}"
        assert err == ""
        assert player.is_playing() is True
        assert player._fadeout_timer is None
    finally:
        player.shutdown()
