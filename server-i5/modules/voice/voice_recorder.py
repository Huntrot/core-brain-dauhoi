"""Quản lý ghi âm và lưu trữ Hồ sơ giọng mẫu (Voice Profiles) phục vụ AI Voice Cloning.

Người dùng chỉ cần thu 1 bản mẫu giọng (30s–2 phút) qua micro Laptop hoặc Web/iPhone,
lưu vào data/voice_samples/ + profiles.json để sau này AI Voice Cloning đọc mọi câu thoại mở rộng.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from core.logger import get_logger

ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".webm", ".m4a", ".ogg"}


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip().lower()).strip("_")
    return slug[:40] or "voice_profile"


class VoiceProfileManager:
    """Lưu trữ, liệt kê và xóa các hồ sơ giọng mẫu trong data/voice_samples/."""

    def __init__(self, samples_dir: Path) -> None:
        self._samples_dir = samples_dir
        self._samples_dir.mkdir(parents=True, exist_ok=True)
        self._index_file = self._samples_dir / "profiles.json"
        self._lock = threading.RLock()
        self._logger = get_logger("voice.recorder")

    def _read_index(self) -> list[dict[str, Any]]:
        if not self._index_file.exists():
            return []
        try:
            data = json.loads(self._index_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError) as exc:
            self._logger.warning("Không đọc được profiles.json (%s) — dùng danh sách rỗng.", exc)
            return []

    def _write_index(self, profiles: list[dict[str, Any]]) -> None:
        self._index_file.write_text(
            json.dumps(profiles, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._read_index()

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        with self._lock:
            for item in self._read_index():
                if item.get("id") == profile_id:
                    return item
            return None

    def get_sample_path(self, profile_id: str) -> Path | None:
        profile = self.get_profile(profile_id)
        if not profile:
            return None
        path = self._samples_dir / profile["filename"]
        return path if path.exists() else None

    def save_uploaded_sample(
        self,
        display_name: str,
        audio_bytes: bytes,
        ext: str = ".webm",
        clone_voice_id: str = "",
    ) -> dict[str, Any]:
        """Lưu bản ghi âm mẫu giọng mới (hoặc ghi đè hồ sơ cùng tên)."""
        if not audio_bytes:
            raise ValueError("Dữ liệu file ghi âm trống.")

        clean_ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
        if clean_ext not in ALLOWED_AUDIO_EXTS:
            raise ValueError(
                f"Định dạng âm thanh '{clean_ext}' không hỗ trợ. Chấp nhận: {sorted(ALLOWED_AUDIO_EXTS)}"
            )

        profile_id = _slugify(display_name)
        filename = f"{profile_id}{clean_ext}"
        target_file = self._samples_dir / filename

        with self._lock:
            profiles = self._read_index()
            # Xóa file cũ nếu profile_id tồn tại với phần mở rộng khác
            for existing in profiles:
                if existing.get("id") == profile_id and existing.get("filename") != filename:
                    old_file = self._samples_dir / existing["filename"]
                    old_file.unlink(missing_ok=True)

            target_file.write_bytes(audio_bytes)

            record: dict[str, Any] = {
                "id": profile_id,
                "display_name": display_name.strip() or profile_id,
                "filename": filename,
                "size_bytes": len(audio_bytes),
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "clone_voice_id": clone_voice_id.strip(),
            }

            updated = [p for p in profiles if p.get("id") != profile_id]
            updated.append(record)
            self._write_index(updated)

        self._logger.info(
            "Đã lưu hồ sơ giọng mẫu '%s' (%s bytes) -> %s",
            profile_id,
            len(audio_bytes),
            filename,
        )
        return record

    def delete_profile(self, profile_id: str) -> bool:
        with self._lock:
            profiles = self._read_index()
            target = next((p for p in profiles if p.get("id") == profile_id), None)
            if target is None:
                return False

            audio_file = self._samples_dir / target["filename"]
            audio_file.unlink(missing_ok=True)
            remaining = [p for p in profiles if p.get("id") != profile_id]
            self._write_index(remaining)

        self._logger.info("Đã xóa hồ sơ giọng mẫu '%s'.", profile_id)
        return True
