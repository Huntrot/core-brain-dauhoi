"""Bộ máy sinh giọng nói tiếng Việt đa engine (gtts -> edge_tts / cloned_voice) kèm cache .mp3.

Lộ trình giọng nói:
  - gtts (mặc định ban đầu): Giọng Google Dịch tiếng Việt, miễn phí, siêu nhẹ.
  - edge_tts               : Giọng Microsoft Neural tiếng Việt (HoaiMy / NamMinh).
  - cloned_voice           : Khung nâng cấp nhân bản giọng người chỉ định từ data/voice_samples/.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Literal

from core.config import VoiceConfig, VoiceGreetingsConfig
from core.events import DoorName
from core.logger import get_logger

TimePeriod = Literal["morning", "afternoon", "evening"]
EngineName = Literal["gtts", "edge_tts", "cloned_voice"]


def get_time_period(hour: int | None = None) -> TimePeriod:
    """Xác định khung giờ hiện tại: sáng (5-11h), chiều (11-18h), tối (18-5h)."""
    h = datetime.now().hour if hour is None else hour
    if 5 <= h < 11:
        return "morning"
    if 11 <= h < 18:
        return "afternoon"
    return "evening"


def _safe_tag(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip())
    return cleaned[:24] or "default"


class TtsEngine:
    """Sinh và cache file .mp3 theo hash nội dung để phát tức thì không độ trễ."""

    def __init__(
        self,
        cache_dir: Path,
        engine: str = "gtts",
        tts_voice: str = "vi-VN-HoaiMyNeural",
        active_profile: str = "",
    ) -> None:
        self._cache_dir = cache_dir
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._engine = engine.lower().strip() or "gtts"
        self._tts_voice = tts_voice
        self._active_profile = active_profile
        self._logger = get_logger("voice.tts")

    @property
    def engine(self) -> str:
        return self._engine

    def configure(
        self,
        engine: str | None = None,
        tts_voice: str | None = None,
        active_profile: str | None = None,
    ) -> None:
        if engine is not None:
            self._engine = engine.lower().strip() or "gtts"
        if tts_voice is not None:
            self._tts_voice = tts_voice
        if active_profile is not None:
            self._active_profile = active_profile

    def _cache_path_for(self, text: str) -> Path:
        voice_id = (
            self._active_profile
            if self._engine == "cloned_voice"
            else (self._tts_voice if self._engine == "edge_tts" else "vi")
        )
        key = f"{self._engine}|{voice_id}|{text.strip()}"
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
        filename = f"{_safe_tag(self._engine)}_{_safe_tag(voice_id)}_{digest}.mp3"
        return self._cache_dir / filename

    def _synthesize_gtts(self, text: str, out_file: Path) -> None:
        from gtts import gTTS

        tts = gTTS(text=text, lang="vi", slow=False)
        tts.save(str(out_file))

    def _synthesize_edge_tts(self, text: str, out_file: Path) -> None:
        import edge_tts

        async def _run() -> None:
            communicate = edge_tts.Communicate(text=text, voice=self._tts_voice)
            await communicate.save(str(out_file))

        asyncio.run(_run())

    def _synthesize_cloned_voice(self, text: str, out_file: Path) -> None:
        """Khung tích hợp AI Voice Cloning (ElevenLabs / F5-TTS / XTTS) từ hồ sơ giọng mẫu.

        Khi chưa cấu hình ELEVENLABS_API_KEY + profile clone_voice_id, tự fallback an toàn
        sang gTTS để robot không bao giờ bị mất tiếng.
        """
        api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
        if not api_key or not self._active_profile:
            self._logger.warning(
                "Engine 'cloned_voice' chưa cấu hình ELEVENLABS_API_KEY hoặc active_profile "
                "— tạm fallback sang gTTS."
            )
            self._synthesize_gtts(text, out_file)
            return

        # TODO (Giai đoạn nâng cấp Voice Cloning): Gọi ElevenLabs / Local F5-TTS API với active_profile
        self._logger.info(
            "Chưa bật backend Voice Cloning cho profile '%s' — tạm dùng gTTS.",
            self._active_profile,
        )
        self._synthesize_gtts(text, out_file)

    def synthesize_text(self, text: str, force: bool = False) -> Path:
        """Sinh (hoặc lấy từ cache) file .mp3 cho bất kỳ câu văn bản tiếng Việt nào."""
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("Nội dung văn bản TTS không được rỗng.")

        out_file = self._cache_path_for(clean_text)
        if out_file.exists() and out_file.stat().st_size > 0 and not force:
            self._logger.debug("Dùng cache TTS: %s", out_file.name)
            return out_file

        tmp_file = out_file.with_suffix(".tmp.mp3")
        try:
            self._logger.info(
                "Đang sinh âm thanh [%s]: '%s'", self._engine, clean_text[:60]
            )
            if self._engine == "edge_tts":
                self._synthesize_edge_tts(clean_text, tmp_file)
            elif self._engine == "cloned_voice":
                self._synthesize_cloned_voice(clean_text, tmp_file)
            else:
                self._synthesize_gtts(clean_text, tmp_file)

            tmp_file.replace(out_file)
            return out_file
        finally:
            if tmp_file.exists():
                tmp_file.unlink(missing_ok=True)

    def prewarm_greetings(
        self,
        greetings: VoiceGreetingsConfig,
    ) -> dict[tuple[TimePeriod, DoorName], Path]:
        """Sinh sẵn cache 6 file .mp3 cho (morning|afternoon|evening) x (main|side)."""
        cached: dict[tuple[TimePeriod, DoorName], Path] = {}
        periods: tuple[TimePeriod, ...] = ("morning", "afternoon", "evening")
        doors: tuple[DoorName, ...] = ("main", "side")

        for period in periods:
            door_cfg = getattr(greetings, period)
            for door in doors:
                text = getattr(door_cfg, door)
                try:
                    cached[(period, door)] = self.synthesize_text(text)
                except Exception as exc:
                    self._logger.warning(
                        "Không pre-warm được lời chào (%s, %s): %s", period, door, exc
                    )
        return cached

    @classmethod
    def from_config(cls, voice_cfg: VoiceConfig, cache_dir: Path) -> TtsEngine:
        return cls(
            cache_dir=cache_dir,
            engine=voice_cfg.engine,
            tts_voice=voice_cfg.tts_voice,
            active_profile=voice_cfg.active_profile,
        )
