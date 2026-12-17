"""OrchestratorModule: bộ não điều phối sự kiện Vision, Robot, Voice và ưu tiên chủ nhà IMOU."""

from __future__ import annotations

import threading
from typing import Any

from pydantic import ValidationError

from core.config import AppConfig
from core.events import OwnerControl, RobotCmd, RobotState, VisionEvent
from core.module_base import BaseModule
from core.mqtt_bus import MqttBus
from modules.orchestrator.state_machine import GreeterStateMachine, OrchestratorAction


class OrchestratorModule(BaseModule):
    name = "orchestrator"

    def __init__(self, config: AppConfig, mqtt_bus: MqttBus) -> None:
        super().__init__(config=config, mqtt_bus=mqtt_bus)
        ocfg = config.orchestrator
        self._sm = GreeterStateMachine(
            move_timeout_sec=ocfg.move_timeout_sec,
            greeting_timeout_sec=ocfg.greeting_timeout_sec,
            pending_ttl_sec=45.0,
        )
        self._lock = threading.RLock()
        self._voice_module: Any | None = None
        self._stop_event = threading.Event()
        self._ticker_thread: threading.Thread | None = None

    def attach_runtime(self, modules_by_name: dict[str, BaseModule]) -> None:
        """Liên kết với VoiceModule trong cùng Modular Monolith để phát/ngắt lời chào."""
        self._voice_module = modules_by_name.get("voice")

    def start(self) -> None:
        if self._running:
            return
        topics = self.config.mqtt.topics
        self.mqtt_bus.subscribe_json(topics.vision_event, self._on_vision_event)
        self.mqtt_bus.subscribe_json(topics.robot_state, self._on_robot_state)
        self.mqtt_bus.subscribe_json(topics.owner_control, self._on_owner_control)

        self._stop_event.clear()
        self._running = True
        self._ticker_thread = threading.Thread(
            target=self._tick_loop, name="orchestrator-ticker", daemon=True
        )
        self._ticker_thread.start()
        self.logger.info("OrchestratorModule đã sẵn sàng (trạng thái: %s).", self._sm.state.value)

    def stop(self) -> None:
        self._stop_event.set()
        topics = self.config.mqtt.topics
        self.mqtt_bus.unsubscribe(topics.vision_event, self._on_vision_event)
        self.mqtt_bus.unsubscribe(topics.robot_state, self._on_robot_state)
        self.mqtt_bus.unsubscribe(topics.owner_control, self._on_owner_control)
        if self._ticker_thread is not None and self._ticker_thread.is_alive():
            self._ticker_thread.join(timeout=2.0)
        self._running = False

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._sm.snapshot()

    def health(self) -> dict[str, Any]:
        snap = self.get_snapshot()
        return {"module": self.name, "running": self._running, **snap}

    def _apply_action(self, action: OrchestratorAction) -> None:
        if action.note:
            self.logger.info(action.note)

        if action.stop_voice and self._voice_module is not None:
            self._voice_module.stop_speaking()

        if action.speak_door is not None:
            if self._voice_module is not None:
                self._voice_module.speak_greeting(action.speak_door)
            else:
                self.logger.info(
                    "VoiceModule chưa bật — bỏ qua phát tiếng cho cửa '%s'.",
                    action.speak_door,
                )

        if action.robot_cmd is not None:
            speed = 0 if action.robot_cmd == "STOP" else self.config.orchestrator.default_robot_speed
            cmd = RobotCmd(cmd=action.robot_cmd, speed=speed)
            self.mqtt_bus.publish_json(self.config.mqtt.topics.robot_cmd, cmd)

    def _on_vision_event(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            ev = VisionEvent.model_validate(payload)
        except ValidationError as exc:
            self.logger.warning("Payload vision_event không hợp lệ: %s", exc)
            return

        with self._lock:
            action = self._sm.on_vision_event(door=ev.door)
        self._apply_action(action)

    def _on_robot_state(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            rs = RobotState.model_validate(payload)
        except ValidationError as exc:
            self.logger.warning("Payload robot_state không hợp lệ: %s", exc)
            return

        with self._lock:
            action = self._sm.on_robot_state(hw_state=rs.state, door=rs.door)
        self._apply_action(action)

    def _on_owner_control(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            ctrl = OwnerControl.model_validate(payload)
        except ValidationError as exc:
            self.logger.warning("Payload owner_control không hợp lệ: %s", exc)
            return

        with self._lock:
            action = self._sm.on_owner_control(owner_speaking=ctrl.owner_speaking)
        self._apply_action(action)

    def _tick_loop(self) -> None:
        while not self._stop_event.wait(timeout=0.3):
            voice_playing = (
                self._voice_module.is_playing()
                if self._voice_module is not None
                else False
            )
            with self._lock:
                action = self._sm.on_tick(voice_is_playing=voice_playing)
            self._apply_action(action)
