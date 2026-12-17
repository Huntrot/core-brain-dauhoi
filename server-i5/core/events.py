"""Schema JSON chuẩn cho 4 MQTT topics dùng chung giữa giả lập và ESP32 thật.

Topics:
  - greeter/vision/event   -> VisionEvent
  - greeter/robot/cmd      -> RobotCmd
  - greeter/robot/state    -> RobotState
  - greeter/owner/control  -> OwnerControl
"""

from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, Field

DoorName = Literal["main", "side"]
RobotCommandName = Literal["GO_MAIN", "GO_SIDE", "RETURN_HOME", "STOP"]
RobotHardwareState = Literal["IDLE", "MOVING", "ARRIVED", "OBSTACLE", "HOME_ARRIVED"]


class BaseEvent(BaseModel):
    """Lớp nền chung cho mọi sự kiện MQTT của các module mở rộng trong Core Brain."""

    ts: int = Field(default_factory=lambda: int(time.time()))


class VisionEvent(BaseEvent):
    """Sự kiện khách đi vào vùng cửa (vision -> orchestrator / web)."""

    door: DoorName
    confidence: float = Field(ge=0.0, le=1.0)
    snapshot_path: str | None = None
    crop_path: str | None = None


class RobotCmd(BaseModel):
    """Lệnh điều khiển robot (orchestrator / web -> ESP32 / mock_robot)."""

    cmd: RobotCommandName
    speed: int = Field(default=160, ge=0, le=255)


class RobotState(BaseModel):
    """Phản hồi trạng thái từ robot (ESP32 / mock_robot -> orchestrator)."""

    state: RobotHardwareState
    door: DoorName | None = None
    dist_cm: float | None = Field(default=None, ge=0.0)


class OwnerControl(BaseModel):
    """Tín hiệu chủ nhà tiếp quản đàm thoại qua IMOU (web -> orchestrator / voice)."""

    owner_speaking: bool
