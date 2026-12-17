"""FastAPI routes cho Web Dashboard & Mobile iPhone API (bản thử nghiệm: mở không xác thực).

Endpoints chính:
  - GET  /                          : Giao diện điều khiển nhanh (Jinja2 HTML)
  - GET  /health/ready              : Healthcheck cho Update_Backend.bat & Cloudflare
  - GET  /api/status                : Trạng thái robot, cửa đang phục vụ, pending_door, MQTT
  - GET  /api/visitors              : Nhật ký khách Cửa chính / Cửa sau kèm ảnh khuôn mặt
  - POST /api/owner/takeover        : Chủ nhà nói qua IMOU (owner_speaking: true/false)
  - POST /api/robot/return          : Gọi robot về chỗ (RETURN_HOME)
  - POST /api/robot/estop           : Dừng khẩn cấp (STOP + tắt tiếng AI)
  - GET  /api/greetings             : Xem 6 lời chào theo khung giờ x 2 cửa
  - PUT  /api/greetings             : Sửa lời chào, lưu config.yaml & sinh lại .mp3
  - POST /api/voice/speak           : Phát câu văn bản tùy ý ngay lập tức
  - GET  /api/voice/profiles        : Danh sách hồ sơ giọng mẫu & engine hiện tại
  - POST /api/voice/profiles/upload : Tải lên / ghi âm mẫu giọng từ Web hoặc iPhone
  - DELETE /api/voice/profiles/{id} : Xóa hồ sơ giọng mẫu
  - PUT  /api/voice/engine          : Đổi bộ máy giọng (gtts / edge_tts / cloned_voice)
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

import yaml
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from core.config import AppConfig
from core.events import DoorName, OwnerControl, RobotCmd
from core.logger import get_logger
from core.mqtt_bus import MqttBus
from modules.voice.voice_recorder import VoiceProfileManager

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
WEB_DIST_DIR = Path(__file__).resolve().parents[3] / "web-dashboard" / "dist"


class TakeoverRequest(BaseModel):
    owner_speaking: bool


class GreetingUpdateRequest(BaseModel):
    period: Literal["morning", "afternoon", "evening"]
    door: DoorName
    text: str = Field(min_length=1, max_length=500)


class SpeakTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class VoiceEngineUpdateRequest(BaseModel):
    engine: Literal["gtts", "edge_tts", "cloned_voice"]
    tts_voice: str | None = None
    active_profile: str | None = None


@dataclass
class WebRuntimeContext:
    config: AppConfig
    mqtt_bus: MqttBus
    get_modules_health: Callable[[], dict[str, Any]] = field(default=lambda: {})
    voice_module: Any | None = None
    orchestrator_module: Any | None = None

    # Trạng thái realtime cập nhật từ MQTT
    lock: threading.RLock = field(default_factory=threading.RLock)
    workflow_state: str = "IDLE"
    robot_state: str = "IDLE"
    current_door: str | None = None
    pending_door: str | None = None
    dist_cm: float | None = None
    owner_speaking: bool = False
    last_updated_ts: int | None = None


def _save_yaml_section(config_path: Path, updater: Callable[[dict[str, Any]], None]) -> None:
    raw: dict[str, Any] = {}
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    updater(raw)
    with config_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f, allow_unicode=True, sort_keys=False)


def _read_visitors(captures_dir: Path, limit: int = 30, door: str | None = None) -> list[dict[str, Any]]:
    log_file = captures_dir / "visitors.jsonl"
    if not log_file.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in log_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if door and item.get("door") != door:
            continue
        snap = item.get("snapshot_path")
        crop = item.get("crop_path")
        item["snapshot_url"] = f"/captures/{snap}" if snap else None
        item["crop_url"] = f"/captures/{crop}" if crop else None
        records.append(item)
    records.reverse()
    return records[:limit]


def create_app(ctx: WebRuntimeContext) -> FastAPI:
    logger = get_logger("web.routes")
    app = FastAPI(
        title=ctx.config.project.name,
        description="Backend API & Bảng điều khiển AI Greeter Robot (Bản thử nghiệm - tạm tắt xác thực)",
        version="0.1.0",
    )

    # Mở CORS cho Web React (A8) & Mobile iPhone
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    captures_dir = ctx.config.resolve_path(ctx.config.vision.captures_dir)
    captures_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/captures", StaticFiles(directory=str(captures_dir)), name="captures")

    samples_dir = ctx.config.resolve_path(ctx.config.voice.voice_samples_dir)
    samples_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/voice-samples", StaticFiles(directory=str(samples_dir)), name="voice_samples")

    if (WEB_DIST_DIR / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(WEB_DIST_DIR / "assets")), name="web_assets")

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    profile_manager = (
        ctx.voice_module.profiles
        if ctx.voice_module is not None
        else VoiceProfileManager(samples_dir=samples_dir)
    )

    @app.get("/", response_model=None)
    def dashboard_page(request: Request) -> FileResponse | HTMLResponse:
        built_index = WEB_DIST_DIR / "index.html"
        if built_index.exists():
            return FileResponse(str(built_index))
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"project_name": ctx.config.project.name},
        )

    @app.get("/manifest.webmanifest", response_model=None)
    def pwa_manifest() -> FileResponse:
        f = WEB_DIST_DIR / "manifest.webmanifest"
        if not f.exists():
            raise HTTPException(status_code=404, detail="manifest not built")
        return FileResponse(str(f), media_type="application/manifest+json")

    @app.get("/icon.svg", response_model=None)
    def pwa_icon() -> FileResponse:
        f = WEB_DIST_DIR / "icon.svg"
        if not f.exists():
            raise HTTPException(status_code=404, detail="icon not built")
        return FileResponse(str(f), media_type="image/svg+xml")

    @app.get("/health/ready")
    def health_ready() -> dict[str, Any]:
        return {
            "ready": True,
            "project": ctx.config.project.name,
            "mqtt_connected": ctx.mqtt_bus.is_connected,
            "modules": ctx.get_modules_health(),
        }

    @app.get("/api/status")
    def get_status() -> dict[str, Any]:
        with ctx.lock:
            status: dict[str, Any] = {
                "project": ctx.config.project.name,
                "mqtt_connected": ctx.mqtt_bus.is_connected,
                "workflow_state": ctx.workflow_state,
                "robot_state": ctx.robot_state,
                "current_door": ctx.current_door,
                "pending_door": ctx.pending_door,
                "dist_cm": ctx.dist_cm,
                "owner_speaking": ctx.owner_speaking,
                "last_updated_ts": ctx.last_updated_ts,
                "voice_engine": ctx.config.voice.engine,
                "active_profile": ctx.config.voice.active_profile,
                "modules": ctx.get_modules_health(),
            }
        if ctx.orchestrator_module is not None and hasattr(ctx.orchestrator_module, "get_snapshot"):
            snap = ctx.orchestrator_module.get_snapshot()
            status.update(snap)
        return status

    @app.get("/api/visitors")
    def get_visitors(limit: int = 30, door: DoorName | None = None) -> dict[str, Any]:
        items = _read_visitors(captures_dir, limit=max(1, min(limit, 200)), door=door)
        return {"count": len(items), "items": items}

    @app.post("/api/owner/takeover")
    def owner_takeover(body: TakeoverRequest) -> dict[str, Any]:
        payload = OwnerControl(owner_speaking=body.owner_speaking)
        with ctx.lock:
            ctx.owner_speaking = body.owner_speaking
        published = ctx.mqtt_bus.publish_json(
            ctx.config.mqtt.topics.owner_control, payload
        )
        if body.owner_speaking and ctx.voice_module is not None:
            ctx.voice_module.stop_speaking()
        logger.info("API owner_takeover -> owner_speaking=%s (mqtt=%s)", body.owner_speaking, published)
        return {"ok": True, "owner_speaking": body.owner_speaking, "mqtt_published": published}

    @app.post("/api/robot/return")
    def robot_return_home() -> dict[str, Any]:
        cmd = RobotCmd(cmd="RETURN_HOME", speed=ctx.config.orchestrator.default_robot_speed)
        published = ctx.mqtt_bus.publish_json(ctx.config.mqtt.topics.robot_cmd, cmd)
        logger.info("API robot_return -> RETURN_HOME (mqtt=%s)", published)
        return {"ok": True, "cmd": cmd.cmd, "mqtt_published": published}

    @app.post("/api/robot/estop")
    def robot_estop() -> dict[str, Any]:
        cmd = RobotCmd(cmd="STOP", speed=0)
        pub_cmd = ctx.mqtt_bus.publish_json(ctx.config.mqtt.topics.robot_cmd, cmd)
        pub_ctrl = ctx.mqtt_bus.publish_json(
            ctx.config.mqtt.topics.owner_control, OwnerControl(owner_speaking=True)
        )
        with ctx.lock:
            ctx.owner_speaking = True
            ctx.pending_door = None
        if ctx.voice_module is not None:
            ctx.voice_module.stop_speaking()
        logger.warning("API E-STOP ĐƯỢC KÍCH HOẠT! (cmd=%s, ctrl=%s)", pub_cmd, pub_ctrl)
        return {"ok": True, "cmd": "STOP", "mqtt_published": pub_cmd}

    @app.get("/api/greetings")
    def get_greetings() -> dict[str, Any]:
        return {
            "engine": ctx.config.voice.engine,
            "tts_voice": ctx.config.voice.tts_voice,
            "active_profile": ctx.config.voice.active_profile,
            "greetings": ctx.config.voice.greetings.model_dump(),
        }

    @app.put("/api/greetings")
    def update_greeting(body: GreetingUpdateRequest) -> dict[str, Any]:
        door_cfg = getattr(ctx.config.voice.greetings, body.period)
        setattr(door_cfg, body.door, body.text.strip())

        def _updater(raw: dict[str, Any]) -> None:
            raw.setdefault("voice", {}).setdefault("greetings", {}).setdefault(body.period, {})[body.door] = (
                body.text.strip()
            )

        _save_yaml_section(ctx.config.config_path, _updater)

        regenerated_file: str | None = None
        if ctx.voice_module is not None:
            try:
                path = ctx.voice_module.regenerate_greeting(body.period, body.door, body.text.strip())
                regenerated_file = path.name
            except Exception as exc:
                logger.warning("Đã lưu câu chào nhưng chưa sinh lại được .mp3: %s", exc)

        return {
            "ok": True,
            "period": body.period,
            "door": body.door,
            "text": body.text.strip(),
            "regenerated_file": regenerated_file,
        }

    @app.post("/api/voice/speak")
    def speak_custom_text(body: SpeakTextRequest) -> dict[str, Any]:
        if ctx.voice_module is None:
            raise HTTPException(
                status_code=503,
                detail="VoiceModule chưa được bật trong phiên chạy hiện tại.",
            )
        played = ctx.voice_module.speak_text(body.text)
        return {"ok": True, "played": played, "text": body.text}

    @app.get("/api/voice/profiles")
    def list_voice_profiles() -> dict[str, Any]:
        items = profile_manager.list_profiles()
        for item in items:
            item["audio_url"] = f"/voice-samples/{item['filename']}"
        return {
            "engine": ctx.config.voice.engine,
            "tts_voice": ctx.config.voice.tts_voice,
            "active_profile": ctx.config.voice.active_profile,
            "profiles": items,
        }

    @app.post("/api/voice/profiles/upload")
    async def upload_voice_profile(
        display_name: str = Form(...),
        clone_voice_id: str = Form(""),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        audio_bytes = await file.read()
        ext = Path(file.filename or "sample.webm").suffix or ".webm"
        try:
            record = profile_manager.save_uploaded_sample(
                display_name=display_name,
                audio_bytes=audio_bytes,
                ext=ext,
                clone_voice_id=clone_voice_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        record["audio_url"] = f"/voice-samples/{record['filename']}"
        return {"ok": True, "profile": record}

    @app.delete("/api/voice/profiles/{profile_id}")
    def delete_voice_profile(profile_id: str) -> dict[str, Any]:
        deleted = profile_manager.delete_profile(profile_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ giọng mẫu.")
        return {"ok": True, "deleted": profile_id}

    @app.put("/api/voice/engine")
    def update_voice_engine(body: VoiceEngineUpdateRequest) -> dict[str, Any]:
        ctx.config.voice.engine = body.engine
        if body.tts_voice is not None:
            ctx.config.voice.tts_voice = body.tts_voice
        if body.active_profile is not None:
            ctx.config.voice.active_profile = body.active_profile

        def _updater(raw: dict[str, Any]) -> None:
            v = raw.setdefault("voice", {})
            v["engine"] = body.engine
            if body.tts_voice is not None:
                v["tts_voice"] = body.tts_voice
            if body.active_profile is not None:
                v["active_profile"] = body.active_profile

        _save_yaml_section(ctx.config.config_path, _updater)
        if ctx.voice_module is not None:
            ctx.voice_module.tts.configure(
                engine=body.engine,
                tts_voice=body.tts_voice,
                active_profile=body.active_profile,
            )

        return {
            "ok": True,
            "engine": ctx.config.voice.engine,
            "tts_voice": ctx.config.voice.tts_voice,
            "active_profile": ctx.config.voice.active_profile,
        }

    return app
