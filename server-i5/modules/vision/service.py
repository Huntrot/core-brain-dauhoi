"""VisionModule: worker thread đọc camera (mp4/webcam/RTSP), chụp khuôn mặt & publish VisionEvent."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import cv2

from core.config import AppConfig
from core.events import VisionEvent
from core.module_base import BaseModule
from core.mqtt_bus import MqttBus
from modules.vision.detector import DoorRoiTracker, VisitorCapture, YoloPersonDetector


class VisionModule(BaseModule):
    name = "vision"

    def __init__(self, config: AppConfig, mqtt_bus: MqttBus) -> None:
        super().__init__(config=config, mqtt_bus=mqtt_bus)
        vcfg = config.vision

        self._detector = YoloPersonDetector(
            model_name=vcfg.model,
            confidence_threshold=vcfg.confidence_threshold,
        )
        self._tracker = DoorRoiTracker(
            rois={"main": vcfg.rois.main, "side": vcfg.rois.side},
            dwell_time_sec=vcfg.dwell_time_sec,
            grace_window_sec=vcfg.grace_window_sec,
            cooldown_sec=vcfg.cooldown_sec,
        )
        self._capture = VisitorCapture(
            captures_dir=config.resolve_path(vcfg.captures_dir)
        )

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._camera_connected = False
        self._actual_fps = 0.0
        self._captures_count = 0

    def start(self) -> None:
        if self._running:
            return
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop, name="vision-worker", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._camera_connected = False
        self._running = False

    def health(self) -> dict[str, Any]:
        rois_cfg = self.config.vision.rois
        return {
            "module": self.name,
            "running": self._running,
            "camera_connected": self._camera_connected,
            "fps": round(self._actual_fps, 2),
            "captures_count": self._captures_count,
            "rois_configured": {
                "main": len(rois_cfg.main) >= 3,
                "side": len(rois_cfg.side) >= 3,
            },
        }

    def _is_local_video_file(self, source: int | str) -> bool:
        return isinstance(source, str) and not source.lower().startswith(
            ("rtsp://", "http://", "https://")
        ) and Path(source).exists()

    def _run_loop(self) -> None:
        vcfg = self.config.vision
        source = vcfg.source
        frame_interval = 1.0 / max(vcfg.target_fps, 0.5)
        is_video_file = self._is_local_video_file(source)

        if len(vcfg.rois.main) < 3 and len(vcfg.rois.side) < 3:
            self.logger.warning(
                "Chưa cấu hình vùng cửa ROI_MAIN / ROI_SIDE trong config.yaml. "
                "Hãy chạy 'python main.py --calibrate-roi' để vẽ vùng cửa."
            )

        try:
            self._detector.load()
        except Exception as exc:
            self.logger.exception("Không nạp được model YOLO: %s", exc)
            self._running = False
            return

        cap: cv2.VideoCapture | None = None
        try:
            while not self._stop_event.is_set():
                if cap is None or not cap.isOpened():
                    self._camera_connected = False
                    self.logger.info("Đang mở nguồn video/camera: %s", source)
                    cap = cv2.VideoCapture(source)
                    if not cap.isOpened():
                        self.logger.warning(
                            "Không mở được nguồn '%s'. Thử kết nối lại sau 2 giây...",
                            source,
                        )
                        cap.release()
                        cap = None
                        self._stop_event.wait(timeout=2.0)
                        continue
                    self._camera_connected = True
                    self.logger.info("Đã kết nối nguồn video/camera: %s", source)

                loop_start = time.monotonic()
                ok, frame = cap.read()
                if not ok or frame is None:
                    if is_video_file:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    self.logger.warning("Mất tín hiệu khung hình. Đang kết nối lại...")
                    self._camera_connected = False
                    cap.release()
                    cap = None
                    self._stop_event.wait(timeout=2.0)
                    continue

                detections = self._detector.detect_persons(frame)
                triggers = self._tracker.update(detections)

                for trigger in triggers:
                    rel_full, rel_face = self._capture.save(
                        frame=frame,
                        trigger=trigger,
                        polygons=self._tracker.polygons,
                    )
                    self._captures_count += 1
                    event = VisionEvent(
                        door=trigger.door,
                        confidence=trigger.confidence,
                        ts=trigger.ts,
                        snapshot_path=rel_full,
                        crop_path=rel_face,
                    )
                    self.mqtt_bus.publish_json(
                        self.config.mqtt.topics.vision_event,
                        event,
                    )

                elapsed = time.monotonic() - loop_start
                if elapsed > 0:
                    self._actual_fps = 1.0 / max(elapsed, frame_interval)
                sleep_time = frame_interval - elapsed
                if sleep_time > 0:
                    self._stop_event.wait(timeout=sleep_time)
        finally:
            if cap is not None:
                cap.release()
            self._camera_connected = False
