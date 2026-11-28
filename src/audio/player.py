from __future__ import annotations

import io
import threading
import wave
from pathlib import Path

import pygame

from src.paths import resolve_resource_path


def slice_wav_bytes(path: str | Path, start_sec: float) -> bytes:
    """Slice a PCM .wav file starting at start_sec into an in-memory WAV byte buffer."""
    with wave.open(str(path), "rb") as src:
        params = src.getparams()
        framerate = src.getframerate()
        total_frames = src.getnframes()
        start_frame = max(0, min(total_frames, int(round(max(0.0, start_sec) * framerate))))
        src.setpos(start_frame)
        raw_frames = src.readframes(max(0, total_frames - start_frame))

    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setparams(params)
        dst.writeframes(raw_frames)
    return out.getvalue()


def compute_fadeout_delay_sec(duration_sec: float, fadeout_sec: float) -> float:
    """Return delay before starting fadeout so playback ends at duration_sec."""
    return max(0.0, float(duration_sec) - max(0.0, float(fadeout_sec)))


class AudioPlayer:
    """pygame.mixer audio player with start-offset seek, timed fadeout, and generation guard."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._initialized = False
        self._generation_id = 0
        self._fadeout_timer: threading.Timer | None = None
        self._wav_buffer: io.BytesIO | None = None
        self._volume = 0.8

    @property
    def generation_id(self) -> int:
        with self._lock:
            return self._generation_id

    @property
    def volume(self) -> float:
        with self._lock:
            return self._volume

    def _ensure_mixer(self) -> tuple[bool, str]:
        with self._lock:
            if self._initialized and pygame.mixer.get_init() is not None:
                return True, ""
            try:
                if pygame.mixer.get_init() is None:
                    pygame.mixer.init()
                self._initialized = True
                return True, ""
            except Exception as exc:
                return False, f"音频设备初始化失败: {exc}"

    def set_volume(self, volume: float) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))
            if self._initialized and pygame.mixer.get_init() is not None:
                try:
                    pygame.mixer.music.set_volume(self._volume)
                except Exception:
                    pass

    def is_playing(self) -> bool:
        with self._lock:
            if not self._initialized or pygame.mixer.get_init() is None:
                return False
            try:
                return bool(pygame.mixer.music.get_busy())
            except Exception:
                return False

    def _cancel_timer_locked(self) -> None:
        if self._fadeout_timer is not None:
            self._fadeout_timer.cancel()
            self._fadeout_timer = None

    def play_clip(
        self,
        file_path: str,
        start_sec: float = 0.0,
        duration_sec: float = 0.0,
        fadeout_sec: float = 1.5,
        volume: float = 0.8,
        retrigger_policy: str = "interrupt",
        is_trigger: bool = True,
    ) -> tuple[bool, str]:
        with self._lock:
            if not file_path:
                return False, "未选择音频文件"
            path = resolve_resource_path(file_path)
            if not path.exists() or not path.is_file():
                return False, f"音频文件不存在: {file_path}"

            ok, err = self._ensure_mixer()
            if not ok:
                return False, err

            if is_trigger and retrigger_policy == "ignore" and self.is_playing():
                return False, ""

            self._cancel_timer_locked()
            self._generation_id += 1
            gen_id = self._generation_id
            self._volume = max(0.0, min(1.0, float(volume)))

            try:
                pygame.mixer.music.stop()
                suffix = path.suffix.lower()
                if suffix == ".wav":
                    wav_bytes = slice_wav_bytes(path, start_sec=max(0.0, float(start_sec)))
                    self._wav_buffer = io.BytesIO(wav_bytes)
                    pygame.mixer.music.load(self._wav_buffer, "wav")
                    pygame.mixer.music.set_volume(self._volume)
                    pygame.mixer.music.play()
                else:
                    self._wav_buffer = None
                    pygame.mixer.music.load(str(path))
                    pygame.mixer.music.set_volume(self._volume)
                    try:
                        pygame.mixer.music.play(start=max(0.0, float(start_sec)))
                    except Exception:
                        pygame.mixer.music.play()
            except Exception as exc:
                return False, f"音频播放失败: {exc}"

            dur = float(duration_sec)
            if dur > 0.0:
                dur = max(0.2, dur)
                fade = max(0.0, float(fadeout_sec))
                delay = compute_fadeout_delay_sec(dur, fade)
                fadeout_ms = int(round(min(dur, fade) * 1000))

                timer = threading.Timer(delay, self._on_fadeout_timer, args=(gen_id, fadeout_ms))
                timer.daemon = True
                self._fadeout_timer = timer
                timer.start()
            return True, ""

    def _on_fadeout_timer(self, gen_id: int, fadeout_ms: int) -> None:
        with self._lock:
            if gen_id != self._generation_id:
                return
            if not self._initialized or pygame.mixer.get_init() is None:
                return
            try:
                if fadeout_ms > 0:
                    pygame.mixer.music.fadeout(fadeout_ms)
                else:
                    pygame.mixer.music.stop()
            except Exception:
                pass

    def stop(self) -> None:
        with self._lock:
            self._cancel_timer_locked()
            self._generation_id += 1
            if self._initialized and pygame.mixer.get_init() is not None:
                try:
                    pygame.mixer.music.stop()
                except Exception:
                    pass
            self._wav_buffer = None

    def shutdown(self) -> None:
        self.stop()
        with self._lock:
            if self._initialized and pygame.mixer.get_init() is not None:
                try:
                    pygame.mixer.quit()
                except Exception:
                    pass
            self._initialized = False
