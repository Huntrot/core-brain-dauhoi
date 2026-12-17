"""Wrapper Paho-MQTT dùng chung cho toàn bộ Modular Monolith.

Hỗ trợ:
  - 1 kết nối MQTT duy nhất dùng chung giữa các module.
  - Tự kết nối lại (auto-reconnect) và tự đăng ký lại topic (re-subscribe).
  - publish_json() và subscribe_json() an toàn đa luồng.
"""

from __future__ import annotations

import json
import socket
import threading
import uuid
from typing import Any, Callable

import paho.mqtt.client as mqtt
from pydantic import BaseModel

from core.config import MqttConfig
from core.logger import get_logger

JsonMessageHandler = Callable[[str, dict[str, Any]], None]


class MqttBus:
    def __init__(self, config: MqttConfig) -> None:
        self._config = config
        self._logger = get_logger("core.mqtt_bus")
        self._lock = threading.RLock()
        self._connected_event = threading.Event()
        self._handlers: dict[str, list[tuple[JsonMessageHandler, int]]] = {}

        client_id = f"{config.client_id_prefix}-{uuid.uuid4().hex[:8]}"
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            clean_session=True,
        )
        self._client.connect_timeout = 2.0
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    @property
    def is_connected(self) -> bool:
        return self._connected_event.is_set()

    def _probe_broker(self, timeout: float = 1.5) -> bool:
        """Kiểm tra nhanh cổng TCP của Mosquitto trước khi khởi động vòng lặp MQTT."""
        try:
            with socket.create_connection(
                (self._config.host, self._config.port), timeout=timeout
            ):
                return True
        except OSError:
            return False

    def connect(self, timeout: float = 3.0, fail_fast: bool = False) -> bool:
        """Kết nối tới Mosquitto Broker và chạy network loop ở nền."""
        self._connected_event.clear()
        self._logger.info(
            "Đang kết nối MQTT Broker %s:%s ...",
            self._config.host,
            self._config.port,
        )
        if fail_fast and not self._probe_broker(timeout=min(timeout, 1.5)):
            self._logger.warning(
                "Mosquitto Broker %s:%s không phản hồi (chưa bật hoặc bị chặn cổng).",
                self._config.host,
                self._config.port,
            )
            return False

        try:
            self._client.connect_async(
                host=self._config.host,
                port=self._config.port,
                keepalive=self._config.keepalive,
            )
            self._client.loop_start()
        except Exception as exc:
            self._logger.error("Lỗi khi khởi tạo kết nối MQTT: %s", exc)
            return False

        connected = self._connected_event.wait(timeout=timeout)
        if not connected:
            self._logger.warning(
                "Chưa kết nối được MQTT Broker %s:%s sau %.1fs (sẽ tự thử lại ở nền).",
                self._config.host,
                self._config.port,
                timeout,
            )
        return connected

    def disconnect(self) -> None:
        """Ngắt kết nối MQTT an toàn, không bị treo nếu broker đang offline."""
        self._logger.info("Đang ngắt kết nối MQTT Broker...")
        self._connected_event.clear()
        try:
            self._client.disconnect()
        except Exception:
            pass
        # Dừng network thread với timeout ngắn để tránh treo khi socket đang chờ connect trên Windows
        stopper = threading.Thread(target=self._client.loop_stop, daemon=True)
        stopper.start()
        stopper.join(timeout=2.0)

    def publish_json(
        self,
        topic: str,
        payload: dict[str, Any] | BaseModel,
        qos: int = 1,
        retain: bool = False,
    ) -> bool:
        """Gửi bản tin JSON lên một MQTT topic."""
        data = (
            payload.model_dump(exclude_none=True)
            if isinstance(payload, BaseModel)
            else payload
        )
        encoded = json.dumps(data, ensure_ascii=False)
        info = self._client.publish(topic, encoded, qos=qos, retain=retain)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            self._logger.warning(
                "Publish thất bại tới topic '%s' (rc=%s).", topic, info.rc
            )
            return False
        self._logger.debug("PUB [%s] %s", topic, encoded)
        return True

    def subscribe_json(
        self,
        topic: str,
        handler: JsonMessageHandler,
        qos: int = 1,
    ) -> None:
        """Đăng ký lắng nghe bản tin JSON từ topic (tự re-subscribe khi reconnect)."""
        with self._lock:
            entries = self._handlers.setdefault(topic, [])
            if not any(existing_fn is handler for existing_fn, _ in entries):
                entries.append((handler, qos))
            if self.is_connected:
                self._client.subscribe(topic, qos=qos)
                self._logger.info("Đã subscribe topic '%s' (qos=%s).", topic, qos)

    def unsubscribe(
        self,
        topic: str,
        handler: JsonMessageHandler | None = None,
    ) -> None:
        """Hủy đăng ký handler (hoặc toàn bộ topic nếu handler=None)."""
        with self._lock:
            if topic not in self._handlers:
                return
            if handler is None:
                del self._handlers[topic]
                if self.is_connected:
                    self._client.unsubscribe(topic)
            else:
                self._handlers[topic] = [
                    (fn, q) for fn, q in self._handlers[topic] if fn is not handler
                ]
                if not self._handlers[topic]:
                    del self._handlers[topic]
                    if self.is_connected:
                        self._client.unsubscribe(topic)

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        if reason_code == 0 or getattr(reason_code, "is_failure", False) is False:
            self._connected_event.set()
            self._logger.info(
                "Đã kết nối MQTT Broker %s:%s.",
                self._config.host,
                self._config.port,
            )
            with self._lock:
                for topic, entries in self._handlers.items():
                    max_qos = max((q for _, q in entries), default=1)
                    client.subscribe(topic, qos=max_qos)
                    self._logger.info("Re-subscribe topic '%s' (qos=%s).", topic, max_qos)
        else:
            self._logger.error("Kết nối MQTT bị từ chối: %s", reason_code)

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        self._connected_event.clear()
        if reason_code != 0:
            self._logger.warning(
                "Mất kết nối MQTT Broker (reason=%s). Đang tự động kết nối lại...",
                reason_code,
            )

    def _on_message(
        self,
        client: mqtt.Client,
        userdata: Any,
        msg: mqtt.MQTTMessage,
    ) -> None:
        raw_text = msg.payload.decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError:
            self._logger.warning(
                "Bỏ qua bản tin không phải JSON trên topic '%s': %s",
                msg.topic,
                raw_text[:200],
            )
            return

        if not isinstance(payload, dict):
            self._logger.warning(
                "Bỏ qua payload JSON không phải object trên topic '%s'.",
                msg.topic,
            )
            return

        self._logger.debug("SUB [%s] %s", msg.topic, raw_text)
        with self._lock:
            matched_handlers: list[JsonMessageHandler] = []
            for topic_filter, entries in self._handlers.items():
                if mqtt.topic_matches_sub(topic_filter, msg.topic):
                    matched_handlers.extend(fn for fn, _ in entries)

        for handler in matched_handlers:
            try:
                handler(msg.topic, payload)
            except Exception as exc:
                self._logger.exception(
                    "Lỗi trong handler khi xử lý topic '%s': %s", msg.topic, exc
                )
