"""Máy trạng thái trung tâm của AI Greeter Robot kèm hàng đợi 2 cửa (pending_door).

Luồng trạng thái chuẩn:
  IDLE -> MOVING_TO_DOOR -> GREETING -> (pending_door | RETURNING) -> IDLE
  Mọi trạng thái -> OWNER_TAKEOVER (ưu tiên tối đa khi chủ nhà nói qua IMOU)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

from core.events import DoorName, RobotCommandName


class WorkflowState(str, Enum):
    IDLE = "IDLE"
    MOVING_TO_DOOR = "MOVING_TO_DOOR"
    GREETING = "GREETING"
    OWNER_TAKEOVER = "OWNER_TAKEOVER"
    RETURNING = "RETURNING"


@dataclass
class OrchestratorAction:
    """Hành động OrchestratorModule cần thực thi sau mỗi chuyển trạng thái."""

    robot_cmd: RobotCommandName | None = None
    speak_door: DoorName | None = None
    stop_voice: bool = False
    note: str = ""


class GreeterStateMachine:
    """State Machine thuần logic (dễ unit-test, độc lập MQTT)."""

    def __init__(
        self,
        move_timeout_sec: float = 30.0,
        greeting_timeout_sec: float = 20.0,
        pending_ttl_sec: float = 45.0,
    ) -> None:
        self.move_timeout_sec = move_timeout_sec
        self.greeting_timeout_sec = greeting_timeout_sec
        self.pending_ttl_sec = pending_ttl_sec

        self.state: WorkflowState = WorkflowState.IDLE
        self.current_door: DoorName | None = None
        self.pending_door: DoorName | None = None
        self.pending_queued_at: float | None = None
        self.owner_speaking: bool = False
        self.state_entered_at: float = time.monotonic()

    def _transition(self, new_state: WorkflowState, now: float) -> None:
        self.state = new_state
        self.state_entered_at = now

    @staticmethod
    def _cmd_for_door(door: DoorName) -> RobotCommandName:
        return "GO_MAIN" if door == "main" else "GO_SIDE"

    def _clear_pending(self) -> None:
        self.pending_door = None
        self.pending_queued_at = None

    def _pop_valid_pending(self, now: float) -> DoorName | None:
        if self.pending_door is None or self.pending_queued_at is None:
            return None
        door = self.pending_door
        age = now - self.pending_queued_at
        self._clear_pending()
        if age <= self.pending_ttl_sec:
            return door
        return None

    def on_vision_event(self, door: DoorName, now: float | None = None) -> OrchestratorAction:
        ts = time.monotonic() if now is None else now

        # Chủ nhà đang nói qua IMOU -> không tự ý chạy hay nói đè
        if self.owner_speaking or self.state == WorkflowState.OWNER_TAKEOVER:
            return OrchestratorAction(note=f"Bỏ qua cửa '{door}' vì chủ nhà đang tiếp quản.")

        if self.state == WorkflowState.IDLE:
            self.current_door = door
            self._transition(WorkflowState.MOVING_TO_DOOR, ts)
            return OrchestratorAction(
                robot_cmd=self._cmd_for_door(door),
                note=f"Phát hiện khách cửa '{door}' -> điều robot đi đón.",
            )

        # Robot đang bận ở cửa khác hoặc đang quay về -> xếp vào hàng đợi 1 slot (ưu tiên main > side)
        if door != self.current_door:
            if self.pending_door is None or (door == "main" and self.pending_door == "side"):
                self.pending_door = door
                self.pending_queued_at = ts
                return OrchestratorAction(
                    note=f"Robot đang bận ({self.state.value}) -> xếp cửa '{door}' vào pending_door."
                )

        return OrchestratorAction(note=f"Giữ nguyên trạng thái {self.state.value}.")

    def on_robot_state(
        self,
        hw_state: str,
        door: DoorName | None = None,
        now: float | None = None,
    ) -> OrchestratorAction:
        ts = time.monotonic() if now is None else now

        if hw_state == "ARRIVED" and self.state == WorkflowState.MOVING_TO_DOOR:
            target = door or self.current_door or "main"
            self.current_door = target
            self._transition(WorkflowState.GREETING, ts)
            return OrchestratorAction(
                speak_door=target,
                note=f"Robot đã tới cửa '{target}' -> phát lời chào AI.",
            )

        if hw_state == "HOME_ARRIVED":
            self.current_door = None
            next_door = self._pop_valid_pending(ts)
            if next_door is not None and not self.owner_speaking:
                self.current_door = next_door
                self._transition(WorkflowState.MOVING_TO_DOOR, ts)
                return OrchestratorAction(
                    robot_cmd=self._cmd_for_door(next_door),
                    note=f"Về tới chỗ và phục vụ tiếp cửa chờ '{next_door}'.",
                )
            self._transition(WorkflowState.IDLE, ts)
            return OrchestratorAction(note="Robot đã về vị trí chờ -> IDLE.")

        if hw_state == "OBSTACLE":
            return OrchestratorAction(note="Cảnh báo: Robot báo gặp vật cản (OBSTACLE).")

        if hw_state == "IDLE" and self.state in (
            WorkflowState.MOVING_TO_DOOR,
            WorkflowState.RETURNING,
        ):
            self.current_door = None
            self._clear_pending()
            self._transition(WorkflowState.IDLE, ts)
            return OrchestratorAction(note="Robot dừng về IDLE.")

        return OrchestratorAction()

    def on_greeting_finished(self, now: float | None = None) -> OrchestratorAction:
        ts = time.monotonic() if now is None else now
        if self.state != WorkflowState.GREETING:
            return OrchestratorAction()

        next_door = self._pop_valid_pending(ts)
        if next_door is not None and not self.owner_speaking:
            self.current_door = next_door
            self._transition(WorkflowState.MOVING_TO_DOOR, ts)
            return OrchestratorAction(
                robot_cmd=self._cmd_for_door(next_door),
                note=f"Chào xong cửa trước -> đi thẳng sang cửa đang chờ '{next_door}'.",
            )

        self._transition(WorkflowState.RETURNING, ts)
        return OrchestratorAction(
            robot_cmd="RETURN_HOME",
            note="Chào xong -> gọi robot quay về chỗ nghỉ.",
        )

    def on_owner_control(
        self,
        owner_speaking: bool,
        now: float | None = None,
    ) -> OrchestratorAction:
        ts = time.monotonic() if now is None else now
        self.owner_speaking = owner_speaking

        if owner_speaking:
            self._clear_pending()
            self._transition(WorkflowState.OWNER_TAKEOVER, ts)
            return OrchestratorAction(
                stop_voice=True,
                note="Chủ nhà tiếp quản qua IMOU -> OWNER_TAKEOVER & tắt tiếng AI.",
            )

        # Chủ nhà kết thúc đàm thoại
        if self.state == WorkflowState.OWNER_TAKEOVER:
            if self.current_door is not None:
                self._transition(WorkflowState.RETURNING, ts)
                return OrchestratorAction(
                    robot_cmd="RETURN_HOME",
                    note="Chủ nhà nói xong -> gọi robot quay về chỗ.",
                )
            self._transition(WorkflowState.IDLE, ts)
            return OrchestratorAction(note="Chủ nhà nói xong -> IDLE.")

        return OrchestratorAction()

    def on_tick(
        self,
        voice_is_playing: bool = False,
        now: float | None = None,
    ) -> OrchestratorAction:
        """Kiểm tra định kỳ timeout di chuyển / hết lời chào / hết hạn pending_door."""
        ts = time.monotonic() if now is None else now
        elapsed = ts - self.state_entered_at

        # Hủy pending_door nếu đã quá hạn tươi
        if (
            self.pending_door is not None
            and self.pending_queued_at is not None
            and (ts - self.pending_queued_at) > self.pending_ttl_sec
        ):
            self._clear_pending()

        if self.state == WorkflowState.MOVING_TO_DOOR and elapsed >= self.move_timeout_sec:
            self._transition(WorkflowState.RETURNING, ts)
            return OrchestratorAction(
                robot_cmd="RETURN_HOME",
                note="Hết thời gian chờ di chuyển (move_timeout) -> gọi robot về chỗ.",
            )

        if self.state == WorkflowState.GREETING:
            # Đợi tối thiểu 1.0s sau khi bắt đầu chào rồi mới xét voice_is_playing == False
            if elapsed >= self.greeting_timeout_sec or (
                elapsed >= 1.0 and not voice_is_playing
            ):
                return self.on_greeting_finished(now=ts)

        if self.state == WorkflowState.RETURNING and elapsed >= self.move_timeout_sec:
            self.current_door = None
            self._transition(WorkflowState.IDLE, ts)
            return OrchestratorAction(
                note="Hết thời gian chờ quay về (return_timeout) -> đặt lại IDLE."
            )

        return OrchestratorAction()

    def snapshot(self) -> dict[str, Any]:
        return {
            "workflow_state": self.state.value,
            "current_door": self.current_door,
            "pending_door": self.pending_door,
            "owner_speaking": self.owner_speaking,
        }
