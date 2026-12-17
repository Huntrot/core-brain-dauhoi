"""AI Greeter Robot — Robot Tiếp Thị / Lễ Tân Tự Động (SmartHomeSystem).

Entrypoint duy nhất cho Backend Modular Monolith (server-i5).

Các chế độ kích hoạt:
  - python main.py
  - python main.py --mock-robot
  - python main.py --modules orchestrator,voice,web,mock_robot
  - python main.py --calibrate-roi
  - python main.py --check-only
"""

from __future__ import annotations

import argparse
import importlib
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

# Đảm bảo import được core/* và modules/* bất kể chạy main.py từ thư mục nào
SERVER_ROOT = Path(__file__).resolve().parent
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from core.config import AppConfig, load_config
from core.events import OwnerControl, RobotCmd, RobotState, VisionEvent
from core.logger import get_logger, setup_logging
from core.module_base import BaseModule
from core.mqtt_bus import MqttBus
from core.registry import discover_available_modules, load_module_class


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI Greeter Robot — Robot Tiếp Thị / Lễ Tân Tự Động (SmartHomeSystem)"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=SERVER_ROOT / "config.yaml",
        help="Đường dẫn file config.yaml (mặc định: server-i5/config.yaml)",
    )
    parser.add_argument(
        "--modules",
        type=str,
        default=None,
        help="Danh sách module cần chạy, cách nhau bằng dấu phẩy (vd: orchestrator,voice,web)",
    )
    parser.add_argument(
        "--mock-robot",
        action="store_true",
        help="Bật thêm module giả lập ESP32 (mock_robot) để test End-to-End",
    )
    parser.add_argument(
        "--calibrate-roi",
        action="store_true",
        help="Mở công cụ chấm chuột vẽ vùng cửa ROI_MAIN / ROI_SIDE",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Kiểm tra nhanh config, schema, logging và kết nối pub/sub MQTT rồi thoát",
    )
    return parser.parse_args(argv)


def resolve_module_names(args: argparse.Namespace, config: AppConfig) -> list[str]:
    if args.modules is not None:
        names = [m.strip() for m in args.modules.split(",") if m.strip()]
    else:
        names = list(config.modules.enabled)

    if args.mock_robot and "mock_robot" not in names:
        names.append("mock_robot")
    return names


def run_self_check(config: AppConfig, mqtt_bus: MqttBus) -> int:
    """Tự kiểm tra A1: config + 4 event schemas + kết nối & pub/sub MQTT."""
    logger = get_logger("main.check")
    logger.info("=== BẮT ĐẦU SELF-CHECK A1 ===")
    logger.info("Dự án: %s", config.project.name)
    logger.info("MQTT Broker: %s:%s", config.mqtt.host, config.mqtt.port)
    logger.info("Web Dashboard: %s:%s", config.web.host, config.web.port)

    # 1. Kiểm tra 4 Pydantic schema chuẩn
    sample_events = [
        VisionEvent(door="main", confidence=0.92),
        RobotCmd(cmd="GO_MAIN", speed=config.orchestrator.default_robot_speed),
        RobotState(state="ARRIVED", door="main", dist_cm=85.0),
        OwnerControl(owner_speaking=True),
    ]
    for ev in sample_events:
        logger.info("Schema OK [%s]: %s", type(ev).__name__, ev.model_dump())

    # 2. Kiểm tra kết nối & pub/sub thật tới Mosquitto (fail-fast tối đa ~2s)
    if not mqtt_bus.connect(timeout=2.0, fail_fast=True):
        logger.error(
            "SELF-CHECK THẤT BẠI: Không kết nối được Mosquitto tại %s:%s. "
            "Hãy chạy Setup_Mosquitto.bat trước.",
            config.mqtt.host,
            config.mqtt.port,
        )
        return 1

    received_event = threading.Event()
    received_payload: dict[str, Any] = {}
    test_topic = "greeter/system/healthcheck"

    def _on_check_msg(_topic: str, payload: dict[str, Any]) -> None:
        received_payload.update(payload)
        received_event.set()

    try:
        mqtt_bus.subscribe_json(test_topic, _on_check_msg)
        time.sleep(0.2)
        ping_payload = {"ping": "smarthome-a1", "ts": int(time.time())}
        mqtt_bus.publish_json(test_topic, ping_payload)

        if received_event.wait(timeout=3.0) and received_payload.get("ping") == "smarthome-a1":
            logger.info("MQTT Pub/Sub Roundtrip OK: %s", received_payload)
            logger.info("=== SELF-CHECK A1 THÀNH CÔNG ===")
            return 0

        logger.error("SELF-CHECK THẤT BẠI: Không nhận lại được bản tin test trên '%s'.", test_topic)
        return 1
    finally:
        mqtt_bus.disconnect()


