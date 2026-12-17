"""Tự động phát hiện và nạp module mở rộng theo chuẩn Modular Monolith (không cần __init__.py).

Quy ước cho bất kỳ tính năng mới nào trong tương lai:
  1. Tạo thư mục: modules/<ten_tinh_nang>/service.py
  2. Định nghĩa 1 lớp kế thừa BaseModule (đặt name = "<ten_tinh_nang>")
  3. Thêm "<ten_tinh_nang>" vào config.yaml -> modules.enabled
  => Core Brain tự động nạp và quản lý vòng đời mà không cần sửa main.py!
"""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path

from core.logger import get_logger
from core.module_base import BaseModule


def discover_available_modules(modules_root: Path) -> list[str]:
    """Quét thư mục modules/ tìm mọi thư mục con có file service.py."""
    if not modules_root.exists():
        return []
    found: list[str] = []
    for child in sorted(modules_root.iterdir()):
        if child.is_dir() and not child.name.startswith(("_", ".")) and (child / "service.py").exists():
            found.append(child.name)
    return found


def load_module_class(module_name: str) -> type[BaseModule] | None:
    """Import modules.<module_name>.service và tìm lớp con của BaseModule."""
    logger = get_logger("core.registry")
    import_path = f"modules.{module_name}.service"
    try:
        py_mod = importlib.import_module(import_path)
    except ModuleNotFoundError:
        logger.warning("Không tìm thấy module '%s' (%s).", module_name, import_path)
        return None

    for _attr_name, obj in inspect.getmembers(py_mod, inspect.isclass):
        if issubclass(obj, BaseModule) and obj is not BaseModule and obj.__module__ == py_mod.__name__:
            return obj

    logger.warning("File '%s' không chứa lớp con nào của BaseModule.", import_path)
    return None
