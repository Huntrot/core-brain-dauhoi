"""Interface chung cho mọi module trong kiến trúc Modular Monolith."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from core.config import AppConfig
from core.logger import get_logger
from core.mqtt_bus import MqttBus


class BaseModule(ABC):
    name: str = "base"

    def __init__(self, config: AppConfig, mqtt_bus: MqttBus) -> None:
        self.config = config
        self.mqtt_bus = mqtt_bus
        self.logger = get_logger(f"module.{self.name}")
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    @abstractmethod
    def start(self) -> None:
        """Khởi động module (non-blocking)."""

    @abstractmethod
    def stop(self) -> None:
        """Dừng module an toàn (graceful shutdown)."""

    def health(self) -> dict[str, Any]:
        """Trả về trạng thái sức khỏe của module."""
        return {"module": self.name, "running": self._running}
