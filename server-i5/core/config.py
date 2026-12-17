"""Đọc và kiểm tra tính hợp lệ của config.yaml kết hợp biến môi trường từ .env."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field


class ProjectConfig(BaseModel):
    name: str = "Đầu Hói Core (core-brain-dauhoi) — AI Greeter Robot"


class MqttTopicsConfig(BaseModel):
    vision_event: str = "greeter/vision/event"
    robot_cmd: str = "greeter/robot/cmd"
    robot_state: str = "greeter/robot/state"
    owner_control: str = "greeter/owner/control"


class MqttConfig(BaseModel):
    host: str = "localhost"
    port: int = Field(default=1883, ge=1, le=65535)
    keepalive: int = Field(default=60, ge=5, le=3600)
    client_id_prefix: str = "greeter-server"
    topics: MqttTopicsConfig = Field(default_factory=MqttTopicsConfig)


class ModulesConfig(BaseModel):
    enabled: list[str] = Field(
        default_factory=lambda: ["vision", "orchestrator", "voice", "web"]
    )


class VisionRoisConfig(BaseModel):
    main: list[list[int]] = Field(default_factory=list)
    side: list[list[int]] = Field(default_factory=list)


class VisionConfig(BaseModel):
    source: int | str = 0
    model: str = "yolov8n.pt"
    confidence_threshold: float = Field(default=0.5, ge=0.05, le=1.0)
    target_fps: float = Field(default=6.0, gt=0.0, le=60.0)
    dwell_time_sec: float = Field(default=0.8, ge=0.0)
    grace_window_sec: float = Field(default=0.3, ge=0.0)
    cooldown_sec: float = Field(default=30.0, ge=0.0)
    captures_dir: str = "data/captures"
    rois: VisionRoisConfig = Field(default_factory=VisionRoisConfig)


class OrchestratorConfig(BaseModel):
    move_timeout_sec: float = Field(default=30.0, gt=0.0)
    greeting_timeout_sec: float = Field(default=20.0, gt=0.0)
    default_robot_speed: int = Field(default=160, ge=0, le=255)


class VoiceDoorGreetings(BaseModel):
    main: str = "Xin chào quý khách! Mời quý khách vào cửa chính ạ."
    side: str = "Xin chào quý khách! Mời quý khách vào cửa sau ạ."


class VoiceGreetingsConfig(BaseModel):
    morning: VoiceDoorGreetings = Field(default_factory=VoiceDoorGreetings)
    afternoon: VoiceDoorGreetings = Field(default_factory=VoiceDoorGreetings)
    evening: VoiceDoorGreetings = Field(default_factory=VoiceDoorGreetings)


class VoiceConfig(BaseModel):
    engine: str = "gtts"
    tts_voice: str = "vi-VN-HoaiMyNeural"
    active_profile: str = ""
    audio_cache_dir: str = "data/audio_cache"
    voice_samples_dir: str = "data/voice_samples"
    greetings: VoiceGreetingsConfig = Field(default_factory=VoiceGreetingsConfig)


class WebConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)
    proxy_headers: bool = True
    forwarded_allow_ips: str = "*"
    public_url: str = ""
    access_pin: str = ""


class LoggingConfig(BaseModel):
    level: str = "INFO"
    log_dir: str = "data/logs"


class AppConfig(BaseModel):
    """Cấu hình gốc của Core Brain — tự động chấp nhận thêm section mới cho các module mở rộng."""

    model_config = ConfigDict(extra="allow")

    project: ProjectConfig = Field(default_factory=ProjectConfig)
    mqtt: MqttConfig = Field(default_factory=MqttConfig)
    modules: ModulesConfig = Field(default_factory=ModulesConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)
    orchestrator: OrchestratorConfig = Field(default_factory=OrchestratorConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    web: WebConfig = Field(default_factory=WebConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    # Đường dẫn thư mục gốc của server-i5 (không xuất ra YAML)
    base_dir: Path = Field(default_factory=lambda: Path.cwd(), exclude=True)
    config_path: Path = Field(
        default_factory=lambda: Path("config.yaml"), exclude=True
    )

    def resolve_path(self, relative_or_abs: str | Path) -> Path:
        p = Path(relative_or_abs)
        return p if p.is_absolute() else (self.base_dir / p)

    def get_module_config(self, module_name: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
        """Lấy cấu hình riêng của một module mở rộng mới khai báo trong config.yaml."""
        extras = self.model_extra or {}
        val = extras.get(module_name)
        if isinstance(val, dict):
            return val
        return {} if default is None else default


def _apply_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    """Ghi đè các thông số nhạy cảm từ biến môi trường (.env) nếu được khai báo."""
    if project_name := os.getenv("PROJECT_NAME", "").strip():
        raw.setdefault("project", {})["name"] = project_name

    if mqtt_host := os.getenv("MQTT_HOST", "").strip():
        raw.setdefault("mqtt", {})["host"] = mqtt_host

    if mqtt_port := os.getenv("MQTT_PORT", "").strip():
        raw.setdefault("mqtt", {})["port"] = int(mqtt_port)

    if public_url := os.getenv("PUBLIC_URL", "").strip():
        raw.setdefault("web", {})["public_url"] = public_url

    if access_pin := os.getenv("WEB_ACCESS_PIN", "").strip():
        raw.setdefault("web", {})["access_pin"] = access_pin

    if rtsp_url := os.getenv("CAMERA_RTSP_URL", "").strip():
        raw.setdefault("vision", {})["source"] = rtsp_url

    return raw


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    """Đọc file config.yaml, nạp .env cùng thư mục và validate thành AppConfig."""
    config_file = Path(path).resolve()
    if not config_file.exists():
        raise FileNotFoundError(f"Không tìm thấy file cấu hình: {config_file}")

    base_dir = config_file.parent
    env_file = base_dir / ".env"
    if env_file.exists():
        load_dotenv(dotenv_path=env_file, override=False)

    with config_file.open("r", encoding="utf-8") as f:
        raw_data = yaml.safe_load(f) or {}

    if not isinstance(raw_data, dict):
        raise ValueError(f"Nội dung {config_file} phải là một YAML mapping hợp lệ.")

    merged = _apply_env_overrides(raw_data)
    return AppConfig.model_validate(
        {**merged, "base_dir": base_dir, "config_path": config_file}
    )
