"""Trình phát loa non-blocking dùng pygame.mixer, hỗ trợ ngắt tiếng tức thì (< 50ms)."""

from __future__ import annotations

import threading
from pathlib import Path

from core.logger import get_logger


class AudioPlayer:
    """Phát file âm thanh (.mp3/.wav) không chặn luồng chính và dừng ngay lập tức khi cần."""

    def __init__(self) -> None:
        self._logger = get_logger("voice.player")
        self._lock = threading.RLock()
        self._initialized = False
        self._available = False

    @property
    def is_available(self) -> bool:
        return self._available

    def init(self) -> bool:
        with self._lock:
            if self._initialized:
                return self._available
            try:
                import pygame

                pygame.mixer.init()
                self._initialized = True
                self._available = True
                self._logger.info("Đã khởi tạo AudioPlayer (pygame.mixer).")
            except Exception as exc:
                self._initialized = True
                self._available = False
                self._logger.warning(
                    "Không khởi tạo được thiết bị loa (%s) — chạy ở chế độ không phát loa.",
                    exc,
                )
            return self._available

    def play_file(self, audio_path: Path) -> bool:
        """Phát file âm thanh non-blocking (dừng bài cũ nếu đang phát)."""
        if not audio_path.exists():
            self._logger.error("Không tìm thấy file âm thanh: %s", audio_path)
            return False

        with self._lock:
            if not self._initialized:
                self.init()
            if not self._available:
                self._logger.warning(
                    "Bỏ qua phát loa (thiết bị loa chưa sẵn sàng): %s", audio_path.name
                )
                return False

            import pygame

            try:
                pygame.mixer.music.stop()
                pygame.mixer.music.load(str(audio_path))
                pygame.mixer.music.play()
                self._logger.info("Đang phát âm thanh: %s", audio_path.name)
                return True
            except Exception as exc:
                self._logger.error("Lỗi khi phát '%s': %s", audio_path.name, exc)
                return False

    def stop_immediately(self) -> None:
        """Ngắt âm thanh ngay lập tức (< 50ms) khi chủ nhà tiếp quản qua IMOU."""
        with self._lock:
            if not self._available:
                return
            import pygame

            try:
                pygame.mixer.music.stop()
                if hasattr(pygame.mixer.music, "unload"):
                    pygame.mixer.music.unload()
                self._logger.info("Đã ngắt âm thanh AI tức thì.")
            except Exception as exc:
                self._logger.warning("Lỗi khi dừng âm thanh: %s", exc)

    def is_playing(self) -> bool:
        with self._lock:
            if not self._available:
                return False
            import pygame

            try:
                return bool(pygame.mixer.music.get_busy())
            except Exception:
                return False

    def close(self) -> None:
        with self._lock:
            if not self._available:
                return
            import pygame

            try:
                pygame.mixer.music.stop()
                pygame.mixer.quit()
            except Exception:
                pass
            finally:
                self._available = False
                self._initialized = False
