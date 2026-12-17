"""MockRobotModule: giả lập ESP32 nhận lệnh greeter/robot/cmd và phản hồi greeter/robot/state."""

from __future__ import annotations

import threading
from typing import Any

from pydantic import ValidationError

from core.config import AppConfig
from core.events import DoorName, RobotCmd, RobotState
from core.module_base import BaseModule
from core.mqtt_bus import MqttBus


class MockRobotModule(BaseModule):
    name = "mock_robot"

    def __init__(
        self,
        config: AppConfig,
        mqtt_bus: MqttBus,
        travel_time_sec: float = 2.5,
    ) -> None:
        super().__init__(config=config, mqtt_bus=mqtt_bus)
        self.travel_time_sec = travel_time_sec
        self._lock = threading.RLock()
        self._cancel_move = threading.Event()
        self._move_thread: threading.Thread | None = None
        self._hw_state = "IDLE"
        self._current_door: DoorName | None = None

    def start(self) -> None:
        if self._running:
            return
        self.mqtt_bus.subscribe_json(
            self.config.mqtt.topics.robot_cmd, self._on_robot_cmd
        )
        self._running = True
        self._publish_state("IDLE", door=None, dist_cm=120.0)
        self.logger.info("MockRobotModule đã sẵn sàng (giả lập ESP32, travel=%.1fs).", self.travel_time_sec)

    def stop(self) -> None:
        self._cancel_active_move()
        self.mqtt_bus.unsubscribe(
            self.config.mqtt.topics.robot_cmd, self._on_robot_cmd
        )
        self._running = False

    def health(self) -> dict[str, Any]:
        return {
            "module": self.name,
            "running": self._running,
            "hw_state": self._hw_state,
            "door": self._current_door,
        }

    def _publish_state(
        self,
        state: str,
        door: DoorName | None = None,
        dist_cm: float | None = None,
    ) -> None:
        self._hw_state = state
        self._current_door = door
        payload = RobotState(state=state, door=door, dist_cm=dist_cm)  # type: ignore[arg-type]
        self.mqtt_bus.publish_json(self.config.mqtt.topics.robot_state, payload)

    def _cancel_active_move(self) -> None:
        with self._lock:
            self._cancel_move.set()
            t = self._move_thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.0)

    def _schedule_move(
        self,
        moving_door: DoorName | None,
        end_state: str,
        end_door: DoorName | None,
        end_dist_cm: float,
    ) -> None:
        self._cancel_active_move()
        with self._lock:
            cancel_ev = threading.Event()
            self._cancel_move = cancel_ev
            self._publish_state("MOVING", door=moving_door, dist_cm=130.0)

            def _worker() -> None:
                if cancel_ev.wait(timeout=self.travel_time_sec):
                    return  # Bị hủy bởi STOP hoặc lệnh mới
                self._publish_state(end_state, door=end_door, dist_cm=end_dist_cm)

            t = threading.Thread(target=_worker, name="mock-robot-move", daemon=True)
            self._move_thread = t
            t.start()

    def _on_robot_cmd(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            cmd = RobotCmd.model_validate(payload)
        except ValidationError as exc:
            self.logger.warning("Payload robot_cmd không hợp lệ: %s", exc)
            return

        self.logger.info("Mock ESP32 nhận lệnh: %s (speed=%s)", cmd.cmd, cmd.speed)
        if cmd.cmd == "GO_MAIN":
            self._schedule_move("main", "ARRIVED", "main", 85.0)
        elif cmd.cmd == "GO_SIDE":
            self._schedule_move("side", "ARRIVED", "side", 80.0)
        elif cmd.cmd == "RETURN_HOME":
            self._schedule_move(None, "HOME_ARRIVED", None, 120.0)
        elif cmd.cmd == "STOP":
            self._cancel_active_move()
            self._publish_state("IDLE", door=None, dist_cm=95.0)
