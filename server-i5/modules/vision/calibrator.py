"""Công cụ chấm chuột vẽ 2 đa giác vùng cửa ROI_MAIN và ROI_SIDE rồi lưu vào config.yaml.

Phím tắt trong cửa sổ hiệu chỉnh:
  - Click chuột trái : Thêm điểm cho vùng đang chọn
  - Click chuột phải : Xóa điểm vừa chấm
  - Phím 1           : Chọn vùng Cửa chính (main)
  - Phím 2           : Chọn vùng Cửa sau (side)
  - Phím r           : Xóa toàn bộ điểm của vùng đang chọn
  - Phím s           : Lưu tọa độ vào config.yaml
  - Phím q / ESC     : Thoát
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml

from core.config import AppConfig
from core.logger import get_logger

DOOR_COLORS: dict[str, tuple[int, int, int]] = {
    "main": (0, 220, 0),    # Xanh lá
    "side": (0, 165, 255),  # Cam
}


def save_rois_to_config(
    config_path: Path,
    rois: dict[str, list[list[int]]],
) -> None:
    """Lưu tọa độ 2 đa giác ROI_MAIN và ROI_SIDE vào config.yaml."""
    raw: dict[str, Any] = {}
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    raw.setdefault("vision", {})["rois"] = {
        "main": [[int(x), int(y)] for x, y in rois.get("main", [])],
        "side": [[int(x), int(y)] for x, y in rois.get("side", [])],
    }

    with config_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(raw, f, allow_unicode=True, sort_keys=False)


def _grab_reference_frame(source: int | str) -> np.ndarray:
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được nguồn video/camera: {source}")
    try:
        frame = None
        for _ in range(15):
            ok, img = cap.read()
            if ok and img is not None:
                frame = img
                break
        if frame is None:
            raise RuntimeError(f"Không đọc được khung hình từ nguồn: {source}")
        return frame
    finally:
        cap.release()


def run_roi_calibrator(config: AppConfig) -> None:
    """Mở cửa sổ vẽ đa giác ROI_MAIN / ROI_SIDE và lưu tọa độ vào config.yaml."""
    logger = get_logger("vision.calibrator")
    frame = _grab_reference_frame(config.vision.source)

    rois: dict[str, list[list[int]]] = {
        "main": [list(pt) for pt in config.vision.rois.main],
        "side": [list(pt) for pt in config.vision.rois.side],
    }
    state: dict[str, Any] = {"active": "main", "status_msg": ""}

    window_name = "AI Greeter Robot - ROI Calibrator (1:Main | 2:Side | R:Reset | S:Save | Q:Quit)"

    def _on_mouse(event: int, x: int, y: int, _flags: int, _param: Any) -> None:
        active = state["active"]
        if event == cv2.EVENT_LBUTTONDOWN:
            rois[active].append([x, y])
            state["status_msg"] = ""
        elif event == cv2.EVENT_RBUTTONDOWN and rois[active]:
            rois[active].pop()
            state["status_msg"] = ""

    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(window_name, _on_mouse)

    try:
        while True:
            canvas = frame.copy()
            overlay = canvas.copy()

            for door_name in ("main", "side"):
                pts = rois[door_name]
                color = DOOR_COLORS[door_name]
                if len(pts) >= 3:
                    poly = np.array(pts, dtype=np.int32)
                    cv2.fillPoly(overlay, [poly], color)
                    cv2.polylines(canvas, [poly], isClosed=True, color=color, thickness=2)
                elif len(pts) == 2:
                    cv2.line(canvas, tuple(pts[0]), tuple(pts[1]), color, 2)

                for pt in pts:
                    cv2.circle(canvas, tuple(pt), 5, color, -1)

                if pts:
                    label_pt = (pts[0][0], max(20, pts[0][1] - 10))
                    cv2.putText(
                        canvas,
                        f"ROI_{door_name.upper()} ({len(pts)} pts)",
                        label_pt,
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        color,
                        2,
                    )

            cv2.addWeighted(overlay, 0.2, canvas, 0.8, 0, canvas)

            header = (
                f"Active: ROI_{state['active'].upper()} | "
                "L-Click:Add  R-Click:Undo  1:Main  2:Side  R:Reset  S:Save  Q:Quit"
            )
            cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 36), (20, 20, 20), -1)
            cv2.putText(
                canvas,
                header,
                (10, 24),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                1,
            )

            if state["status_msg"]:
                cv2.putText(
                    canvas,
                    state["status_msg"],
                    (10, canvas.shape[0] - 15),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (0, 255, 255),
                    2,
                )

            cv2.imshow(window_name, canvas)
            key = cv2.waitKey(30) & 0xFF
            if key in (ord("q"), 27):  # q or ESC
                break
            elif key == ord("1"):
                state["active"] = "main"
            elif key == ord("2"):
                state["active"] = "side"
            elif key == ord("r"):
                rois[state["active"]].clear()
                state["status_msg"] = f"Da xoa ROI_{state['active'].upper()}"
            elif key == ord("s"):
                save_rois_to_config(config.config_path, rois)
                logger.info("Đã lưu tọa độ ROI vào %s: %s", config.config_path, rois)
                state["status_msg"] = "DA LUU THANH CONG VAO config.yaml!"
    finally:
        cv2.destroyAllWindows()
