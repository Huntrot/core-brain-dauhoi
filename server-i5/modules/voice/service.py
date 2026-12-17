"""VoiceModule: phát lời chào/văn bản tùy ý, quản lý hồ sơ giọng mẫu và ngắt tiếng tức thì."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from core.config import AppConfig
from core.events import DoorName, OwnerControl
from core.module_base import BaseModule
from core.mqtt_bus import MqttBus
from modules.voice.audio_player import AudioPlayer
from modules.voice.tts_engine import TimePeriod, TtsEngine, get_time_period
from modules.voice.voice_recorder import VoiceProfileManager


class VoiceModule(BaseModule):
    name = "voice"

    def __init__(self, config: AppConfig, mqtt_bus: MqttBus) -> None:
        super().__init__(config=config, mqtt_bus=mqtt_bus)
        vcfg = config.voice
        self._tts = TtsEngine.from_config(
            voice_cfg=vcfg,
            cache_dir=config.resolve_path(vcfg.audio_cache_dir),
        )
        self._profiles = VoiceProfileManager(
            samples_dir=config.resolve_path(vcfg.voice_samples_dir)
        )
        self._player = AudioPlayer()
        self._owner_speaking = False
        self._prewarm_thread: threading.Thread | None = None

    @property
    def tts(self) -> TtsEngine:
        return self._tts

    @property
    def profiles(self) -> VoiceProfileManager:
        return self._profiles

    @property
    def owner_speaking(self) -> bool:
        return self._owner_speaking

    def start(self) -> None:
        if self._running:
            return
        self._player.init()
        self.mqtt_bus.subscribe_json(
            self.config.mqtt.topics.owner_control,
            self._on_owner_control,
        )
        self._running = True

        # Pre-warm cache 6 câu chào ở nền để không chặn khởi động main.py
        self._prewarm_thread = threading.Thread(
            target=self._prewarm_worker, name="voice-prewarm", daemon=True
        )
        self._prewarm_thread.start()

    def stop(self) -> None:
        self.mqtt_bus.unsubscribe(
            self.config.mqtt.topics.owner_control,
            self._on_owner_control,
        )
        self._player.stop_immediately()
        self._player.close()
        self._running = False

    def health(self) -> dict[str, Any]:
        return {
            "module": self.name,
            "running": self._running,
            "engine": self._tts.engine,
            "active_profile": self.config.voice.active_profile,
            "audio_available": self._player.is_available,
            "playing": self._player.is_playing(),
            "owner_speaking": self._owner_speaking,
            "profiles_count": len(self._profiles.list_profiles()),
        }

    def _prewarm_worker(self) -> None:
        self.logger.info("Đang pre-warm cache 6 lời chào (%s)...", self._tts.engine)
        cached = self._tts.prewarm_greetings(self.config.voice.greetings)
        self.logger.info("Đã sẵn sàng %s/6 file cache lời chào.", len(cached))

    def _on_owner_control(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            ctrl = OwnerControl.model_validate(payload)
        except ValidationError as exc:
            self.logger.warning("Payload owner_control không hợp lệ: %s", exc)
            return

        self._owner_speaking = ctrl.owner_speaking
        if ctrl.owner_speaking:
            self.logger.info("Chủ nhà tiếp quản qua IMOU -> ngắt tiếng AI tức thì!")
            self._player.stop_immediately()
        else:
            self.logger.info("Chủ nhà kết thúc đàm thoại -> AI Voice sẵn sàng trở lại.")

    def speak_greeting(
        self,
        door: DoorName,
        period: TimePeriod | None = None,
    ) -> bool:
        """Phát lời chào theo khung giờ hiện tại và cửa (main: Cửa chính, side: Cửa sau)."""
        if self._owner_speaking:
            self.logger.info("Bỏ qua phát lời chào vì chủ nhà đang nói qua IMOU.")
            return False

        chosen_period = period or get_time_period()
        door_cfg = getattr(self.config.voice.greetings, chosen_period)
        text = getattr(door_cfg, door)
        return self.speak_text(text)

    def speak_text(self, text: str) -> bool:
        """Phát bất kỳ câu văn bản tiếng Việt nào (mở rộng không giới hạn 6 câu)."""
        if self._owner_speaking:
            self.logger.info("Bỏ qua speak_text vì chủ nhà đang nói qua IMOU.")
            return False

        try:
            audio_path = self._tts.synthesize_text(text)
            return self._player.play_file(audio_path)
        except Exception as exc:
            self.logger.error("Lỗi khi phát văn bản '%s': %s", text[:50], exc)
            return False

    def stop_speaking(self) -> None:
        self._player.stop_immediately()

    def is_playing(self) -> bool:
        return self._player.is_playing()

    def regenerate_greeting(
        self,
        period: TimePeriod,
        door: DoorName,
        text: str,
    ) -> Path:
        """Cập nhật lời chào trong bộ nhớ và sinh lại file .mp3 ngay lập tức."""
        door_cfg = getattr(self.config.voice.greetings, period)
        setattr(door_cfg, door, text.strip())
        return self._tts.synthesize_text(text.strip(), force=True)