def start_modules(
    module_names: list[str],
    config: AppConfig,
    mqtt_bus: MqttBus,
) -> list[BaseModule]:
    """Tự động phát hiện, nạp, liên kết runtime và khởi động các module được bật."""
    logger = get_logger("main")
    available = discover_available_modules(SERVER_ROOT / "modules")
    logger.debug("Các module phát hiện trong modules/: %s", available)

    instances: list[BaseModule] = []
    by_name: dict[str, BaseModule] = {}

    for name in module_names:
        module_cls = load_module_class(name)
        if module_cls is None:
            logger.warning("Bỏ qua module không hợp lệ: '%s'", name)
            continue

        try:
            instance: BaseModule = module_cls(config=config, mqtt_bus=mqtt_bus)
            instances.append(instance)
            by_name[name] = instance
        except Exception as exc:
            logger.exception("Lỗi khi khởi tạo module '%s': %s", name, exc)

    # Liên kết runtime giữa các module trong cùng Modular Monolith (nếu module hỗ trợ)
    for instance in instances:
        attach_fn = getattr(instance, "attach_runtime", None)
        if callable(attach_fn):
            attach_fn(by_name)

    started: list[BaseModule] = []
    for instance in instances:
        try:
            instance.start()
            started.append(instance)
            logger.info("Đã khởi động module '%s'.", instance.name)
        except NotImplementedError as exc:
            logger.warning("Module '%s' chưa triển khai (%s) — bỏ qua.", instance.name, exc)
        except Exception as exc:
            logger.exception("Lỗi khi khởi động module '%s': %s", instance.name, exc)

    return started


def stop_modules(modules: list[BaseModule]) -> None:
    """Dừng các module theo thứ tự ngược lại để giải phóng tài nguyên an toàn."""
    logger = get_logger("main")
    for mod in reversed(modules):
        try:
            mod.stop()
            logger.info("Đã dừng module '%s'.", mod.name)
        except NotImplementedError:
            pass
        except Exception as exc:
            logger.exception("Lỗi khi dừng module '%s': %s", mod.name, exc)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(args.config)

    log_dir = config.resolve_path(config.logging.log_dir)
    log_file = setup_logging(level=config.logging.level, log_dir=log_dir)
    logger = get_logger("main")
    logger.info("Khởi chạy %s", config.project.name)
    logger.info("File log: %s", log_file)

    if args.calibrate_roi:
        try:
            cal_mod = importlib.import_module("modules.vision.calibrator")
            run_fn = getattr(cal_mod, "run_roi_calibrator", None)
            if run_fn is None:
                logger.warning("Công cụ vẽ ROI (A2) chưa được triển khai.")
                return 1
            run_fn(config)
            return 0
        except NotImplementedError as exc:
            logger.warning("Công cụ vẽ ROI chưa sẵn sàng: %s", exc)
            return 1

    mqtt_bus = MqttBus(config.mqtt)

    if args.check_only:
        return run_self_check(config, mqtt_bus)

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: Any) -> None:
        logger.info("Nhận tín hiệu dừng (%s). Đang tắt hệ thống an toàn...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    mqtt_bus.connect(timeout=5.0)
    module_names = resolve_module_names(args, config)
    logger.info("Danh sách module kích hoạt: %s", module_names)
    running_modules = start_modules(module_names, config, mqtt_bus)

    if not running_modules:
        logger.warning(
            "Hiện chưa có module nào đang chạy. Nhấn Ctrl+C để thoát "
            "(hoặc dùng --check-only để kiểm tra nhanh hạ tầng A1)."
        )

    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=0.5)
    except KeyboardInterrupt:
        logger.info("Nhận KeyboardInterrupt. Đang tắt hệ thống...")
    finally:
        stop_modules(running_modules)
        mqtt_bus.disconnect()
        logger.info("Hệ thống đã dừng sạch sẽ.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
