"""WebModule: khởi chạy FastAPI + Uvicorn trong vòng đời của main.py (hỗ trợ Cloudflare proxy)."""

from __future__ import annotations

import threading
import time
from typing import Any

import uvicorn
from pydantic import ValidationError

from core.config import AppConfig
from core.events import OwnerControl, RobotState
from core.module_base import BaseModule
from core.mqtt_bus import MqttBus
from modules.web.routes import WebRuntimeContext, create_app


class WebModule(BaseModule):
    name = "web"

    def __init__(self, config: AppConfig, mqtt_bus: MqttBus) -> None:
        super().__init__(config=config, mqtt_bus=mqtt_bus)
        self._ctx = WebRuntimeContext(config=config, mqtt_bus=mqtt_bus)
        self._app = create_app(self._ctx)
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def app(self) -> Any:
        return self._app

    def attach_runtime(self, modules_by_name: dict[str, BaseModule]) -> None:
        """Gắn tham chiếu đọc trạng thái & điều phối với các module khác trong cùng Modular Monolith."""
        self._ctx.voice_module = modules_by_name.get("voice")
        self._ctx.orchestrator_module = modules_by_name.get("orchestrator")
        self._ctx.get_modules_health = lambda: {
            name: mod.health() for name, mod in modules_by_name.items()
        }

    def start(self) -> None:
        if self._running:
            return

        self.mqtt_bus.subscribe_json(
            self.config.mqtt.topics.robot_state, self._on_robot_state
        )
        self.mqtt_bus.subscribe_json(
            self.config.mqtt.topics.owner_control, self._on_owner_control
        )

        wcfg = self.config.web
        uv_config = uvicorn.Config(
            app=self._app,
            host=wcfg.host,
            port=wcfg.port,
            proxy_headers=wcfg.proxy_headers,
            forwarded_allow_ips=wcfg.forwarded_allow_ips,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(uv_config)
        # Để main.py toàn quyền xử lý Ctrl+C (SIGINT/SIGTERM)
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._server = server

        self._running = True
        self._thread = threading.Thread(
            target=self._serve, name="web-uvicorn", daemon=True
        )
        self._thread.start()
        self.logger.info(
            "Web Dashboard đang chạy tại http://%s:%s (Cloudflare ready: proxy_headers=%s)",
            wcfg.host,
            wcfg.port,
            wcfg.proxy_headers,
        )

    def _serve(self) -> None:
        if self._server is not None:
            self._server.run()

    def stop(self) -> None:
        self.mqtt_bus.unsubscribe(
            self.config.mqtt.topics.robot_state, self._on_robot_state
        )
        self.mqtt_bus.unsubscribe(
            self.config.mqtt.topics.owner_control, self._on_owner_control
        )
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._running = False

    def health(self) -> dict[str, Any]:
        return {
            "module": self.name,
            "running": self._running,
            "host": self.config.web.host,
            "port": self.config.web.port,
            "public_url": self.config.web.public_url,
        }

    def _on_robot_state(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            rs = RobotState.model_validate(payload)
        except ValidationError:
            return
        with self._ctx.lock:
            self._ctx.robot_state = rs.state
            if rs.door is not None:
                self._ctx.current_door = rs.door
            if rs.dist_cm is not None:
                self._ctx.dist_cm = rs.dist_cm
            self._ctx.last_updated_ts = int(time.time())

    def _on_owner_control(self, _topic: str, payload: dict[str, Any]) -> None:
        try:
            oc = OwnerControl.model_validate(payload)
        except ValidationError:
            return
        with self._ctx.lock:
            self._ctx.owner_speaking = oc.owner_speaking
            self._ctx.last_updated_ts = int(time.time())
