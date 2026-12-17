"""Nhận diện người bằng YOLO, theo dõi ROI 2 cửa độc lập và chụp khuôn mặt khách tức thì."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from core.events import DoorName
from core.logger import get_logger

DOOR_ORDER: tuple[DoorName, ...] = ("main", "side")
DOOR_COLORS: dict[DoorName, tuple[int, int, int]] = {
    "main": (0, 220, 0),
    "side": (0, 165, 255),
}


@dataclass(frozen=True)
class PersonDetection:
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    confidence: float

    @property
    def foot_point(self) -> tuple[int, int]:
        x1, _y1, x2, y2 = self.bbox
        return ((x1 + x2) // 2, y2)


@dataclass(frozen=True)
class DoorTrigger:
    door: DoorName
    confidence: float
    detection: PersonDetection
    ts: int


@dataclass
class _DoorState:
    first_seen_at: float | None = None
    last_seen_at: float | None = None
    last_triggered_at: float | None = None


class DoorRoiTracker:
    """Theo dõi độc lập 2 vùng cửa (main/side) với dwell_time, grace_window và cooldown."""

    def __init__(
        self,
        rois: dict[str, list[list[int]]],
        dwell_time_sec: float = 0.8,
        grace_window_sec: float = 0.3,
        cooldown_sec: float = 30.0,
    ) -> None:
        self._dwell_time_sec = dwell_time_sec
        self._grace_window_sec = grace_window_sec
        self._cooldown_sec = cooldown_sec
        self._polygons: dict[DoorName, np.ndarray | None] = {}
        self._states: dict[DoorName, _DoorState] = {
            door: _DoorState() for door in DOOR_ORDER
        }
        self.update_rois(rois)

    def update_rois(self, rois: dict[str, list[list[int]]]) -> None:
        for door in DOOR_ORDER:
            pts = rois.get(door, [])
            if len(pts) >= 3:
                self._polygons[door] = np.array(pts, dtype=np.int32)
            else:
                self._polygons[door] = None

    @property
    def polygons(self) -> dict[DoorName, np.ndarray | None]:
        return self._polygons

    def _is_point_in_door(self, door: DoorName, point: tuple[int, int]) -> bool:
        poly = self._polygons.get(door)
        if poly is None:
            return False
        return cv2.pointPolygonTest(poly, (float(point[0]), float(point[1])), False) >= 0

    def update(
        self,
        detections: list[PersonDetection],
        now: float | None = None,
    ) -> list[DoorTrigger]:
        """Cập nhật trạng thái 2 cửa và trả về danh sách sự kiện vừa đủ điều kiện kích hoạt."""
        ts_now = time.time() if now is None else now
        triggers: list[DoorTrigger] = []

        # Duyệt main trước, side sau để ưu tiên thứ tự khi cả 2 cửa nổ cùng 1 frame
        for door in DOOR_ORDER:
            state = self._states[door]
            inside = [
                det for det in detections if self._is_point_in_door(door, det.foot_point)
            ]

            if inside:
                best = max(inside, key=lambda d: d.confidence)
                if state.first_seen_at is None:
                    state.first_seen_at = ts_now
                state.last_seen_at = ts_now

                dwell_elapsed = ts_now - state.first_seen_at
                cooldown_ok = (
                    state.last_triggered_at is None
                    or (ts_now - state.last_triggered_at) >= self._cooldown_sec
                )

                if dwell_elapsed >= self._dwell_time_sec and cooldown_ok:
                    state.last_triggered_at = ts_now
                    state.first_seen_at = None
                    state.last_seen_at = None
                    triggers.append(
                        DoorTrigger(
                            door=door,
                            confidence=round(best.confidence, 3),
                            detection=best,
                            ts=int(ts_now),
                        )
                    )
            else:
                if (
                    state.last_seen_at is not None
                    and (ts_now - state.last_seen_at) > self._grace_window_sec
                ):
                    state.first_seen_at = None
                    state.last_seen_at = None

        return triggers


class VisitorCapture:
    """Chụp ảnh toàn cảnh + cắt cận khuôn mặt/đầu-vai và ghi nhật ký visitors.jsonl."""

    def __init__(self, captures_dir: Path) -> None:
        self._captures_dir = captures_dir
        self._captures_dir.mkdir(parents=True, exist_ok=True)
        self._log_file = self._captures_dir / "visitors.jsonl"
        self._logger = get_logger("vision.capture")

        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        self._face_cascade = (
            cv2.CascadeClassifier(str(cascade_path)) if cascade_path.exists() else None
        )

    def _extract_face_or_head_crop(
        self,
        frame: np.ndarray,
        bbox: tuple[int, int, int, int],
    ) -> np.ndarray:
        h, w = frame.shape[:2]
        x1 = max(0, min(w - 1, bbox[0]))
        y1 = max(0, min(h - 1, bbox[1]))
        x2 = max(x1 + 1, min(w, bbox[2]))
        y2 = max(y1 + 1, min(h, bbox[3]))

        person_crop = frame[y1:y2, x1:x2]
        if person_crop.size == 0:
            return frame

        ph, pw = person_crop.shape[:2]
        # Ưu tiên tìm khuôn mặt ở nửa trên của bounding box người
        upper_h = max(1, int(ph * 0.6))
        upper_region = person_crop[0:upper_h, 0:pw]

        if self._face_cascade is not None and not self._face_cascade.empty():
            gray = cv2.cvtColor(upper_region, cv2.COLOR_BGR2GRAY)
            faces = self._face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(24, 24),
            )
            if len(faces) > 0:
                fx, fy, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                pad_x = int(fw * 0.25)
                pad_y = int(fh * 0.25)
                cx1 = max(0, fx - pad_x)
                cy1 = max(0, fy - pad_y)
                cx2 = min(pw, fx + fw + pad_x)
                cy2 = min(upper_h, fy + fh + pad_y)
                face_img = upper_region[cy1:cy2, cx1:cx2]
                if face_img.size > 0:
                    return face_img

        # Fallback: cắt vùng đầu-vai (45% trên cùng của người) để không bao giờ bị trống ảnh
        fallback_h = max(1, int(ph * 0.45))
        return person_crop[0:fallback_h, 0:pw]

    def save(
        self,
        frame: np.ndarray,
        trigger: DoorTrigger,
        polygons: dict[DoorName, np.ndarray | None] | None = None,
    ) -> tuple[str, str]:
        """Lưu _full.jpg, _face.jpg và ghi 1 dòng vào visitors.jsonl. Trả về (rel_full, rel_face)."""
        dt = datetime.fromtimestamp(trigger.ts)
        day_dir = self._captures_dir / dt.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)

        stamp = f"{dt.strftime('%H%M%S')}_{int((time.time() % 1) * 1000):03d}"
        base_name = f"{stamp}_{trigger.door}_conf{trigger.confidence:.2f}"
        full_file = day_dir / f"{base_name}_full.jpg"
        face_file = day_dir / f"{base_name}_face.jpg"

        # 1. Ảnh cắt cận mặt / đầu-vai (lấy từ frame gốc chưa vẽ đè khung)
        face_crop = self._extract_face_or_head_crop(frame, trigger.detection.bbox)
        cv2.imwrite(str(face_file), face_crop)

        # 2. Ảnh toàn cảnh có đánh dấu khung người & vùng cửa
        annotated = frame.copy()
        if polygons:
            for door_name, poly in polygons.items():
                if poly is not None:
                    cv2.polylines(
                        annotated, [poly], isClosed=True, color=DOOR_COLORS[door_name], thickness=2
                    )
        x1, y1, x2, y2 = trigger.detection.bbox
        color = DOOR_COLORS[trigger.door]
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
        cv2.putText(
            annotated,
            f"{trigger.door.upper()} {trigger.confidence:.2f}",
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            color,
            2,
        )
        cv2.imwrite(str(full_file), annotated)

        rel_full = full_file.relative_to(self._captures_dir).as_posix()
        rel_face = face_file.relative_to(self._captures_dir).as_posix()

        record: dict[str, Any] = {
            "ts": trigger.ts,
            "iso_time": dt.isoformat(timespec="seconds"),
            "door": trigger.door,
            "confidence": trigger.confidence,
            "snapshot_path": rel_full,
            "crop_path": rel_face,
        }
        with self._log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        self._logger.info(
            "Đã chụp khách cửa '%s' -> full=%s | face=%s",
            trigger.door,
            rel_full,
            rel_face,
        )
        return rel_full, rel_face


class YoloPersonDetector:
    """Wrapper YOLOv8n/YOLO11n chỉ phát hiện đối tượng người (COCO class 0)."""

    def __init__(self, model_name: str = "yolov8n.pt", confidence_threshold: float = 0.5) -> None:
        self._model_name = model_name
        self._confidence_threshold = confidence_threshold
        self._model: Any = None
        self._logger = get_logger("vision.yolo")

    def load(self) -> None:
        if self._model is not None:
            return
        from ultralytics import YOLO

        self._logger.info("Đang nạp model YOLO '%s' ...", self._model_name)
        self._model = YOLO(self._model_name)
        self._logger.info("Đã nạp xong model YOLO '%s'.", self._model_name)

    def detect_persons(self, frame: np.ndarray) -> list[PersonDetection]:
        if self._model is None:
            self.load()

        results = self._model.predict(
            source=frame,
            classes=[0],  # 0 = person
            conf=self._confidence_threshold,
            verbose=False,
        )

        detections: list[PersonDetection] = []
        for res in results:
            boxes = getattr(res, "boxes", None)
            if boxes is None:
                continue
            for box in boxes:
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                conf = float(box.conf[0].item())
                detections.append(
                    PersonDetection(
                        bbox=(int(x1), int(y1), int(x2), int(y2)),
                        confidence=conf,
                    )
                )
        return detections
